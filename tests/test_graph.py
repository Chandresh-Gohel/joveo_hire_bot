import os, sys
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

def test_state_fields():
    from src.scout.state import ScoutState
    assert "role" in ScoutState.__annotations__
    assert "postings" in ScoutState.__annotations__

def test_clarity_routing():
    from src.scout.llm import heuristic_clarity
    need, qs = heuristic_clarity("Data Analyst", "Bangalore", {})
    assert need is False
    need2, qs2 = heuristic_clarity("Engineer", "Texas", {})
    assert need2 is True and 1 <= len(qs2) <= 3

def test_graph_compiles_and_runs_clear():
    from langgraph.types import Command
    from src.scout.graph import graph
    import uuid
    cfg = {"configurable": {"thread_id": f"t-{uuid.uuid4().hex[:6]}"}}
    out = graph.invoke({"role": "Data Analyst", "location": "Bangalore", "details": {}, "user_id": "test"}, config=cfg)
    snap = graph.get_state(cfg)
    # clear request skips clarify but still pauses for plan review
    if snap.next:
        payload = snap.tasks[0].interrupts[0].value
        assert payload.get("type") == "plan_review"
        out = graph.invoke(Command(resume={"approved": True, "plan": payload["plan"], "feedback": ""}), config=cfg)
    assert out.get("brief_json", {}).get("postings_analyzed", 0) > 0
    assert "brief_markdown" in out
