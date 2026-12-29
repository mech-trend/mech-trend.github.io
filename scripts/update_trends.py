#!/usr/bin/env python3
"""Daily updater for the Mech & Aero Trends board.

Fetches real headlines / papers from a curated list of public RSS, Atom and
arXiv API endpoints (Python standard library only — no pip packages), sorts
them into six engineering tracks, and writes ../data.js for the static site.

Usage:
    python3 scripts/update_trends.py             # fetch live, write data.js
    python3 scripts/update_trends.py --dry-run   # fetch live, print stats only
    python3 scripts/update_trends.py --output X  # write somewhere else
"""

from __future__ import annotations

import argparse
import datetime as dt
import email.utils
import hashlib
import html
import json
import re
import sys
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUTPUT = ROOT / "data.js"

USER_AGENT = (
    "Mozilla/5.0 (compatible; MechAeroTrendsBot/1.0; "
    "+https://github.com/me-trends/me-trends)"
)
KST = dt.timezone(dt.timedelta(hours=9))
MAX_AGE_DAYS = 45
MAX_SUMMARY_CHARS = 230

# ---------------------------------------------------------------------------
# Tracks
# ---------------------------------------------------------------------------

TRACKS = [
    "Aerospace",
    "Semiconductors",
    "Robotics",
    "Thermal & Energy",
    "Materials & Mfg",
    "Simulation & CAD",
]

# Per-track caps keep the feed balanced (Aerospace leads, Semiconductors gets
# a full dedicated share) and keep the board under ~80 fresh items.
TRACK_CAPS = {
    "Aerospace": 15,
    "Semiconductors": 15,
    "Robotics": 12,
    "Thermal & Energy": 12,
    "Materials & Mfg": 12,
    "Simulation & CAD": 12,
}

