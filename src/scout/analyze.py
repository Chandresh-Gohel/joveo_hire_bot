"""Batch analysis helpers. Counts skills once per posting, merges pay stats."""
from __future__ import annotations
import html
import re
from collections import Counter
from datetime import date, datetime
from statistics import median

SKILL_ALIASES = {
    "postgresql": "PostgreSQL", "postgres": "PostgreSQL",
    "powerbi": "Power BI", "power bi": "Power BI", "ms power bi": "Power BI",
    "ml": "Machine Learning", "machine learning": "Machine Learning",
    "k8s": "Kubernetes", "kubernetes": "Kubernetes",
    "js": "JavaScript", "javascript": "JavaScript",
    "react.js": "React", "reactjs": "React",
    "node.js": "Node.js", "nodejs": "Node.js",
    "ms excel": "Excel", "microsoft excel": "Excel",
    "google sheets": "Excel",
    "large language models": "LLMs", "llm": "LLMs", "llms": "LLMs",
    "ci/cd": "CI/CD", "cicd": "CI/CD",
    "rest apis": "REST APIs", "rest api": "REST APIs", "rest": "REST APIs",
}
SKILL_VOCAB = [
    "SQL", "Python", "Excel", "Power BI", "Tableau", "PostgreSQL", "MySQL", "Snowflake", "BigQuery",
    "dbt", "Statistics", "A/B Testing", "Machine Learning", "LLMs", "R", "SAS", "ETL", "Airflow", "Spark",
    "Data Visualisation", "Dashboarding", "Stakeholder Management",
    "AutoCAD", "MATLAB", "Project Management", "Safety Compliance", "SolidWorks",
    "Java", "JavaScript", "TypeScript", "React", "Node.js", "Go", "C++", "Spring Boot",
    "AWS", "Azure", "GCP", "Docker", "Kubernetes", "Terraform", "CI/CD", "Git", "REST APIs",
    "System Design", "Microservices", "Kafka",
    "Communication", "Documentation",
]

# Precompile once. Word boundaries stop "R" matching every word containing r.
_SKILL_PATTERNS = {}
for _s in SKILL_VOCAB:
    pats = [r"\b" + re.escape(_s.lower()) + r"\b"]
    for alias, canon in SKILL_ALIASES.items():
        if canon == _s:
            pats.append(r"\b" + re.escape(alias) + r"\b")
    _SKILL_PATTERNS[_s] = re.compile("|".join(pats))


def clean_text(text: str) -> str:
    """Strip HTML/entities from job-board descriptions before matching."""
    text = html.unescape(text or "")
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", text).strip().lower()


def _posting_text(p: dict) -> str:
    parts = [p.get("title", ""), p.get("description", "")]
    if isinstance(p.get("skills"), (list, tuple)):
        parts.append(" ".join(str(s) for s in p["skills"]))
    elif p.get("skills"):
        parts.append(str(p["skills"]))
    return clean_text(" ".join(str(x) for x in parts))


def extract_skills(p: dict) -> set[str]:
    txt = _posting_text(p)
    return {s for s, pat in _SKILL_PATTERNS.items() if pat.search(txt)}


def normalize_salary(value, period: str = "", salary_max=None) -> float | None:
    """Return an annualised salary, or None for missing/non-positive values."""
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    if v <= 0:
        return None
    p = (period or "").lower()
    if "hour" in p or v < 500:  # hourly rate, e.g. 45/hr -> annual full-time equivalent
        return v * 2080
    if "month" in p:
        return v * 12
    if "week" in p:
        return v * 52
    if "day" in p:
        return v * 260
    return v


def _parse_date(value) -> date | None:
    if not value:
        return None
    if isinstance(value, (int, float)) and value > 1_000_000_000:  # epoch seconds/ms
        try:
            ts = value / 1000 if value > 1_000_000_000_000 else value
            return datetime.utcfromtimestamp(ts).date()
        except Exception:
            return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).date()
    except Exception:
        try:
            return datetime.strptime(str(value)[:10], "%Y-%m-%d").date()
        except Exception:
            return None


