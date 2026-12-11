"""Source-bound copy checks; words and numbers never assign topic labels."""
import re
import json
import unicodedata
from pathlib import Path

# These are observed output-corruption shapes, not language or topic filters.
# A literal occurrence in the supplied source remains quotable.
_COPY_ARTIFACT = re.compile(r"(?<=[A-Za-z])\|(?=[A-Za-z])|[,;]\s*\.json\b|[\ufffd\U00010102]|[A-Za-z][’']\d{2,}(?:[.,]\d+)+\b|\b(?:and|or|but)[’'][A-Za-z]{2,}\b", re.I)
_COPY_ENDING = re.compile(r'\b(?:a|an)\s+(?:capable|effective|reliable|powerful|strong)[.!?]?\s*$', re.I)
_COPY_JOINED_VERB = re.compile(r'\b(?:improve|increase|reduce|ensure|strengthen|moderni[sz]e)(?:-[A-Za-z]+){3,}\b', re.I)
_COPY_MIXED_SCRIPT = re.compile(r'(?:[A-Za-z][\u0370-\u03ff\u0400-\u052f\u3040-\u30ff\u3400-\u9fff]|[\u0370-\u03ff\u0400-\u052f\u3040-\u30ff\u3400-\u9fff][A-Za-z])\S*')
_COPY_SEPARATORS = re.compile(r'\|{2,}|[A-Za-z][’\']?[A-Za-z]*_[A-Za-z]+')
_COPY_CYRILLIC_TOKEN = re.compile(r'[\u0400-\u052f]{2,}')
_COPY_WORD = re.compile(r"[A-Za-z0-9]+(?:[’'][A-Za-z0-9]+)*[’']?")
_COPY_DANGLING_OBJECT = re.compile(
    r'\b(?:expanding|increasing|promoting)\s+(?:agricultural|municipal|national|Georgian)[.!?]?\s*$', re.I)
_COPY_DANGLING_PREPOSITION = re.compile(r'\b(in|of|to|for|with|from|and|or)[;,.!?]\s*$', re.I)
_COPY_DANGLING_POSSESSIVE = re.compile(r"\b(?:the|a|an|its)\s+[A-Za-z][A-Za-z -]{1,70}[’']s[.!?]\s*$", re.I)
_COPY_JOINED_NEGATION = re.compile(
    r'\b(?:does|do|did)\s+not[A-Z][A-Za-z]+\b')
_COPY_INCOMPLETE_REPORT = re.compile(
    r'\b(?:the\s+)?(?:source|article|release|statement|text)\s+'
    r'(?:does|did)\s+not\s*(?:report|state|specify|describe|confirm|explain|provide)'
    r'\s*[;,.!?]?\s*$', re.I)
_COPY_FUSED_AI = re.compile(r'\b(?:to|for|with|on|about|including)AI(?=\b|[-A-Z])')
_COPY_OBSERVED_FUSION = re.compile(r'\bandgreateraccountabilityfor\b',re.I)
_COPY_AI_WORD_FUSION = re.compile(r'\b[A-Za-z]*artificialintelligence[A-Za-z]*\b',re.I)
_COPY_OBSERVED_MALFORMATION = re.compile(
    r'\breport\s*,\s*-informed\s*,\s*by-|\bantibiotic-resistantance-related\?'
    r'|\bwater-sectoral\?',re.I)
_COPY_JOINED_CONJUNCTION = re.compile(r'\b(?:and|but|or)[A-Z][a-z]+')
_COPY_GARBLED_COMPOUND_QUESTION = re.compile(r'\b[A-Za-z]+(?:-[A-Za-z]+){2,}\?\s*$')
_COPY_JOINED_COMMA = re.compile(r',[A-Za-z-][A-Za-z-]*|,\d{1,2}\?\s*$')
_COPY_GARBLED_HYPHEN_CHAIN = re.compile(r'\b[A-Za-z]+(?:-[A-Za-z]+){3,}[.!?]?\s*$')
_COPY_GARBLED_EU_STRATEGY = re.compile(r'\bEU-sectoral-strategy\b', re.I)
_COPY_JOINED_NUMBER_QUESTION = re.compile(r'\b(?:and|or|but)\d{1,2}\?\s*$', re.I)
_COPY_GARBLED_CANDIDATE_STATUS = re.compile(r'\bfor candidate-country-status[.!?]?\s*$', re.I)
_COPY_GARBLED_EMDASH_QUESTION = re.compile(
    r'\b[A-Za-z]+(?:-[A-Za-z]+){2,}[—–][A-Za-z]+\?\s*$')


def numbered_quote_prefix(source,quote):
    """Recognize a quote ending in the next item number of a consecutive list."""
    clean=lambda value:' '.join(str(value or '').split()).casefold()
    original,value=clean(source),clean(quote)
    match=re.fullmatch(r'(.+\S)\s+(\d{1,2})\.',value)
    if not match or not 2<=int(match[2])<=98:return None
    number=int(match[2])
    own_marker=re.match(str(number-1)+r'\.\s+',value)
    pattern=(r'(?<![\w.])'+(re.escape(value) if own_marker else
             str(number-1)+r'\.\s+'+re.escape(value)))
    for located in re.finditer(pattern,original):
        tail=original[located.end():]
        following=re.search(r'(?<![\w.])(\d{1,2})\.\s+(?=[^\W\d_])',tail)
        if re.match(r'\s+[^\W\d_]',tail) and following and int(following[1])==number+1:
            # Preserve the reviewed quotation's exact original spelling/case.
            return re.sub(r'\s+\d{1,2}\.$','',str(quote).strip()).strip()
    return None


