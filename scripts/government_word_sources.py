"""Bounded full-text extraction for official legacy binary Word attachments."""

import re
import shutil
import subprocess
import tempfile

OLE_WORD_MAGIC = bytes.fromhex("d0cf11e0a1b11ae1")
MAX_WORD_BYTES = 2_000_000


def attachment_title_matches(text, title):
    """Bind an official full-text attachment to its archive speaker and event."""
    normalize = lambda value: re.sub(r"[^a-z0-9]+", " ", value.casefold()).strip()
    expected = normalize(re.sub(r"^Full text:\s*", "", title, flags=re.I))
    heading = normalize(text[:800])
    if expected and expected in heading:
        return True
    # Publisher headlines often call a premier "Chinese Premier" while the
    # document uses "Premier of the State Council". Accept that variation only
    # for a keynote speech with the same named speaker and dated event.
    match = re.fullmatch(
        r"Full text:\s*Keynote speech by (.+?) at (?:the )?opening ceremony of (.+)",
        title, flags=re.I)
    if not match:
        return False
    speaker = normalize(match.group(1)).split()
    event = normalize(match.group(2))
    compact = lambda value: " ".join(token for token in value.split() if token != "the")
    return (len(speaker) >= 2 and len(event.split()) >= 4
            and "keynote speech" in heading[:250]
            and " ".join(speaker[-2:]) in heading[:250]
            and compact(event) in compact(heading[:500]))


def extract_legacy_word(document, title):
    """Reject unreadable/encrypted/mismatched sources rather than return a notice."""
    if not document.startswith(OLE_WORD_MAGIC) or len(document) > MAX_WORD_BYTES:
        raise RuntimeError("Official legacy Word attachment has invalid format or size")
    executable = shutil.which("antiword")
    if not executable:
        raise RuntimeError("Official legacy Word attachment requires the antiword reader")
    # Fixed command, stdin, no shell and a timeout. Files bound retained output;
    # neither a parser error nor a partial body is an acceptable source fallback.
    with tempfile.TemporaryFile() as output, tempfile.TemporaryFile() as errors:
        try:
            result = subprocess.run(
                [executable, "-m", "UTF-8.txt", "-w", "0", "-"],
                input=document, stdout=output, stderr=errors, timeout=10, check=False)
        except (OSError, subprocess.TimeoutExpired) as error:
            raise RuntimeError("Official legacy Word attachment could not be read completely") from error
        output.seek(0)
        raw = output.read(MAX_WORD_BYTES + 1)
    if result.returncode or len(raw) > MAX_WORD_BYTES:
        raise RuntimeError("Official legacy Word attachment could not be read completely")
    try:
        text = " ".join(raw.decode("utf-8").split())
    except UnicodeDecodeError as error:
        raise RuntimeError("Official legacy Word attachment has invalid text encoding") from error
    if len(text) < 300 or not attachment_title_matches(text, title):
        raise RuntimeError("Official attachment title does not match the archive record")
    return text
