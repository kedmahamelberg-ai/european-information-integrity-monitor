"""One evidence contract for classification and independent government audits.

Vocabulary helps find and describe candidates; it never assigns a topic.
"""
import re

TOPIC_CONTRACT_VERSION = "government-topics-2"
TOPIC_REVIEW_VERSION = "government-topic-review-4"
SECURITY_RELEVANCE_GUIDANCE = (
    "RELATED requires a substantive proposition about national or collective security, sovereignty, "
    "essential resources or systems, or collective resilience. The source must state a concrete "
    "security risk, protection measure, essential-system dependency, territorial claim, or resilience "
    "action. A routine policy, appointment, diplomatic meeting, welfare measure, ordinary AI education "
    "or generic benefit alone does not qualify. Public health requires a collective health threat or "
    "response; critical infrastructure requires a system whose disruption affects essential services; "
    "economic security requires explicit strategic vulnerability or protection; climate/environment "
    "requires a concrete hazard, adaptation or risk protection. Political institutions requires an "
    "institutional security or sovereignty issue. Diplomacy and alliances requires substantive "
    "international security cooperation. Technology and supply chains covers explicit technology "
    "dependence or supply-chain security, including food-supply-chain resilience. Routine adoption, "
    "general technology-sector growth, innovation and AI sovereignty alone do not establish "
    "technology_supply_chains. Require a specific dependency, vulnerability or supply-chain measure. "
    "Do not transfer a security mandate to adjacent trade proposals. A call for resilient "
    "transport corridors and stable supply chains alone states neither a protection measure "
    "nor a strategic vulnerability. For critical infrastructure identify which essential "
    "service depends on the corridor. Check separately for concrete safeguards elsewhere. "
    "A specific financing institution that addresses defence-production financing gaps and "
    "strengthens supply chains explicitly relied on for collective security can support "
    "technology_supply_chains. It need not name a separate technology or have disbursed funds "
    "already. A generic bank, sector investment or resilience slogan without that source-supported "
    "supply-chain protection connection does not qualify. Apply the same "
    "threshold to every topic, including other_security."
)

TOPIC_QUALIFICATION_GUIDANCE = (
    "Before selecting EACH topic, identify the source-stated qualifying threat, dependency, "
    "territorial claim or protective action. A sector, intended benefit or reassuring adjective "
    "is not that proposition. Explain the qualifying connection in the rationale, in plain "
    "language; a topic code need not be repeated verbatim. Health_biosecurity requires a "
    "collective health threat, biosecurity risk, or prevention/response to such a threat. "
    "Routine personalised medicine, genomic research, medical-data sharing and ordinary "
    "health-service improvement do not qualify merely because they concern health. "
    "Secure or responsible access to health data does not by itself establish a health threat. "
    "Technology_supply_chains requires an explicit technology dependency, strategic vulnerability "
    "or supply-chain protection/resilience measure. Long-term operation of a data infrastructure, "
    "a trusted-data platform, research partnership or proposed consortium does not itself "
    "establish technology dependence or supply-chain security. For example, an application "
    "to create a European genomic-data consortium for personalised medicine, with an offer "
    "to host its seat, alone supports neither of these two topics. Do not transfer a generic "
    "data-security adjective to an unrelated security label or use other_security as a fallback. "
    "Read the COMPLETE article before excluding a topic: an explicit outbreak response, "
    "protection against a stated data attack, or dependency-reduction measure elsewhere can "
    "independently qualify. A source-explicit protective proposal can qualify before approval "
    "or implementation; ordinary research coordination cannot acquire a security connection "
    "by inference. Preserve the existing positive cases, including defence-supply-chain "
    "financing and substantive AI-governance safeguards. Apply this proposition-first test "
    "to every topic and country, not just health, technology or the headline topic."
)