def ai_quote_only_middle_of_list(quote):
    """Hold an AI mention offered only as an entry of a broad list.

    This is a review gate, never an automatic negative AI decision. A source
    with a concrete AI project should supply that project's own evidence.
    """
    value = str(quote or '')
    for match in re.finditer(r'\b(?:artificial intelligence|AI)\b', value, re.I):
        if value[:match.start()].rstrip().endswith(',') and value[match.end():].lstrip().startswith(','):
            return True
        # A final "and addressing AI challenges" entry is still an agenda
        # mention. The old middle-entry check missed it because no comma
        # follows the AI term before the speaker attribution.
        before = value[:match.start()]
        if (re.search(r'\b(?:such as|including)\b[^.!?]{0,400},[^.!?]{0,250},\s*'
                      r'(?:and|or)\s+[^.!?]{0,120}
def ai_quote_names_funded_project(quote):
    """Keep a named, costed AI investment eligible despite a technology list.

    A concrete recipient receiving funds to invest in AI is different from a
    diplomatic wish list or a release-wide sector inventory. The source quote
    must carry the recipient, amount and investment action together.
    """
    value = str(quote or '')
    return bool(re.search(
        r'\b[A-Z][A-Za-z0-9 .&-]{2,80}\s+is receiving:\s*\$[\d,]+'
        r'(?:\s*\([^)]{1,40}\))?\s+to invest in\b', value)
        and re.search(r'\b(?:artificial intelligence|AI)\b', value, re.I))


def fused_copy_artifacts(source,fields):
    """Only observed spacing corruptions; never split words by dictionary guess."""
    original=(source or '').casefold()
    return [{'field':field,'artifact':match[0]}
            for field,value in fields.items() if isinstance(value,str)
            for pattern in (_COPY_FUSED_AI,_COPY_OBSERVED_FUSION,_COPY_AI_WORD_FUSION,_COPY_OBSERVED_MALFORMATION,_COPY_JOINED_CONJUNCTION,_COPY_GARBLED_COMPOUND_QUESTION,
                            _COPY_JOINED_COMMA,_COPY_GARBLED_HYPHEN_CHAIN,_COPY_GARBLED_EU_STRATEGY,_COPY_JOINED_NUMBER_QUESTION,_COPY_GARBLED_CANDIDATE_STATUS,_COPY_GARBLED_EMDASH_QUESTION)
            for match in pattern.finditer(value) if match[0].casefold() not in original]


def collapsed_source_phrases(source, value):
    """Find generated tokens that erase spaces in an actual source phrase.

    This does not split unfamiliar words or infer facts from a dictionary.
    Preserve literal source tokens and hyphenated compounds. Only compare
    whitespace-separated spans in this exact input, including a retained
    English translation at the final publication boundary.
    """
    normalize = lambda s: s.casefold().replace('’', "'")
    original = normalize(source or '')
    tokens = list(_COPY_WORD.finditer(original))
    candidates = {normalize(m[0]) for m in _COPY_WORD.finditer(value)
                  if len(m[0]) >= 12 and normalize(m[0]) not in original}
    if not candidates:
        return []
    matches = set()
    for pos, token in enumerate(tokens):
        joined, end = token[0], token.end()
        for nxt in tokens[pos + 1:pos + 6]:
            if not original[end:nxt.start()].isspace():
                break
            joined += nxt[0]
            end = nxt.end()
            if joined in candidates:
                matches.add(joined)
    return sorted(matches)


def unsupported_copy_artifacts(source, fields):
    """Hold garbled generated prose without rewriting or retrying it."""
    original = (source or '').casefold()
    issues = [{'field': field, 'artifact': match[0]}
            for field, value in fields.items() if isinstance(value, str)
            for pattern in (_COPY_ARTIFACT, _COPY_ENDING, _COPY_JOINED_VERB,
                            _COPY_MIXED_SCRIPT, _COPY_SEPARATORS, _COPY_DANGLING_OBJECT,
                            _COPY_CYRILLIC_TOKEN, _COPY_JOINED_NEGATION,
                            _COPY_DANGLING_POSSESSIVE,
                            _COPY_INCOMPLETE_REPORT,_COPY_FUSED_AI,_COPY_OBSERVED_FUSION,_COPY_AI_WORD_FUSION,_COPY_OBSERVED_MALFORMATION,_COPY_JOINED_CONJUNCTION,_COPY_GARBLED_COMPOUND_QUESTION,
                            _COPY_JOINED_COMMA,_COPY_GARBLED_HYPHEN_CHAIN,_COPY_GARBLED_EU_STRATEGY,_COPY_JOINED_NUMBER_QUESTION,_COPY_GARBLED_CANDIDATE_STATUS,_COPY_GARBLED_EMDASH_QUESTION)
            for match in pattern.finditer(value)
            if match[0].casefold() not in original]
    for field, value in fields.items():
        if not isinstance(value, str):
            continue
        issues.extend({'field': field, 'artifact': f'unsupported_format_character_U+{ord(char):04X}'}
                      for char in sorted(set(value))
                      if unicodedata.category(char) == 'Cf' and char not in (source or ''))
        issues.extend({'field': field, 'artifact': word}
                      for word in collapsed_source_phrases(source, value))
        # English copy can quote native names, but an unrelated isolated
        # script fragment must not pass merely because punctuation separates
        # it from the Latin text. Accented Latin letters remain ordinary text.
        for token in re.finditer(r'[^\W\d_]+', value):
            native_alias = (re.search(r'[A-Z][A-Za-z0-9-]*\s+\($', value[:token.start()])
                            and value[token.end():].startswith(')'))
            if (any(unicodedata.category(char).startswith('L')
                    and 'LATIN' not in unicodedata.name(char, '')
                    for char in token[0]) and not native_alias and not re.search(
                        r'(?<!\w)' + re.escape(token[0].casefold()) + r'(?!\w)', original)):
                issues.append({'field': field, 'artifact': token[0]})
        ending = _COPY_DANGLING_PREPOSITION.search(value)
        if ending and not re.search(r'(?<!\w)' + re.escape(ending[0].strip().casefold()), original):
            previous = re.findall(r'[A-Za-z]+', value[:ending.start()].casefold())[-1:]
            phrasal_in = {'opt', 'opts', 'opted', 'opting', 'log', 'logs', 'logged',
                          'logging', 'sign', 'signs', 'signed', 'signing', 'check',
                          'checks', 'checked', 'checking', 'join', 'joins', 'joined'}
            if not (ending[1].casefold() == 'in' and previous and previous[0] in phrasal_in):
                issues.append({'field': field, 'artifact': ending[0]})
        if (field in {'english_summary', 'short_english_summary'} and len(value.split()) >= 30
                and not re.search(r'[.!?][\"”’\')\]]*\s*$', value)
                and value.casefold() not in original):
            issues.append({'field': field, 'artifact': 'unfinished_summary_sentence'})
    return issues

SOURCE_EVIDENCE_GUIDANCE = (
    "An evidence_quote is a continuous literal passage, not a paraphrase or reconstructed "
    "sentence. Keep its words and their order; only whitespace and typographic quotation "
    "variants may differ. If the official source is already English, preserve its complete "
    "wording in english_translation; write any paraphrase only in the separate summary or "
    "ticker. For a non-English source, translate faithfully without adding security claims, "
    "and quote the supplied English translation literally when classifying. When auditing, "
    "equivalent wording can be correct in unquoted summaries but is not sufficient for an "
    "evidence quotation. Do not repair a purported quote by silently rewriting the source. "
    "A rationale that explicitly describes a qualifying fact, such as nuclear threats, "
    "already explains that label without spelling out its topic code. Do not report that "
    "semantic match as a mismatch. To meet copy limits, omit secondary detail instead of "
    "joining an ordinary phrase with invented hyphens or changing its spaces. Retain "
    "natural established compounds and the source's actual proposal/approval status."
)

COPY_FACT_GUIDANCE = (
    SOURCE_EVIDENCE_GUIDANCE + " " +
    "Before returning copy, check each number against its exact source proposition: "
    "actor, action, unit, programme, place and time period. Count a complete enumeration "
    "instead of guessing its length. Keep summary and ticker counts consistent. "
    "A number appearing elsewhere in the source is not evidence for another claim. "
    "Preserve totals versus components and proposals versus completed actions; name the "
    "actual appointing or approving authority, not merely the body authorising it. "
    "Keep funding amounts bound to their stated period: an allocation over several "
    "years is a total for that period, not an annual payment. Each donor does not mean "
    "each year. Never annualise or multiply a multi-year total unless the source "
    "explicitly states a yearly rate; preserve genuine annual payments as annual. "
    "Do not invent completion, signed agreements, or irrelevant claims about their absence. "
    "Translate every supplied passage, including its ending. Never insert an invented "
    "source-ending, truncation or omitted-text notice. A literal source quotation may "
    "contain such words, but do not add them yourself. For short tickers, omit a nonessential "
    "number rather than invent or change it to meet the word limit. "
    "When auditing, first read the saved sentence with its full grammatical scope. "
    "Do not allege programme-count conflation where the sentence already separates them. "
    "A correctly stated aggregate such as 46 plus 3 equals 49 is not an error. "
    "Omitting a secondary detail from a short summary is not itself a false claim."
)

_WORDS = dict(zip(('one','two','three','four','five','six','seven','eight','nine','ten',
                  'eleven','twelve','thirteen','fourteen','fifteen','sixteen','seventeen',
                  'eighteen','nineteen','twenty'), range(1,21)))
_NUMBER = r'(?:\d+|' + '|'.join(_WORDS) + r')'
_APPOINTMENT = re.compile(
    r'\b([A-Z][\w\-]+(?:\s+[A-Z][\w\-]+){0,4})\s+was appointed\s+(?:as\s+)?ambassador to\s+'
    r'([^.,;\n]+?)(?=,|\.|;|\n|$)')
_COUNTRIES = re.compile(r'\b(?:appointments?|ambassadors?)\s+to\s+('+_NUMBER+r')\s+countries\b',re.I)
_PEOPLE = re.compile(r'\b(?:appoints?|appointed|appointing)\s+('+_NUMBER+r')\s+(?:new\s+)?ambassadors?\b',re.I)
_TRUNCATION = re.compile(
    r'\[\s*(?:the\s+)?(?:(?:(?:supplied|provided)\s+)?source(?:\s+text)?\s+ends\s+here|translation\s+(?:is\s+)?truncated|'
    r'(?:remaining|rest\s+of\s+the)\s+text\s+omitted)\s*[.!]?\s*\]|'
    r'\b(?:the\s+)?(?:(?:(?:supplied|provided)\s+)?source(?:\s+text)?|(?:supplied|provided)\s+text)\s+ends\s+mid[- ]sentence'
    r'(?:\s+after\s+[“"\'][^”"\'\n]*[”"\'])?\s*[.!]?',re.I)


def enumeration_facts(source):
    """Only a publisher's explicitly complete appointment list is countable.

    A generic mention, historical total or partial example list is insufficient.
    Keep people and distinct destination counts separate.
    """
    if not re.search(r'\bappointed the following ambassadors\b',source,re.I):
        return None
    rows = list(_APPOINTMENT.finditer(source))
    if len(rows) < 2:
        return None
    # One diplomat can cover several countries. Even a country name containing
    # 'and' is ambiguous here; decline to infer its count rather than guess.
    ambiguous_destinations = (any(re.search(r'\b(?:and|also|concurrently)\b|&', m[2], re.I) for m in rows)
                              or re.search(r'\b(?:concurrently|non-resident)\b', source, re.I))
    return {'ambassadors':len({m[1].casefold() for m in rows}),
            'countries':None if ambiguous_destinations else len({m[2].strip().casefold() for m in rows}),
            'evidence':' '.join(m[0] for m in rows)}


def foreign_minister_count_issues(source, fields):
    """Count only an explicitly complete, recognized-country signatory list.

    This is a copy check, never a topic or actor-role decision. Ambiguous
    conjunctions, organizations and unfamiliar names make the count unavailable.
    """
    match = re.search(r'\bForeign Ministers of ([^.;:]{1,1600}?)\s+condemn\b', source, re.I)
    if not match:
        return []
    root = Path(__file__).resolve().parents[1]
    catalog = json.loads((root / 'config/government_role_countries.json').read_text())
    names = {x['name'].casefold():x['iso3'] for x in catalog['countries']}
    names.update({'united states':'USA'})
    for country in json.loads((root / 'config/countries.json').read_text())['countries']:
        names.update({x.casefold():country['iso3'] for x in
                      (country['country_name'],country['common_english_name'],*country.get('variants',[]))})
    pieces = match[1].split(',')
    last, separator, final = pieces.pop().rpartition(' and ')
    if not separator:
        return []
    pieces.extend([last,final])
    countries=[]
    for piece in pieces:
        name=' '.join(piece.casefold().split()).removeprefix('the ')
        if name not in names:
            return []
        countries.append(names[name])
    total=len(set(countries))
    if total < 2:
        return []
    issues=[]
    for field,value in fields.items():
        if not isinstance(value,str):
            continue
        for number in re.finditer(r'\b(?:foreign\s+)?ministers\s+(?:from|of)\s+(\d+)\s+countries\s+(?:jointly\s+)?condemn\b',value,re.I):
            if int(number[1]) != total:
                issues.append({'field':field,'kind':'editorial','evidence':match[0],
                               'explanation':f'The complete named-country list gives {total} countries; copy says {number[1]}.'})
    return issues


def cabinet_agenda_count_issues(source, fields):
    """Keep a nested personnel sublist distinct from the whole cabinet agenda."""
    marker = re.search(r'\b(?:odlučila\s+o|decided\s+on)\s*:', source, re.I)
    if not marker:
        return []
    agenda = source[marker.end():]
    main = {int(value) for value in re.findall(
        r'(?<![\w.\-])(\d{1,2})\.(?!\d)\s+(?=[^\W\d_])', agenda)}
    main_count = 0
    while main_count + 1 in main and main_count < 50:
        main_count += 1
    children = {}
    for parent, child in re.findall(r'(?<![\w.\-])(\d{1,2})\.(\d{1,2})\.(?!\d)\s+', agenda):
        children.setdefault(int(parent), set()).add(int(child))
    if (main_count < 2 or not children
            or any(parent > main_count or values != set(range(1, max(values) + 1))
                   for parent, values in children.items())):
        return []
    child_counts = {len(values) for values in children.values()}
    leaf_count = main_count - len(children) + sum(map(len, children.values()))
    claim = re.compile(r'\b(?:decided|voted|ruled|approved)\b[^.!?;]{0,130}?\b('
                       + _NUMBER + r')\s+(?:(?:listed|agenda|numbered)\s+)?'
                       r'(?:matters|items|decisions)\b', re.I)
    issues = []
    for field, value in fields.items():
        if not isinstance(value, str):
            continue
        for match in claim.finditer(value):
            word = match[1].lower()
            count = int(word) if word.isdigit() else _WORDS[word]
            if count in child_counts and count not in {main_count, leaf_count}:
                issues.append({'field': field, 'kind': 'editorial',
                    'evidence': f'{main_count} main agenda headings; nested sublists of '
                                + ', '.join(map(str, sorted(child_counts))) + ' items.',
                    'explanation': f'Saved copy uses a nested sublist count ({count}) as '
                                   f'the whole agenda count; the source has {main_count} main '
                                   f'headings and {leaf_count} leaf entries.'})
    return issues


def copy_fact_issues(source, fields):
    issues = (nomination_count_issues(source, fields) + foreign_minister_count_issues(source, fields)
              + cabinet_agenda_count_issues(source, fields) + faroese_office_issues(source, fields))
    # Parliamentary approval of ratification is a stage in the agreement
    # process when the same release says that procedures remain unfinished.
    if ("ha approvato la ratifica dell'Accordo di Associazione" in source
            and "Il completamento delle procedure previste dalle parti" in source):
        for field, value in fields.items():
            if isinstance(value, str) and re.search(r'\bparliament\s+ratif(?:ies|ied)\b', value, re.I):
                issues.append({'field': field, 'kind': 'editorial',
                    'evidence': "ha approvato la ratifica dell'Accordo di Associazione",
                    'explanation': 'Parliament approved ratification; the official release says further procedures remain.'})
    # This cabinet notice records decisions *on proposals*. It does not say
    # that the proposed constitutional change took effect. Hold the two
    # observed English overstatements while leaving other cabinet decisions
    # and later, explicit adoption notices to their own source review.
    if re.search(r'Predlogu amandmana na Predlog za promjenu Ustava Crne Gore', source, re.I):
        for field, value in fields.items():
            if not isinstance(value, str):
                continue
            asserted_change = (re.search(r'\b(?:amended|amending)\b[^.!?]{0,40}\bConstitution\b', value, re.I)
                               and not re.search(r'\b(?:proposal|proposed|draft)\b', value, re.I))
            asserted_approval = re.search(
                r'\b(?:approves?|approved|adopts?|adopted)\b[^.!?]{0,120}'
                r'\bconstitutional amendment proposals?\b', value, re.I)
            if asserted_change or asserted_approval:
                issues.append({'field': field, 'kind': 'editorial',
                    'evidence': 'Predlogu amandmana na Predlog za promjenu Ustava Crne Gore',
                    'explanation': 'The official notice says the cabinet decided on a proposal; it does not establish an enacted constitutional change or approval of the amendment proposal.'})
    # An article that names a funding round may link its recipient breakdown
    # separately.  Absence from the extracted release body is not evidence that
    # no AI recipient or allocation was identified by the publisher.  Hold such
    # generated negative claims for source review; never infer an allocation.
    if re.search(r'\b(?:artificial intelligence|AI)\b', source, re.I):
        for field, value in fields.items():
            if not isinstance(value, str):
                continue
            claim = re.search(
                r'\b(?:does not|doesn.t|did not|didn.t|fails to|no)\s+'
                r'(?:identify|specify|name|list|disclose|report|give|provide)?\s*'
                r'(?:an?\s+|any\s+)?AI[- ]specific\s+'
                r'(?:recipient|company|project|allocation|funding|amount)s?\b',
                value, re.I)
            if claim and claim[0].casefold() not in source.casefold():
                issues.append({'field': field, 'kind': 'editorial',
                    'evidence': 'AI and a funding announcement occur in the source; linked official recipient details may be separate.',
                    'explanation': 'The negative AI-recipient or allocation claim is not source-stated. Review official linked backgrounders before publishing it.'})
    # A bare media advisory announces a future press event, not the content of
    # the embargoed decision. Hold generated claims of an unspecified measure
    # when the full source offers only the future-announcement notice.
    if (re.search(r'\bMedia advisory\b', source, re.I)
            and re.search(r'\bwill make a significant announcement regarding\b', source, re.I)
            and not re.search(r'\b(?:measure|initiative|policy|programme|program|grant|investment)\b', source, re.I)):
        for field,value in fields.items():
            if (isinstance(value,str)
                    and re.search(r'\bwill announce\b[^.!?]{0,100}\bmeasure\b', value, re.I)):
                issues.append({'field':field,'kind':'editorial',
                    'evidence':'The complete media advisory states only a future announcement and embargoed briefing.',
                    'explanation':'A specific measure is not disclosed in this advisory; describe the announcement without supplying its content.'})
    facts = enumeration_facts(source)
    if facts is None:
        return issues
    for field, value in fields.items():
        if not isinstance(value,str):
            continue
        for pattern,unit in ((_COUNTRIES,'countries'),(_PEOPLE,'ambassadors')):
            if facts[unit] is None:
                continue
            for match in pattern.finditer(value):
                word=match[1].lower()
                count=int(word) if word.isdigit() else _WORDS[word]
                if count != facts[unit]:
                    issues.append({'field':field,'kind':'editorial',
                        'evidence':facts['evidence'],
                        'explanation':f'Complete official list gives {facts[unit]} {unit}; saved copy says {count}.'})
    return issues


def faroese_office_issues(source, fields):
    """The Faroese head-of-government title is not a legal profession."""
    title = re.search(r'\b(?:lögmann\w*|løgma(?:ður|nn\w*))\s+Færeyja\b', source, re.I)
    if not title:
        return []
    return [{'field':field, 'kind':'editorial', 'evidence':title[0],
             'explanation':'The Faroese office is prime minister, not lawyer.'}
            for field,value in fields.items() if isinstance(value,str)
            and re.search(r'\b(?:Faroe Islands?\s+lawyer|Faroese\s+lawyer|lawyer\s+(?:of|from)\s+(?:the\s+)?Faroe Islands?)\b', value, re.I)]


def nomination_count_issues(source, fields):
    """Count only a complete, uniform board-membership nomination list.

    Reappointment for a second term is another nomination, not another person
    or another occupied board position. Mixed roles or unparsed text abstain.
    """
    marker = 'NOMINATIONS SENT TO THE SENATE:'
    if marker not in source:
        return []
    tail = source.split(marker, 1)[1].strip()
    row = re.compile(r"\b([A-Z][\w’'-]+(?:\s+[A-Z][\w’'-]+){1,4}), of [^.,]+, "
                     r"to be a Member of the Board of Directors of the ([^.]+?) for "
                     r"(?:the remainder of the term|a term) expiring [^.]+\.")
    rows = list(row.finditer(tail))
    remainder = re.sub(r'\(Reappointment\)', '', row.sub('', tail)).strip()
    if not rows or remainder or len({m[2] for m in rows}) != 1:
        return []
    people = len({m[1] for m in rows})
    board = re.escape(rows[0][2])
    counts = [(re.compile(r'\b('+_NUMBER+r')\s+(?:'+board+r'\s+)?(?:board\s+)?nominations\b', re.I),len(rows),'nominations'),
              (re.compile(r'\b('+_NUMBER+r')\s+(?:distinct\s+)?(?:people|persons|nominees)\b', re.I),people,'people')]
    if people < len(rows) and '(Reappointment)' in tail:
        counts.append((re.compile(r'\b('+_NUMBER+r')\s+(?:'+board+r'\s+)?board positions\b',re.I),
                       people,'board positions'))
    issues = []
    for field, value in fields.items():
        if not isinstance(value, str):
            continue
        for pattern, expected, unit in counts:
            for match in pattern.finditer(value):
                word = match[1].lower()
                count = int(word) if word.isdigit() else _WORDS[word]
                if count != expected:
                    issues.append({'field':field,'kind':'editorial','evidence':tail,
                                   'explanation':f'Complete board list gives {len(rows)} nominations for {people} people; copy says {count} {unit}.'})
    return issues


def invented_translation_notice(source, translated):
    """Reject fabricated omission markers without rejecting quoted originals."""
    original = ' '.join(source.casefold().split())
    for match in _TRUNCATION.finditer(translated or ''):
        if ' '.join(match[0].casefold().split()) not in original:
            return True
    # Legacy fragments can be individually well formed yet invent a cutoff at
    # their join: "Our foreign…\nPolitics" or "sustain …\n…cultural life".
    # Keep genuine source ellipses quotable rather than banning punctuation.
    if not re.search(r'…|\.{3}', source) and re.search(
            r'(?:…|\.{3})[ \t]*\r?\n[ \t]*(?:(?:…|\.{3})[ \t]*)?(?=\w)',
            translated or ''):
        return True
    return False
, before, re.I)
                and re.match(r'\s*(?:[,.;]|$)', value[match.end():])):
            return True
    return False


