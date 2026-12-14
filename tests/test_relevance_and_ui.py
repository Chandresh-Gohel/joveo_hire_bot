import os, sys
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
import src.scout.tools as T
from src.scout.graph import make_plan


def _p(loc, title="Data Analyst", company="Acme"):
    return {"title": title, "company": company, "location": loc, "description": "SQL Python",
            "salary_min": None, "salary_max": None, "currency": "", "posted_at": "", "url": "https://x/1"}


def test_bangalore_filter_drops_europe_and_other_indian_cities():
    rows = [_p("London"), _p("Berlin"), _p("Amsterdam"), _p("Bengaluru, Karnataka"),
            _p("Bangalore, India"), _p("Mumbai, India"), _p("Gurugram, Haryana"),
            _p("Remote, India"), _p("India")]
    kept, dropped = T.filter_by_location(rows, "Bangalore, India")
    # City request: only Bangalore/Bengaluru local, plus India-remote.
    # Other Indian cities and country-only "India" postings are not Bangalore.
    assert {p["location"] for p in kept} == {"Bengaluru, Karnataka", "Bangalore, India", "Remote, India"}
    assert dropped == 6


def test_india_wide_request_keeps_indian_cities():
    rows = [_p("Mumbai, India"), _p("Bengaluru, Karnataka"), _p("London")]
    kept, dropped = T.filter_by_location(rows, "India")
    assert len(kept) == 2 and dropped == 1


def test_texas_filter_keeps_tx_drops_india_and_europe():
    rows = [_p("Austin, TX"), _p("Dallas, Texas"), _p("Bangalore, India"), _p("Berlin"), _p("Remote")]
    kept, dropped = T.filter_by_location(rows, "Texas")
    assert dropped == 3  # India, Berlin, and bare "Remote" with no US signal
    assert len(kept) == 2


def test_search_jobs_never_tops_up_with_irrelevant_postings(monkeypatch):
    monkeypatch.delenv("SCOUT_FORCE_MOCK", raising=False)
    monkeypatch.setenv("JSEARCH_API_KEY", "k")
    monkeypatch.setattr(T, "_fetch_jsearch", lambda q, l, c, co="": [_p("Bengaluru, Karnataka", company=f"C{i}") for i in range(3)])
    monkeypatch.setattr(T, "_fetch_arbeitnow", lambda q, l, c: [_p("Berlin", company=f"E{i}") for i in range(10)])
    res = T.search_jobs.invoke({"query": "Data Analyst", "location": "Bangalore, India", "count": 40})
    assert len(res) == 3 and all("Berlin" not in p["location"] for p in res)
    assert T.last_search_info["dropped_irrelevant"] == 10


def test_search_jobs_returns_empty_not_fiction_when_nothing_relevant(monkeypatch):
    monkeypatch.delenv("SCOUT_FORCE_MOCK", raising=False)
    monkeypatch.delenv("SCOUT_ALLOW_SAMPLE_FALLBACK", raising=False)
    monkeypatch.setenv("JSEARCH_API_KEY", "k")
    monkeypatch.setattr(T, "_fetch_jsearch", lambda q, l, c, co="": [_p("London", company="E1")])
    monkeypatch.setattr(T, "_fetch_arbeitnow", lambda q, l, c: [_p("Berlin", company="E2")])
    # Live mode: no relevant postings -> empty, never fictional example.com data
    res = T.search_jobs.invoke({"query": "Data Analyst", "location": "Bangalore, India", "count": 12})
    assert res == []
    # Explicitly allowed (samples/tests/offline demo): sample fixture is used
    monkeypatch.setenv("SCOUT_ALLOW_SAMPLE_FALLBACK", "1")
    res2 = T.search_jobs.invoke({"query": "Data Analyst", "location": "Bangalore, India", "count": 12})
    assert res2 and all(p["source"] == "sample_fixture" for p in res2)


def test_target_postings_from_details_reaches_plan():
    out = make_plan({"role": "Data Analyst", "location": "Bangalore", "clarification_answers": {},
                     "fetch_attempt": 0, "details": {"target_postings": 120}})
    assert out["search_plan"]["target_count"] == 120
    out2 = make_plan({"role": "Data Analyst", "location": "Bangalore", "clarification_answers": {},
                      "fetch_attempt": 0, "details": {"target_postings": 9999}})
    assert out2["search_plan"]["target_count"] == 200  # clamped


def test_target_is_a_cap_not_a_minimum():
    from src.scout.graph import check_volume
    ten = [{"title": "Data Analyst"}] * 10
    # Asked for 10, got 10 -> complete run, no broadening retry.
    assert check_volume({"postings": ten, "search_plan": {"target_count": 10}})["enough_postings"] is True
    # Asked for 40, got 10 -> not enough, broadening is justified.
    assert check_volume({"postings": ten, "search_plan": {"target_count": 40}})["enough_postings"] is False
    # Asked for 200, got 170 (85%) -> enough, do not burn more credits.
    many = [{"title": "Data Analyst"}] * 170
    assert check_volume({"postings": many, "search_plan": {"target_count": 200}})["enough_postings"] is True


def test_webapp_has_no_api_key_inputs_and_shows_all_postings():
    src = open(os.path.join(os.path.dirname(__file__), "..", "app", "streamlit_app.py"), encoding="utf-8").read()
    assert 'type="password"' not in src, "API keys must not be typed into the web page"
    assert "st.secrets" in src and "configured" in src
    assert "All postings analysed" in src and "Download all postings CSV" in src
    assert "How many postings to analyse" in src
    assert "Save edits + fetch" not in src and src.count("Approve + fetch") == 1
    assert "Keys are intentionally not entered on this page" not in src
