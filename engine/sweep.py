#!/usr/bin/env python3
"""Sweep public career-site feeds for relevant postings and add new ones to career.db as status=found.

  python3 engine/sweep.py            # all enabled sources in me/sources.yaml
  python3 engine/sweep.py --dry-run  # print matches, write nothing

Which titles count, how they rank and what to search for come from me/pack.yaml (engine/pack.py).
Feeds are public JSON, RSS or Atom documents (no sign-in). A failing source is reported and skipped.
"""
import argparse
import datetime as dt
import email.utils
import xml.etree.ElementTree as ET
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

import yaml

import ct
import pack
import repo

UA = "Mozilla/5.0 (X11; Linux x86_64) job-sweep/1.0"
US_STATE = re.compile(r",\s*(A[LKZR]|C[AOT]|D[EC]|FL|GA|HI|I[ADLN]|K[SY]|LA|M[ADEINOST]|N[CDEHJMVY]|O[HKR]|PA|RI|S[CD]|"
                      r"T[NX]|UT|V[AT]|W[AIVY])\b")
US_STATE_NAMES = ("alabama", "alaska", "arizona", "arkansas", "california", "colorado", "connecticut", "delaware",
                  "district of columbia", "florida", "georgia", "hawaii", "idaho", "illinois", "indiana", "iowa",
                  "kansas", "kentucky", "louisiana", "maine", "maryland", "massachusetts", "michigan", "minnesota",
                  "mississippi", "missouri", "montana", "nebraska", "nevada", "new hampshire", "new jersey",
                  "new mexico", "new york", "north carolina", "north dakota", "ohio", "oklahoma", "oregon",
                  "pennsylvania", "rhode island", "south carolina", "south dakota", "tennessee", "texas", "utah",
                  "vermont", "virginia", "washington", "west virginia", "wisconsin", "wyoming")
US_NAME = re.compile(r"\b(us|usa|united states|" + "|".join(US_STATE_NAMES) + r")\b")
US_WORDS = ("remote", "locations")   # "2 Locations" (Workday multi-site) counts as US on purpose
# A foreign country stops "remote"/"locations" counting as US ("UK | England | Remote"); an explicit US name still wins.
FOREIGN = re.compile(r"\b(uk|united kingdom|england|scotland|ireland|canada|mexico|brazil|india|germany|france|spain|"
                     r"netherlands|poland|romania|singapore|japan|australia|new zealand|israel|malaysia|philippines|costa rica|"
                     r"emea|apac|latam)\b")


RETRY_WAITS = (5, 15, 40)   # seconds before each retry of an HTTP 429 (Workday rate-limits bursts)


def http_json(url, body=None):
    data = json.dumps(body).encode() if body is not None else None
    for attempt in range(len(RETRY_WAITS) + 1):
        req = urllib.request.Request(url, data=data, headers={"User-Agent": UA, "Content-Type": "application/json",
                                                              "Accept": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code != 429 or attempt == len(RETRY_WAITS):
                raise
            time.sleep(RETRY_WAITS[attempt])


def _require_http(url) -> None:
    if not str(url).lower().startswith(("http://", "https://")):
        raise ValueError(f"feed url must start with http:// or https://, got {str(url)[:60]!r}")


def http_text(url) -> str:
    """GET a public page as text; same user agent and HTTP 429 retry as http_json. Only http(s) URLs."""
    _require_http(url)
    for attempt in range(len(RETRY_WAITS) + 1):
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/rss+xml, application/atom+xml, "
                                                                           "application/xml, text/xml, */*"})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.read().decode(r.headers.get_content_charset() or "utf-8", errors="replace")
        except urllib.error.HTTPError as e:
            if e.code != 429 or attempt == len(RETRY_WAITS):
                raise
            time.sleep(RETRY_WAITS[attempt])


def iso_date(value) -> str | None:
    """A feed's post date -> 'YYYY-MM-DD'. Takes ISO stamps (Greenhouse, Ashby), epoch milliseconds (Lever) and
    'November 25, 2026' (Amazon) and RFC 2822 (RSS pubDate). Anything else -> None."""
    if value is None or value == "":
        return None
    try:
        if isinstance(value, (int, float)):
            return dt.datetime.fromtimestamp(value / 1000).date().isoformat()
        text = str(value).strip()
        try:
            return dt.datetime.fromisoformat(text.replace("Z", "+00:00")).date().isoformat()
        except ValueError:
            pass
        try:
            return dt.datetime.strptime(re.sub(r"\s+", " ", text), "%B %d, %Y").date().isoformat()
        except ValueError:
            return email.utils.parsedate_to_datetime(text).date().isoformat()
    except (ValueError, TypeError, IndexError, OverflowError, OSError):
        return None


