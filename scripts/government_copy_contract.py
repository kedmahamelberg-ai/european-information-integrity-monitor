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
_COPY_JOINED_CONJUNCTION = re.compile(r'\b(?:(?:and|but|or)[A-Z][a-z]+|and(?:assist|security)\b)')
_COPY_GARBLED_COMPOUND_QUESTION = re.compile(r'\b[A-Za-z]+(?:-[A-Za-z]+){2,}\?\s*$')
_COPY_JOINED_COMMA = re.compile(r',[A-Za-z-][A-Za-z-]*|,\d{1,2}\?\s*$')
_COPY_GARBLED_HYPHEN_CHAIN = re.compile(r'\b[A-Za-z]+(?:-[A-Za-z]+){3,}[.!?]?\s*$')
_COPY_GARBLED_EU_STRATEGY = re.compile(r'\bEU-sectoral-strategy\b', re.I)
_COPY_JOINED_NUMBER_QUESTION = re.compile(r'\b(?:and|or|but)\d{1,2}\?\s*$', re.I)
_COPY_GARBLED_CANDIDATE_STATUS = re.compile(r'\bfor candidate-country-status[.!?]?\s*$', re.I)
_COPY_GARBLED_EMDASH_QUESTION = re.compile(
    r'\b[A-Za-z]+(?:-[A-Za-z]+){2,}[—–][A-Za-z]+\?\s*$')
_COPY_JOINED_YEAR = re.compile(r'\b(?:in|by|for|from|since)\d{4}\b', re.I)

_COPY_CURRENCY_FUSION = re.compile(
    r'(?<![A-Za-z])(?:a|an|the)?€\d{1,3}(?:[.,]\d{3})+[a-z]{8,}', re.I)


_COPY_COMMA_FRAGMENT_QUESTION = re.compile(r'[,;][—–-]?[A-Za-z]+\?\s*$')
_COPY_UNFINISHED_POSSESSIVE = re.compile(
    r'\b(?:including|completion of)\b[^.!?]{0,100}[\wÀ-ÿ][’\']s[.!?]\s*$', re.I)
_COPY_JOINED_ARTICLE_YEAR = re.compile(
    r'\b(?:by|of|for|in|to|from|with)?the(?:19|20)\d{2}[A-Z]{2,}[a-z]*\b')
_COPY_BROKEN_SENTENCE_END = re.compile(r'(?:,\s*\.|\?\.)\s*$')
_COPY_JOINED_FOR_CHAIN = re.compile(r'\b[a-z]{4,}for-[a-z]+(?:-[a-z]+)+\b', re.I)
_COPY_OBSERVED_COPY_FUSION = re.compile(
    r'\b(?:safeguardingtraditions|digital-transition-area)\b', re.I)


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


def numbered_quote_crosses_ordinal_item(source, quote):
    """Return the supported prefix when a quote spills into the next item.

    Portuguese government priorities use ordinal markers such as ``6.ª``.
    The next item's prose is a separate proposition, even when the quote is
    continuous and passes the literal-source check.
    """
    value = ' '.join(str(quote or '').split())
    original = ' '.join(str(source or '').split())
    if value not in original:
        return None
    marker = re.search(r'(?<=\.)\s+[2-9]\d?\.[ªº]\s+(?=[A-ZÀ-Ý])', value)
    return value[:marker.start()].strip() if marker else None


