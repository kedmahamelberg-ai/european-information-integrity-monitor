"""Complete one official server's omitted intermediate without changing root trust."""
from functools import lru_cache
import hashlib
from pathlib import Path
import ssl
from urllib.parse import urlsplit

INTERMEDIATE = Path(__file__).resolve().parents[1] / 'config/certificates/certum-dv-tls-g2-r39.pem'
INTERMEDIATE_SHA256 = '83c0a5a76844c840dfaf820ffd02adf6573a26823ef6af758a3384a0ac044083'


@lru_cache(maxsize=1)
def moldova_context():
    # This intermediate is not a root or a leaf trust exception. The chain
    # must still terminate at an existing system-trusted root. Never enable
    # partial-chain validation, disable expiry checks or bypass hostname checks.
    pem = INTERMEDIATE.read_text()
    der = ssl.PEM_cert_to_DER_cert(pem)
    if hashlib.sha256(der).hexdigest() != INTERMEDIATE_SHA256:
        raise RuntimeError('Reviewed Moldova intermediate certificate changed')
    context = ssl.create_default_context()
    context.verify_flags &= ~getattr(ssl, 'VERIFY_X509_PARTIAL_CHAIN', 0)
    context.load_verify_locations(cadata=pem)
    if context.verify_mode != ssl.CERT_REQUIRED or not context.check_hostname:
        raise RuntimeError('Official source TLS verification must remain enabled')
    return context


def official_tls_context(url):
    parsed = urlsplit(url)
    if parsed.scheme == 'https' and parsed.hostname in {'gov.md', 'www.gov.md'}:
        return moldova_context()
    return None
