"""Minimal web UI. Handles both pauses inline. Run: streamlit run app/streamlit_app.py"""
import json
import uuid
import sys, os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from langgraph.types import Command
import streamlit as st

from src.scout.graph import graph

st.set_page_config(page_title="Talent Market Scout", layout="centered")
st.title("Talent Market Scout")
st.caption("Role + location in, evidence-backed brief out. Pauses when it needs you.")

# Server-side secrets (.env locally, Streamlit Secrets when deployed). Keys are
# never typed into this page: a password box only hides shoulder-surfers, the
# value still goes to the server, so visitors must never paste keys here.
for _k in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY", "GROQ_API_KEY", "GROQ_MODEL",
           "JSEARCH_API_KEY", "RAPIDAPI_KEY", "JSEARCH_COUNTRY", "LLM_MODEL"):
    try:
        _v = st.secrets.get(_k)  # type: ignore[attr-defined]
    except Exception:
        _v = None
    if _v and not os.getenv(_k):
        os.environ[_k] = str(_v)

if "thread_id" not in st.session_state:
    st.session_state.thread_id = f"web-{uuid.uuid4().hex[:8]}"
if "anon_id" not in st.session_state:
    st.session_state.anon_id = f"anon-{uuid.uuid4().hex[:8]}"
if "done" not in st.session_state:
    st.session_state.done = None

def _configured(*names):
    return any(os.getenv(n) for n in names)