# Keyword rules. A title match is worth 3 points, a summary match 1 point.
# Track order is also the tie-break priority (Semiconductors before Materials
# so chip papers are never swallowed by the materials bucket).
TRACK_KEYWORDS = {
    "Aerospace": [
        r"\baerospace\b", r"\baeronautic", r"\baircraft\b", r"\bairplane", r"\baviation\b",
        r"\bjets?\b", r"\brockets?\b", r"\bspacecraft\b", r"\bspaceflight\b", r"\bspace\b",
        r"\bsatellites?\b", r"\borbit(?:al|s|ing)?\b", r"\bpropulsion\b", r"\bthrusters?\b",
        r"\bdrone", r"\buavs?\b", r"\bquadcopter", r"\bvtol\b", r"\baerodynamic",
        r"\bhypersonic", r"\bnasa\b", r"\bartemis\b", r"\bflight\b", r"\bturbofan",
        r"\baero[- ]engines?\b", r"\bwing\b", r"\bseaglider\b", r"\blunar\b", r"\bmars\b",
        r"\bstarlink\b", r"\bspacex\b", r"\bboeing\b", r"\bairbus\b", r"\bavionics\b",
        r"\bspacewalk",
    ],
    "Semiconductors": [
        r"\bsemiconductors?\b", r"\bchips?\b", r"\bchiplets?\b", r"\blithograph", r"\beuv\b",
        r"\bwafers?\b", r"\bhbm\b", r"\bdram\b", r"\bnand\b", r"\btsmc\b", r"\bsk hynix\b",
        r"\bhynix\b", r"\bsamsung foundry\b", r"\bfoundr(?:y|ies)\b", r"\btransistors?\b",
        r"\bcmos\b", r"\bfinfet\b", r"\bgaafet\b", r"\bgate[- ]all[- ]around\b",
        r"\binterposers?\b", r"\bsilicon\b", r"\bfabs?\b", r"\basml\b", r"\bphotoresist\b",
        r"\bhybrid bonding\b", r"\badvanced packaging\b", r"\bchip packaging\b",
        r"\bthrough[- ]silicon\b", r"\btsvs?\b", r"\bnanofab", r"\bmicrochips?\b",
        r"\bgpus?\b", r"\bnpus?\b", r"\basics?\b", r"\bfpgas?\b", r"\bprocess node\b",
        r"\b(?:1\.4|2|3)nm\b", r"\b18a\b", r"\b14a\b", r"\bkioxia\b", r"\bmicron\b",
        r"\bglobalfoundries\b", r"\bchipmakers?\b", r"\bchip industry\b", r"\bchip manufacturing\b",
        r"\bsemiconductor manufacturing\b", r"\bsic\b", r"\bgan\b", r"\bpackaging materials\b",
        r"\bphotonics?\b", r"\bmcus?\b", r"\bmicrocontrollers?\b", r"\beda\b", r"\bsocs?\b",
    ],
    "Robotics": [
        r"\brobots?\b", r"\brobotics?\b", r"\bhumanoids?\b", r"\bactuators?\b", r"\bquadrupeds?\b",
        r"\bmanipulators?\b", r"\blegged\b", r"\bgrippers?\b", r"\blidar\b", r"\bautonomous\b",
        r"\bmotion planning\b", r"\bembodied\b", r"\bexoskeletons?\b", r"\bunmanned\b",
        r"\bself-driving\b", r"\bdrone delivery\b",
    ],
    "Thermal & Energy": [
        r"\bthermal\b", r"\bheat\b", r"\bheating\b", r"\bcooling\b", r"\bbatter(?:y|ies)\b",
        r"\benergy\b", r"\bsolar\b", r"\bphotovoltaic", r"\bnuclear\b", r"\bsmrs?\b",
        r"\breactors?\b", r"\bgrid\b", r"\bhydrogen\b", r"\belectroly[sz]er", r"\bfuel cells?\b",
        r"\bcombustion\b", r"\bpower plants?\b", r"\brenewables?\b", r"\bhvac\b",
        r"\brefrigeration\b", r"\bcryogenic", r"\bheat pumps?\b", r"\belectricity\b",
        r"\bpowertrain", r"\bdata centers?\b", r"\bfusion\b", r"\bgeothermal\b",
        r"\bammonia\b", r"\bburnup\b", r"\bradiators?\b", r"\bthermodynamic",
    ],
    "Materials & Mfg": [
        r"\bmaterials?\b", r"\balloys?\b", r"\bcomposites?\b", r"\bpolymers?\b", r"\bceramics?\b",
        r"\bmetallurg", r"\bmicrostructure\b", r"\bnanomaterial", r"\bmetamaterial",
        r"\bsupermaterial", r"\bgraphene\b", r"\bthin[- ]films?\b", r"\bcoatings?\b",
        r"\bsintering\b", r"\badditive manufacturing\b", r"\b3d[- ]print", r"\bpowder bed\b",
        r"\bmachining\b", r"\bcnc\b", r"\bwelding\b", r"\bcasting\b", r"\bforging\b",
        r"\binjection molding\b", r"\bmanufacturing\b", r"\bfabrication\b", r"\bmetrology\b",
        r"\bfracture\b", r"\bfatigue\b", r"\bresidual stress\b", r"\bmetals?\b",
        r"\bplastics?\b", r"\bcrystals?\b", r"\bcrystalli", r"\bsteel\b", r"\baluminum\b",
        r"\btitanium\b", r"\bconcrete\b", r"\bminerals?\b", r"\bnanofabrication\b",
    ],
    "Simulation & CAD": [
        r"\bsimulat", r"\bcfd\b", r"\bcomputational fluid", r"\bfinite element", r"\bfea\b",
        r"\bdigital twins?\b", r"\bcad\b", r"\btopology optimization\b", r"\bmultiphysics\b",
        r"\bmodeling\b", r"\bmodelling\b", r"\bsolvers?\b", r"\bmesh(?:ing|es)?\b",
        r"\bnumerical\b", r"\bmonte carlo\b", r"\blattice boltzmann\b", r"\bmolecular dynamics\b",
        r"\bdensity functional\b", r"\bcomputational\b", r"\bdesign software\b",
        r"\bgenerative design\b", r"\btcad\b", r"\bdigital engineering\b",
    ],
}