def ai_quote_names_funded_project(quote):
    """Keep a named, costed AI investment eligible despite a technology list.

    A concrete recipient receiving funds to invest in AI is different from a
    diplomatic wish list or a release-wide sector inventory. The source quote
    must carry the recipient, amount and investment action together.
    """
    value = str(quote or '')
    return bool(re.search(
        r'\b[A-Z][A-Za-z0-9 .&-]{2,80}\s+is receiving:\s*\$[\d,]+'
        r'(?:\s*\([^)]{1,40}\))?\s+to invest in\b', value)
        and re.search(r'\b(?:artificial intelligence|AI)\b', value, re.I))


def fused_copy_artifacts(source,fields):
    """Only observed spacing corruptions; never split words by dictionary guess."""
    original=(source or '').casefold()
    return [{'field':field,'artifact':match[0]}
            for field,value in fields.items() if isinstance(value,str)
            for pattern in (_COPY_FUSED_AI,_COPY_OBSERVED_FUSION,_COPY_AI_WORD_FUSION,_COPY_OBSERVED_MALFORMATION,_COPY_JOINED_CONJUNCTION,_COPY_GARBLED_COMPOUND_QUESTION,
                            _COPY_JOINED_COMMA,_COPY_GARBLED_HYPHEN_CHAIN,_COPY_GARBLED_EU_STRATEGY,_COPY_JOINED_NUMBER_QUESTION,_COPY_GARBLED_CANDIDATE_STATUS,_COPY_GARBLED_EMDASH_QUESTION)
            for match in pattern.finditer(value) if match[0].casefold() not in original]