with st.sidebar:
    st.subheader("Settings")
    profile = st.text_input("Profile name (optional)", value="",
                            help="Only used to recall your preferences (currency, seniority) on this deployment. "
                                 "Not a login — no password, anyone typing the same name shares the same prefs.")
    user_id = f"web:{profile.strip().lower().replace(' ', '-')}" if profile.strip() else st.session_state.anon_id
    st.session_state.user_id = user_id
    st.caption(f"Preference identity: {user_id} (stored locally on the server, keyed by this name/id)")
    provider = st.selectbox("LLM provider", ["auto", "groq", "openai", "anthropic"], index=0,
                            help="Which configured LLM key to use. Keys come from .env / server secrets, not from this page.")
    os.environ["LLM_PROVIDER"] = provider
    groq_model = st.text_input("Groq model (if using Groq)", value=os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile"))
    if groq_model.strip():
        os.environ["GROQ_MODEL"] = groq_model.strip()
    st.caption(
        f"Groq: {'configured' if _configured('GROQ_API_KEY') else 'not configured'} · "
        f"OpenAI: {'configured' if _configured('OPENAI_API_KEY') else 'not configured'} · "
        f"Anthropic: {'configured' if _configured('ANTHROPIC_API_KEY') else 'not configured'}")
    if not _configured("GROQ_API_KEY", "OPENAI_API_KEY", "ANTHROPIC_API_KEY"):
        st.caption("No LLM key configured — running in heuristic mode (no LLM calls). Add keys to .env and restart.")
    st.divider()
    st.subheader("Jobs API")
    st.caption(
        f"JSearch (RapidAPI): {'configured' if _configured('JSEARCH_API_KEY', 'RAPIDAPI_KEY') else 'not configured — using fallback sources'}")

with st.form("intake"):
    role = st.text_input("Role", value="Data Analyst")
    location = st.text_input("Location", value="Bangalore, India")
    target = st.slider("How many postings to analyse", min_value=10, max_value=200, value=40, step=10,
                       help="More postings = stronger evidence, but uses more JSearch quota and takes longer.")
    c1, c2, c3 = st.columns(3)
    seniority = c1.selectbox("Seniority", ["Any", "Junior", "Mid-level", "Senior", "Lead"])
    work_mode = c2.selectbox("Work pattern", ["Any", "Hybrid", "Remote", "On-site"])
    currency = c3.text_input("Currency (blank = auto)", value="", placeholder="INR / USD")
    go = st.form_submit_button("Run scout")

def cfg():
    return {"configurable": {"thread_id": st.session_state.thread_id}}

if go:
    st.session_state.thread_id = f"web-{uuid.uuid4().hex[:8]}"
    st.session_state.done = None
    st.session_state.pop("pending", None)
    details = {"target_postings": int(target)}
    if seniority != "Any":
        details["seniority"] = seniority
    if work_mode != "Any":
        details["work_mode"] = work_mode
    if currency.strip():
        details["currency"] = currency.strip().upper()
    with st.spinner("Scouting..."):
        out = graph.invoke({"role": role, "location": location, "details": details,
                            "user_id": st.session_state.get("user_id", st.session_state.anon_id)}, config=cfg())
    snap = graph.get_state(cfg())
    if snap.next:
        st.session_state.pending = True
    else:
        st.session_state.done = out
    st.rerun()

# resume loop — show pause UI if graph is waiting
try:
    snap = graph.get_state(cfg())
except Exception:
    snap = None

if snap is not None and getattr(snap, "next", None):
    tasks = getattr(snap, "tasks", []) or []
    intr = tasks[0].interrupts[0] if tasks and getattr(tasks[0], "interrupts", None) else None
    payload = intr.value if intr else {}
    if isinstance(payload, dict) and payload.get("type") == "clarify":
        st.warning("The request was a bit vague — quick follow-up:")
        qs = payload.get("questions", [])
        answers = {}
        for i, q in enumerate(qs):
            answers[q] = st.text_input(f"Q{i+1}: {q}", key=f"q{i}")
        if st.button("Submit answers"):
            with st.spinner("Resuming..."):
                out = graph.invoke(Command(resume=answers), config=cfg())
            snap2 = graph.get_state(cfg())
            if snap2.next:
                st.rerun()
            else:
                st.session_state.done = out
                st.session_state.pop("pending", None)
                st.rerun()
    elif isinstance(payload, dict) and payload.get("type") == "plan_review":
        st.info("Review the search plan before I fetch (edit if you want):")
        plan = payload.get("plan", {}) or {}
        titles = st.text_input("Title variants (comma-separated)", value=", ".join(plan.get("title_variants", [])))
        loc = st.text_input("Location query", value=str(plan.get("location_query", "")))
        tgt = st.number_input("How many postings to fetch", min_value=10, max_value=200, step=10,
                              value=int(plan.get("target_count", 40)))
        pc1, pc2 = st.columns(2)
        sen = pc1.text_input("Seniority filter (blank = any)", value=str(plan.get("seniority", "")))
        mode = pc2.text_input("Work pattern filter (blank = any)", value=str(plan.get("work_mode", "")))
        fb = st.text_input("Feedback (optional)", value="")
        # One action: whatever is in the fields above (original or edited)
        # is the plan that gets fetched. There is no separate "save" step.
        go_fetch = st.button("Approve + fetch")
        if go_fetch:
            new_plan = {**plan, "title_variants": [t.strip() for t in titles.split(",") if t.strip()],
                        "location_query": loc, "target_count": int(tgt),
                        "seniority": sen.strip(), "work_mode": mode.strip()}
            with st.spinner("Fetching postings..."):
                out = graph.invoke(Command(resume={"approved": True, "plan": new_plan, "feedback": fb}), config=cfg())
            # fetching can take a while; loop resumes (volume retry is automatic, no UI needed)
            snap2 = graph.get_state(cfg())
            # drain any further auto pauses (shouldn't be any, but be safe)
            for _ in range(5):
                if not snap2.next:
                    break
                t = snap2.tasks[0].interrupts[0] if snap2.tasks and snap2.tasks[0].interrupts else None
                if not t:
                    break
                out = graph.invoke(Command(resume={}), config=cfg())
                snap2 = graph.get_state(cfg())
            st.session_state.done = out
            st.rerun()

if st.session_state.done:
    done = st.session_state.done
    md = done.get("brief_markdown", "")
    js = done.get("brief_json", {})
    postings = done.get("postings", []) or []
    st.success(f"Done — {js.get('postings_analyzed', '?')} postings analyzed (target was set in the form above).")
    _sources = {p.get("source", "") for p in postings}
    if postings and _sources == {"sample_fixture"}:
        st.warning("This brief was built from the offline sample dataset, not live job adverts. "
                   "Sample employers and example.com links are illustrative. Check the run notes for why live sources returned nothing relevant.")
    elif not postings:
        st.error("No relevant live postings were found for this request. The brief below says so plainly — "
                 "check the run notes for the jobs-API reason (subscription, quota, country support, or genuinely thin market).")
    st.markdown(md)
    c1, c2, c3 = st.columns(3)
    c1.download_button("Download brief JSON", data=json.dumps(js, indent=2), file_name="brief.json")
    c2.download_button("Download all postings JSON", data=json.dumps(postings, indent=2, ensure_ascii=False),
                       file_name="postings.json")
    def _salary(p):
        lo, hi, cur = p.get("salary_min"), p.get("salary_max"), p.get("currency", "")
        if lo and hi:
            return f"{cur} {lo:,.0f}–{hi:,.0f} {p.get('salary_period','')}".strip()
        return "not disclosed"
    rows = [{"Title": p.get("title", ""), "Company": p.get("company", ""), "Location": p.get("location", ""),
             "Salary": _salary(p), "Posted": str(p.get("posted_at", ""))[:10], "Source": p.get("source", ""),
             "URL": p.get("url", "")} for p in postings]
    import csv, io
    buf = io.StringIO()
    if rows:
        w = csv.DictWriter(buf, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    c3.download_button("Download all postings CSV", data=buf.getvalue(), file_name="postings.csv")
    with st.expander(f"All postings analysed ({len(postings)}) — scroll, sort and filter", expanded=True):
        st.dataframe(rows, use_container_width=True, height=420)