AI_COPY_GUIDANCE = (
    "When the source substantively discusses AI in a security or governance policy, use, risk, "
    "investment, research or cooperation, retain that AI connection explicitly in the English "
    "summary or ticker you are writing: name the technology and its actual role. This also applies "
    "when the source covers other topics. Do not turn an incidental AI ministry name, agenda or "
    "sector list into an AI claim. Preserve whether it is a proposal, policy call or implemented "
    "measure. In a combined summary retain substantive AI context already present in the inputs."
)
AI_TERMS = re.compile(
    r"(?<!\w)(?-i:AI|AGI|[Gg]en[Aa][Ii]|[Gg]en[ -]AI)(?!\w)|"
    r"\b(?:artificial(?: general| super)? intelligence|generative (?:artificial intelligence|AI)|"
    r"intelligence artificielle|machine learning|large language models?|foundation models?|"
    r"super[ -]?intelligence)\b", re.I)
# Ambiguous acronyms must be expanded or established in the complete source.
AMBIGUOUS_AI_ACRONYMS = re.compile(r"(?<!\w)(?:SAI|ASI|SI)(?!\w)")

TOPIC_GUIDANCE = (
    SECURITY_RELEVANCE_GUIDANCE + " " + TOPIC_QUALIFICATION_GUIDANCE + " Evaluate EVERY supplied topic independently against the COMPLETE source, including secondary topics, "
    "checking false positives AND false negatives. A primary topic must not suppress another directly "
    "evidenced topic. Preserve the existing security-relevance threshold and topic meanings. "
    "For EACH topic, first identify the specific qualifying proposition and then its literal evidence. "
    "An endorsed code of ethics governing AI use in journalism, explicitly discussed alongside "
    "protecting democratic rights and press freedom, is a substantive AI-governance position. "
    "Distinguish this from a passing AI reference or ordinary training; do not require a new law "
    "or implementation result before recognizing an explicitly endorsed safeguard. "
    "For classroom AI, distinguish ordinary training or adoption from a source-explicit "
    "governance safeguard. When the source connects responsible AI use to a named plan "
    "protecting students’ personal data or wellbeing, assess that protective policy; "
    "do not dismiss it solely because the setting is education. Do not infer this "
    "connection from unrelated privacy boilerplate or teacher training alone. "
    "A matching technology word is evidence of a mention, not evidence that the topic qualifies. "
    "Apply the exclusions before choosing a passage ID. The final rationale must positively explain "
    "the accepted topics and must never reject a topic that remains selected. If the rationale says "
    "a topic does not qualify, leave its passage ID empty. Check this in both directions. "
    "For example, adapting ordinary vocational training to rapid AI development, while retaining "
    "practical craft skills, is ordinary AI education and does not qualify. Teaching how to identify "
    "AI-generated election misinformation as a concrete response to manipulation can qualify. "
    "A funded AI study explicitly tied to strategic resilience or a policy safeguarding people from "
    "AI harms can qualify; do not require a separate AI budget or an already implemented outcome. "
    "An explicit policy position, proposal, or call for safeguards can qualify; it need not already "
    "be implemented, funded, quantified, or produce a result. Describe its actual status accurately. "
    "A substantive source passage can suffice even if a term occurs only once. Mention frequency is "
    "not the test. A ministry name, routine education, passing agenda or sector list, or generic "
    "economic benefit alone still does not establish a security narrative or topic. "
    "A ward expansion for routine demand does not establish a collective health threat simply "
    "because it treats emergencies. Habitat recovery that responds to a stated threat to a wild "
    "population can support climate_environment. This includes conserving depleted fish stocks "
    "in response to stated overfishing: identify the ecological pressure and the conservation "
    "response, even in a farming or fisheries release headed by production or funding. Routine "
    "fishery subsidies, sector growth or a sustainability adjective alone do not qualify. Before "
    "dismissing the remaining material as routine sector support, read every substantive section "
    "for independently qualifying protection measures; a short summary is not the classification "
    "source. Do not assign the whole fisheries budget to a specific conservation action unless "
    "the source does so. A restoration project can also support water "
    "if it specifically improves water retention, infiltration or flood protection. In a cabinet "
    "roundup, assess separate substantive decisions, such as seismic reconstruction and a land-border "
    "treaty proposal, even when only one appears in the headline. "
    "A substantive position on states deciding who may reside in their territory and duties toward "
    "people fleeing war can support migration_displacement without a newly implemented enforcement "
    "measure. A diplomat described as non-resident, student exchanges, aid to people affected by "
    "conflict without evidence of displacement, and a passing migration agenda item do not "
    "establish that topic. "
    "For artificial_intelligence recognise AI, generative AI, GenAI, generative artificial intelligence, "
    "AGI/artificial general intelligence, ASI/artificial superintelligence and super intelligence or "
    "superintelligence, plus equivalent terminology in the original language. SAI, ASI and SI are "
    "ambiguous: use an AI meaning only when the full source establishes it (SAI may instead mean "
    "Supreme Audit Institution). AGI does not automatically mean superintelligence. Keep these within "
    "the existing artificial_intelligence topic; do not add a new taxonomy label. Require AI's "
    "substantive use, risk, policy position, investment, research or cooperation in the security "
    "narrative, not a keyword match. A concrete protection program explicitly addressing AI risks "
    "qualifies even when the program also addresses other technologies and AI has no separate "
    "budget. For example, support for AI applications in cyberspace together "
    "with safeguards against misuse and cyber/data-security risks is an AI policy position; an "
    "unrelated industry list containing AI is insufficient."
)