def ai_quote_only_middle_of_list(quote):
    """Hold an AI mention offered only as an entry of a broad list.

    This is a review gate, never an automatic negative AI decision. A source
    with a concrete AI project should supply that project's own evidence.
    """
    value = str(quote or '')
    # A development goal listing frontier sectors supplies no AI action.
    if re.fullmatch(r"(?:foster|cultivate|develop) new drivers of (?:growth|development) "
                    r"in (?:frontier|emerging) (?:areas|fields) such as "
                    r"(?:AI|artificial intelligence), biotechnology,? and (?:the )?digital economy[.]?",
                    " ".join(value.split()), re.I):
        return True
    # Generic calls to cooperate across sectors do not specify an AI measure.
    if len(re.findall(r"\b(?:AI|artificial intelligence)\b", value, re.I)) == 1 and re.fullmatch(
            r"[^.!?]{0,100}\b(?:deepen|expand|strengthen|enhance) cooperation in "
            r"(?:areas|fields|sectors) (?:such as|including) (?:[^,.;!?]{2,55}, ){1,6}"
            r"(?:artificial intelligence|AI),? and [\w-]+(?: [\w-]+){0,2}"
            r"(?: to (?:help )?(?:promote|support|strengthen) [\w -]{1,55}development)?"
            r"(?:, [\w -]{1,30} said)?[.]?", " ".join(value.split()), re.I):
        return True
    # Praise for cooperation across sectors in Croatian can end with
    # "... AI and industrial development" without an AI-specific action.
    if re.search(r'\bsuradnju\b[^.!?]{0,160}\bna području\b(?:[^,.!?]{2,100},){3,8}'
                 r'\s*umjetne inteligencije i razvoja hrvatske industrije[.]?\s*$', value, re.I):
        return True
    # A technological wave with AI as an example gives no specific AI measure.
    if re.search(r'\btechnological revolution,? such as (?:AI|artificial intelligence),? '
                 r'deepen informatization and digitization\b', value, re.I) and len(
            re.findall(r'\b(?:AI|artificial intelligence)\b', value, re.I)) == 1:
        return True
    # A generic fund's first listed sector is still a sector-list mention.
    # An amount for the overall fund does not identify a funded AI project.
    if re.search(r'\b(?:areas|sectors|industries|fields)\s+(?:like|including)\s+'
                 r'(?:artificial intelligence|AI)\s*,\s*[^,.;]{2,90}\s*,\s*[^.;]{2,220}',
                 value, re.I):
        return True
    for match in re.finditer(r'\b(?:artificial intelligence|AI)\b', value, re.I):
        if value[:match.start()].rstrip().endswith(',') and value[match.end():].lstrip().startswith(','):
            return True
        # A final "and addressing AI challenges" entry is still an agenda
        # mention. The old middle-entry check missed it because no comma
        # follows the AI term before the speaker attribution.
        before = value[:match.start()]
        if (re.search(r'\b(?:such as|including)\b[^.!?]{0,400},[^.!?]{0,250},\s*'
                      r'(?:and|or)\s+[^.!?]{0,120}$', before, re.I)
                and re.match(r'\s*(?:[,.;]|$)', value[match.end():])):
            return True
    return False


def ai_quote_only_credential(source, quote):
    """Hold AI evidence that only describes a person's prior credentials.

    This is a review gate, never an automatic negative decision. A separate
    source statement about an AI project or policy remains eligible for review.
    """
    source = str(source or '')
    quote = str(quote or '')
    ai = r'\b(?:artificial intelligence|AI)\b'
    mentions = list(re.finditer(ai, source, re.I))
    if quote not in source or not re.search(ai, quote, re.I) or not mentions:
        return False
    # A company in a board biography is not an announced deployment.
    # Inspect the sentence even if the model quotes only the platform name.
    founder_bio = re.compile(
        r'\b(?:is|was|serves as)\s+(?:also\s+)?(?:(?:the|a)\s+)?'
        r'(?:co[- ]?)?founder of\b[^.!?]{1,140}' + ai, re.I)
    if (len(mentions) == 1
            and re.search(r'\b(?:appointees?|appointments?|board of directors)\b', source, re.I)
            and not re.search(r'\b(?:GenAI|AGI|ASI|LLMs?|machine learning)\b', source, re.I)):
        sentence = next((part for part in re.split(r'(?<=[.!?])\s+', source)
                         if re.search(ai, part, re.I)), '')
        if (founder_bio.search(sentence)
                and not re.search(r'\b(?:will|shall|to lead|mandate|tasked|selected|contract\w*|'
                                  r'pilot\w*|launch\w*|fund\w*|deploy\w*|invest\w*|'
                                  r'adopt\w*|using|uses?|implement\w*)\b', sentence, re.I)):
            return True
    # This gate applies only when every AI reference in the article belongs to
    # a personnel biography. An independent AI measure elsewhere may qualify.
    credential_context = re.compile(
        r'\b(?:recognized leader|recognised leader|expertise|expert|experience|'
        r'background|skills|specialist|holds? patents?|degree|M\.?S\.?|Ph\.?D\.?)\b',
        re.I)
    if any(not credential_context.search(source[max(0, match.start()-110):match.start()])
           for match in mentions):
        return False
    credential = bool(re.search(
        r'\b(?:recognized leader|recognised leader|expertise|expert|experience|'
        r'background|skills|specialist)\b\s+(?:in|with|on)\b[^.!?]{0,160}' + ai,
        quote, re.I)
        or re.search(r'\bholds? patents?\s+for\s+AI[- ]driven\b', quote, re.I)
        or re.search(r'\b(?:earned|holds?|completing)\b[^.!?]{0,80}'
                     r'\b(?:degree|M\.?S\.?|Ph\.?D\.?)\s+in\s+artificial intelligence\b',
                     quote, re.I))
    return (credential
        and not re.search(r'\b(?:will|plans?|announces?|launches?|deploys?|'
                          r'develops?|funds?|invests?|regulates?|uses?|pilots?)\b'
                          r'[^.!?]{0,80}' + ai, quote, re.I)
        and not re.search(ai + r'[^.!?]{0,80}\b(?:project|system|programme|program|'
                          r'policy|strategy|model|platform|service)\b', quote, re.I))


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