def analyze_batch(postings: list[dict]) -> dict:
    skills = Counter()
    pays = []
    disclosed = 0
    employers = Counter()
    titles = Counter()
    work_modes = Counter()
    seniority = Counter()
    recent = Counter()
    today = date.today()
    for p in postings:
        for s in extract_skills(p):
            skills[s] += 1  # once per posting, aliases already merged
        lo, hi = p.get("salary_min"), p.get("salary_max")
        if lo is not None and hi is not None:
            try:
                if float(lo) > float(hi):
                    lo, hi = hi, lo
            except (TypeError, ValueError):
                pass
        period = str(p.get("salary_period") or p.get("period") or "")
        lo_n = normalize_salary(lo, period)
        hi_n = normalize_salary(hi, period)
        mid = None
        if lo_n and hi_n:
            mid = (lo_n + hi_n) / 2
        elif lo_n:
            mid = lo_n
        elif hi_n:
            mid = hi_n
        if mid:
            pays.append(mid)
            disclosed += 1
        if p.get("company"):
            employers[str(p["company"]).strip()] += 1
        if p.get("title"):
            titles[re.sub(r"\s+", " ", str(p["title"])).strip()] += 1
        blob = _posting_text(p) + " " + clean_text(str(p.get("work_mode", "")))
        for mode in ("remote", "hybrid", "on-site", "onsite"):
            if mode in blob:
                work_modes["On-site" if mode == "onsite" else mode.title()] += 1
                break
        title_l = clean_text(str(p.get("title", "")))
        for level in ("intern", "junior", "senior", "lead", "staff", "principal", "manager"):
            if re.search(r"\b" + level + r"\b", title_l):
                seniority[level.title()] += 1
                break
        d = _parse_date(p.get("posted_at") or p.get("created_at"))
        if d:
            age = (today - d).days
            if age <= 7:
                recent["last_7d"] += 1
            if age <= 14:
                recent["last_14d"] += 1
            if age <= 30:
                recent["last_30d"] += 1
            recent["dated"] += 1
    pays_sorted = sorted(pays)
    if pays_sorted:
        n = len(pays_sorted)
        comp = {"median": median(pays_sorted), "p25": pays_sorted[n // 4], "p75": pays_sorted[(3 * n) // 4],
                "disclosure_rate": disclosed / max(1, len(postings)), "posting_count": disclosed}
    else:
        comp = {"median": None, "p25": None, "p75": None, "disclosure_rate": 0.0, "posting_count": 0}
    return {"skills": dict(skills), "comp_pays": pays_sorted, "employers": dict(employers),
            "titles": dict(titles), "work_modes": dict(work_modes), "seniority": dict(seniority),
            "recent": dict(recent), "n": len(postings)}


def merge_batches(summaries: list[dict], total_postings: int) -> dict:
    skills, employers, titles, work_modes, seniority, recent = Counter(), Counter(), Counter(), Counter(), Counter(), Counter()
    all_pays: list[float] = []
    for s in summaries:
        for counter, key in ((skills, "skills"), (employers, "employers"), (titles, "titles"),
                             (work_modes, "work_modes"), (seniority, "seniority"), (recent, "recent")):
            for k, v in (s.get(key) or {}).items():
                counter[k] += v
        all_pays.extend(s.get("comp_pays") or [])
    all_pays.sort()
    if all_pays:
        n = len(all_pays)
        comp = {"median": median(all_pays), "p25": all_pays[n // 4], "p75": all_pays[(3 * n) // 4],
                "disclosure_rate": len(all_pays) / max(1, total_postings), "posting_count": len(all_pays)}
    else:
        comp = {"median": None, "p25": None, "p75": None, "disclosure_rate": 0.0, "posting_count": 0}
    return {"skills": dict(skills), "comp": comp,
            "top_skills": [k for k, _ in skills.most_common(8)],
            "top_employers": [k for k, _ in employers.most_common(5)],
            "top_titles": [k for k, _ in titles.most_common(5)],
            "titles": dict(titles), "employers": dict(employers),
            "work_modes": dict(work_modes), "seniority": dict(seniority), "recent": dict(recent)}