COMPILED_KEYWORDS = {
    track: [re.compile(p, re.IGNORECASE) for p in patterns]
    for track, patterns in TRACK_KEYWORDS.items()
}

# ---------------------------------------------------------------------------
# Feed configuration (every URL verified live — HTTP 200, fresh entries)
# ---------------------------------------------------------------------------

FEEDS = [
    # --- Aerospace ---------------------------------------------------------
    dict(
        id="nasa-news", source="NASA", url="https://www.nasa.gov/feed/",
        type="news", track="Aerospace", mode="fixed", limit=3,
        exclude=r"^APOD:",
    ),
    dict(
        id="nasa-tech", source="NASA Technology", url="https://www.nasa.gov/technology/feed/",
        type="news", track="Aerospace", mode="fixed", limit=3,
    ),
    dict(
        id="spacenews", source="SpaceNews", url="https://spacenews.com/feed/",
        type="news", track="Aerospace", mode="fixed", limit=4,
    ),
    dict(
        id="ieee-aero", source="IEEE Spectrum",
        url="https://spectrum.ieee.org/feeds/topic/aerospace.rss",
        type="news", track="Aerospace", mode="fixed", limit=4,
    ),
    dict(
        id="arxiv-fluids", source="arXiv",
        url="https://export.arxiv.org/rss/physics.flu-dyn",
        api_query="cat:physics.flu-dyn",
        type="paper", track="Aerospace", mode="fixed", limit=4,
    ),
    # --- Semiconductors (dedicated track) ----------------------------------
    dict(
        id="semiengineering", source="Semiconductor Engineering",
        url="https://semiengineering.com/feed/",
        type="news", track="Semiconductors", mode="fixed", limit=5,
    ),
    dict(
        id="ieee-semi", source="IEEE Spectrum",
        url="https://spectrum.ieee.org/feeds/topic/semiconductors.rss",
        type="news", track="Semiconductors", mode="fixed", limit=4,
    ),
    dict(
        id="eetimes", source="EE Times", url="https://www.eetimes.com/feed/",
        type="news", track="Semiconductors", mode="keywords", require_keyword=True, limit=5,
    ),
    dict(
        id="semidigest", source="Semiconductor Digest",
        url="https://www.semiconductor-digest.com/feed/",
        type="news", track="Semiconductors", mode="fixed", limit=3,
    ),
    dict(
        id="arxiv-semi", source="arXiv", url=None,
        api_query=(
            'abs:semiconductor AND abs:(transistor OR lithography OR wafer OR chiplet '
            'OR HBM OR CMOS OR FinFET OR "advanced packaging" OR silicon)'
        ),
        type="paper", track="Semiconductors", mode="fixed", limit=4,
    ),
    # --- Robotics ----------------------------------------------------------
    dict(
        id="ieee-robotics", source="IEEE Spectrum",
        url="https://spectrum.ieee.org/feeds/topic/robotics.rss",
        type="news", track="Robotics", mode="fixed", limit=4,
    ),
    dict(
        id="robotreport", source="The Robot Report", url="https://www.therobotreport.com/feed/",
        type="news", track="Robotics", mode="fixed", limit=4,
        exclude=r"call for speakers",
    ),
    dict(
        id="arxiv-ro", source="arXiv", url="https://export.arxiv.org/rss/cs.RO",
        api_query="cat:cs.RO",
        type="paper", track="Robotics", mode="fixed", limit=4,
    ),
    # --- Thermal & Energy --------------------------------------------------
    dict(
        id="ieee-energy", source="IEEE Spectrum",
        url="https://spectrum.ieee.org/feeds/topic/energy.rss",
        type="news", track="Thermal & Energy", mode="fixed", limit=4,
    ),
    dict(
        id="mit-energy", source="MIT News", url="https://news.mit.edu/rss/topic/energy",
        type="news", track="Thermal & Energy", mode="keywords", require_keyword=True, limit=5,
        exclude=r"\bCOP\d+\b|Early Career Awards",
    ),
    dict(
        id="utilitydive", source="Utility Dive", url="https://www.utilitydive.com/feeds/news/",
        type="news", track="Thermal & Energy", mode="fixed", limit=3,
    ),
    # --- Materials & Mfg ---------------------------------------------------
    dict(
        id="mit-mfg", source="MIT News", url="https://news.mit.edu/rss/topic/manufacturing",
        type="news", track="Materials & Mfg", mode="keywords", limit=5,
    ),
    dict(
        id="3dpi", source="3D Printing Industry", url="https://www.3dprintingindustry.com/feed/",
        type="news", track="Materials & Mfg", mode="fixed", limit=4,
        exclude=r"review of the year",
    ),
    dict(
        id="arxiv-mtrl", source="arXiv", url="https://export.arxiv.org/rss/cond-mat.mtrl-sci",
        api_query="cat:cond-mat.mtrl-sci",
        type="paper", track="Materials & Mfg", mode="keywords", limit=5,
    ),
    # --- Simulation & CAD --------------------------------------------------
    dict(
        id="simscale", source="SimScale Blog", url="https://www.simscale.com/blog/feed/",
        type="news", track="Simulation & CAD", mode="keywords", limit=4,
    ),
    dict(
        id="comsol", source="COMSOL Blog", url="https://www.comsol.com/blogs/feed/",
        type="news", track="Simulation & CAD", mode="keywords", limit=4,
    ),
    dict(
        id="arxiv-compph", source="arXiv", url="https://export.arxiv.org/rss/physics.comp-ph",
        api_query="cat:physics.comp-ph",
        type="paper", track="Simulation & CAD", mode="fixed", limit=4,
    ),
]