def division_name_only(quote):
    """Distinguish credit to a named collaborator from an actual AI measure."""
    q = ' '.join(quote.casefold().split())
    if not re.search(r'\b(?:collaboration|collaborated|worked|partnership|coopération)\b', q):
        return False
    stripped = re.sub(r'\b(?:data\s*/\s*ai division|division data\s*/\s*ia)\b', '', q)
    return stripped != q and not re.search(
        r'\b(?:ai|ia|agi|genai|asi|llms?|models?|algorithms?|algorithmes?|modèles?)\b|'
        r'artificial intelligence|intelligence artificielle|machine learning|deep learning', stripped)


def data_prerequisite_only(quote):
    """General data quality benefit, without an AI assignment or project."""
    return bool(isinstance(quote, str) and re.fullmatch(
        r'(?:reliable|trustworthy)(?:, | and )(?:consistent|harmoni[sz]ed|standardi[sz]ed) data '
        r'(?:also )?(?:provide|form|lay|create) (?:a |the )?(?:foundation|basis|groundwork) for '
        r'(?:the )?responsible use of (?:artificial intelligence|ai)'
        r'(?: in (?:the public sector|government|public administration))?[.]?',
        ' '.join(quote.casefold().split())))


def ai_context_only(quote):
    """Reject evidence that only names an institution, analogy or background trend."""
    q = " ".join(quote.casefold().split())
    # A general cooperation list can end in AI. Match the complete sentence
    # or its list clause, without swallowing a following AI-specific action.
    if len(re.findall(r"\b(?:ai|artificial intelligence)\b", q)) == 1 and re.search(
            r"\b(?:advance|strengthen|promote|expand|deepen) (?:practical )?cooperation "
            r"in (?:areas|fields|sectors) (?:that include|including|such as) "
            r"(?:[^,.;!?]{2,65}, ){1,6}[^,.;!?]{2,55},? and (?:ai|artificial intelligence)[.]?$", q):
        return True
    # AI (the acronym following the expanded name) is one sector, not
    # a second proposition. Require an entire bare list and optional attribution.
    sectors = q.replace("artificial intelligence (ai)", "ai")
    if len(re.findall(r"\b(?:ai|artificial intelligence)\b", sectors)) == 1:
        listing = re.search(
            r"\b(?:boost|expand|expanding|deepen|accelerate|strengthen) (?:mutually beneficial )?"
            r"cooperation in (?:emerging )?(?:fields|areas|sectors) (?:including|such as|like) (.+)$", sectors)
        field = (r"(?:ai|artificial intelligence|technological innovation|(?:the )?digital (?:economy|industry)|"
                 r"green (?:development|industries|economy)|the green economy|new energy|clean energy|"
                 r"electric vehicles|climate change response)")
        if (listing and re.search(r"\b(?:ai|artificial intelligence)\b", listing[1])
                and re.fullmatch(rf"{field}(?:, {field}){{0,6}},? and {field}"
                                 r"(?:, [\w -]{1,60} said(?: (?:on )?(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday))?)?\.?",
                                 listing[1])):
            return True
    if re.search(r"\b(?:enhance|pursue|pursuing) cooperation in emerging (?:areas|fields) such as "
                 r"(?:ai|artificial intelligence)(?:, clean energy and biomedicine "
                 r"to jointly foster and strengthen new growth drivers)?\.?$", sectors
                 ) and len(re.findall(r"\b(?:ai|artificial intelligence)\b", sectors)) == 1:
        return True
    # Generic growth or cultural-exchange clauses can follow a bare sector
    # list. Keep the end anchored so a specific project can still qualify.
    if len(re.findall(r"\b(?:ai|artificial intelligence)\b", q)) == 1 and re.search(
            r"\b(?:carry out|expand|deepen|strengthen|promote) (?:practical )?cooperation "
            r"(?:with [\w -]{1,50} )?in (?:emerging |new )?(?:fields|areas|sectors),? "
            r"(?:including|such as) (?:the )?(?:digital economy|mining|transportation|energy|"
            r"fishery|forestry|agriculture|infrastructure)"
            r"(?:, (?:mining|transportation|energy|fishery|forestry|agriculture|infrastructure)){0,6}"
            r",? and (?:artificial intelligence|ai)"
            r"(?:, and create (?:further |new )?growth drivers to (?:better )?promote common development"
            r"|, expand people-to-people and cultural exchanges such as youth training, "
            r"strengthen multilateral collaboration, and promote better development of [\w -]{1,60} relations)?"
            r"(?:, [\w -]{1,30} (?:said|added|noted))?[.]?$", q):
        return True
    # Match bare sectors surrounding AI. Keep concrete actions eligible.
    if len(re.findall(r"\b(?:ai|artificial intelligence)\b", q)) == 1:
        sector = (r"(?:the )?(?:automotive industry|agriculture and fisheries|aerospace satellites|"
                  r"information and communication|clean energy|green energy|connectivity|finance|"
                  r"green economy|digital economy|green development|artificial intelligence|ai)")
        listing = re.search(
            r"\b(?:(?:advance|strengthen|promote|expand|deepen(?:ing)?) (?:practical )?|"
            r"explore new growth drivers of )cooperation in (?:areas|fields|sectors) "
            r"(?:that include|including|such as) (.+)$", q)
        if listing and re.search(r"\b(?:ai|artificial intelligence)\b", listing.group(1)) and re.fullmatch(
                rf"{sector}(?:, {sector}){{0,6}},? and {sector}"
                r"(?:, (?:continuously enhance|and enhancing) people-to-people and (?:local|cultural) exchanges"
                r"(?:, and further advance the [\w -]{1,90})?"
                r"|, and promote the early conclusion of the free trade agreement negotiations between [\w -]{1,85})?"
                r"(?:, [\w -]{1,30} (?:said|added|noted))?[.]?", listing.group(1)):
            return True
    if division_name_only(q) or data_prerequisite_only(q):
        return True
    # A generic progress statement supplies no implementation detail.
    # Match the entire proposition so an actual project remains eligible.
    if re.fullmatch(
            r"(?:the country|china) has (?:also )?made (?:continuous|ongoing) efforts "
            r"to integrate (?:ai|artificial intelligence) into education"
            r"(?: as it accelerates endeavors to develop this technology and adapt its "
            r"economy to an increasingly digital future)?[.]?", q):
        return True
    # A cross-reference to an existing strategy only describes its purpose.
    # Require the entire quote to match so additional measures remain eligible.
    if re.fullmatch(
            r"(?:zusammenspiel mit anderen bundesstrategien )?"
            r"(?:die strategie daten der bundesverwaltung |sie )?ergänzt die bestehenden strategien "
            r"des bundes, beispielsweise die strategie zum einsatz von ki-systemen in der "
            r"bundesverwaltung, die eine kompetente, vertrauenswürdige und effiziente verwendung "
            r"von künstlicher intelligenz \(ki\) in der bundesverwaltung fördert[.]?", q):
        return True
    stripped = re.sub(r"жасанды интеллект(?: және цифрлық даму)? министрлі\w*|"
                      r"ministry of artificial intelligence|\bai ministry\b", "", q)
    if stripped != q and not re.search(
            r"жасанды интеллект|\b(?:ai|жи|agi)\b|artificial intelligence|machine learning", stripped):
        return True
    return bool(re.fullmatch(
        r"(?:dhe,? )?sa më shumë (?:që )?kemi inteligjencë artificiale,? aq më shumë na duhet inteligjenca njerëzore[.!]?|"
        r"(?:as )?transformações trazidas pelo digital e a revolução tecnológica introduzida pela inteligência artificial "
        r"alteraram e continuarão a alterar (?:estruturalmente )?as nossas sociedades e a forma como os alunos aprendem[.!]?", q))