def collapsed_source_phrases(source, value):
    """Find generated tokens that erase spaces in an actual source phrase.

    This does not split unfamiliar words or infer facts from a dictionary.
    Preserve literal source tokens and hyphenated compounds. Only compare
    whitespace-separated spans in this exact input, including a retained
    English translation at the final publication boundary.
    """
    normalize = lambda s: s.casefold().replace('’', "'")
    original = normalize(source or '')
    tokens = list(_COPY_WORD.finditer(original))
    candidates = {normalize(m[0]) for m in _COPY_WORD.finditer(value)
                  if len(m[0]) >= 12 and normalize(m[0]) not in original}
    if not candidates:
        return []
    matches = set()
    for pos, token in enumerate(tokens):
        joined, end = token[0], token.end()
        for nxt in tokens[pos + 1:pos + 6]:
            if not original[end:nxt.start()].isspace():
                break
            joined += nxt[0]
            end = nxt.end()
            if joined in candidates:
                matches.add(joined)
    return sorted(matches)


def unsupported_copy_artifacts(source, fields):
    """Hold garbled generated prose without rewriting or retrying it."""
    original = (source or '').casefold()
    issues = [{'field': field, 'artifact': match[0]}
            for field, value in fields.items() if isinstance(value, str)
            for pattern in (_COPY_ARTIFACT, _COPY_ENDING, _COPY_JOINED_VERB,
                            _COPY_MIXED_SCRIPT, _COPY_SEPARATORS, _COPY_DANGLING_OBJECT,
                            _COPY_CYRILLIC_TOKEN, _COPY_JOINED_NEGATION,
                            _COPY_DANGLING_POSSESSIVE,
                            _COPY_INCOMPLETE_REPORT,_COPY_FUSED_AI,_COPY_OBSERVED_FUSION,_COPY_AI_WORD_FUSION,_COPY_OBSERVED_MALFORMATION,_COPY_JOINED_CONJUNCTION,_COPY_GARBLED_COMPOUND_QUESTION,
                            _COPY_JOINED_COMMA,_COPY_GARBLED_HYPHEN_CHAIN,_COPY_GARBLED_EU_STRATEGY,_COPY_JOINED_NUMBER_QUESTION,_COPY_GARBLED_CANDIDATE_STATUS,_COPY_GARBLED_EMDASH_QUESTION)
            for match in pattern.finditer(value)
            if match[0].casefold() not in original]
    for field, value in fields.items():
        if not isinstance(value, str):
            continue
        issues.extend({'field': field, 'artifact': f'unsupported_format_character_U+{ord(char):04X}'}
                      for char in sorted(set(value))
                      if unicodedata.category(char) == 'Cf' and char not in (source or ''))
        issues.extend({'field': field, 'artifact': word}
                      for word in collapsed_source_phrases(source, value))
        # English copy can quote native names, but an unrelated isolated
        # script fragment must not pass merely because punctuation separates
        # it from the Latin text. Accented Latin letters remain ordinary text.
        for token in re.finditer(r'[^\W\d_]+', value):
            native_alias = (re.search(r'[A-Z][A-Za-z0-9-]*\s+\($', value[:token.start()])
                            and value[token.end():].startswith(')'))
            if (any(unicodedata.category(char).startswith('L')
                    and 'LATIN' not in unicodedata.name(char, '')
                    for char in token[0]) and not native_alias and not re.search(
                        r'(?<!\w)' + re.escape(token[0].casefold()) + r'(?!\w)', original)):
                issues.append({'field': field, 'artifact': token[0]})
        ending = _COPY_DANGLING_PREPOSITION.search(value)
        if ending and not re.search(r'(?<!\w)' + re.escape(ending[0].strip().casefold()), original):
            previous = re.findall(r'[A-Za-z]+', value[:ending.start()].casefold())[-1:]
            phrasal_in = {'opt', 'opts', 'opted', 'opting', 'log', 'logs', 'logged',
                          'logging', 'sign', 'signs', 'signed', 'signing', 'check',
                          'checks', 'checked', 'checking', 'join', 'joins', 'joined'}
            if not (ending[1].casefold() == 'in' and previous and previous[0] in phrasal_in):
                issues.append({'field': field, 'artifact': ending[0]})
        if (field in {'english_summary', 'short_english_summary'} and len(value.split()) >= 30
                and not re.search(r'[.!?][\"”’\')\]]*\s*$', value)
                and value.casefold() not in original):
            issues.append({'field': field, 'artifact': 'unfinished_summary_sentence'})
    return issues

