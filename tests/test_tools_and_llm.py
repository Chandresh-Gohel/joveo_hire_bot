import os, sys
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from src.scout.tools import dedupe_postings, _mock_postings, search_jobs
from src.scout import llm as L


def test_dedupe_is_case_and_whitespace_insensitive():
    rows = [{"title": "Data Analyst", "company": "Acme", "location": "Bangalore"},
            {"title": " data  analyst ", "company": "ACME", "location": "bangalore"},
            {"title": "Data Analyst", "company": "Other", "location": "Bangalore"}]
    assert len(dedupe_postings(rows)) == 2


def test_mock_dataset_is_deterministic_rich_and_labelled():
    a = _mock_postings("Data Analyst", "Bangalore", 40)
    b = _mock_postings("Data Analyst", "Bangalore", 40)
    assert len(a) == len(b) == 40
    assert a[0]["description"] == b[0]["description"]  # stable content
    assert all(len(p["description"]) > 300 for p in a)  # JD-style, not one-liners
    assert all(p["source"] == "sample_fixture" for p in a)
    disclosed = [p for p in a if p["salary_min"]]
    assert 0.4 < len(disclosed) / len(a) < 0.9  # partial disclosure, like real boards


def test_force_mock_short_circuits_live_apis(monkeypatch):
    monkeypatch.setenv("SCOUT_FORCE_MOCK", "1")
    res = search_jobs.invoke({"query": "Data Analyst", "location": "Bangalore", "count": 12, "country": "in"})
    assert len(res) >= 5 and all(p["source"] == "sample_fixture" for p in res)


def test_clarity_edge_cases():
    assert L.heuristic_clarity("", "", {})[0] is True            # nothing given -> ask
    assert L.heuristic_clarity("Engineer", "Austin, Texas", {})[0] is True   # role still vague
    assert L.heuristic_clarity("Software Engineer", "Texas", {})[0] is True  # location vague
    assert L.heuristic_clarity("Software Engineer", "Austin", {})[0] is False
    assert L.heuristic_clarity("Product Manager", "Remote", {})[0] is True
    need, qs = L.heuristic_clarity("Manager", "India", {})
    assert need and len(qs) <= 3


def test_plan_broadens_on_retry_and_uses_answers():
    plan0 = L.build_plan("Engineer", "Texas", {"q": "Software engineer"}, attempt=0)
    assert "Software Engineer" in plan0["title_variants"]
    plan1 = L.build_plan("Data Analyst", "Bangalore", {}, attempt=1)
    assert len(plan1["title_variants"]) >= len(L.build_plan("Data Analyst", "Bangalore", {}, attempt=0)["title_variants"])
    assert L.build_plan("Civil Engineer", "Texas", {"q": "civil"}, attempt=0)["title_variants"]


def test_groq_provider_selection(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "gsk_test")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setenv("LLM_PROVIDER", "groq")
    assert L._pick_provider("anything") == "groq"
    monkeypatch.setenv("LLM_PROVIDER", "auto")
    assert L._pick_provider("llama-3.3-70b-versatile") == "groq"
    assert L.has_llm_key() is True


def test_malformed_llm_output_falls_back_to_rule_based(monkeypatch):
    class BadModel:
        def with_structured_output(self, schema):
            raise ValueError("malformed json")
    monkeypatch.setattr(L, "get_chat_model", lambda name=None: BadModel())
    from src.scout.analyze import analyze_batch, merge_batches
    postings = [{"title": "Data Analyst", "company": "Acme", "location": "Bangalore",
                 "description": "SQL Python", "salary_min": 800000, "salary_max": 1000000,
                 "currency": "INR", "posted_at": ""}]
    merged = merge_batches([analyze_batch(postings)], 1)
    brief = L.robust_brief("prompt", dict(role="Data Analyst", location="Bangalore", postings=postings,
                                          merged=merged, questions_asked=[], answers_given={}, assumptions=[]))
    assert brief.postings_analyzed == 1 and brief.role == "Data Analyst"