def ai_quote_only_discussion(quote):
    """A topic of conversation alone establishes no government AI action."""
    # A retrospective saying AI featured prominently names no specific decision.
    if re.fullmatch(
            r"(?:technology and )?(?:AI|artificial intelligence) "
            r"(?:(?:was|were) prominent|featured(?: prominently)?) in "
            r"(?:the [\w’' -]{1,80} )?discussions and resolutions"
            r"(?: (?:at|during) (?:its|the) (?:autumn|spring|summer|winter) session)?[.]?",
            " ".join(quote.split()), re.I):
        return True
    # Forum segment headings identify a theme, without attributing a position.
    if re.fullmatch(
            r"(?:décider|comprendre|agir|transmettre)\s*,?\s*(?:ensuite,? )?face à "
            r"l[’']intelligence artificielle(?: et à l[’']accélération technologique)?[.!]?",
            " ".join(quote.split()), re.I):
        return True
    return bool(re.fullmatch(
        r"(?:(?:finally|also|in addition|lastly),? )?"
        r"(?:there was (?:a )?(?:discussion|exchange of views) (?:of|on|about)|"
        r"(?:they|the participants|participants|the ministers|the two sides|the leaders) "
        r"(?:also )?discussed) (?:the )?(?:(?:recent |latest )?developments in )?"
        r"(?:artificial intelligence|AI)(?: and (?:hybrid threats|cybersecurity|digitalisation|digitalization))?[.!]?",
        " ".join(quote.split()), re.I))


