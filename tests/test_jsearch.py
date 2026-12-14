import os, sys
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
import src.scout.tools as T


class _Resp:
    def __init__(self, payload, status=200):
        self._payload, self.status_code = payload, status
    def json(self):
        return self._payload
    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"http {self.status_code}")


_PAYLOAD = {"status": "OK", "data": [
    {"job_id": "1", "job_title": "Data Analyst", "employer_name": "Acme Analytics",
     "job_city": "Bengaluru", "job_state": "Karnataka", "job_country": "IN",
     "job_description": "Build dashboards. Strong SQL, Python and Power BI.",
     "job_required_skills": ["SQL", "Python"], "job_apply_link": "https://jobs.example/1",
     "job_min_salary": 900000, "job_max_salary": 1200000, "job_salary_currency": "INR",
     "job_salary_period": "YEAR", "job_posted_at_datetime_utc": "2026-12-10T10:00:00.000Z"},
    {"job_id": "2", "job_title": "Software Engineer", "employer_name": "LoneStar",
     "job_location": "Austin, TX", "job_description": "Python AWS Docker Kubernetes",
     "job_apply_link": "https://jobs.example/2", "job_min_salary": 45, "job_max_salary": 55,
     "job_salary_currency": "USD", "job_salary_period": "HOUR", "job_posted_at_datetime_utc": "2026-12-11T10:00:00.000Z"},
]}


def test_jsearch_request_shape_and_field_mapping(monkeypatch):
    seen = {}
    def fake_get(url, params=None, headers=None, timeout=None):
        seen.update(url=url, params=params, headers=headers)
        return _Resp(_PAYLOAD)
    monkeypatch.setattr(T.httpx, "get", fake_get)
    monkeypatch.setenv("JSEARCH_API_KEY", "test-key")
    out = T._fetch_jsearch("Data Analyst", "Bangalore", 20, "")
    assert seen["url"] == "https://jsearch.p.rapidapi.com/search-v2"
    assert seen["headers"]["X-RapidAPI-Key"] == "test-key"
    assert seen["params"]["country"] == "in" and "Bangalore" in seen["params"]["query"]
    assert "jobs in Bangalore" in seen["params"]["query"]  # docs wording: title + 'jobs in' + location
    assert seen["params"]["num_pages"] == 2  # target 20 -> 2 pages in one call
    assert "cursor" not in seen["params"]  # first call has no cursor
    first = out[0]
    assert first["source"] == "jsearch" and first["company"] == "Acme Analytics"
    assert first["salary_min"] == 900000 and first["currency"] == "INR"
    assert first["skills"] == ["SQL", "Python"] and first["posted_at"].startswith("2026-12-10")


def test_jsearch_v2_jobs_shape_and_hourly_pay_preserved(monkeypatch):
    monkeypatch.setattr(T.httpx, "get", lambda *a, **k: _Resp({"data": {"jobs": _PAYLOAD["data"]}}))
    monkeypatch.setenv("RAPIDAPI_KEY", "rk")
    monkeypatch.delenv("JSEARCH_API_KEY", raising=False)
    out = T._fetch_jsearch("Software Engineer", "Austin, Texas", 10, "")
    assert len(out) == 2 and out[1]["salary_period"] == "hour"
    from src.scout.analyze import analyze_batch
    assert analyze_batch([out[1]])["comp_pays"] == [(45 * 2080 + 55 * 2080) / 2]


def test_jsearch_salary_recovered_from_description_text(monkeypatch):
    # Mirrors the real payload the user received: structured salary null,
    # money only in the description, data as {"jobs": [...], "cursor": ...}.
    payload = {"status": "OK", "data": {"jobs": [
        {"job_title": "Full Stack Developer", "employer_name": "Intelacia",
         "job_location": "Gurugram, Haryana", "job_country": "IN",
         "job_description": "Salary: ₹10 LPA – ₹24 LPA\n\nLocation: Gurgaon\nExperience: 2–6 Years. Skills: React, Python, PostgreSQL.",
         "job_min_salary": None, "job_max_salary": None, "job_salary_period": None,
         "job_salary_string": None, "job_apply_link": "https://in.linkedin.com/jobs/1",
         "job_posted_at_datetime_utc": "2026-12-11T00:00:00.000Z"},
        {"job_title": "Backend Developer", "employer_name": "Cuatro",
         "job_location": "India", "job_country": "IN",
         "job_description": "Salary: 3,60,000 - 6,00,000 per year. Compensation: 30,000 - 50,000 per month is wrong trail. Experience 0 - 5 Years.",
         "job_min_salary": None, "job_max_salary": None,
         "job_apply_link": "https://shine.com/2", "job_posted_at_datetime_utc": None},
    ], "cursor": "abc"}}
    monkeypatch.setattr(T.httpx, "get", lambda *a, **k: _Resp(payload))
    monkeypatch.setenv("JSEARCH_API_KEY", "k")
    out = T._fetch_jsearch("Developer", "India", 10, "")
    assert out[0]["salary_min"] == 1000000 and out[0]["salary_max"] == 2400000
    assert out[0]["currency"] == "INR" and out[0]["salary_period"] == "annual"
    assert out[1]["salary_min"] == 360000 and out[1]["salary_max"] == 600000