# Source display names used in the footer attribution (unique, in feed order).
SOURCE_LINKS = {
    "NASA": "https://www.nasa.gov/",
    "NASA Technology": "https://www.nasa.gov/technology/",
    "SpaceNews": "https://spacenews.com/",
    "IEEE Spectrum": "https://spectrum.ieee.org/",
    "arXiv": "https://arxiv.org/",
    "Semiconductor Engineering": "https://semiengineering.com/",
    "EE Times": "https://www.eetimes.com/",
    "Semiconductor Digest": "https://www.semiconductor-digest.com/",
    "The Robot Report": "https://www.therobotreport.com/",
    "MIT News": "https://news.mit.edu/",
    "Utility Dive": "https://www.utilitydive.com/",
    "3D Printing Industry": "https://www.3dprintingindustry.com/",
    "SimScale Blog": "https://www.simscale.com/blog/",
    "COMSOL Blog": "https://www.comsol.com/blogs/",
}

ARXIV_API = "https://export.arxiv.org/api/query"
_last_arxiv_call = 0.0


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------

def log(message: str) -> None:
    print(message, flush=True)


def local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].lower()


def find_child(el, *names):
    for child in el:
        if local_name(child.tag) in names:
            return child
    return None


def child_text(el, *names) -> str:
    node = find_child(el, *names)
    if node is None:
        return ""
    return "".join(node.itertext()).strip()


def strip_html(value: str) -> str:
    value = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", value, flags=re.IGNORECASE | re.DOTALL)
    value = re.sub(r"<[^>]+>", " ", value)
    value = html.unescape(value)
    value = re.sub(r"\s+", " ", value).strip()
    return value


def clean_title(value: str) -> str:
    value = strip_html(value)
    value = re.sub(r"\s*\((?:replace|replace, cross-list)\)\s*$", "", value, flags=re.IGNORECASE)
    return value.strip(" -–—|")


def clean_summary(value: str) -> str:
    text = strip_html(value)
    # arXiv RSS prefixes every description with metadata.
    text = re.sub(r"^arXiv:\S+\s*", "", text)
    text = re.sub(r"^Announce Type:\s*\S+\s*", "", text, flags=re.IGNORECASE)
    text = re.sub(r"^(?:Abstract|Comments|Journal ref):\s*", "", text, flags=re.IGNORECASE)
    text = re.sub(r"^Abstract:\s*", "", text, flags=re.IGNORECASE)
    # WordPress / newsletter boilerplate.
    text = re.sub(r"\s*The post .+? appeared first on .+?\.?\s*$", "", text)
    text = re.sub(r"\s*(?:Continue reading|Read more|Read the full story).*$", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\s*\[…\]\s*$", "", text)
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) > MAX_SUMMARY_CHARS:
        cut = text[:MAX_SUMMARY_CHARS]
        if " " in cut:
            cut = cut.rsplit(" ", 1)[0]
        text = cut.rstrip(" ,.;:-") + "…"
    return text


