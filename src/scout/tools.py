"""Jobs API wrapped as LangChain tools.

Primary: JSearch via RapidAPI (needs JSEARCH_API_KEY or RAPIDAPI_KEY).
Fallback: Arbeitnow (no key). Remote-skewed, so we filter locally.
Last resort: local sample fixture so CLI/tests/samples run offline.
"""
from __future__ import annotations
import os
import re
import time
import random
from datetime import datetime, timedelta, timezone

import httpx
from langchain_core.tools import tool


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").strip().lower())


def dedupe_postings(postings: list[dict]) -> list[dict]:
    seen = set()
    out = []
    for p in postings:
        key = (_norm(p.get("title", "")), _norm(p.get("company", "")), _norm(p.get("location", "")))
        if key in seen:
            continue
        seen.add(key)
        out.append(p)
    return out


_DATA_SKILLS = [("SQL", 0.88), ("Excel", 0.72), ("Python", 0.68), ("Power BI", 0.58), ("Tableau", 0.42),
                ("Statistics", 0.48), ("PostgreSQL", 0.34), ("Snowflake", 0.30), ("dbt", 0.24),
                ("A/B Testing", 0.22), ("Dashboarding", 0.52), ("Stakeholder Management", 0.46),
                ("ETL", 0.28), ("Airflow", 0.18), ("Communication", 0.62)]
_SW_SKILLS = [("Python", 0.78), ("SQL", 0.64), ("Java", 0.56), ("AWS", 0.60), ("REST APIs", 0.66), ("JavaScript", 0.50),
              ("Docker", 0.54), ("Kubernetes", 0.44), ("TypeScript", 0.38), ("React", 0.40),
              ("PostgreSQL", 0.42), ("Microservices", 0.46), ("System Design", 0.42), ("CI/CD", 0.44),
              ("Git", 0.48), ("Kafka", 0.22), ("Terraform", 0.26), ("Communication", 0.46)]


def _rich_description(rnd, title, location, skills, mode, level, domain):
    must = ", ".join(skills[:4])
    pref = ", ".join(skills[4:7]) if len(skills) > 4 else "related tooling"
    years = {"Junior": "1-3", "Mid-level": "3-5", "Senior": "5-8"}.get(level, "3-5")
    if domain == "software engineering":
        intro = f"You will design, build and run production services used by customers across the region, working closely with product managers, designers and other engineers."
        resp = ("Responsibilities: Design and build reliable APIs and services; write tested, well-reviewed code; own services in production "
                "including monitoring, incident response and performance; contribute to architecture decisions and mentor less experienced engineers where appropriate.")
    elif domain == "analytics":
        intro = f"You will work with product, engineering and business stakeholders to turn operational data and customer behaviour into decisions the team can act on."
        resp = ("Responsibilities: Own regular reporting and ad-hoc analysis; design and maintain dashboards used by senior stakeholders; "
                "partner with cross-functional teams to define metrics, investigate trends and present clear recommendations; improve data quality and document definitions so reporting is trusted.")
    else:
        intro = f"You will support day-to-day delivery for clients and internal teams, keeping work documented, measurable and on schedule."
        resp = ("Responsibilities: Coordinate deliverables across stakeholders; maintain accurate documentation and reporting; identify risks early "
                "and propose practical fixes; improve recurring processes so the team can scale without adding manual work.")
    return (
        f"About the role: We are hiring a {title} to join our {domain} team based in {location}. {intro}\n\n"
        f"{resp}\n\n"
        f"Requirements: {years} years of relevant experience. Strong {must}. You should be comfortable working with imperfect information, explaining your work to non-technical audiences and prioritising requests from several stakeholders.\n\n"
        f"Preferred: experience with {pref}. Exposure to automation, experimentation or mentoring is a plus.\n\n"
        f"Working pattern: {mode}. Location: {location}. We offer a collaborative team, learning budget and a clear progression path."
    )