def ai_quote_only_generic_future_trend(quote):
    """A forecast of AI advances alone is not evidence of an AI action.

    This rejects an insufficient quoted proposition, not the whole source. A
    substantive source can still qualify with a different concrete quotation.
    """
    value = ' '.join(str(quote or '').split())
    return bool(re.search(
        r'\b(?:reality|realities|future)\b[^.!?]{0,100}'
        r'\b(?:advance|advances|advancement|developments?)\b[^.!?]{0,100}'
        r'\b(?:artificial intelligence|AI)\b', value, re.I))


# Generated summaries at the word limit can hide a whole clause inside
# their final token. Never split the token or infer a new label from it.
_TICKER_TAIL = re.compile(
    r'[A-Za-z]{21,}|reducedroom-for-manoeuvre|on»\d{1,2}»[A-Za-z]+»\d{4}|'
    r'care—informed\?|cybersecurity-related-systemity|Indigenous-languageS\ufe0f|'
    r'(?:;[a-z-]+){3,}|praised/rebuked\?|border-securityY')


_INCOMPLETE_TICKER = re.compile(
    r'(?:a|an|and|or|the|of|until|towards|with|for|to|from|by|in|on)[.!…۔—#;,]*|'
    r'.+[,;:]|.+,,;|.+’s|theireffects\.?|areunderway\.?|andtraining\.?|'
    r'ofblocked|onClimate|isdue\.?|needto|toUse\.?|protect\.cod\.|UK’s,2027|'
    r'from—noture\?|water-rail\?')


def ticker_tail_issues(source, fields):
    """Hold suspect compression at the ticker limit without guessing a repair."""
    value = fields.get('ticker_message')
    words = value.split() if isinstance(value, str) else []
    if len(words) >= 18:
        tail = words[-1].rstrip('.,!')
        # At the cap a declarative clause may end in a guessed adjective
        # and a question mark. Preserve source terms and real questions.
        suspect = (words[-2].casefold() in {'for', 'of', 'to', 'with', 'in'}
                   and re.fullmatch(r'[A-Za-z-]+[?]', tail)
                   and words[0].casefold() not in {
                       'who', 'what', 'when', 'where', 'why', 'how', 'which',
                       'can', 'could', 'will', 'would', 'should', 'is', 'are',
                       'do', 'does', 'did', 'has', 'have'}
                   and not re.search(r'\b' + re.escape(tail[:-1]) + r'\b', source or '', re.I))
        if (suspect or _INCOMPLETE_TICKER.fullmatch(words[-1]) or
                (_TICKER_TAIL.search(tail) and tail.casefold() not in (source or '').casefold())):
            yield {'field': 'ticker_message', 'artifact': tail}


def summary_tail_issues(source, fields):
    for field in ('english_summary', 'short_english_summary', 'summary', 'ai_announcement.summary'):
        value = fields.get(field)
        if not isinstance(value, str) or not value.strip():
            continue
        if re.search(r'\b(?:prevent|avoid|reduce the risk of) similar[.!?]?\s*$', value, re.I):
            yield {'field': field, 'artifact': 'missing_object_after_similar'}
        words = value.split()
        tail = words[-1].rstrip('.!?')
        if not tail or tail.casefold() in (source or '').casefold():
            continue
        if (len(words) >= 45 and (
                re.search(r'[a-zA-Z]{24,}', tail) or 'anInterpretiveCentreof' in tail
                or re.search(r'(?:andpreparethereport|CanadaGamesCentre|willbeawardedat|fatalcrashesin|net-zerotargets|mediaandvideo|workhasbegun|expectedfrom)', tail)
                or re.search(r'[a-zA-Z]{0,20}\d{1,2}(?:January|February|March|April|May|June|July|August|September|October|November|December)\d{4}', tail)
                or tail.count('—') >= 3 or tail.count('-') >= 5
                or any(unicodedata.category(c) in ('Cf', 'Cc') for c in tail))):
            yield {'field': field, 'artifact': tail}


def _source_chain(original, match):
    # The source may continue with a designation after a complete place name.
    token = match[0].strip().rstrip('.!?').casefold()
    return re.search(r'(?<![\w-])' + re.escape(token) + r'(?![\w-])', original) is not None


