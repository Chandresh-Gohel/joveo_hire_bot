import os, sys
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from src.scout.tools import filter_by_seniority, filter_by_work_mode, classify_seniority
from src.scout.graph import make_plan, broaden

_USER_LIST = ["Senior Software Engineer (FullStack)", "Full-Stack Developer (.NET / UI)",
              "Principal Software Engineer - Fullstack", "Senior Full-Stack UI/UX Engineer (Next.js)",
              "Lead Full Stack Software Engineer", "Lead Software Engineer - Full Stack & AI Solutions",
              "Senior Software Engineer-Full stack Developer (Java React)", "Full Stack Software Engineer",
              "Full Stack Developer-.NET, React & Azure", "NodeJs Backend Developer (Typescript, AWS)"]


def _rows(titles):
    return [{"title": t, "company": "X", "location": "Bengaluru, Karnataka",
             "description": "", "salary_min": None, "salary_max": None} for t in titles]


def test_junior_request_drops_senior_principal_lead_from_user_list():
    kept, dropped = filter_by_seniority(_rows(_USER_LIST), "Junior")
    kept_titles = {p["title"] for p in kept}
    assert dropped == 6  # 3x Senior, Principal, 2x Lead
    assert kept_titles == {"Full-Stack Developer (.NET / UI)", "Full Stack Software Engineer",
                           "Full Stack Developer-.NET, React & Azure", "NodeJs Backend Developer (Typescript, AWS)"}


def test_senior_and_lead_requests_are_strict():
    kept, _ = filter_by_seniority(_rows(_USER_LIST), "Senior")
    assert len(kept) == 6 and all(classify_seniority(p["title"]) in ("senior", "lead") for p in kept)
    kept_lead, _ = filter_by_seniority(_rows(_USER_LIST), "Lead")
    assert {p["title"] for p in kept_lead} == {"Principal Software Engineer - Fullstack",
                                               "Lead Full Stack Software Engineer",
                                               "Lead Software Engineer - Full Stack & AI Solutions"}
    kept_any, dropped_any = filter_by_seniority(_rows(_USER_LIST), "Any")
    assert len(kept_any) == 10 and dropped_any == 0


def test_work_mode_filters():
    rows = [{"title": "A", "location": "Bangalore", "description": "Hybrid role, 3 days in office"},
            {"title": "B", "location": "Remote, India", "description": "Fully remote", "is_remote": True},
            {"title": "C", "location": "Bangalore", "description": "Work from office, on-site"}]
    assert [p["title"] for p in filter_by_work_mode(rows, "Remote")[0]] == ["B"]
    assert [p["title"] for p in filter_by_work_mode(rows, "Hybrid")[0]] == ["A"]
    assert [p["title"] for p in filter_by_work_mode(rows, "On-site")[0]] == ["C"]
    assert len(filter_by_work_mode(rows, "Any")[0]) == 3


def test_seniority_reaches_the_search_plan_and_survives_broadening():
    out = make_plan({"role": "Software Engineer", "location": "Bangalore, India",
                     "clarification_answers": {}, "fetch_attempt": 0,
                     "details": {"seniority": "Junior", "target_postings": 20}})
    plan = out["search_plan"]
    assert plan["seniority"] == "Junior"
    assert plan["title_variants"][0].startswith("Junior")
    assert not any("Senior" in v for v in plan["title_variants"])
    widened = broaden({"role": "Software Engineer", "location": "Bangalore, India",
                       "clarification_answers": {}, "fetch_attempt": 0,
                       "search_plan": plan, "details": {"seniority": "Junior"}})
    assert widened["search_plan"]["target_count"] == 20
    assert widened["search_plan"]["seniority"] == "Junior"