def _mock_postings(query: str, location: str, count: int) -> list[dict]:
    """Deterministic sample dataset for offline demo/tests.

    Deliberately richer than a one-line stub: full JD-style descriptions,
    weighted skill frequencies, salary disclosure on ~65% of postings and
    spread posting dates, so the resulting brief looks like a real run.
    Companies are fictional sample employers, not real adverts.
    """
    rnd = random.Random(f"{query}|{location}")
    q = query.lower()
    loc_l = location.lower()
    if "data analyst" in q or "analyst" in q:
        titles = [("Data Analyst", "Mid-level"), ("Senior Data Analyst", "Senior"), ("Business Data Analyst", "Mid-level"),
                  ("Data Analyst", "Junior"), ("Analytics Associate", "Junior"), ("Senior Data Analyst", "Senior")]
        companies = ["FinEdge Payments", "MediKart Health", "ShopKart Retail", "LearnLoop Education",
                     "FleetIQ Logistics", "CloudNest Software", "AgriSense Technologies", "TravelNest India"]
        locs = ["Bangalore, Karnataka", "Bengaluru (Hybrid)", "Bangalore - Whitefield", "Bangalore - Koramangala"]
        skill_weights, base_pay, curr, domain = _DATA_SKILLS, 1050000, "INR", "analytics"
    elif "engineer" in q:
        titles = [("Software Engineer", "Mid-level"), ("Senior Software Engineer", "Senior"), ("Software Engineer II", "Mid-level"),
                  ("Backend Software Engineer", "Mid-level"), ("Full Stack Software Engineer", "Mid-level"), ("Software Engineer", "Junior")]
        companies = ["LoneStar Cloud", "Austin Health Systems", "TexGrid Energy", "FinCore Austin",
                     "LogiRoute Inc", "CyberShield TX", "HillCountry Robotics", "Alamo Data Systems"]
        locs = ["Austin, TX", "Austin, TX (Hybrid)", "Dallas, TX", "Houston, TX", "Texas (Remote)"]
        skill_weights, base_pay, curr, domain = _SW_SKILLS, 118000, "USD", "software engineering"
    else:
        titles = [(query.title(), "Mid-level"), (f"Senior {query.title()}", "Senior"), (f"{query.title()} Associate", "Junior")]
        companies = ["NorthPeak Consulting", "BrightWorks Group", "Summit Services", "ClearPath Solutions"]
        locs = [location]
        skill_weights = [("Communication", 0.7), ("SQL", 0.45), ("Python", 0.4), ("Excel", 0.5),
                         ("Documentation", 0.55), ("Stakeholder Management", 0.5)]
        base_pay, curr, domain = (95000, "USD", "operations") if any(x in loc_l for x in ("texas", "austin", "us")) else (900000, "INR", "operations")

    postings = []
    used = set()
    for i in range(count * 2):
        if len(postings) >= count:
            break
        title, level = titles[i % len(titles)]
        company = companies[(i * 3 + (i // len(titles))) % len(companies)]
        loc = locs[i % len(locs)]
        key = (title, company, loc)
        if key in used:
            loc = f"{loc} #{i}"
        used.add((title, company, loc))
        skills = [s for s, p in skill_weights if rnd.random() < p]
        if len(skills) < 3:
            skills = [s for s, _ in skill_weights[:4]]
        rnd.shuffle(skills)
        mult = {"Junior": 0.72, "Mid-level": 1.0, "Senior": 1.38}.get(level, 1.0)
        pay = int(base_pay * mult * rnd.uniform(0.88, 1.15))
        disclose = rnd.random() < 0.65
        mode = rnd.choice(["Hybrid (2-3 days in office)", "Hybrid (3 days in office)", "On-site", "Remote friendly"])
        postings.append({
            "title": title, "company": company, "location": loc,
            "salary_min": int(pay * 0.9) if disclose else None,
            "salary_max": int(pay * 1.12) if disclose else None,
            "salary_period": "annual",
            "currency": curr,
            "description": _rich_description(rnd, title, loc, skills, mode, level, domain),
            "url": f"https://example.com/jobs/{abs(hash((query, location, i, company))) % 100000}",
            "posted_at": (datetime.now(timezone.utc) - timedelta(days=int(rnd.triangular(0, 30, 5)))).date().isoformat(),
            "source": "sample_fixture",
        })
    return postings


_COUNTRY_HINTS = [
    (("bangalore", "bengaluru", "india", "mumbai", "delhi", "hyderabad", "pune", "chennai", "kolkata", "gurgaon", "noida"), "in"),
    (("texas", "austin", "dallas", "houston", "united states", "usa", "new york", "california", "seattle", "chicago", "denver", "boston", "atlanta", "phoenix"), "us"),
    (("london", "united kingdom", "england", "scotland", "wales", "manchester", "birmingham"), "gb"),
    (("berlin", "germany", "munich", "hamburg", "frankfurt"), "de"),
    (("amsterdam", "netherlands", "rotterdam"), "nl"),
    (("dubai", "abu dhabi", "uae", "united arab emirates"), "ae"),
    (("singapore",), "sg"), (("toronto", "vancouver", "canada"), "ca"), (("sydney", "melbourne", "australia"), "au"),
    (("dublin", "ireland"), "ie"), (("paris", "france"), "fr"), (("madrid", "spain"), "es"),
]


def infer_country(location: str, hint: str = "") -> str:
    """JSearch country code. A recognisable location wins over a stale plan hint."""
    loc = _norm(location or "")
    for keys, code in _COUNTRY_HINTS:
        if any(k in loc for k in keys):
            return code
    h = (hint or os.getenv("JSEARCH_COUNTRY", "") or "").strip().lower()
    return h[:2] if h else "us"


def _jsearch_key() -> str:
    return os.getenv("JSEARCH_API_KEY", "") or os.getenv("RAPIDAPI_KEY", "")


_LOCATION_SYNONYMS = {
    "bangalore": ["bangalore", "bengaluru", "karnataka", "india"],
    "bengaluru": ["bangalore", "bengaluru", "karnataka", "india"],
    "india": ["india", "in", "bangalore", "bengaluru", "mumbai", "delhi", "hyderabad", "pune", "chennai", "kolkata", "gurgaon", "gurugram", "noida", "kochi", "ahmedabad", "jaipur", "indore"],
    "texas": ["texas", "tx", "austin", "dallas", "houston", "san antonio", "fort worth", "plano", "arlington"],
    "austin": ["austin", "texas", "tx"],
    "dallas": ["dallas", "texas", "tx"],
    "houston": ["houston", "texas", "tx"],
    "london": ["london", "united kingdom", "uk", "england"],
    "berlin": ["berlin", "germany", "deutschland", "de"],
    "germany": ["germany", "deutschland", "de", "berlin", "munich", "hamburg", "frankfurt", "cologne", "stuttgart"],
    "amsterdam": ["amsterdam", "netherlands", "nl", "rotterdam", "utrecht"],
    "dublin": ["dublin", "ireland", "ie"],
    "singapore": ["singapore", "sg"],
    "dubai": ["dubai", "uae", "united arab emirates", "abu dhabi"],
    "toronto": ["toronto", "canada", "ca", "ontario"],
    "sydney": ["sydney", "australia", "au", "melbourne"],
    "new york": ["new york", "ny", "united states", "usa"],
    "california": ["california", "ca", "san francisco", "los angeles", "san jose", "san diego", "united states", "usa"],
    "united states": ["united states", "usa", "us"],
    "usa": ["united states", "usa", "us"],
    "remote": ["remote"],
}
_COUNTRY_NAMES = {"in": "india", "us": "united states", "gb": "united kingdom", "de": "germany",
                  "nl": "netherlands", "ie": "ireland", "sg": "singapore", "ae": "uae",
                  "ca": "canada", "au": "australia", "fr": "france", "es": "spain"}

# Diagnostics from the most recent search_jobs call (surfaced in the brief/UI).
last_search_info: dict = {"raw": 0, "kept": 0, "dropped_irrelevant": 0, "dropped_role": 0, "sources": [], "errors": []}


_ROLE_SPECIAL = [
    (("front-end", "frontend", "front end"), {"front end", "frontend", "ui", "web", "react", "angular", "vue", "full stack", "fullstack", "javascript", "typescript"}),
    (("data analyst",), {"data analyst", "business analyst", "analytics"}),
    (("data engineer",), {"data engineer", "data platform", "etl", "analytics engineer"}),
    (("data scientist",), {"data scientist", "machine learning", "ml", "scientist"}),
    (("software engineer", "software developer"), {"software", "engineer", "developer", "backend", "back end", "front end", "frontend", "full stack", "fullstack", "devops", "sde"}),
    (("developer",), {"developer", "engineer", "software", "front end", "frontend", "backend", "back end", "full stack", "fullstack", "web"}),
    (("engineer",), {"engineer", "developer", "software", "backend", "back end", "mechanical", "civil", "electrical"}),
    (("product manager",), {"product manager", "product", "programme manager", "program manager"}),
    (("designer",), {"designer", "design", "ui", "ux"}),
]
_ROLE_STOP = {"senior", "junior", "mid", "level", "lead", "staff", "principal", "the", "a", "an", "jobs", "job"}


def _role_anchors(query: str) -> set[str]:
    q = _norm(query).replace("-", " ")
    for keys, anchors in _ROLE_SPECIAL:
        if any(k.replace("-", " ") in q for k in keys):
            return set(anchors)
    tokens = {w for w in q.split() if len(w) > 2 and w not in _ROLE_STOP}
    return tokens


_SENIOR_MARKERS = ("senior", "sr.", "sr ", "staff", "principal", "lead", "manager", "architect", "head of")
_JUNIOR_MARKERS = ("junior", "jr.", "jr ", "entry level", "entry-level", "intern", "trainee", "graduate", "fresher", "associate")
_LEAD_MARKERS = ("lead", "principal", "staff", "manager", "architect", "head of")


def classify_seniority(title: str) -> str:
    t = f" {_norm(title)} "
    if any(m in t for m in _LEAD_MARKERS) and any(m in t for m in ("lead", "principal", "staff", "architect", "head of")):
        return "lead"
    if any(m in t for m in _SENIOR_MARKERS):
        return "senior"
    if any(m in t for m in _JUNIOR_MARKERS):
        return "junior"
    return "unspecified"


def filter_by_seniority(postings: list[dict], seniority: str) -> tuple[list[dict], int]:
    """Keep only postings compatible with the requested seniority.

    Unmarked titles ('Full Stack Software Engineer') count as unspecified:
    they pass a Junior or Mid request, but not a Senior/Lead one, where the
    level is the point of the request. Marked opposites are always dropped.
    """
    req = _norm(seniority or "")
    if not req or req == "any":
        return list(postings), 0
    kept, dropped = [], 0
    for p in postings:
        cls = classify_seniority(p.get("title", ""))
        if "junior" in req or "entry" in req:
            ok = cls in ("junior", "unspecified")
        elif "lead" in req or "principal" in req:
            ok = cls == "lead"
        elif "senior" in req:
            ok = cls in ("senior", "lead")
        else:  # mid-level and anything else
            ok = cls in ("unspecified", "junior")
        if ok:
            kept.append(p)
        else:
            dropped += 1
    return kept, dropped


def filter_by_work_mode(postings: list[dict], work_mode: str) -> tuple[list[dict], int]:
    req = _norm(work_mode or "").replace("-", " ")
    if not req or req == "any":
        return list(postings), 0
    kept, dropped = [], 0
    for p in postings:
        blob = _norm(f"{p.get('title','')} {p.get('location','')} {p.get('description','')}")
        is_remote = bool(p.get("is_remote")) or "remote" in blob or "work from home" in blob
        is_hybrid = "hybrid" in blob
        is_onsite = "on site" in blob or "onsite" in blob or "in office" in blob or "work from office" in blob
        if "remote" in req:
            ok = is_remote and not is_hybrid
        elif "hybrid" in req:
            ok = is_hybrid
        elif "site" in req or "office" in req:
            ok = is_onsite and not is_remote and not is_hybrid  # hybrid mentions office days too
        else:
            ok = True
        if ok:
            kept.append(p)
        else:
            dropped += 1
    return kept, dropped


def filter_by_role(postings: list[dict], query: str) -> tuple[list[dict], int]:
    """Drop postings whose title plainly is not the requested role.

    Keyword search (especially the fallback board) returns backend/data/ML
    jobs for a front-end query because the words appear in the description.
    The title has to carry a role anchor; description hits are not enough.
    """
    if not query:
        return list(postings), 0
    anchors = _role_anchors(query)
    if not anchors:
        return list(postings), 0
    kept, dropped = [], 0
    for p in postings:
        title = _norm(p.get("title", "")).replace("-", " ")
        if any(a.replace("-", " ") in title for a in anchors):
            kept.append(p)
        else:
            dropped += 1
    return kept, dropped


_CITY_KEYS = {"bangalore", "bengaluru", "austin", "dallas", "houston", "london", "berlin",
              "amsterdam", "dublin", "singapore", "dubai", "toronto", "sydney", "mumbai",
              "delhi", "hyderabad", "pune", "chennai", "kolkata"}


def _location_tokens(location: str) -> tuple[set[str], set[str]]:
    """Return (place tokens, country-context tokens).

    'Bangalore, India' is a city request: only Bangalore/Bengaluru matches
    count as local. India is context, used only to accept India-remote jobs —
    it must not make Gurgaon or Mumbai count as Bangalore.
    """
    parts = [p.strip() for p in re.split(r"[,/]", _norm(location or "")) if p.strip()]
    if not parts:
        return set(), set()
    primary = parts[0]
    place = {primary}
    if primary in _LOCATION_SYNONYMS:
        place.update(_LOCATION_SYNONYMS[primary])
    if primary in _CITY_KEYS:
        # strip country-level words that slipped in via synonyms
        place -= {"india", "united kingdom", "england", "uk", "germany", "deutschland",
                  "netherlands", "ireland", "uae", "canada", "australia", "united states", "usa"}
    country_ctx = set()
    for part in parts[1:]:
        country_ctx.add(part)
        if part in _LOCATION_SYNONYMS:
            country_ctx.update(_LOCATION_SYNONYMS[part])
    code = infer_country(location, "")
    if code and code in _COUNTRY_NAMES:
        country_ctx.add(_COUNTRY_NAMES[code])
        country_ctx.add(code)
    return place, country_ctx


def _contains_token(blob: str, token: str) -> bool:
    return re.search(r"\b" + re.escape(token) + r"\b", blob) is not None


def filter_by_location(postings: list[dict], location: str) -> tuple[list[dict], int]:
    """Drop postings that plainly are not in the requested location.

    JSearch (Google Jobs) often returns country-wide results for a city
    query. For a city request only that city matches; remote postings are
    kept only when they name the requested country.
    """
    if not location or _norm(location) == "remote":
        return list(postings), 0
    place_tokens, country_tokens = _location_tokens(location)
    kept, dropped = [], 0
    for p in postings:
        blob = _norm(f"{p.get('location','')} {p.get('country','')} {p.get('job_country','')}")
        if not blob.strip():  # source gave no location; the query already scoped it
            kept.append(p)
            continue
        is_remote = "remote" in blob or bool(p.get("is_remote"))
        if any(_contains_token(blob, t) for t in place_tokens if t):
            kept.append(p)
        elif is_remote and any(_contains_token(blob, t) for t in country_tokens if t):
            kept.append(p)
        else:
            dropped += 1
    return kept, dropped


_SALARY_RANGE_RE = re.compile(
    r"(?P<cur1>₹|\$|rs\.?|inr|usd|€|eur|£|gbp)?\s*"
    r"(?P<a>[\d,]+(?:\.\d+)?)\s*(?P<u1>lpa|lakhs?|k)?\s*"
    r"(?:-|–|—|to)\s*"
    r"(?P<cur2>₹|\$|rs\.?|inr|usd|€|eur|£|gbp)?\s*"
    r"(?P<b>[\d,]+(?:\.\d+)?)\s*(?P<u2>lpa|lakhs?)?\s*"
    r"(?P<per>per year|per annum|per month|per hour|/year|/month|/hour|monthly|annually)?", re.I)
_SALARY_SINGLE_RE = re.compile(
    r"(?P<cur>₹|\$|rs\.?|inr|usd|€|eur|£|gbp)\s*"
    r"(?P<a>[\d,]+(?:\.\d+)?)\s*(?P<u>lpa|lakhs?|k)?\s*"
    r"(?P<per>per year|per annum|per month|per hour|/year|/month|/hour|monthly|annually)?", re.I)
_SALARY_WORDS = ("salary", "compensation", "stipend", "pay", "ctc", "package")


def _amount(num: str, unit: str | None) -> float | None:
    try:
        cleaned = (num or "").replace(",", "").strip()
        if not cleaned:
            return None
        v = float(cleaned)
    except (TypeError, ValueError):
        return None
    u = (unit or "").lower()
    if u in ("lpa", "lakh", "lakhs"):
        return v * 100000
    if u == "k":
        return v * 1000
    return v


def _num_or_none(value) -> float | None:
    """JSearch sometimes returns '' instead of null for salary fields."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    try:
        v = float(str(value).replace(",", ""))
    except (TypeError, ValueError):
        return None
    return v if v > 0 else None


def _currency_from(cur: str | None, country_code: str) -> str:
    c = (cur or "").lower()
    if c in ("₹", "rs.", "rs", "inr"):
        return "INR"
    if c in ("$", "usd"):
        return "USD"
    if c in ("€", "eur"):
        return "EUR"
    if c in ("£", "gbp"):
        return "GBP"
    return {"in": "INR", "us": "USD", "gb": "GBP", "de": "EUR", "nl": "EUR",
            "ie": "EUR", "fr": "EUR", "es": "EUR", "sg": "SGD", "ae": "AED",
            "ca": "CAD", "au": "AUD"}.get(country_code, "")


def parse_salary_from_text(text: str, country_code: str = "") -> tuple[float | None, float | None, str, str]:
    """Extract (min, max, currency, period) from JD text.

    JSearch structured salary fields are usually null (see real payloads);
    the money is in the description: '₹10 LPA – ₹24 LPA',
    'Salary: 3,60,000 - 6,00,000 per year', 'stipend of ₹40,000 per month'.
    A match only counts with a currency/unit present, or a salary keyword
    just before it — otherwise '2-6 years of experience' would parse as pay.
    """
    if not text:
        return None, None, "", ""
    flat = html_unescape(text)
    for m in _SALARY_RANGE_RE.finditer(flat):
        has_signal = bool(m.group("cur1") or m.group("cur2") or m.group("u1") or m.group("u2") or m.group("per"))
        context = flat[max(0, m.start() - 45):m.start()].lower()
        if not has_signal and not any(w in context for w in _SALARY_WORDS):
            continue
        lo, hi = _amount(m.group("a"), m.group("u1") or m.group("u2")), _amount(m.group("b"), m.group("u2") or m.group("u1"))
        if lo is None or hi is None:
            continue
        if lo > hi:
            lo, hi = hi, lo
        # sanity: ignore tiny ranges that are clearly not pay (e.g. team size)
        if hi < 1000 and not ("lpa" in (m.group("u1") or m.group("u2") or "").lower()):
            continue
        per = (m.group("per") or "").lower()
        period = "monthly" if "month" in per else "hourly" if "hour" in per else "annual"
        if (m.group("u1") or m.group("u2") or "").lower().startswith(("lpa", "lakh")):
            period = "annual"
        return lo, hi, _currency_from(m.group("cur1") or m.group("cur2"), country_code), period
    m = _SALARY_SINGLE_RE.search(flat)
    if m:
        single = _amount(m.group("a"), m.group("u"))
        if single is None:
            return None, None, "", ""
        per = (m.group("per") or "").lower()
        period = "monthly" if "month" in per else "hourly" if "hour" in per else "annual"
        if (m.group("u") or "").lower().startswith(("lpa", "lakh")):
            period = "annual"
        return single, None, _currency_from(m.group("cur"), country_code), period
    return None, None, "", ""


def html_unescape(text: str) -> str:
    import html as _h
    return _h.unescape(text or "")


def canonical_location(location: str) -> str:
    """Expand a bare country code ('in') to its name ('india').

    The LLM tool-caller sometimes passes the JSearch country code as the
    location, which produced queries like 'Data Analyst in in' and made
    every posting fail the location filter.
    """
    loc = (location or "").strip()
    if loc.lower() in _COUNTRY_NAMES:
        return _COUNTRY_NAMES[loc.lower()]
    return loc


def _fetch_jsearch(query: str, location: str, count: int, country: str = "") -> list[dict]:
    """JSearch (RapidAPI) search with cursor pagination.

    Proper parameters (per JSearch docs): query must carry title + location,
    country is the 2-letter code, and pagination is cursor-based —
    each returned page (~10 results) consumes one request credit, so we
    fetch one page at a time and stop as soon as we have `count` postings.
    JSearch allows up to 20 pages, so target maps directly: 20 postings =
    2 pages, 200 postings = 20 pages (the app's maximum target).
    """
    api_key = _jsearch_key()
    if not api_key:
        raise RuntimeError("jsearch key missing (set JSEARCH_API_KEY or RAPIDAPI_KEY)")
    host = os.getenv("JSEARCH_HOST", "jsearch.p.rapidapi.com")
    country_code = infer_country(location, country)
    headers = {"X-RapidAPI-Key": api_key, "X-RapidAPI-Host": host}

    def _request(params):
        # Current JSearch is /search-v2 (data: {jobs, cursor}); the old
        # /search endpoint returns 404. Try configured endpoint first,
        # then search-v2, then search — a 404 costs no credit.
        endpoints = []
        for ep in (os.getenv("JSEARCH_ENDPOINT", "search-v2").strip("/"), "search-v2", "search"):
            if ep and ep not in endpoints:
                endpoints.append(ep)
        last_exc: Exception | None = None
        for ep in endpoints:
            for attempt in range(2):  # one retry on 429/5xx
                try:
                    r = httpx.get(f"https://{host}/{ep}", params=params, headers=headers, timeout=30.0)
                    if r.status_code == 404:
                        last_exc = RuntimeError(f"jsearch endpoint /{ep} returned 404")
                        break  # try next endpoint
                    if r.status_code in (429, 500, 502, 503) and attempt == 0:
                        time.sleep(2)
                        continue
                    r.raise_for_status()
                    return r
                except Exception as e:  # noqa: BLE001
                    last_exc = e
                    if attempt == 0:
                        time.sleep(2)
                        continue
                    break
        raise last_exc or RuntimeError("jsearch request failed")

    location = canonical_location(location)
    country_code = infer_country(location, country)
    out: list[dict] = []
    cursor = ""
    # Per JSearch docs: num_pages = maximum pages to return in this call
    # (1-20, ~10 jobs each, one credit per page). Target maps directly:
    # 20 postings -> num_pages=2, 200 -> num_pages=20. If a response still
    # returns a cursor and we are short of target, follow it for the rest.
    for _batch in range(20):
        remaining = count - len(out)
        if remaining <= 0:
            break
        pages_needed = min(20, max(1, (remaining + 9) // 10))
        q = (query or "").strip()
        search_query = q if " job" in f" {q.lower()} " else f"{q} jobs"
        params = {
            "query": f"{search_query} in {location}" if location else search_query,
            "num_pages": pages_needed,
            "country": country_code,
            "date_posted": os.getenv("JSEARCH_DATE_POSTED", "month"),
        }
        lang = os.getenv("JSEARCH_LANGUAGE", "").strip()
        if lang:  # docs: leave empty to use the country's primary language
            params["language"] = lang
        if location:
            params["location"] = location
        if cursor:
            params["cursor"] = cursor
        r = _request(params)
        payload = r.json() if r is not None else {}
        data = payload.get("data") or []
        next_cursor = ""
        if isinstance(data, dict):  # search-v2 shape: {"jobs": [...], "cursor": ...}
            next_cursor = str(data.get("cursor") or "")
            data = data.get("jobs") or data.get("data") or []
        jobs = list(data)
        for j in jobs:
            out.append(_map_jsearch_job(j, location, country_code))
            if len(out) >= count:
                break
        if len(out) >= count or not jobs or not next_cursor or next_cursor == cursor:
            break
        cursor = next_cursor
    return out


def _map_jsearch_job(j: dict, location: str, country_code: str) -> dict:
    highlights = j.get("job_highlights") or {}
    quals = highlights.get("Qualifications") or highlights.get("qualifications") or []
    desc_parts = [j.get("job_description", "")]
    if quals:
        desc_parts.append("Qualifications: " + "; ".join(str(x) for x in quals))
    city, state = j.get("job_city", ""), j.get("job_state", "")
    loc = j.get("job_location") or ", ".join(x for x in (city, state) if x) or location
    sal_min, sal_max = _num_or_none(j.get("job_min_salary")), _num_or_none(j.get("job_max_salary"))
    sal_period = (j.get("job_salary_period") or "").lower()
    sal_curr = (j.get("job_salary_currency") or "").upper()
    if sal_min is None and sal_max is None:
        p_min, p_max, p_curr, p_per = parse_salary_from_text(
            " ".join(str(x) for x in (j.get("job_salary_string"), j.get("job_salary"),
                                      j.get("job_description", "")) if x), country_code)
        sal_min, sal_max = p_min, p_max
        sal_period = sal_period or p_per
        sal_curr = sal_curr or p_curr
    return {
        "title": j.get("job_title", ""),
        "company": j.get("employer_name", "Unknown"),
        "location": loc,
        "country": j.get("job_country", ""),
        "salary_min": sal_min,
        "salary_max": sal_max,
        "salary_period": sal_period,
        "currency": sal_curr,
        "description": "\n".join(desc_parts)[:8000],
        "skills": j.get("job_required_skills") or [],
        "url": j.get("job_apply_link", "") or j.get("job_google_link", ""),
        "posted_at": j.get("job_posted_at_datetime_utc", "") or j.get("job_posted_at_timestamp", ""),
        "is_remote": bool(j.get("job_is_remote")),
        "source": "jsearch",
    }


def _fetch_arbeitnow(query: str, location: str, count: int) -> list[dict]:
    # no key needed. Single endpoint, we filter locally.
    r = httpx.get("https://www.arbeitnow.com/api/job-board-api", timeout=20.0)
    r.raise_for_status()
    jobs = r.json().get("data", [])
    q_words = [w for w in _norm(query).split() if len(w) > 2]
    scored = []
    for j in jobs:
        title_blob = _norm(j.get('title', ''))
        full_blob = _norm(f"{j.get('title','')} {j.get('description','')} {j.get('company_name','')}")
        # require every query word present, and at least one in the title (avoids JD boilerplate hits)
        if not all(w in full_blob for w in q_words):
            continue
        if not any(w in title_blob for w in q_words):
            continue
        score = sum(full_blob.count(w) for w in q_words)
        scored.append((score, j))
    # keep only real keyword matches — if too few, caller falls through to mock
    scored.sort(key=lambda x: -x[0])
    out = []
    for score, j in scored:
        if score == 0:
            continue
        out.append({
            "title": j.get("title", ""),
            "company": j.get("company_name", "Unknown"),
            # Never stamp the requested location onto a posting that did not
            # state it — that is how European remote jobs became "India".
            "location": j.get("location") or "Remote / location not specified",
            "is_remote": bool(j.get("remote")),
            "salary_min": None,
            "salary_max": None,
            "currency": "",
            "description": (j.get("description", "") or "")[:6000],
            "url": j.get("url", ""),
            "posted_at": j.get("created_at", ""),
            "source": "arbeitnow",
        })
        if len(out) >= count:
            break
    return out


@tool
def search_jobs(query: str, location: str, count: int = 40, country: str = "") -> list[dict]:
    """Search real job postings via JSearch. Args: query (job title), location, count,
    country (2-letter code; inferred from location when empty).
    Returns postings with title/company/location/salary/currency/description/skills/url.
    Postings whose location plainly does not match the requested location are dropped.
    """
    global last_search_info
    location = canonical_location(location)
    errors: list[str] = []
    raw = kept_total = dropped_total = dropped_role_total = 0
    sources: list[str] = []
    if os.getenv("SCOUT_FORCE_MOCK", "").lower() in ("1", "true", "yes"):
        res = dedupe_postings(_mock_postings(query, location, count))
        last_search_info = {"raw": len(res), "kept": len(res), "dropped_irrelevant": 0,
                            "sources": ["sample_fixture"], "errors": []}
        return res

    combined: list[dict] = []

    def _add(rows, source):
        nonlocal raw, kept_total, dropped_total, dropped_role_total
        raw += len(rows)
        kept, dropped = filter_by_location(rows, location)
        kept, dropped_role = filter_by_role(kept, query)
        kept_total += len(kept)
        dropped_total += dropped
        dropped_role_total += dropped_role
        if kept:
            sources.append(source)
        return kept

    if _jsearch_key():
        try:
            combined += _add(_fetch_jsearch(query, location, count, country), "jsearch")
            combined = dedupe_postings(combined)
            if len(combined) >= 5:
                last_search_info = {"raw": raw, "kept": kept_total, "dropped_irrelevant": dropped_total,
                                    "dropped_role": dropped_role_total, "sources": sources, "errors": errors}
                return combined[:count]
            errors.append(f"jsearch returned only {len(combined)} relevant postings for '{location}'")
        except Exception as e:
            errors.append(f"jsearch failed: {e}")
    try:
        combined += _add(_fetch_arbeitnow(query, location, count), "arbeitnow")
        combined = dedupe_postings(combined)
    except Exception as e:
        errors.append(f"arbeitnow failed: {e}")
    last_search_info = {"raw": raw, "kept": kept_total, "dropped_irrelevant": dropped_total,
                        "dropped_role": dropped_role_total, "sources": sources, "errors": errors}
    if combined:
        # Even 1-4 relevant postings beat irrelevant ones. The graph will
        # broaden and retry, and the brief will flag the small sample.
        return combined[:count]
    # Nothing relevant from live sources. Do NOT dress up fictional sample
    # postings as live evidence — return empty and let the graph retry and
    # the brief say plainly that no postings were found. The sample fixture
    # is only used when explicitly allowed (samples/tests/offline demo).
    if os.getenv("SCOUT_ALLOW_SAMPLE_FALLBACK", "").lower() in ("1", "true", "yes"):
        last_search_info = {**last_search_info, "sources": ["sample_fixture"]}
        return dedupe_postings(_mock_postings(query, location, count))
    return []


TOOLS = [search_jobs]