def topic_rationale_conflicts(rationale, selected):
    """Detect explicit rejection of a selected topic, including its public name.

    The absence of one kind of risk is not a rejection of a valid governance
    measure. Match qualification/selection denials, not every 'no risk' phrase.
    """
    if selected and re.search(
            r'(?:^|[.!?:,;]\s*)(?:(?:so|therefore)\s+)?no (?:security )?topic qualifies'
            r'(?: as a security narrative)?(?=\s*(?:[,.;!]|$))', rationale.strip(), re.I):
        return True
    # A model cannot justify economic security from generic opportunities
    # after explicitly acknowledging that the source states no threat or
    # resilience measure. Hold the contradiction for source review.
    if ('economic_financial_security' in selected
            and re.search(r'does not identify (?:a|any) (?:specific )?security threat or resilience measure', rationale, re.I)):
        return True
    aliases = {
        'artificial_intelligence': r'(?:artificial[ _]intelligence|AI|GenAI|AGI|superintelligence)',
        'cyber': r'(?:cyber|cybersecurity|cyber[ -]security)',
        'health_biosecurity': r'(?:health[ _]biosecurity|public health|biosecurity)',
        'civil_protection': r'civil[ _]protection',
        'climate_environment': r'(?:climate[ _]environment|climate and environment)',
        'technology_supply_chains': r'(?:technology[ _]supply[ _]chains|technology and supply chains)',
    }
    denial = (r'(?:not\s+(?:selected|assigned|included|supported|justified|warranted)|'
              r'excluded|omitted|unsupported|does not qualify|do not qualify|'
              r'does not suffice|do not suffice|does not establish the required security narrative)')
    clauses = re.split(r'[.;!?\n]|\b(?:but|whereas|while)\b', rationale, flags=re.I)
    for code in selected:
        name = aliases.get(code, re.escape(code).replace('_', r'[ _]'))
        if any(re.search(r'(?<!\w)' + name + r'(?!\w)[^.;!?\n]{0,160}?\b' + denial,
                     clause, re.I) for clause in clauses):
            return True
        if any(re.search(r'\b' + denial + r'[^.;!?\n]{0,100}?\b(?:for|as)\s+(?:the\s+)?' + name +
                     r'(?:\s+topic)?\b', clause, re.I) for clause in clauses):
            return True
    return False


def resolve_topic_decisions(result, topics, passages):
    """Derive ordered labels and relevance from the single evidence checklist."""
    decisions = result.get("topic_checks")
    if not isinstance(decisions, list):
        raise ValueError("topic_checks_incomplete")
    checks = {}
    for decision in decisions:
        if not isinstance(decision, dict):
            raise ValueError("topic_checks_invalid_decision")
        code = decision.get("topic")
        anchor = decision.get("passage_id")
        if not isinstance(code, str) or code not in topics or code in checks:
            raise ValueError("topic_checks_invalid_topic")
        if not isinstance(anchor, str) or (anchor and anchor not in passages):
            raise ValueError("topic_checks_invalid_passage")
        checks[code] = passages[anchor] if anchor else ""
    if set(checks) != set(topics):
        raise ValueError("topic_checks_incomplete")
    sufficient = result.get("source_sufficient")
    if not isinstance(sufficient, bool):
        raise ValueError("topic_checks_invalid_source_assessment")
    chosen = [code for code, quote in checks.items() if quote]
    return {
        **{key: value for key, value in result.items() if key != "source_sufficient"},
        "topic_checks": checks,
        "topics": chosen,
        "relevance": "related" if chosen else ("not_related" if sufficient else "unclear"),
    }


