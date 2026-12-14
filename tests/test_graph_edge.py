import os, sys, uuid
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
os.environ["SCOUT_FORCE_MOCK"] = "1"
from langgraph.types import Command
from src.scout.graph import graph
import src.scout.graph as G


def _run(role, location, answers=None, details=None):
    cfg = {"configurable": {"thread_id": f"edge-{uuid.uuid4().hex[:8]}"}}
    inp = {"role": role, "location": location, "details": details or {}, "user_id": f"edge-{uuid.uuid4().hex[:8]}"}
    out = {}
    for _ in range(12):
        out = graph.invoke(inp, config=cfg)
        snap = graph.get_state(cfg)
        if not snap.next:
            return out
        payload = snap.tasks[0].interrupts[0].value
        if payload.get("type") == "clarify":
            qs = payload["questions"]
            inp = Command(resume={q: (answers or {}).get(f"q{i}", "") for i, q in enumerate(qs)})
        else:
            inp = Command(resume={"approved": True, "plan": payload.get("plan", {}), "feedback": ""})
    raise AssertionError("graph did not finish")


def test_ambiguous_run_pauses_clarifies_then_completes():
    out = _run("Engineer", "Texas", {"q0": "Software engineering", "q1": "Mid-level", "q2": "Austin, hybrid"})
    # Mid-level answer is enforced as a filter, so marked Senior titles are
    # excluded and the analysed count is lower than the raw fetch.
    assert out["brief_json"]["postings_analyzed"] >= 10
    assert out["clarification_questions"], "ambiguous request must ask questions"
    assert "## Recommendations" in out["brief_markdown"]


def test_vague_answers_still_complete_with_assumption_flag():
    out = _run("Engineer", "Texas", {"q0": "not sure", "q1": "whatever", "q2": ""})
    assert out["brief_json"]["postings_analyzed"] > 0
    blob = " ".join(out["brief_json"]["assumptions"] + out["brief_json"]["risks"]).lower()
    assert "vague" in blob


def test_clear_run_skips_clarify_but_reviews_plan():
    cfg = {"configurable": {"thread_id": f"edge-{uuid.uuid4().hex[:8]}"}}
    graph.invoke({"role": "Data Analyst", "location": "Bangalore", "details": {}, "user_id": "edge"}, config=cfg)
    snap = graph.get_state(cfg)
    assert snap.next and snap.tasks[0].interrupts[0].value["type"] == "plan_review"


def test_niche_role_retries_at_most_twice_then_writes_brief(monkeypatch):
    calls = {"n": 0}
    def fake_fetch(query, location, count, country):
        calls["n"] += 1
        return ([{"title": "Fungal Taxonomist", "company": "Herbarium", "location": location,
                  "description": "Documentation, Communication", "salary_min": None, "salary_max": None,
                  "currency": "INR", "posted_at": "", "url": "https://x/1"}], "stub")
    monkeypatch.setattr(G, "_fetch_via_model", fake_fetch)
    out = _run("Fungal Taxonomist", "Shillong")
    assert out["fetch_attempt"] == 2, "retry loop must stop at MAX_RETRIES=2"
    assert out["brief_json"]["postings_analyzed"] >= 1
    assert out["brief_json"]["hiring_outlook"] in ("Hard to fill", "Favourable", "Competitive")


def test_currency_pref_does_not_override_posting_currency():
    out = G.write_brief({"role": "Software Engineer", "location": "Texas", "user_id": "edge-curr",
                         "details": {"currency": "INR"},
                         "postings": [{"title": "Software Engineer", "company": "Acme", "location": "Austin, TX",
                                       "description": "Python AWS Docker", "salary_min": 100000, "salary_max": 130000,
                                       "currency": "USD", "posted_at": "", "url": "https://x/1"}],
                         "batch_summaries": [], "clarification_questions": [], "clarification_answers": {}, "assumptions": []})
    assert out["brief_json"]["compensation"]["currency"] == "USD"


def test_over_200_postings_fan_out_into_parallel_batches(monkeypatch):
    big = [{"title": "Data Analyst", "company": f"C{i}", "location": "Bangalore",
            "description": "SQL Python Excel Power BI Tableau", "salary_min": 800000, "salary_max": 1000000,
            "currency": "INR", "posted_at": "2026-12-10", "url": f"https://x/{i}"} for i in range(230)]
    monkeypatch.setattr(G, "_fetch_via_model", lambda q, l, c, co: (big, "stub"))
    out = _run("Data Analyst", "Bangalore", details={"target_postings": 200})
    # 230 returned by the source, capped at the requested target of 200.
    assert out["brief_json"]["postings_analyzed"] == 200
    assert len(out["batch_summaries"]) >= 4, "200 postings at batch=50 must fan out to >=4 Send workers"
    assert out["brief_json"]["skills_breakdown"][0]["posting_count"] == 200
