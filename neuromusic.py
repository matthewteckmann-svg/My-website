"""NeuroMusic research database helpers (SQLite). Used by the agent scripts.

Two ways to add a study:
  add_study(query, ask_once, system)                 -> model searches the web (needs a search-capable API)
  add_study_from_text(text, url, ask_once, system)   -> you paste the abstract/paper text (no search needed)
"""
import json
import re
import sqlite3
from contextlib import closing
from pathlib import Path

DB = Path.home() / "agent_workspace" / "neuromusic.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS studies (
  id INTEGER PRIMARY KEY, title TEXT, authors TEXT, year INTEGER, journal TEXT,
  url TEXT UNIQUE, study_type TEXT, participants TEXT, methodology TEXT,
  verified INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS findings (
  id INTEGER PRIMARY KEY, study_id INTEGER REFERENCES studies(id),
  memory_type TEXT, disease_stage TEXT, musician_status TEXT, familiarity TEXT,
  measurement TEXT, result TEXT, limitations TEXT);
CREATE TABLE IF NOT EXISTS brain_regions (
  id INTEGER PRIMARY KEY, study_id INTEGER REFERENCES studies(id),
  region TEXT, region_function TEXT, relevance TEXT, finding TEXT);
"""

JSON_SHAPE = """{"study": {"title": str, "authors": str, "year": int, "journal": str,
   "url": str,
   "study_type": "case report | small experiment | controlled study | systematic review/meta-analysis | narrative review | neuroimaging study",
   "participants": str, "methodology": str},
 "findings": [{"memory_type": "procedural | semantic | autobiographical | other",
   "disease_stage": "mild | moderate | severe | not reported",
   "musician_status": "musician | non-musician | not reported",
   "familiarity": "familiar | unfamiliar | both | not reported",
   "measurement": "recall | recognition | performance | neuroimaging | other",
   "result": str, "limitations": str}],
 "brain_regions": [{"region": str, "region_function": str, "relevance": str, "finding": str}]}"""

RULES = ("Rules: use null when the source does not say. Do NOT guess sample sizes, stages, or "
         "brain regions; list a region only if the paper itself discusses it. Do not invent a URL.")


def search_prompt(query):
    return (f"Find this published paper using web search: {query}\n\n"
            "Read the abstract or page you actually find, then return ONLY one JSON object:\n"
            f"{JSON_SHAPE}\n\n{RULES} If you cannot find this exact paper, return "
            '{"study": null}.')


def text_prompt(text):
    return ("Below is the text of a published paper (abstract or excerpt) pasted by the user. "
            "Extract data using ONLY this text, with no outside knowledge. Return ONLY one "
            f"JSON object in this shape:\n{JSON_SHAPE}\n\n{RULES} If the text is too short to "
            "tell something (like study type or sample size), use null. If the text is not a "
            'research paper, return {"study": null}.\n\nPAPER TEXT:\n' + text)


def connect():
    DB.parent.mkdir(exist_ok=True)
    con = sqlite3.connect(DB)
    con.executescript(SCHEMA)
    return con


def _s(v):
    if v is None:
        return None
    return ", ".join(map(str, v)) if isinstance(v, list) else str(v)


def _parse(raw):
    try:
        return json.loads(re.search(r"\{.*\}", raw, re.S).group(0))
    except Exception:
        return None


def _store(data, url_override=None, fallback_url=None, manual_ok=False):
    s = (data or {}).get("study")
    if not s or not s.get("title"):
        print("Could not extract a study from that. Nothing was saved.")
        return None
    url = url_override or s.get("url") or fallback_url
    if not url and manual_ok:       # pasted text with no DOI/URL: still unique, but flagged
        url = "manual-entry:" + re.sub(r"[^a-z0-9]+", "-", str(s["title"]).lower())[:60]
    if not url:
        print("No URL or DOI found for this study. Nothing was saved.")
        return None
    try:
        year = int(s.get("year")) if s.get("year") else None
    except (TypeError, ValueError):
        year = None
    with closing(connect()) as con:
        try:
            cur = con.execute(
                "INSERT INTO studies (title,authors,year,journal,url,study_type,participants,"
                "methodology) VALUES (?,?,?,?,?,?,?,?)",
                (_s(s["title"]), _s(s.get("authors")), year, _s(s.get("journal")), url,
                 _s(s.get("study_type")), _s(s.get("participants")), _s(s.get("methodology"))))
        except sqlite3.IntegrityError:
            con.rollback()
            print("That study is already in the database.")
            return None
        sid = cur.lastrowid
        for f in data.get("findings") or []:
            con.execute(
                "INSERT INTO findings (study_id,memory_type,disease_stage,musician_status,"
                "familiarity,measurement,result,limitations) VALUES (?,?,?,?,?,?,?,?)",
                (sid, *[_s(f.get(k)) for k in ("memory_type", "disease_stage",
                 "musician_status", "familiarity", "measurement", "result", "limitations")]))
        for r in data.get("brain_regions") or []:
            con.execute(
                "INSERT INTO brain_regions (study_id,region,region_function,relevance,finding)"
                " VALUES (?,?,?,?,?)",
                (sid, *[_s(r.get(k)) for k in ("region", "region_function", "relevance",
                                               "finding")]))
        con.commit()
    print(f"Saved study #{sid}: {s['title']} ({year})\n  {url}\n"
          f"  {len(data.get('findings') or [])} findings, "
          f"{len(data.get('brain_regions') or [])} brain regions. "
          f"UNVERIFIED: compare with the paper, then run /verify {sid}")
    return sid


def add_study(query, ask_once, system):
    """Search mode: needs an ask_once that supports search=True."""
    raw, sources = ask_once(search_prompt(query), system, search=True, max_tokens=3000)
    data = _parse(raw)
    if data is None:
        print("Could not parse the model's answer. Try a more specific title.")
        return None
    return _store(data, fallback_url=next(iter(sources), None))


def add_study_from_text(text, url, ask_once, system):
    """No-search mode: extract from text you pasted. Your URL/DOI is used as the source."""
    raw, _ = ask_once(text_prompt(text), system, search=False, max_tokens=3000)
    data = _parse(raw)
    if data is None:
        print("Could not parse the model's answer. Try pasting more of the paper.")
        return None
    return _store(data, url_override=url, manual_ok=True)


def list_studies():
    with closing(connect()) as con:
        rows = con.execute(
            "SELECT id, verified, year, title, url FROM studies ORDER BY id").fetchall()
    if not rows:
        print("No studies yet. Try: /addstudy")
    for i, v, y, t, u in rows:
        print(f"  #{i} [{'verified' if v else 'UNVERIFIED'}] {y} {t}\n      {u}")
    print(f"\n{len(rows)} studies, {sum(r[1] for r in rows)} verified.")


def mark_verified(study_id):
    with closing(connect()) as con:
        n = con.execute("UPDATE studies SET verified=1 WHERE id=?", (study_id,)).rowcount
        con.commit()
    print(f"Study #{study_id} marked verified." if n else f"No study #{study_id}.")