def test_salary_parser_variants_and_no_experience_false_positive():
    from src.scout.tools import parse_salary_from_text
    assert parse_salary_from_text("Stipend of ₹40,000 per month", "in")[:2] == (40000.0, None)
    assert parse_salary_from_text("Pay $120k - $150k per year", "us")[:2] == (120000.0, 150000.0)
    assert parse_salary_from_text("Experience: 2-6 Years. Team of 5-10 people.", "in")[:2] == (None, None)
    lo, hi, cur, per = parse_salary_from_text("Salary: ₹10 LPA – ₹24 LPA", "in")
    assert (lo, hi, cur, per) == (1000000.0, 2400000.0, "INR", "annual")


def test_jsearch_cursor_pagination_follows_cursor(monkeypatch):
    calls = []
    page1 = {"data": {"jobs": _PAYLOAD["data"], "cursor": "CURSOR123"}}
    page2 = {"data": {"jobs": _PAYLOAD["data"], "cursor": ""}}
    def fake_get(url, params=None, headers=None, timeout=None):
        calls.append(dict(params or {}))
        return _Resp(page1 if len(calls) == 1 else page2)
    monkeypatch.setattr(T.httpx, "get", fake_get)
    monkeypatch.setenv("JSEARCH_API_KEY", "k")
    out = T._fetch_jsearch("Data Analyst", "Bangalore", 20, "")
    assert len(out) == 4 and len(calls) == 2
    assert calls[1].get("cursor") == "CURSOR123"


def test_jsearch_404_on_v2_falls_back_to_legacy_search(monkeypatch):
    urls = []
    def fake_get(url, params=None, headers=None, timeout=None):
        urls.append(url)
        if url.endswith("/search-v2"):
            return _Resp({}, status=404)
        return _Resp(_PAYLOAD)
    monkeypatch.setattr(T.httpx, "get", fake_get)
    monkeypatch.setattr(T.time, "sleep", lambda s: None)
    monkeypatch.setenv("JSEARCH_API_KEY", "k")
    out = T._fetch_jsearch("Data Analyst", "Bangalore", 10, "")
    assert len(out) == 2 and urls[0].endswith("/search-v2") and urls[-1].endswith("/search")


def test_empty_string_salary_fields_do_not_crash(monkeypatch):
    # Real-world edge: JSearch returns '' instead of null for salary fields.
    payload = {"data": [{"job_title": "Data Analyst", "employer_name": "Acme",
                         "job_location": "Bengaluru, Karnataka", "job_country": "IN",
                         "job_description": "SQL Python. Salary: ₹8 LPA - ₹12 LPA",
                         "job_min_salary": "", "job_max_salary": "", "job_salary": "",
                         "job_salary_string": "", "job_apply_link": "https://x/1"}]}
    monkeypatch.setattr(T.httpx, "get", lambda *a, **k: _Resp(payload))
    monkeypatch.setenv("JSEARCH_API_KEY", "k")
    out = T._fetch_jsearch("Data Analyst", "Bangalore, India", 10, "")
    assert out[0]["salary_min"] == 800000 and out[0]["salary_max"] == 1200000
    assert T.parse_salary_from_text("Salary: , - , per year", "in")[:2] == (None, None)


def test_country_code_location_is_expanded(monkeypatch):
    seen = {}
    def fake_get(url, params=None, headers=None, timeout=None):
        seen.update(params or {})
        return _Resp(_PAYLOAD)
    monkeypatch.setattr(T.httpx, "get", fake_get)
    monkeypatch.setenv("JSEARCH_API_KEY", "k")
    T._fetch_jsearch("Data Analyst", "in", 10, "")
    assert seen["query"].endswith("in india") and seen["country"] == "in"
    assert T.canonical_location("in") == "india" and T.canonical_location("Bangalore") == "Bangalore"