def workday_date(posted_on, today=None) -> str | None:
    """Workday's 'Posted Today' / 'Posted Yesterday' / 'Posted 4 Days Ago' -> a date; '30+ Days Ago' -> None."""
    today = today or dt.date.today()
    text = (posted_on or "").lower()
    if "today" in text:
        return today.isoformat()
    if "yesterday" in text:
        return (today - dt.timedelta(days=1)).isoformat()
    m = re.search(r"(\d+) days? ago", text)
    return (today - dt.timedelta(days=int(m.group(1)))).isoformat() if m and "+" not in text else None


def fetch_amazon(src):
    for q in src.get("queries", []):
        url = ("https://www.amazon.jobs/en/search.json?" +
               urllib.parse.urlencode({"base_query": q, "country": "USA", "result_limit": 50, "sort": "recent"}))
        for j in http_json(url).get("jobs", []):
            yield (j["title"], "https://www.amazon.jobs" + j["job_path"], j.get("normalized_location") or j.get("location", ""),
                   iso_date(j.get("posted_date")))


def fetch_greenhouse(src):
    for j in http_json(f"https://boards-api.greenhouse.io/v1/boards/{src['board']}/jobs").get("jobs", []):
        yield (j["title"], j["absolute_url"], (j.get("location") or {}).get("name", ""),
               iso_date(j.get("first_published") or j.get("updated_at")))


def fetch_lever(src):
    for j in http_json(f"https://api.lever.co/v0/postings/{src['company']}?mode=json"):
        yield j["text"], j["hostedUrl"], (j.get("categories") or {}).get("location", ""), iso_date(j.get("createdAt"))


def fetch_workday(src):
    base = f"https://{src['host']}/wday/cxs/{src['tenant']}/{src['site']}/jobs"
    for q in src.get("queries") or [""]:   # search terms come from the user's sources.yaml; "" lists all
        d = http_json(base, {"limit": 20, "offset": 0, "searchText": q, "appliedFacets": {}})
        for j in d.get("jobPostings", []):
            yield (j["title"], f"https://{src['host']}/{src['site']}{j['externalPath']}", j.get("locationsText", ""),
                   workday_date(j.get("postedOn")))


def fetch_ashby(src):
    for j in http_json(f"https://api.ashbyhq.com/posting-api/job-board/{src['board']}").get("jobs", []):
        if j.get("isListed", True) is False:
            continue
        yield j["title"], j["jobUrl"], j.get("location") or "", iso_date(j.get("publishedAt"))


ATOM = "{http://www.w3.org/2005/Atom}"


def _text(el, *names):
    for n in names:
        child = el.find(n)
        if child is not None and (child.text or "").strip():
            return child.text.strip()
    return ""


def _atom_href(entry) -> str:
    """The entry's page: a link with rel="alternate", else one with no rel; self/replies/etc. are never the page."""
    links = entry.findall(ATOM + "link")
    for want in ("alternate", None):
        for link in links:
            if link.get("rel") == want and link.get("href"):
                return link.get("href")
    return ""


def fetch_rss(src):
    """An RSS 2.0 or Atom feed. A document with a DOCTYPE is refused (entity tricks), not parsed."""
    _require_http(src["url"])
    text = http_text(src["url"])
    if "<!doctype" in text.lower():
        raise ValueError("feed contains a DOCTYPE declaration; refusing to parse it")
    root = ET.fromstring(text)
    default_loc = src.get("location", "")
    for item in root.iter("item"):
        if not _text(item, "link"):
            continue
        yield (_text(item, "title"), _text(item, "link"), _text(item, "location") or default_loc,
               iso_date(_text(item, "pubDate")))
    for entry in root.iter(ATOM + "entry"):
        href = _atom_href(entry)
        if not href:
            continue
        yield (_text(entry, ATOM + "title"), href,
               _text(entry, "location", ATOM + "location") or default_loc,
               iso_date(_text(entry, ATOM + "published", ATOM + "updated")))


FETCHERS = {"amazon": fetch_amazon, "greenhouse": fetch_greenhouse, "lever": fetch_lever, "workday": fetch_workday,
            "ashby": fetch_ashby, "rss": fetch_rss}