SOURCE_EVIDENCE_GUIDANCE = (
    "An evidence_quote is a continuous literal passage, not a paraphrase or reconstructed "
    "sentence. Keep its words and their order; only whitespace and typographic quotation "
    "variants may differ. If the official source is already English, preserve its complete "
    "wording in english_translation; write any paraphrase only in the separate summary or "
    "ticker. For a non-English source, translate faithfully without adding security claims, "
    "and quote the supplied English translation literally when classifying. When auditing, "
    "equivalent wording can be correct in unquoted summaries but is not sufficient for an "
    "evidence quotation. Do not repair a purported quote by silently rewriting the source. "
    "A rationale that explicitly describes a qualifying fact, such as nuclear threats, "
    "already explains that label without spelling out its topic code. Do not report that "
    "semantic match as a mismatch. To meet copy limits, omit secondary detail instead of "
    "joining an ordinary phrase with invented hyphens or changing its spaces. Retain "
    "natural established compounds and the source's actual proposal/approval status."
)

COPY_FACT_GUIDANCE = (
    SOURCE_EVIDENCE_GUIDANCE + " " +
    "Before returning copy, check each number against its exact source proposition: "
    "actor, action, unit, programme, place and time period. Count a complete enumeration "
    "instead of guessing its length. Keep summary and ticker counts consistent. "
    "A number appearing elsewhere in the source is not evidence for another claim. "
    "Preserve totals versus components and proposals versus completed actions; name the "
    "actual appointing or approving authority, not merely the body authorising it. "
    "Keep funding amounts bound to their stated period: an allocation over several "
    "years is a total for that period, not an annual payment. Each donor does not mean "
    "each year. Never annualise or multiply a multi-year total unless the source "
    "explicitly states a yearly rate; preserve genuine annual payments as annual. "
    "Do not invent completion, signed agreements, or irrelevant claims about their absence. "
    "Translate every supplied passage, including its ending. Never insert an invented "
    "source-ending, truncation or omitted-text notice. A literal source quotation may "
    "contain such words, but do not add them yourself. For short tickers, omit a nonessential "
    "number rather than invent or change it to meet the word limit. "
    "When auditing, first read the saved sentence with its full grammatical scope. "
    "Do not allege programme-count conflation where the sentence already separates them. "
    "A correctly stated aggregate such as 46 plus 3 equals 49 is not an error. "
    "Omitting a secondary detail from a short summary is not itself a false claim."
)