def parse_date(value: str):
    if not value:
        return None
    value = value.strip()
    try:
        parsed = email.utils.parsedate_to_datetime(value)
        if parsed is not None:
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=dt.timezone.utc)
            return parsed.astimezone(dt.timezone.utc)
    except (TypeError, ValueError, IndexError):
        pass
    try:
        parsed = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=dt.timezone.utc)
        return parsed.astimezone(dt.timezone.utc)
    except ValueError:
        return None


def canonical_url(url: str) -> str:
    url = (url or "").strip()
    if not url:
        return ""
    try:
        parts = urllib.parse.urlsplit(url)
    except ValueError:
        return url
    netloc = parts.netloc.lower()
    path = re.sub(r"/+$", "", parts.path)
    query = urllib.parse.urlencode(
        [(k, v) for k, v in urllib.parse.parse_qsl(parts.query) if not k.lower().startswith("utm_")]
    )
    if netloc == "arxiv.org":
        query = ""
    scheme = "https" if parts.scheme in ("http", "https") else parts.scheme
    return urllib.parse.urlunsplit((scheme, netloc, path, query, ""))


def url_dedupe_key(url: str) -> str:
    canonical = canonical_url(url)
    parts = urllib.parse.urlsplit(canonical)
    netloc = parts.netloc
    if netloc.startswith("www."):
        netloc = netloc[4:]
    path = parts.path
    # Same arXiv paper may show up with or without a version suffix.
    if netloc == "arxiv.org" and path.startswith("/abs/"):
        path = re.sub(r"v\d+$", "", path)
    return urllib.parse.urlunsplit((parts.scheme, netloc, path, parts.query, ""))


