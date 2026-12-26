"""Publisher-verified URL renames, shared by collection and publication QA."""
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

REGISTRY = Path(__file__).resolve().parents[1] / 'config/government_source_identities.json'


def load_identities():
    aliases, stable_ids = {}, {}
    for row in json.loads(REGISTRY.read_text())['identities']:
        preferred = row['preferred_url']
        ident = row['id']
        if not re.fullmatch(r'[a-f0-9]{20}', ident):
            raise ValueError('Invalid stable publisher record ID')
        if row['evidence'] != 'http_200_redirect_and_matching_publisher_canonical':
            raise ValueError('Unverified publisher identity')
        for url in [preferred, *row['aliases']]:
            parts = urlsplit(url)
            if (parts.scheme != 'https' or parts.hostname != 'www.stjornarradid.is'
                    or not parts.path.startswith('/efst-a-baugi/frettir/stok-frett/')):
                raise ValueError('Publisher identity is outside its verified source')
            key = url.rstrip('/')
            if key in aliases and aliases[key] != preferred:
                raise ValueError('Conflicting publisher URL identities')
            aliases[key] = preferred
        if preferred in stable_ids and stable_ids[preferred] != ident:
            raise ValueError('Conflicting stable publisher IDs')
        stable_ids[preferred] = ident
    return aliases, stable_ids


URL_ALIASES, STABLE_IDS = load_identities()


def resolved_source_url(url):
    if url.startswith('https://www.stjornarradid.is/efst-a-baugi/frettir/stok-frett/'):
        url = url.rstrip('/')
    return URL_ALIASES.get(url, url)

# La Moncloa moved this 4 November release under its year directory.
# The old route now serves PageNotFoundError with HTTP 200. Both saved
# releases match on title, timestamp and the 3,699-character article length.
ES_OBSERVER_LEGACY = (
    "https://www.lamoncloa.gob.es/serviciosdeprensa/notasprensa/exteriores/"
    "Paginas/041126-bienvenida-observadores-conferencia-iberoam.aspx"
)
ES_OBSERVER_CURRENT = ES_OBSERVER_LEGACY.replace("/Paginas/", "/Paginas/2026/")
URL_ALIASES[ES_OBSERVER_LEGACY] = ES_OBSERVER_CURRENT
STABLE_IDS[ES_OBSERVER_CURRENT] = "e37c07a9bff67dedf3fe"

# Verified redirects, canonical links and identical full articles, 26 Dec 2026.
EE_RSS_IDS = {}
EE_45048 = 'https://valitsus.ee/uudised/valitsuse-viimane-korraline-istung-ja-aastalopu-pressikonverents-29-detsembril'
URL_ALIASES['https://valitsus.ee/uudised/aasta-viimane-valitsuse-korraline-istung-ja-pressikonverents-29-detsembril'] = EE_45048
STABLE_IDS[EE_45048] = '2c94e88d13f5f680efea'
EE_RSS_IDS[EE_45048] = '45048'
EE_44694 = 'https://valitsus.ee/uudised/istung-labi-pressikonverentsil-ligi-tsahkna-leis-ja-terras'
URL_ALIASES['https://valitsus.ee/uudised/istung-labi-pressikonverentsil-ligi-tsahkna-ja-leis'] = EE_44694
STABLE_IDS[EE_44694] = '2ffbf6c592deb61c1ead'
EE_RSS_IDS[EE_44694] = '44694'

# Same GOV.UK content ID, publisher redirect, canonical URL and full body.
GB_FEIJOO_PREVIOUS = 'https://www.gov.uk/government/news/pm-call-with-the-leader-of-spains-peoples-party-and-future-prime-minister-of-spain-alberto-nunez-feijoo-21-december-2026'
GB_FEIJOO_CURRENT = 'https://www.gov.uk/government/news/pm-call-with-the-leader-of-spains-peoples-party-alberto-nunez-feijoo-21-december-2026'
URL_ALIASES[GB_FEIJOO_PREVIOUS] = GB_FEIJOO_CURRENT
STABLE_IDS[GB_FEIJOO_CURRENT] = '3027d8461b0761cb0015'