def test_api_timeout_and_error_never_crash_search(monkeypatch):
    import httpx as _httpx
    monkeypatch.delenv("SCOUT_FORCE_MOCK", raising=False)
    monkeypatch.delenv("SCOUT_ALLOW_SAMPLE_FALLBACK", raising=False)
    monkeypatch.setenv("JSEARCH_API_KEY", "k")
    def boom(*a, **k):
        raise _httpx.ConnectTimeout("timed out")
    monkeypatch.setattr(T, "_fetch_jsearch", boom)
    monkeypatch.setattr(T, "_fetch_arbeitnow", boom)
    assert T.search_jobs.invoke({"query": "Data Analyst", "location": "Bangalore, India", "count": 10}) == []
    assert any("failed" in e for e in T.last_search_info["errors"])


def test_target_maps_to_pages_at_10_jobs_per_page(monkeypatch):
    calls = {"n": 0}
    def fake_get(url, params=None, headers=None, timeout=None):
        calls["n"] += 1
        jobs = [{"job_title": "Data Analyst", "employer_name": f"C{calls['n']}-{i}",
                 "job_location": "Bengaluru, Karnataka", "job_country": "IN",
                 "job_description": "SQL Python", "job_apply_link": f"https://x/{calls['n']}-{i}"} for i in range(10)]
        return _Resp({"data": {"jobs": jobs, "cursor": f"NEXT{calls['n']}"}})
    monkeypatch.setattr(T.httpx, "get", fake_get)
    monkeypatch.setattr(T.time, "sleep", lambda s: None)
    monkeypatch.setenv("JSEARCH_API_KEY", "k")
    assert len(T._fetch_jsearch("Data Analyst", "Bangalore", 20, "")) == 20 and calls["n"] == 2
    calls["n"] = 0
    assert len(T._fetch_jsearch("Data Analyst", "Bangalore", 200, "")) == 200 and calls["n"] == 20


def test_frontend_role_filter_drops_backend_and_data_titles():
    from src.scout.tools import filter_by_role
    rows = [{"title": t} for t in ("Full Stack Developer", "React Developer", "Senior Data Engineer",
                                   "Senior Software Developer: Inference Infrastructure",
                                   "Backend Engineer (Managed Kubernetes)", "Front-End Developer")]
    kept, dropped = filter_by_role(rows, "Front-end developer fullstack")
    assert {p["title"] for p in kept} == {"Full Stack Developer", "React Developer", "Front-End Developer"}
    assert dropped == 3


def test_infer_country_location_wins_over_stale_hint():
    assert T.infer_country("Austin, Texas", "in") == "us"
    assert T.infer_country("Bangalore", "us") == "in"
    assert T.infer_country("London", "") == "gb"
    assert T.infer_country("Somewhere", "de") == "de"


def test_jsearch_missing_key_and_429_retry(monkeypatch):
    monkeypatch.delenv("JSEARCH_API_KEY", raising=False)
    monkeypatch.delenv("RAPIDAPI_KEY", raising=False)
    try:
        T._fetch_jsearch("Data Analyst", "Bangalore", 10, "")
        assert False, "expected missing-key error"
    except RuntimeError as e:
        assert "JSEARCH_API_KEY" in str(e)
    calls = {"n": 0}
    def flaky(*a, **k):
        calls["n"] += 1
        return _Resp({}, status=429) if calls["n"] == 1 else _Resp(_PAYLOAD)
    monkeypatch.setattr(T.httpx, "get", flaky)
    monkeypatch.setattr(T.time, "sleep", lambda s: None)
    monkeypatch.setenv("JSEARCH_API_KEY", "k")
    assert len(T._fetch_jsearch("Data Analyst", "Bangalore", 10, "")) == 2 and calls["n"] == 2


def test_search_jobs_prefers_jsearch_when_key_set(monkeypatch):
    monkeypatch.delenv("SCOUT_FORCE_MOCK", raising=False)
    monkeypatch.setenv("JSEARCH_API_KEY", "k")
    monkeypatch.setattr(T, "_fetch_jsearch", lambda q, l, c, co="": _PAYLOAD["data"] and [
        {"title": "Data Analyst", "company": f"C{i}", "location": "Bangalore", "description": "SQL",
         "salary_min": 1, "salary_max": 2, "currency": "INR", "url": f"https://x/{i}",
         "posted_at": "", "source": "jsearch"} for i in range(6)])
    res = T.search_jobs.invoke({"query": "Data Analyst", "location": "Bangalore", "count": 6})
    assert len(res) == 6 and all(p["source"] == "jsearch" for p in res)