def title_key(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", title.lower())[:90]


def item_id(url: str) -> str:
    return hashlib.sha1(canonical_url(url).encode("utf-8")).hexdigest()[:12]


# ---------------------------------------------------------------------------
# HTTP + parsing
# ---------------------------------------------------------------------------

def http_get(url: str, timeout: int = 25, accept: str | None = None) -> bytes:
    headers = {"User-Agent": USER_AGENT}
    if accept:
        headers["Accept"] = accept
    request = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


def parse_feed(raw: bytes):
    """Parse RSS 2.0 or Atom 1.0 into a list of raw dicts."""
    root = ET.fromstring(raw)
    items = []
    for el in root.iter():
        name = local_name(el.tag)
        if name == "item":
            items.append(parse_rss_item(el))
        elif name == "entry":
            items.append(parse_atom_entry(el))
    return [item for item in items if item]


def parse_rss_item(el):
    title = clean_title(child_text(el, "title"))
    link = child_text(el, "link")
    if not link:
        guid = child_text(el, "guid")
        if guid.startswith("http"):
            link = guid
    summary = clean_summary(child_text(el, "description", "encoded", "summary", "content"))
    published = parse_date(child_text(el, "pubdate", "published", "updated", "date"))
    if not title or not link or not published:
        return None
    return {"title": title, "url": link.strip(), "summary": summary, "published": published}


def parse_atom_entry(el):
    title = clean_title(child_text(el, "title"))
    link = ""
    fallback = ""
    for child in el:
        if local_name(child.tag) != "link":
            continue
        href = (child.attrib.get("href") or "").strip()
        if not href:
            continue
        rel = (child.attrib.get("rel") or "alternate").lower()
        if rel == "alternate":
            link = href
            break
        if not fallback:
            fallback = href
    if not link:
        link = fallback or child_text(el, "id")
    summary = clean_summary(child_text(el, "summary", "content", "description"))
    published = parse_date(child_text(el, "published", "updated", "date"))
    if not title or not link.startswith("http") or not published:
        return None
    if link.startswith("http://arxiv.org/"):
        link = "https://" + link[len("http://"):]
    return {"title": title, "url": link.strip(), "summary": summary, "published": published}


# ---------------------------------------------------------------------------
# arXiv API fallback (used when the daily arXiv RSS list is empty, e.g. during
# the annual arXiv holiday pause, or when a query has no dedicated RSS feed)
# ---------------------------------------------------------------------------

def fetch_arxiv_api(query: str, limit: int):
    global _last_arxiv_call
    wait = 4.0 - (time.monotonic() - _last_arxiv_call)
    if wait > 0:
        time.sleep(wait)
    params = urllib.parse.urlencode({
        "search_query": query,
        "sortBy": "submittedDate",
        "sortOrder": "descending",
        "max_results": str(max(limit + 3, 8)),
    })
    url = f"{ARXIV_API}?{params}"
    delays = [10, 15, 25, 35, 45]
    for attempt in range(len(delays) + 1):
        try:
            _last_arxiv_call = time.monotonic()
            raw = http_get(url, timeout=35, accept="application/atom+xml, application/xml;q=0.9, */*;q=0.8")
            items = parse_feed(raw)
            if items:
                return items
            log("    arXiv API returned 0 entries")
        except Exception as exc:  # noqa: BLE001 — network errors vary
            log(f"    arXiv API attempt {attempt + 1} failed: {exc}")
        if attempt < len(delays):
            time.sleep(delays[attempt])
    return []


# ---------------------------------------------------------------------------
# Classification and collection
# ---------------------------------------------------------------------------

def classify(title: str, summary: str, feed: dict):
    """Return the track for an item, or None when a keyword-gated feed skips it."""
    if feed.get("mode", "fixed") == "fixed":
        return feed["track"]

    title_l = title.lower()
    summary_l = summary.lower()
    best_track = None
    best_score = 0
    for track in TRACKS:
        score = 0
        for pattern in COMPILED_KEYWORDS[track]:
            if pattern.search(title_l):
                score += 3
            elif pattern.search(summary_l):
                score += 1
        if score > best_score:
            best_score = score
            best_track = track
    if best_score >= 3:
        return best_track
    if feed.get("require_keyword"):
        return None
    return feed["track"]


def collect_feed(feed: dict, now: dt.datetime):
    """Fetch one feed, clean + filter + classify its entries."""
    raw_items = []
    if feed.get("url"):
        for attempt in range(2):
            try:
                raw_items = parse_feed(http_get(feed["url"]))
                break
            except Exception as exc:  # noqa: BLE001
                if attempt == 0:
                    time.sleep(1.5)
                else:
                    log(f"  ! {feed['id']}: RSS fetch failed ({exc})")
    if not raw_items and feed.get("api_query"):
        if feed.get("url"):
            log(f"  · {feed['id']}: RSS returned 0 entries — trying arXiv API")
        raw_items = fetch_arxiv_api(feed["api_query"], feed["limit"])

    exclude = re.compile(feed["exclude"]) if feed.get("exclude") else None
    accepted = []
    for raw in raw_items:
        title = raw["title"]
        if not title or (exclude and exclude.search(title)):
            continue
        published = raw["published"]
        age = now - published
        if age > dt.timedelta(days=MAX_AGE_DAYS) or age < dt.timedelta(hours=-6):
            continue
        summary = raw.get("summary", "")
        if summary.lower() == title.lower():
            summary = ""
        track = classify(title, summary, feed)
        if not track:
            continue
        url = canonical_url(raw["url"])
        if not url.startswith("https://") and not url.startswith("http://"):
            continue
        accepted.append({
            "id": item_id(url),
            "title": title,
            "url": url,
            "source": feed["source"],
            "type": feed["type"],
            "track": track,
            "published": published.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "_published": published,
            "_summary": summary,
        })
        if len(accepted) >= feed["limit"]:
            break
    return accepted


def build_payload(items, now: dt.datetime):
    # Sort each track newest-first, trim to cap, then merge newest-first.
    per_track = {track: [] for track in TRACKS}
    for item in items:
        per_track[item["track"]].append(item)
    chosen = []
    for track in TRACKS:
        bucket = sorted(per_track[track], key=lambda x: x["_published"], reverse=True)
        chosen.extend(bucket[:TRACK_CAPS[track]])
    chosen.sort(key=lambda x: x["_published"], reverse=True)

    clean_items = []
    for item in chosen:
        clean_items.append({
            "id": item["id"],
            "title": item["title"],
            "url": item["url"],
            "source": item["source"],
            "type": item["type"],
            "track": item["track"],
            "published": item["published"],
            "summary": item["_summary"],
        })

    track_counts = {track: 0 for track in TRACKS}
    for item in clean_items:
        track_counts[item["track"]] += 1

    used_sources = []
    for feed in FEEDS:
        name = feed["source"]
        if name in SOURCE_LINKS and name not in used_sources:
            if any(item["source"] == name for item in clean_items):
                used_sources.append(name)

    kst_now = now.astimezone(KST)
    return {
        "generated_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "updated_kst": kst_now.strftime("%Y-%m-%d %H:%M KST"),
        "total": len(clean_items),
        "tracks": TRACKS,
        "track_counts": track_counts,
        "sources": [{"name": name, "url": SOURCE_LINKS[name]} for name in used_sources],
        "items": clean_items,
    }


def write_data_js(payload: dict, output: Path) -> None:
    body = json.dumps(payload, ensure_ascii=False, indent=2)
    text = (
        "/* Auto-generated by scripts/update_trends.py — do not edit by hand. */\n"
        "window.ME_TRENDS_DATA = " + body + ";\n"
    )
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(text, encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Update Mech & Aero Trends data.js")
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT), help="path to write data.js")
    parser.add_argument("--dry-run", action="store_true", help="fetch and report without writing")
    args = parser.parse_args()

    now = dt.datetime.now(dt.timezone.utc)
    log(f"Mech & Aero Trends update — {now.astimezone(KST).strftime('%Y-%m-%d %H:%M KST')}")

    all_items = []
    seen_urls = set()
    seen_titles = set()
    failed_feeds = []

    for feed in FEEDS:
        items = collect_feed(feed, now)
        kept = []
        for item in items:
            url_key = url_dedupe_key(item["url"])
            t_key = title_key(item["title"])
            if url_key in seen_urls or (t_key and t_key in seen_titles):
                continue
            seen_urls.add(url_key)
            if t_key:
                seen_titles.add(t_key)
            all_items.append(item)
            kept.append(item)
        if not kept:
            failed_feeds.append(feed["id"])
        breakdown = {}
        for item in kept:
            breakdown[item["track"]] = breakdown.get(item["track"], 0) + 1
        detail = ", ".join(f"{k}:{v}" for k, v in breakdown.items())
        log(f"  {feed['id']:<15} {len(kept)}/{len(items)} kept  {detail}")
        if feed.get("type") == "paper":
            time.sleep(1.0)

    payload = build_payload(all_items, now)

    log("")
    log(f"Total items: {payload['total']}")
    for track in TRACKS:
        log(f"  {track:<18} {payload['track_counts'][track]}")
    news = sum(1 for i in payload["items"] if i["type"] == "news")
    papers = sum(1 for i in payload["items"] if i["type"] == "paper")
    log(f"  news={news}  papers={papers}")
    if failed_feeds:
        log(f"Feeds with no items: {', '.join(failed_feeds)}")
    if payload["items"]:
        newest = payload["items"][0]
        oldest = payload["items"][-1]
        log(f"Newest: {newest['published']} — {newest['title'][:80]}")
        log(f"Oldest: {oldest['published']} — {oldest['title'][:80]}")

    if payload["total"] < 10:
        log("ERROR: fewer than 10 items fetched — refusing to overwrite data.js")
        return 1

    if args.dry_run:
        log("Dry run — data.js not written.")
        return 0

    output = Path(args.output)
    write_data_js(payload, output)
    log(f"Wrote {output} ({output.stat().st_size:,} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