def is_us(location):
    loc = (location or "").lower()
    return (bool(US_STATE.search(location or "")) or bool(US_NAME.search(loc))
            or (any(w in loc for w in US_WORDS) and not FOREIGN.search(loc)))


def relevance(title: str, pk: pack.Pack) -> int | None:
    """None when the pack rejects the title; else how many of its relevance terms the title has."""
    return pk.relevance(title) if pk.title_ok(title) else None


IGNORED_KEYS = ("titles_include", "titles_exclude", "relevance_terms")
SEARCH_KINDS = ("workday", "amazon")   # feeds with a search box


def employer_id(con, name):
    row = con.execute("SELECT id FROM employers WHERE name = ?", (name,)).fetchone()
    if row:
        return row["id"]
    return con.execute("INSERT INTO employers (name, verdict, updated) VALUES (?, 'UNSCREENED', ?)",
                      (name, repo.local_today())).lastrowid


def sweep(cfg, pk, dry_run=False, fetchers=FETCHERS, connect=ct.connect, actor="claude"):
    """connect: returns the connection to write to (default: the CLI's database; the web app passes its own).
    cfg is me/sources.yaml; pk is the pack, which decides titles, relevance and default search text.
    A real run (not dry_run) appends a `sweep` event by `actor` in the same transaction."""
    today = repo.local_today()
    added, seen, report = 0, set(), []
    if any(k in cfg for k in IGNORED_KEYS):
        report.append("note   sources.yaml title filters are ignored; the pack sets them")
    con = connect()
    with con:
        for src in cfg["sources"]:
            if src.get("enabled", True) is False:
                report.append(f"skip   {src['employer']} (disabled)")
                continue
            try:
                feed = src
                if src["kind"] in SEARCH_KINDS and not src.get("queries") and pk.queries:
                    feed = {**src, "queries": list(pk.queries)}
                hits = list(fetchers[src["kind"]](feed))
            except Exception as e:  # one broken feed must not stop the sweep
                report.append(f"error  {src['employer']}: {type(e).__name__}: {e}")
                continue
            kept = 0
            for hit in hits:
                title, url, loc = hit[:3]
                if not url:
                    continue   # a posting without a link cannot be tracked or de-duplicated
                posted = hit[3] if len(hit) > 3 else None   # feeds give the post date; older fakes give 3 fields
                score = relevance(title, pk)
                floor = src.get("min_relevance", cfg.get("min_relevance", 0))
                if score is None or url in seen or score < floor or not is_us(loc):
                    continue
                seen.add(url)
                if con.execute("SELECT 1 FROM postings WHERE url = ?", (url,)).fetchone():
                    continue
                kept += 1
                report.append(f"  new  [{score}] {src['employer']}: {title} | {loc} | {url}")
                if not dry_run:
                    con.execute("INSERT INTO postings (employer_id, title, url, location, status, found, posted, notes) "
                                "VALUES (?, ?, ?, ?, 'found', ?, ?, ?)",
                                (employer_id(con, src["employer"]), title, url, loc, today, posted,
                                 f"sweep {today}; relevance {score}"))
            added += kept
            report.append(f"ok     {src['employer']}: {len(hits)} fetched, {kept} new")
        if dry_run:
            con.rollback()
        else:
            repo.insert_event(con, "sweep", f"sweep added {added} postings", actor)
    con.close()
    report.append(f"{'would add' if dry_run else 'added'} {added} postings")
    return "\n".join(report)


def load_sources() -> dict:
    """me/sources.yaml (the job feeds to sweep); a missing file is named, with how to create it."""
    path = ct.paths.sources()
    if not path.is_file():
        raise FileNotFoundError(f"{path} not found: your job sources are written by setup. Run /setup (sweep step).")
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


def main(argv):
    ap = argparse.ArgumentParser(prog="sweep.py", description="Sweep the public job feeds in me/sources.yaml for "
                                 "postings that match your pack, and add new ones to the tracker as found.")
    ap.add_argument("--dry-run", action="store_true", help="print matches, write nothing")
    args = ap.parse_args(argv)
    try:
        pk = pack.load()
        cfg = load_sources()
    except (pack.MissingPack, pack.PackError, FileNotFoundError) as e:
        raise SystemExit(str(e)) from None
    if not ct.DB.exists():
        raise SystemExit(f"{ct.DB} not found; run: python3 engine/ct.py init")
    return sweep(cfg, pk, dry_run=args.dry_run)


if __name__ == "__main__":
    print(main(sys.argv[1:]))