def reviewed_chain_diagnostic(source, rejected, issues):
    """Recognize the old punctuation-only hold on a verified source compound."""
    value = rejected.get('short_english_summary', '')
    match = _COPY_GARBLED_HYPHEN_CHAIN.search(value)
    return bool(match and match[0].strip().endswith(('.', '!', '?'))
                and match[0].casefold() not in source.casefold()
                and _source_chain(source.casefold(), match)
                and issues == [{'field': 'short_english_summary', 'artifact': match[0]}]
                and not unsupported_copy_artifacts(source, rejected))


def fused_copy_artifacts(source,fields):
    """Only observed spacing corruptions; never split words by dictionary guess."""
    original=(source or '').casefold()
    return list(ticker_tail_issues(source, fields)) + list(summary_tail_issues(source, fields)) + [{'field':field,'artifact':match[0]}
            for field,value in fields.items() if isinstance(value,str)
            for pattern in (_COPY_FUSED_AI,_COPY_OBSERVED_FUSION,_COPY_AI_WORD_FUSION,_COPY_OBSERVED_MALFORMATION,_COPY_JOINED_CONJUNCTION,_COPY_GARBLED_COMPOUND_QUESTION,
                            _COPY_CURRENCY_FUSION,_COPY_JOINED_YEAR,_COPY_JOINED_COMMA,_COPY_GARBLED_HYPHEN_CHAIN,_COPY_GARBLED_EU_STRATEGY,_COPY_JOINED_NUMBER_QUESTION,_COPY_GARBLED_CANDIDATE_STATUS,_COPY_GARBLED_EMDASH_QUESTION)
            for match in pattern.finditer(value) if match[0].casefold() not in original
            and not (pattern is _COPY_GARBLED_HYPHEN_CHAIN and _source_chain(original, match))]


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
                  if (len(m[0]) >= 12 or (len(m[0]) >= 9 and normalize(m[0]).startswith('and')))
                  and normalize(m[0]) not in original}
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
            # Standard English spelling of the source phrase "cyber attacks".
            # Keep rejecting longer accidental joins and other missing spaces.
            if joined == 'cyberattacks' and token[0] == 'cyber' and nxt[0] == 'attacks':
                continue
            if joined in candidates:
                matches.add(joined)
    return sorted(matches)


def unsupported_copy_artifacts(source, fields):
    """Hold garbled generated prose without rewriting or retrying it."""
    original = (source or '').casefold()
    issues = list(ticker_tail_issues(source, fields)) + list(summary_tail_issues(source, fields)) + [{'field': field, 'artifact': match[0]}
            for field, value in fields.items() if isinstance(value, str)
            for pattern in (_COPY_ARTIFACT, _COPY_ENDING, _COPY_JOINED_VERB,
                            _COPY_MIXED_SCRIPT, _COPY_SEPARATORS, _COPY_DANGLING_OBJECT,
                            _COPY_CYRILLIC_TOKEN, _COPY_JOINED_NEGATION,
                            _COPY_DANGLING_POSSESSIVE,
                            _COPY_INCOMPLETE_REPORT,_COPY_FUSED_AI,_COPY_OBSERVED_FUSION,_COPY_AI_WORD_FUSION,_COPY_OBSERVED_MALFORMATION,_COPY_JOINED_CONJUNCTION,_COPY_GARBLED_COMPOUND_QUESTION,
                            _COPY_CURRENCY_FUSION,_COPY_JOINED_YEAR,_COPY_JOINED_COMMA,_COPY_GARBLED_HYPHEN_CHAIN,_COPY_GARBLED_EU_STRATEGY,_COPY_JOINED_NUMBER_QUESTION,_COPY_GARBLED_CANDIDATE_STATUS,_COPY_GARBLED_EMDASH_QUESTION,
                            _COPY_COMMA_FRAGMENT_QUESTION,_COPY_UNFINISHED_POSSESSIVE,
                            _COPY_JOINED_ARTICLE_YEAR,_COPY_BROKEN_SENTENCE_END,
                            _COPY_JOINED_FOR_CHAIN,_COPY_OBSERVED_COPY_FUSION)
            for match in pattern.finditer(value)
            if match[0].casefold() not in original
            and not (pattern is _COPY_GARBLED_HYPHEN_CHAIN and _source_chain(original, match))]
    metal_origin = (("surtax" in original or "tariff" in original)
                    and ("melted and poured" in original or "smelted and cast" in original))
    for field, value in fields.items():
        if not isinstance(value, str):
            continue
        if metal_origin and field in {"summary", "short_english_summary", "english_summary", "ticker_message"}:
            match = re.search(r"\bwhere (?:the )?(?:metal|steel|alumin(?:i)?um) (?:was |is )?"
                              r"(?:first|originally) processed\b", value, re.I)
            if match and match[0].casefold() not in original:
                issues.append({"field": field, "artifact": "imprecise_metal_origin_test"})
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


