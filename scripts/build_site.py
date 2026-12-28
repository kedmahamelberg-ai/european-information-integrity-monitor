"""Copy only public assets; research source and secrets never enter Pages output."""

import hashlib, json, shutil, sys, os, urllib.error, urllib.request
from datetime import datetime, timezone
from pathlib import Path
from government_snapshot import fetch_public_snapshot

ROOT = Path(__file__).resolve().parents[1]
source = ROOT / "apps/dashboard"
out = ROOT / "build"
out.mkdir(exist_ok=True)
from collect_government_news import COLLECTOR_READY_CODES, canonical_government_items, SOURCE_TIMEZONES
from government_reviews import apply_confirmed_corrections,load_confirmed_corrections,public_government_item
from government_freshness import stamp_collection_cutoffs, retain_native_publication_day, choose_public_government_snapshot
government_sources = json.loads((ROOT / "config/government_sources.json").read_text())["sources"]
(out / "government-sources.json").write_text(json.dumps({"sources": [
    {"iso2": source["iso2"], "name": source["name"], "url": source["url"],
     "collection_status": "active" if source["iso2"] in COLLECTOR_READY_CODES else "pending"}
    for source in government_sources
]}, ensure_ascii=False, indent=2) + "\n")
for p in source.rglob("*"):
    if p.is_file():
        dst = out / p.relative_to(source)
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(p, dst)
(out / ".nojekyll").write_text("")
gov_state = ROOT / "data" / "government_state.json"
gov_public = out / "government-data.json"
state = json.loads(gov_state.read_text()) if gov_state.exists() else {}
if not gov_public.exists():
    # A normal site rebuild must publish the committed government checkpoint.
    # Keep a newer live snapshot when the daily collector has advanced beyond it.
    snapshot = None
    if gov_state.exists():
        snapshot = {
            "as_of": state.get("last_successful_collection_end"),
            "checkpoint_run_id": (state.get("classification_progress") or {}).get("run_id"),
            "items": [public_government_item(item) for item in state.get("items", [])],
        }
if not gov_public.exists() and ("--live" in sys.argv or "--camera-only" in sys.argv or "--government-only" in sys.argv):
    request = urllib.request.Request(
        f"https://monitor.hamelberg-ai.com/government-data.json?preserve={int(datetime.now(timezone.utc).timestamp())}",
        headers={"Cache-Control": "no-cache", "User-Agent": "EIIM-government-snapshot/1.0"},
    )
    try:
        published = fetch_public_snapshot(request)
        if not isinstance(published,dict) or not isinstance(published.get("items"),list):
            raise RuntimeError("Published government snapshot is invalid")
        snapshot = choose_public_government_snapshot(snapshot, published)
    except urllib.error.HTTPError as error:
        if error.code!=404 or "--camera-only" in sys.argv: raise
if not gov_public.exists():
    snapshot = snapshot or {"items": []}
    snapshot["items"] = list(canonical_government_items(snapshot["items"]).values())
    corrections_file = ROOT / "data" / "government_corrections.json"
    corrections = load_confirmed_corrections(corrections_file)
    for item in snapshot["items"]:
        retain_native_publication_day(item, SOURCE_TIMEZONES)
    _, stale = apply_confirmed_corrections(snapshot["items"], corrections, public=True)
    if stale:
        print(f"Skipped {len(stale)} government reviews whose source evidence changed")
    # Keep real per-source collection cutoffs: a repair/rebuild is not a collection.
    state_cursors = json.loads(gov_state.read_text()).get("source_cursors", {}) if gov_state.exists() else {}
    stamp_collection_cutoffs(snapshot, state_cursors)
    # Publication time must advance for source-only repairs and review-only builds,
    # even when the full-collection cursor and item count have not changed.
    snapshot["as_of"] = datetime.now(timezone.utc).isoformat()
    gov_public.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2) + "\n")
# The interactive dashboard needs display fields, not every research quotation/role.
# Keep all IDs, labels, dates, source links and page copy; Brief keeps the full feed.
from government_display import display_snapshot
full=json.loads(gov_public.read_text())
# Collection and classification runs may already have written gov_public.
# Apply the same source supplement to both build paths, before projection.
from collect_government_news import include_china_embassy_release, apply_opening_archive_reviews
if full["items"]:
    additions = {row["id"]: row for row in full["items"]}
    if len(additions) != len(full["items"]):
        raise ValueError("Government feed has duplicate IDs before publication")
    if any(row.get("country_code") == "CN" for row in full["items"]):
        include_china_embassy_release(additions)
    apply_opening_archive_reviews(additions)
    if len(additions) > len(full["items"]):
        full["items"] = sorted(additions.values(), key=lambda row: row.get("published_at", ""), reverse=True)
from government_reviews import project_government_rows
saved_reviews = load_confirmed_corrections(ROOT / 'data' / 'government_corrections.json')
saved_rows = state.get('items', [])
full['items'] = project_government_rows(full['items'], saved_rows, saved_reviews)
del saved_rows
gov_public.write_text(json.dumps(full,ensure_ascii=False,indent=2)+'\n')
(out / "government-display.json").write_text(json.dumps(
    display_snapshot(json.loads(gov_public.read_text())), ensure_ascii=False,
    separators=(",", ":")) + "\n")
if "--live" in sys.argv:
    sys.path.insert(0, str(ROOT / "src"))
    from eiim.hybrid_public import export_public
    from eiim.storage import Store

    # Publication needs only transcript-access, engagement, translations,
    # recovery health and hybrid labels from pipeline_runs. Ask Supabase for
    # that bounded projection instead of transferring model/cache envelopes.
    print(export_public(Store(public_pipeline_only=True), out / "data.json"))
