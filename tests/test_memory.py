import os, sys, uuid
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from src.scout.memory import load_prefs, save_prefs, get_store
from src.scout.graph import intake, write_brief, graph


def _uid():
    return f"mem-{uuid.uuid4().hex[:8]}"


def test_store_roundtrip_per_user():
    u = _uid()
    assert load_prefs(u) == {}
    save_prefs(u, {"currency": "USD", "seniority": "Junior"})
    assert load_prefs(u)["currency"] == "USD"
    assert load_prefs(_uid()) == {}  # other users are isolated


def test_intake_recalls_prefs_but_explicit_choice_wins():
    u = _uid()
    save_prefs(u, {"currency": "USD", "seniority": "Junior", "work_mode": "Remote"})
    out = intake({"role": "Data Analyst", "location": "Austin", "user_id": u, "details": {}})
    assert out["details"]["currency"] == "USD"
    assert out["details"]["seniority"] == "Junior"
    out2 = intake({"role": "Data Analyst", "location": "Austin", "user_id": u,
                   "details": {"seniority": "Senior"}})
    assert out2["details"]["seniority"] == "Senior"  # explicit beats remembered


def test_write_brief_saves_prefs_for_next_run():
    u = _uid()
    postings = [{"title": "Software Engineer", "company": "Acme", "location": "Austin, TX",
                 "description": "Python AWS", "salary_min": 100000, "salary_max": 120000,
                 "currency": "USD", "posted_at": "", "url": "https://x/1"}]
    write_brief({"role": "Software Engineer", "location": "Texas", "user_id": u,
                 "details": {"seniority": "Senior"}, "postings": postings, "batch_summaries": [],
                 "clarification_questions": [], "clarification_answers": {}, "assumptions": []})
    prefs = load_prefs(u)
    assert prefs["currency"] == "USD" and prefs["seniority"] == "Senior"
    assert prefs["last_role"] == "Software Engineer"


def test_prefs_persist_in_sqlite_file(tmp_path, monkeypatch):
    monkeypatch.setenv("SCOUT_DATA_DIR", str(tmp_path))
    import src.scout.memory as M
    u = _uid()
    M.save_prefs(u, {"currency": "EUR"})
    assert (tmp_path / "scout_prefs.sqlite3").exists()
    M._fallback.clear()  # prove the value came from disk, not process memory
    assert M.load_prefs(u)["currency"] == "EUR"


def test_graph_is_compiled_with_checkpointer_and_store():
    assert graph.checkpointer is not None  # short-term: pause/resume per thread
    assert get_store() is not None  # long-term: prefs across runs (process-local)


def test_checkpointer_resumes_same_thread_after_pause():
    from langgraph.types import Command
    cfg = {"configurable": {"thread_id": f"mem-{uuid.uuid4().hex[:8]}"}}
    graph.invoke({"role": "Data Analyst", "location": "Bangalore, India",
                  "details": {}, "user_id": _uid()}, config=cfg)
    snap = graph.get_state(cfg)
    assert snap.next, "paused run must be held by the checkpointer"
    payload = snap.tasks[0].interrupts[0].value
    out = graph.invoke(Command(resume={"approved": True, "plan": payload.get("plan", {}), "feedback": ""}), config=cfg)
    assert out["brief_json"]["postings_analyzed"] > 0  # resumed, not restarted