def extinction_scope_issues(source, fields):
    """Check paired species with explicit regional population qualifiers."""
    if 'extinct' not in (source or '').lower():
        return []
    issues = []
    for match in re.finditer(
            r'\bthe ([\w-]+(?: [\w-]+){0,4}) \(([^()]{1,60}) population\) and the '
            r'([\w-]+(?: [\w-]+){0,4}) \(([^()]{1,60}) population\)[^.]{0,150}\bconsidered extinct\b',
            ' '.join(source.split()), re.I):
        for field in ('short_english_summary', 'english_summary', 'ticker_message'):
            for sentence in re.split(r'[.!?]', fields.get(field) or ''):
                if not re.search(r'\bextinct\b', sentence, re.I):
                    continue
                for name, region in ((match[1], match[2]), (match[3], match[4])):
                    # The word Atlantic in Atlantic Walrus is not a location.
                    if (name.casefold() in sentence.casefold()
                            and region.casefold() not in sentence.casefold().replace(name.casefold(), '')):
                        issues.append(dict(field=field, kind='editorial', evidence=match[0],
                            explanation=f'Keep the {region} population qualifier for {name}.'))
    return issues


def notification_issues(source, fields):
    policy = re.search(r"\bpolicy requires that (?:the police and )?the coroner be notified\b",
                       source, re.I)
    completed = re.compile(
        r"\b(?:coroner (?:was |were |has been |have been )?notified|"
        r"notified (?:the )?(?:police and (?:the )?)?coroner)\b", re.I)
    if not policy or completed.search(source):
        return []
    return [dict(field=field, kind="editorial", evidence=policy[0],
                 explanation="Required coroner notification is not confirmation it occurred.")
            for field, value in fields.items() if isinstance(value, str) and completed.search(value)]


def recurring_rank_issues(source, fields):
    """Distinguish repeated recognition from repeated placement."""
    recognition = re.search(
        r"\b(?:segundo ano consecutivo de destaque|second consecutive year "
        r"(?:of recognition|(?:it (?:has been|was)|being) (?:highlighted|recognized|recognised)))\b",
        source, re.I)
    if not recognition or not re.search(
            r"\b(?:liderado o ranking|(?:led|topped) the (?:annual )?ranking)\b", source, re.I):
        return []
    claim = re.compile(
        r"\b(?:second|third|fourth|fifth|[2-5](?:nd|rd|th))"
        r"(?:[- ]best[- ]performing economy| place)? for (?:a |the )?second (?:straight|consecutive) year\b",
        re.I)
    return [dict(field=field, kind="editorial", evidence=recognition[0],
                 explanation="Repeated recognition does not establish a repeated ranking.")
            for field, value in fields.items()
            if isinstance(value, str) and (match := claim.search(value)) and match[0] not in source]


def group_scope_issues(source, fields):
    """Keep mixed collections and separate signatories distinct in short copy."""
    issues = []
    for evidence, claim, explanation in (
        (r"\bhét országos közgyűjtemény\b.{0,900}\bOrszágos Széchényi Könyvtár\b",
         r"\b(?:seven|7) (?:national )?museums\b",
         "The seven public collections include a library."),
        (r"\bминистрлер\b[^.]{0,250}қол қойды\. Бұдан бөлек,[^.]{0,400}консорциум[^.]{0,90}қол қойды",
         r"\bministers\b[^.]{0,140}\bsigned agreements\b[^.]{0,100}\bconsortium\b",
         "The consortium has separate signatories from the ministerial agreement."),
    ):
        match = re.search(evidence, source, re.I | re.S)
        if match:
            for field, value in fields.items():
                if isinstance(value, str) and re.search(claim, value, re.I):
                    issues.append(dict(field=field, kind="editorial", evidence=match[0],
                                       explanation=explanation))
    return issues