def has_explicit_ai_copy(text, source=""):
    """Accept clear terms; ambiguous acronyms need an explicit source expansion."""
    text = str(text or "")
    if AI_TERMS.search(text):
        return True
    for acronym in AMBIGUOUS_AI_ACRONYMS.findall(text):
        # A nearby definition, not an unrelated AI mention elsewhere on a page.
        expansion = r"(?:artificial superintelligence|super[ -]?intelligence)"
        if re.search(expansion + r"\s*\(" + acronym + r"\)|\b" + acronym +
                     r"\s*\(" + expansion + r"\)", str(source or ""), re.I):
            return True
        # A source may bind a named programme to its expanded technology without
        # parentheses. Keep this explicit link; unrelated nearby AI words cannot
        # establish an ambiguous acronym, and public copy still needs its name.
        if acronym == "SI" and re.search(
                r"\bsuper[ -]?intelligence\s+technology\s+through\s+(?:the\s+)?"
                r"(?:United\s+States(?:['’]s?)?\s+)?SI\s+Exports\s+Program\b",
                str(source or ""), re.I):
            return True
    return False


def validate_topic_checks(labels, topics, source):
    """Reject omitted, contradictory or ungrounded per-topic decisions; never fill labels."""
    checks = labels.get("topic_checks")
    if not isinstance(checks, dict) or set(checks) != set(topics):
        raise ValueError("topic_checks_incomplete")
    if any(not isinstance(quote, str) for quote in checks.values()):
        raise ValueError("topic_checks_invalid_evidence")
    chosen = labels.get("topics")
    positive = {code for code, quote in checks.items() if quote.strip()}
    if (not isinstance(chosen, list) or any(not isinstance(code, str) for code in chosen)
            or len(chosen) != len(set(chosen)) or positive != set(chosen)):
        raise ValueError("topic_checks_disagree_with_topics")
    if (labels.get("relevance") == "related") != bool(positive):
        raise ValueError("topic_checks_disagree_with_relevance")
    rationale = str(labels.get("short_rationale") or "")
    if topic_rationale_conflicts(rationale, chosen):
        raise ValueError("topic_checks_rationale_contradicts_topic")
    def normalized(value):
        return " ".join(value.translate(str.maketrans({"’": "'", "‘": "'", "“": '"', "”": '"', "–": "-", "—": "-"})).split())
    article = normalized(source)
    if any(normalized(checks[code]) not in article for code in positive):
        raise ValueError("topic_checks_evidence_not_in_source")

    # Require better evidence, never infer a negative decision for the source.
    # A separate passage describing a protective action can still qualify.
    if 'technology_supply_chains' in positive:
        passage = normalized(checks['technology_supply_chains'])
        if re.fullmatch(
                r"(?:(?:the )?ministers welcomed progress on establishing )?(?:a )?"
                r"(?:[a-z-]+ )?economic partnership framework,? focused on sectors such as "
                r"[a-z ,'-]+ and supply[- ]chain resilience[.]?", passage, re.I):
            raise ValueError("topic_checks_sector_list_without_measure")
        # A call for cooperation alone names a field, not a vulnerability.
        # Require a better passage without blocking specific protective action.
        if re.fullmatch(
                r"(?:(?:promote|promoting|strengthen|strengthening|deepen|deepening) )?"
                r"(?:international )?cooperation (?:in|on) (?:industrial and )?"
                r"supply[- ]chains[.]?", passage, re.I):
            raise ValueError("topic_checks_cooperation_without_measure")