if "--camera-only" in sys.argv or "--government-only" in sys.argv:
    # A camera availability refresh must preserve the already published research
    # snapshot; never query Supabase merely to check independent city streams.
    timestamp = int(datetime.now(timezone.utc).timestamp())
    request = urllib.request.Request(
        f"https://monitor.hamelberg-ai.com/data.json?camera-refresh={timestamp}",
        headers={"Cache-Control": "no-cache", "User-Agent": "EIIM-camera-refresh/1.0"},
    )
    payload = fetch_public_snapshot(
        request, reader=lambda response: response.read(10_000_001), first_timeout=30,
    )
    if len(payload) > 10_000_000:
        raise RuntimeError("Published research snapshot exceeds camera refresh limit")
    published = json.loads(payload)
    if not isinstance(published, dict) or not isinstance(published.get("videos"), list):
        raise RuntimeError("Published research snapshot is invalid")
    (out / "data.json").write_bytes(payload)
if "--government-only" in sys.argv:
    # Government corrections can publish without another Supabase export or
    # camera availability check. Reuse the verified public camera snapshot.
    request = urllib.request.Request(
        f"https://monitor.hamelberg-ai.com/cameras.json?government-refresh={int(datetime.now(timezone.utc).timestamp())}",
        headers={"Cache-Control": "no-cache", "User-Agent": "EIIM-government-snapshot/1.0"},
    )
    payload = fetch_public_snapshot(
        request, reader=lambda response: response.read(1_000_001),
    )
    if len(payload) > 1_000_000 or not isinstance(json.loads(payload), (dict, list)):
        raise RuntimeError("Published camera snapshot is invalid")
    (out / "cameras.json").write_bytes(payload)
if "--live" in sys.argv or "--camera-only" in sys.argv:
    from check_cameras import refresh
    refresh(out / "cameras.json", os.environ.get("YOUTUBE_API_KEY"),
            strict="--camera-only" in sys.argv)
from field_wire import render as render_field_wire
from search_pages import add_page_view_script, build_findings, coverage_summary, homepage_finding, sitemap
research = json.loads((out / "data.json").read_text())
government = json.loads(gov_public.read_text())
edition_dates = render_field_wire(out, research, government,
    Path(os.environ.get("FIELD_WIRE_ARCHIVE", ROOT / "build-cache" / "editions")))
findings = build_findings(out, ROOT / "config" / "public-findings.json")
from check_public_counts import check
check(research)
# Bind code, styles and the data snapshot to one deployment revision.
revision = hashlib.sha256(
    b"".join((out / name).read_bytes() for name in ["map-data.js", "app.js", "live.js", "analytics.js", "visitor-count.js", "ads.js", "style.css", "data.json", "cameras.json", "government-data.json", "government-sources.json"])
).hexdigest()[:16]
page = out / "index.html"
html = page.read_text().replace(
    '<html lang="en">', f'<html lang="en" data-build="{revision}">'
)
html = html.replace('src="app.js"', f'src="app.js?v={revision}"').replace(
    'href="style.css"', f'href="style.css?v={revision}"'
)
html = html.replace('src="live.js"', f'src="live.js?v={revision}"')
html = html.replace('src="visitor-count.js"', f'src="visitor-count.js?v={revision}"')
html = html.replace('src="analytics.js"', f'src="analytics.js?v={revision}"')
html = html.replace('src="map-data.js"', f'src="map-data.js?v={revision}"')
html = html.replace('src="ads.js"', f'src="ads.js?v={revision}"')
html = html.replace("<!-- public-research-summary -->", homepage_finding(research, findings))
page.write_text(html)
research_page = out / "research.html"
methods = research_page.read_text().replace('src="ads.js"', f'src="ads.js?v={revision}"')
coverage = coverage_summary(research, government, edition_dates, findings)
research_page.write_text(methods.replace("</main>", coverage + '<p><a href="/#weekly-finding">Read the latest Monitor finding</a></p></main>', 1))
# A stable, server-rendered authorship page is readable without JavaScript.
about = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>About the European AI Security Monitor | Kedma Hamelberg</title>
<meta name="description" content="The European AI Security Monitor is an independent research project created and developed by Kedma Hamelberg, PhD.">
<meta name="author" content="Kedma Hamelberg">
<link rel="canonical" href="https://monitor.hamelberg-ai.com/about.html">
<meta property="og:title" content="About the European AI Security Monitor | Kedma Hamelberg">
<meta property="og:description" content="Meet the creator and learn how the European AI Security Monitor studies security narratives and audience responses.">
<meta property="og:image" content="https://monitor.hamelberg-ai.com/assets/eaism-preview.png">
<link rel="icon" type="image/png" sizes="64x64" href="/assets/favicon.png">
<link rel="stylesheet" href="style.css?v=REV"></head><body>
<main class="methodology"><p><a href="./">Open the European AI Security Monitor</a></p><figure><img src="assets/eaism-preview.png" width="1200" height="630" alt="European AI Security Monitor: research on European security narratives by Kedma Hamelberg" style="display:block;max-width:100%;height:auto"><figcaption>European AI Security Monitor, created and developed by Kedma Hamelberg, PhD.</figcaption></figure>BODY</main>
</body></html>""".replace("REV", revision).replace("BODY", (out / "methodology.html").read_text())
(out / "about.html").write_text(about)
(out / "robots.txt").write_text("User-agent: *\nAllow: /\nSitemap: https://monitor.hamelberg-ai.com/sitemap.xml\n")
(out / "sitemap.xml").write_text(sitemap([
    "/", "/field-wire/", "/about.html", "/contact.html", "/research.html", "/privacy.html",
    *(f"/field-wire/{stamp}/" for stamp in edition_dates),
    *(entry["path"] for entry in findings),
]))
add_page_view_script(out, findings, edition_dates)
print("Public website built in build/")