def pilot_timing_issues(source, fields):
    """Check explicit preparation dates against claims about pilot operations."""
    evidence = re.search(
        r'\b(?:voorbereidingen voor (?:die|de|deze) pilots\b[^.!?]{0,80}\bbegin'
        r'|preparations for (?:(?:these|those|the) )?pilots\b[^.!?]{0,80}\bearly)'
        r'\s+(20[0-9]{2})\b', source, re.I)
    if not evidence:
        return []
    claim = re.compile(
        r'\bpilots?\b(?:\s+to\s+[^.!?;]{1,60}?)?\s+'
        r'(?:(?:are|is)\s+(?:planned|scheduled|set)\s+for|'
        r'(?:will\s+|are expected to\s+)?(?:begin|start|launch|run)\s+in)'
        r'\s+early\s+' + evidence[1] + r'\b', re.I)
    if claim.search(source):
        return []
    issues = []
    for field, value in fields.items():
        if not isinstance(value, str):
            continue
        for match in claim.finditer(value):
            if re.search(r'\bpreparations?\s+for\s+(?:\w+\s+){0,4}$',
                         value[:match.start()], re.I):
                continue
            issues.append(dict(field=field, kind='editorial', evidence=evidence[0],
                               explanation='Check the pilot date against the date for preparations.'))
            break
    return issues


def copy_fact_issues(source, fields):
    issues = (pilot_timing_issues(source, fields) + group_scope_issues(source, fields) + recurring_rank_issues(source, fields) + notification_issues(source, fields) + extinction_scope_issues(source, fields) + nomination_count_issues(source, fields) + foreign_minister_count_issues(source, fields)
              + cabinet_agenda_count_issues(source, fields) + faroese_office_issues(source, fields))
    ambition = re.search(r'\b(?:his|her) ambitions? for a closer trad(?:ing|e) partnership\b', source, re.I)
    pledge = re.compile(r'\b(?:PMs|leaders|both|they|prime ministers) agree(?:d)? to\b'
                        r'[^.!?]{0,105}\b(?:boost|strengthen|deepen|expand|pursue)\b'
                        r'[^.!?]{0,32}\btrad(?:ing|e) partnership\b', re.I)
    if ambition and not pledge.search(source):
        for field in ('ticker_message', 'english_summary', 'short_english_summary'):
            if pledge.search(fields.get(field) or ''):
                issues.append(dict(field=field, kind='editorial', evidence=ambition[0],
                                   explanation='Check whether the trade ambition was shared.'))
    # Do not extend an adjacent bilateral agreement to a unilateral statement.
    unilateral = re.search(r'\b(?:he|she|the prime minister) reiterated\b[^.!?]{0,180}'
                           r'\bimportance of upholding the UK[-–]EU agreement on Gibraltar', source, re.I)
    joint = re.compile(r'\b(?:both|they|the two|the leaders) agreed\b[^.!?]{0,100}'
                       r'\buphold(?:ing)? the UK[-–]EU agreement on Gibraltar', re.I)
    if unilateral and not joint.search(source):
        for field, value in fields.items():
            if isinstance(value, str) and joint.search(value):
                issues.append(dict(field=field, kind='editorial', evidence=unilateral[0],
                                   explanation='Verify who supported upholding the Gibraltar agreement.'))
    # A summary can repeat the right number but turn a bound into an exact
    # amount. Hold only definite mismatches, never infer an amount or label.
    for field in ('short_english_summary', 'english_summary'):
        value = fields.get(field)
        if not isinstance(value, str):
            continue
        for claim in re.finditer(r'\b(?:a|an|the|and(?=\s+\$[\d.]+\s+(?:million|billion)\s+in\b))\s+(\$\d+(?:\.\d+)?\s+(?:million|billion))\b', value, re.I):
            if claim[0].lower().startswith('and') and re.search(
                    r'\bbetween\b[^.!?]{0,80}$', value[:claim.start()], re.I):
                continue
            if re.match(r'[- ](?:cap|ceiling|limit|maximum|minimum|threshold|floor|upper bound|lower bound)\b',
                        value[claim.end():], re.I):
                continue
            mentions = list(re.finditer(
                r'(?:(\b(?:more than|over|up to|at least))\s+)?(?<!\w)'
                + re.escape(claim[1]) + r'\b', source, re.I))
            if mentions and all(m[1] for m in mentions):
                issues.append({'field': field, 'kind': 'editorial', 'evidence': mentions[0][0],
                               'explanation': 'The source qualifies this amount. Preserve the funding bound.'})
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


def aircraft_actor_conflict(source, text):
    """In a Portuguese agenda, 'em aeronave' describes the means of travel."""
    return bool(re.search(r"\bacompanha(?:rá)?\s+(?:a\s+)?missão\b[^.!?]{0,150}\bem aeronave\b", source, re.I)
                and re.search(r"\b(?:aircraft|airplane|plane)\s+(?:(?:will|would|is scheduled to)\s+)?"
                              r"(?:accompan(?:y|ies)|join[s]?)\s+(?:an? |the )?(?:coastal |patrol )*"
                              r"(?:mission|patrol)\b", text, re.I))