_WORDS = dict(zip(('one','two','three','four','five','six','seven','eight','nine','ten',
                  'eleven','twelve','thirteen','fourteen','fifteen','sixteen','seventeen',
                  'eighteen','nineteen','twenty'), range(1,21)))
_NUMBER = r'(?:\d+|' + '|'.join(_WORDS) + r')'
_APPOINTMENT = re.compile(
    r'\b([A-Z][\w\-]+(?:\s+[A-Z][\w\-]+){0,4})\s+was appointed\s+(?:as\s+)?ambassador to\s+'
    r'([^.,;\n]+?)(?=,|\.|;|\n|$)')
_COUNTRIES = re.compile(r'\b(?:appointments?|ambassadors?)\s+to\s+('+_NUMBER+r')\s+countries\b',re.I)
_PEOPLE = re.compile(r'\b(?:appoints?|appointed|appointing)\s+('+_NUMBER+r')\s+(?:new\s+)?ambassadors?\b',re.I)
_TRUNCATION = re.compile(
    r'\[\s*(?:the\s+)?(?:(?:(?:supplied|provided)\s+)?source(?:\s+text)?\s+ends\s+here|translation\s+(?:is\s+)?truncated|'
    r'(?:remaining|rest\s+of\s+the)\s+text\s+omitted)\s*[.!]?\s*\]|'
    r'\b(?:the\s+)?(?:(?:(?:supplied|provided)\s+)?source(?:\s+text)?|(?:supplied|provided)\s+text)\s+ends\s+mid[- ]sentence'
    r'(?:\s+after\s+[“"\'][^”"\'\n]*[”"\'])?\s*[.!]?',re.I)


def enumeration_facts(source):
    """Only a publisher's explicitly complete appointment list is countable.

    A generic mention, historical total or partial example list is insufficient.
    Keep people and distinct destination counts separate.
    """
    if not re.search(r'\bappointed the following ambassadors\b',source,re.I):
        return None
    rows = list(_APPOINTMENT.finditer(source))
    if len(rows) < 2:
        return None
    # One diplomat can cover several countries. Even a country name containing
    # 'and' is ambiguous here; decline to infer its count rather than guess.
    ambiguous_destinations = (any(re.search(r'\b(?:and|also|concurrently)\b|&', m[2], re.I) for m in rows)
                              or re.search(r'\b(?:concurrently|non-resident)\b', source, re.I))
    return {'ambassadors':len({m[1].casefold() for m in rows}),
            'countries':None if ambiguous_destinations else len({m[2].strip().casefold() for m in rows}),
            'evidence':' '.join(m[0] for m in rows)}


def foreign_minister_count_issues(source, fields):
    """Count only an explicitly complete, recognized-country signatory list.

    This is a copy check, never a topic or actor-role decision. Ambiguous
    conjunctions, organizations and unfamiliar names make the count unavailable.
    """
    match = re.search(r'\bForeign Ministers of ([^.;:]{1,1600}?)\s+condemn\b', source, re.I)
    if not match:
        return []
    root = Path(__file__).resolve().parents[1]
    catalog = json.loads((root / 'config/government_role_countries.json').read_text())
    names = {x['name'].casefold():x['iso3'] for x in catalog['countries']}
    names.update({'united states':'USA'})
    for country in json.loads((root / 'config/countries.json').read_text())['countries']:
        names.update({x.casefold():country['iso3'] for x in
                      (country['country_name'],country['common_english_name'],*country.get('variants',[]))})
    pieces = match[1].split(',')
    last, separator, final = pieces.pop().rpartition(' and ')
    if not separator:
        return []
    pieces.extend([last,final])
    countries=[]
    for piece in pieces:
        name=' '.join(piece.casefold().split()).removeprefix('the ')
        if name not in names:
            return []
        countries.append(names[name])
    total=len(set(countries))
    if total < 2:
        return []
    issues=[]
    for field,value in fields.items():
        if not isinstance(value,str):
            continue
        for number in re.finditer(r'\b(?:foreign\s+)?ministers\s+(?:from|of)\s+(\d+)\s+countries\s+(?:jointly\s+)?condemn\b',value,re.I):
            if int(number[1]) != total:
                issues.append({'field':field,'kind':'editorial','evidence':match[0],
                               'explanation':f'The complete named-country list gives {total} countries; copy says {number[1]}.'})
    return issues


def cabinet_agenda_count_issues(source, fields):
    """Keep a nested personnel sublist distinct from the whole cabinet agenda."""
    marker = re.search(r'\b(?:odlučila\s+o|decided\s+on)\s*:', source, re.I)
    if not marker:
        return []
    agenda = source[marker.end():]
    main = {int(value) for value in re.findall(
        r'(?<![\w.\-])(\d{1,2})\.(?!\d)\s+(?=[^\W\d_])', agenda)}
    main_count = 0
    while main_count + 1 in main and main_count < 50:
        main_count += 1
    children = {}
    for parent, child in re.findall(r'(?<![\w.\-])(\d{1,2})\.(\d{1,2})\.(?!\d)\s+', agenda):
        children.setdefault(int(parent), set()).add(int(child))
    if (main_count < 2 or not children
            or any(parent > main_count or values != set(range(1, max(values) + 1))
                   for parent, values in children.items())):
        return []
    child_counts = {len(values) for values in children.values()}
    leaf_count = main_count - len(children) + sum(map(len, children.values()))
    claim = re.compile(r'\b(?:decided|voted|ruled|approved)\b[^.!?;]{0,130}?\b('
                       + _NUMBER + r')\s+(?:(?:listed|agenda|numbered)\s+)?'
                       r'(?:matters|items|decisions)\b', re.I)
    issues = []
    for field, value in fields.items():
        if not isinstance(value, str):
            continue
        for match in claim.finditer(value):
            word = match[1].lower()
            count = int(word) if word.isdigit() else _WORDS[word]
            if count in child_counts and count not in {main_count, leaf_count}:
                issues.append({'field': field, 'kind': 'editorial',
                    'evidence': f'{main_count} main agenda headings; nested sublists of '
                                + ', '.join(map(str, sorted(child_counts))) + ' items.',
                    'explanation': f'Saved copy uses a nested sublist count ({count}) as '
                                   f'the whole agenda count; the source has {main_count} main '
                                   f'headings and {leaf_count} leaf entries.'})
    return issues


def copy_fact_issues(source, fields):
    issues = (nomination_count_issues(source, fields) + foreign_minister_count_issues(source, fields)
              + cabinet_agenda_count_issues(source, fields) + faroese_office_issues(source, fields))
    # Parliamentary approval of ratification is a stage in the agreement
    # process when the same release says that procedures remain unfinished.
    if ("ha approvato la ratifica dell'Accordo di Associazione" in source
            and "Il completamento delle procedure previste dalle parti" in source):
        for field, value in fields.items():
            if isinstance(value, str) and re.search(r'\bparliament\s+ratif(?:ies|ied)\b', value, re.I):
                issues.append({'field': field, 'kind': 'editorial',
                    'evidence': "ha approvato la ratifica dell'Accordo di Associazione",
                    'explanation': 'Parliament approved ratification; the official release says further procedures remain.'})
    # This cabinet notice records decisions *on proposals*. It does not say
    # that the proposed constitutional change took effect. Hold the two
    # observed English overstatements while leaving other cabinet decisions
    # and later, explicit adoption notices to their own source review.
    if re.search(r'Predlogu amandmana na Predlog za promjenu Ustava Crne Gore', source, re.I):
        for field, value in fields.items():
            if not isinstance(value, str):
                continue
            asserted_change = (re.search(r'\b(?:amended|amending)\b[^.!?]{0,40}\bConstitution\b', value, re.I)
                               and not re.search(r'\b(?:proposal|proposed|draft)\b', value, re.I))
            asserted_approval = re.search(
                r'\b(?:approves?|approved|adopts?|adopted)\b[^.!?]{0,120}'
                r'\bconstitutional amendment proposals?\b', value, re.I)
            if asserted_change or asserted_approval:
                issues.append({'field': field, 'kind': 'editorial',
                    'evidence': 'Predlogu amandmana na Predlog za promjenu Ustava Crne Gore',
                    'explanation': 'The official notice says the cabinet decided on a proposal; it does not establish an enacted constitutional change or approval of the amendment proposal.'})
    # An article that names a funding round may link its recipient breakdown
    # separately.  Absence from the extracted release body is not evidence that
    # no AI recipient or allocation was identified by the publisher.  Hold such
    # generated negative claims for source review; never infer an allocation.
    if re.search(r'\b(?:artificial intelligence|AI)\b', source, re.I):
        for field, value in fields.items():
            if not isinstance(value, str):
                continue
            claim = re.search(
                r'\b(?:does not|doesn.t|did not|didn.t|fails to|no)\s+'
                r'(?:identify|specify|name|list|disclose|report|give|provide)?\s*'
                r'(?:an?\s+|any\s+)?AI[- ]specific\s+'
                r'(?:recipient|company|project|allocation|funding|amount)s?\b',
                value, re.I)
            if claim and claim[0].casefold() not in source.casefold():
                issues.append({'field': field, 'kind': 'editorial',
                    'evidence': 'AI and a funding announcement occur in the source; linked official recipient details may be separate.',
                    'explanation': 'The negative AI-recipient or allocation claim is not source-stated. Review official linked backgrounders before publishing it.'})
    # A bare media advisory announces a future press event, not the content of
    # the embargoed decision. Hold generated claims of an unspecified measure
    # when the full source offers only the future-announcement notice.
    if (re.search(r'\bMedia advisory\b', source, re.I)
            and re.search(r'\bwill make a significant announcement regarding\b', source, re.I)
            and not re.search(r'\b(?:measure|initiative|policy|programme|program|grant|investment)\b', source, re.I)):
        for field,value in fields.items():
            if (isinstance(value,str)
                    and re.search(r'\bwill announce\b[^.!?]{0,100}\bmeasure\b', value, re.I)):
                issues.append({'field':field,'kind':'editorial',
                    'evidence':'The complete media advisory states only a future announcement and embargoed briefing.',
                    'explanation':'A specific measure is not disclosed in this advisory; describe the announcement without supplying its content.'})
    facts = enumeration_facts(source)
    if facts is None:
        return issues
    for field, value in fields.items():
        if not isinstance(value,str):
            continue
        for pattern,unit in ((_COUNTRIES,'countries'),(_PEOPLE,'ambassadors')):
            if facts[unit] is None:
                continue
            for match in pattern.finditer(value):
                word=match[1].lower()
                count=int(word) if word.isdigit() else _WORDS[word]
                if count != facts[unit]:
                    issues.append({'field':field,'kind':'editorial',
                        'evidence':facts['evidence'],
                        'explanation':f'Complete official list gives {facts[unit]} {unit}; saved copy says {count}.'})
    return issues


def faroese_office_issues(source, fields):
    """The Faroese head-of-government title is not a legal profession."""
    title = re.search(r'\b(?:lögmann\w*|løgma(?:ður|nn\w*))\s+Færeyja\b', source, re.I)
    if not title:
        return []
    return [{'field':field, 'kind':'editorial', 'evidence':title[0],
             'explanation':'The Faroese office is prime minister, not lawyer.'}
            for field,value in fields.items() if isinstance(value,str)
            and re.search(r'\b(?:Faroe Islands?\s+lawyer|Faroese\s+lawyer|lawyer\s+(?:of|from)\s+(?:the\s+)?Faroe Islands?)\b', value, re.I)]


def nomination_count_issues(source, fields):
    """Count only a complete, uniform board-membership nomination list.

    Reappointment for a second term is another nomination, not another person
    or another occupied board position. Mixed roles or unparsed text abstain.
    """
    marker = 'NOMINATIONS SENT TO THE SENATE:'
    if marker not in source:
        return []
    tail = source.split(marker, 1)[1].strip()
    row = re.compile(r"\b([A-Z][\w’'-]+(?:\s+[A-Z][\w’'-]+){1,4}), of [^.,]+, "
                     r"to be a Member of the Board of Directors of the ([^.]+?) for "
                     r"(?:the remainder of the term|a term) expiring [^.]+\.")
    rows = list(row.finditer(tail))
    remainder = re.sub(r'\(Reappointment\)', '', row.sub('', tail)).strip()
    if not rows or remainder or len({m[2] for m in rows}) != 1:
        return []
    people = len({m[1] for m in rows})
    board = re.escape(rows[0][2])
    counts = [(re.compile(r'\b('+_NUMBER+r')\s+(?:'+board+r'\s+)?(?:board\s+)?nominations\b', re.I),len(rows),'nominations'),
              (re.compile(r'\b('+_NUMBER+r')\s+(?:distinct\s+)?(?:people|persons|nominees)\b', re.I),people,'people')]
    if people < len(rows) and '(Reappointment)' in tail:
        counts.append((re.compile(r'\b('+_NUMBER+r')\s+(?:'+board+r'\s+)?board positions\b',re.I),
                       people,'board positions'))
    issues = []
    for field, value in fields.items():
        if not isinstance(value, str):
            continue
        for pattern, expected, unit in counts:
            for match in pattern.finditer(value):
                word = match[1].lower()
                count = int(word) if word.isdigit() else _WORDS[word]
                if count != expected:
                    issues.append({'field':field,'kind':'editorial','evidence':tail,
                                   'explanation':f'Complete board list gives {len(rows)} nominations for {people} people; copy says {count} {unit}.'})
    return issues


def invented_translation_notice(source, translated):
    """Reject fabricated omission markers without rejecting quoted originals."""
    original = ' '.join(source.casefold().split())
    for match in _TRUNCATION.finditer(translated or ''):
        if ' '.join(match[0].casefold().split()) not in original:
            return True
    # Legacy fragments can be individually well formed yet invent a cutoff at
    # their join: "Our foreign…\nPolitics" or "sustain …\n…cultural life".
    # Keep genuine source ellipses quotable rather than banning punctuation.
    if not re.search(r'…|\.{3}', source) and re.search(
            r'(?:…|\.{3})[ \t]*\r?\n[ \t]*(?:(?:…|\.{3})[ \t]*)?(?=\w)',
            translated or ''):
        return True
    return False
