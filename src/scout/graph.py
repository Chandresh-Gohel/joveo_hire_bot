"""LangGraph StateGraph for Talent Market Scout.

Flow:
  intake -> check_clarity -> [ask_clarify | make_plan]
  ask_clarify (interrupt) -> make_plan
  make_plan -> review_plan (interrupt) -> fetch
  fetch -> check_volume -> [broaden -> fetch | fanout]
  fanout (Send) -> analyze_one (parallel) -> write_brief -> END
"""
from __future__ import annotations
import os
from typing import Literal

from langgraph.graph import StateGraph, START, END
from langgraph.types import interrupt, Command, Send
from langgraph.checkpoint.memory import MemorySaver

from src.scout.state import ScoutState
from src.scout import llm as L
from src.scout.tools import search_jobs, TOOLS, dedupe_postings, filter_by_seniority, filter_by_work_mode
from src.scout.analyze import analyze_batch, merge_batches
from src.scout.brief import build_brief_rule_based, brief_to_markdown, enrich_brief
from src.scout.schemas import MarketBrief
from src.scout.memory import load_prefs, save_prefs, get_store, data_dir

def _make_checkpointer():
    """Durable checkpointer: SQLite on disk so paused runs survive restarts.

    Falls back to MemorySaver if the sqlite package/file is unavailable.
    Short-term graph state lives in <data dir>/scout_checkpoints.sqlite3.
    """
    try:
        import sqlite3
        from langgraph.checkpoint.sqlite import SqliteSaver
        conn = sqlite3.connect(str(data_dir() / "scout_checkpoints.sqlite3"), check_same_thread=False)
        saver = SqliteSaver(conn)
        saver.setup()
        return saver
    except Exception:
        return MemorySaver()


checkpointer = _make_checkpointer()


# ---------- nodes ----------

def intake(state: ScoutState) -> dict:
    details = dict(state.get("details") or {})
    # Long-term prefs (LangGraph Store) fill gaps only — an explicit choice
    # on this run always wins over a remembered one.
    user_id = state.get("user_id", "default")
    prefs = load_prefs(user_id)
    for key in ("currency", "seniority", "work_mode"):
        if prefs.get(key) and not details.get(key):
            details[key] = prefs[key]
    return {
        "role": (state.get("role") or "").strip(),
        "location": (state.get("location") or "").strip(),
        "details": details,
        "fetch_attempt": int(state.get("fetch_attempt") or 0),
        "clarification_answers": dict(state.get("clarification_answers") or {}),
        "assumptions": [],
    }


def check_clarity(state: ScoutState) -> dict:
    need, qs = L.decide_clarity(state.get("role", ""), state.get("location", ""), state.get("details") or {})
    return {"needs_clarification": need, "clarification_questions": qs}


def route_clarity(state: ScoutState) -> Literal["ask_clarify", "make_plan"]:
    return "ask_clarify" if state.get("needs_clarification") else "make_plan"


def ask_clarify(state: ScoutState) -> dict:
    qs = state.get("clarification_questions") or []
    # pause — UI/CLI resumes with Command(resume={...})
    answers = interrupt({"type": "clarify", "questions": qs})
    # answers expected as dict {q: a} or {q0: a,...}; normalize
    norm: dict[str, str] = {}
    if isinstance(answers, dict):
        for i, q in enumerate(qs):
            if q in answers:
                norm[q] = str(answers[q])
            elif f"q{i}" in answers:
                norm[q] = str(answers[f"q{i}"])
            elif str(i) in answers:
                norm[q] = str(answers[str(i)])
        # also keep any extra keys
        for k, v in answers.items():
            if k not in norm and k not in qs:
                norm[str(k)] = str(v)
    elif isinstance(answers, str):
        norm = {qs[0]: answers} if qs else {}
    else:
        norm = {}
    # fold answers into details when obvious (seniority / mode hints)
    details = dict(state.get("details") or {})
    blob = " ".join(norm.values()).lower()
    for senior in ("junior", "mid", "senior", "lead", "staff"):
        if senior in blob and not details.get("seniority"):
            details["seniority"] = senior
    for mode in ("remote", "on-site", "onsite", "hybrid"):
        if mode in blob and not details.get("work_mode"):
            details["work_mode"] = mode
    assumptions = []
    vague_tokens = {"", "not sure", "whatever", "don't know", "dont know", "any", "anything", "idk", "no idea", "-"}
    if not norm or all(v.strip().lower() in vague_tokens for v in norm.values()):
        assumptions.append("Clarifying answers were vague/empty — proceeded with generic interpretation.")
    return {"clarification_answers": norm, "details": details, "needs_clarification": False,
            "assumptions": assumptions}


def make_plan(state: ScoutState) -> dict:
    plan = L.build_plan(state.get("role", ""), state.get("location", ""),
                        state.get("clarification_answers") or {}, attempt=int(state.get("fetch_attempt") or 0))
    # user-chosen target (web form / CLI --target) wins over the env default
    details = state.get("details") or {}
    if details.get("target_postings"):
        try:
            plan = {**plan, "target_count": max(10, min(200, int(details["target_postings"])))}
        except (TypeError, ValueError):
            pass
    # Seniority / work pattern must shape the search itself, not sit unused
    # in details while Senior/Lead titles come back for a Junior request.
    sen = str(details.get("seniority") or "").strip()
    mode = str(details.get("work_mode") or "").strip()
    if sen or mode:
        plan = {**plan, "seniority": sen, "work_mode": mode}
    if sen:
        role = state.get("role", "")
        variants = [v for v in plan.get("title_variants", [])]
        sl = sen.lower()
        if "junior" in sl or "entry" in sl:
            variants = [f"Junior {role}", f"{role} Associate"] + \
                       [v for v in variants if not any(m in v.lower() for m in ("senior", "lead", "principal", "staff"))]
        elif "senior" in sl:
            variants = [f"Senior {role}"] + variants
        elif "lead" in sl or "principal" in sl:
            variants = [f"Lead {role}", f"Senior {role}"] + variants
        plan = {**plan, "title_variants": list(dict.fromkeys(variants))[:6]}
    return {"search_plan": plan, "plan_approved": False}


def review_plan(state: ScoutState) -> dict:
    plan = state.get("search_plan") or {}
    # second pause: user approves or edits. Resume with {"approved": bool, "plan": {...}, "feedback": str}
    resp = interrupt({"type": "plan_review", "plan": plan})
    if isinstance(resp, dict) and ("plan" in resp or "approved" in resp):
        new_plan = dict(resp.get("plan") or plan)
        approved = bool(resp.get("approved", True))
        feedback = str(resp.get("feedback", ""))
    elif isinstance(resp, dict):
        # CLI shorthand: treat as edited plan directly
        new_plan = {**plan, **resp}
        approved, feedback = True, ""
    else:
        new_plan, approved, feedback = plan, True, ""
    notes = [f"Plan edited by user: {feedback}"] if feedback else []
    return {"search_plan": new_plan, "plan_approved": approved, "plan_feedback": feedback,
            "assumptions": notes}


def _fetch_via_model(query: str, location: str, count: int, country: str) -> tuple[list[dict], str]:
    """Use model-bound tool when LLM exists (shows tool-calling), else call tool directly."""
    model = L.get_chat_model()
    if model is None:
        # direct call — still the same @tool function
        res = search_jobs.invoke({"query": query, "location": location, "count": count, "country": country})
        return (list(res), "direct tool call (no LLM key)")
    try:
        bound = model.bind_tools(TOOLS)
        from langchain_core.messages import HumanMessage
        msg = bound.invoke([HumanMessage(
            content=f"Search jobs for '{query}' in '{location}'. Call search_jobs with query='{query}', location='{location}', count={count}, country='{country}'.")])
        tool_calls = getattr(msg, "tool_calls", None) or []
        if tool_calls:
            # execute the model's chosen call (usually just one)
            all_res: list[dict] = []
            for tc in tool_calls:
                args = tc.get("args", {})
                res = search_jobs.invoke(args)
                all_res.extend(list(res))
            return (dedupe_postings(all_res), f"model tool-calls: {len(tool_calls)}")
        # model answered without calling — fall back to direct
        res = search_jobs.invoke({"query": query, "location": location, "count": count, "country": country})
        return (list(res), "model skipped tool, used direct call")
    except Exception as e:
        res = search_jobs.invoke({"query": query, "location": location, "count": count, "country": country})
        return (list(res), f"model tool-call failed ({e}), used direct call")


def fetch(state: ScoutState) -> dict:
    plan = state.get("search_plan") or {}
    titles: list[str] = list(plan.get("title_variants") or [state.get("role", "")])
    loc = plan.get("location_query") or state.get("location", "")
    country = plan.get("country") or os.getenv("JSEARCH_COUNTRY", "")
    target = int(plan.get("target_count") or 40)
    attempt = int(state.get("fetch_attempt") or 0)

    query = titles[0] if titles else state.get("role", "")
    # The user's target is a cap, not a suggestion: retries broaden the
    # title variants, they do not raise the number of postings requested.

    postings, how = _fetch_via_model(query, loc, target, country)
    # if multiple title variants and few results, try one extra variant (still one fetch node)
    if len(postings) < 10 and len(titles) > 1:
        extra, _ = _fetch_via_model(titles[1], loc, target // 2, country)
        postings = dedupe_postings(postings + extra)
    # Seniority / work-pattern filters: the form asked, so enforce them.
    # Senior titles must not survive a Junior request (and vice versa).
    details = state.get("details") or {}
    sen_req = plan.get("seniority") or details.get("seniority") or ""
    mode_req = plan.get("work_mode") or details.get("work_mode") or ""
    postings, dropped_sen = filter_by_seniority(postings, str(sen_req))
    postings, dropped_mode = filter_by_work_mode(postings, str(mode_req))
    prev = list(state.get("postings") or [])
    merged = dedupe_postings(prev + postings) if attempt > 0 else dedupe_postings(postings)
    if target > 0:
        merged = merged[:target]  # never analyse more than the user asked for
    notes = [f"fetch attempt {attempt + 1}: query='{query}' in '{loc}' -> {len(postings)} raw, {len(merged)} after dedupe ({how})"]
    # surface where postings actually came from and what was filtered out
    from collections import Counter as _Counter
    from src.scout import tools as _tools
    src_counts = _Counter(p.get("source", "unknown") for p in merged)
    if src_counts:
        notes.append("Jobs source(s): " + ", ".join(f"{k} ({v})" for k, v in src_counts.most_common()) + ".")
    dropped = int((_tools.last_search_info or {}).get("dropped_irrelevant", 0) or 0)
    if dropped:
        notes.append(f"Dropped {dropped} postings returned by the jobs API whose location did not match '{loc}'.")
    dropped_role = int((_tools.last_search_info or {}).get("dropped_role", 0) or 0)
    if dropped_role:
        notes.append(f"Dropped {dropped_role} postings whose title did not match the requested role '{query}'.")
    if dropped_sen:
        notes.append(f"Dropped {dropped_sen} postings that did not match the requested seniority '{sen_req}'.")
    if dropped_mode:
        notes.append(f"Dropped {dropped_mode} postings that did not match the requested work pattern '{mode_req}'.")
    for err in ((_tools.last_search_info or {}).get("errors") or []):
        notes.append(f"Jobs API note: {err}.")
    if _tools._jsearch_key() and "jsearch" not in src_counts:
        notes.append("JSearch key is configured but no JSearch postings were used — check the RapidAPI subscription/quota, "
                     "or that JSearch supports the requested country.")
    # detect sample fixture (urls on example.com) so brief can say so honestly
    if any(p.get("source") == "sample_fixture" or "example.com" in (p.get("url", "") or "") for p in merged):
        notes.append("Jobs source: deterministic sample fixture (SCOUT_FORCE_MOCK or no live API reachable/keys set). "
                     "Companies and adverts are illustrative sample data, not live client evidence — re-run with a JSearch (RapidAPI) key for a client-facing brief.")
    return {"postings": merged, "fetch_notes": notes}


def check_volume(state: ScoutState) -> dict:
    postings = state.get("postings") or []
    plan = state.get("search_plan") or {}
    target = int(plan.get("target_count") or 40)
    # Enough = close to what the user actually asked for (80% of target).
    # Asking for 10 and getting 10 is a complete run, not a retry trigger.
    enough = len(postings) >= max(3, int(target * 0.8))
    return {"enough_postings": enough}


def route_volume(state: ScoutState) -> Literal["broaden", "fanout"]:
    attempt = int(state.get("fetch_attempt") or 0)
    max_retries = int(os.getenv("MAX_RETRIES", "2"))
    if state.get("enough_postings"):
        return "fanout"
    if attempt < max_retries:
        return "broaden"
    return "fanout"  # out of retries — continue with what we have


def broaden(state: ScoutState) -> dict:
    attempt = int(state.get("fetch_attempt") or 0) + 1
    plan = L.build_plan(state.get("role", ""), state.get("location", ""),
                        state.get("clarification_answers") or {}, attempt=attempt)
    # Preserve the user's target/seniority/work pattern — broadening widens
    # titles only, it must not silently reset the request to defaults.
    old = state.get("search_plan") or {}
    for key in ("target_count", "seniority", "work_mode", "location_query", "country"):
        if old.get(key):
            plan = {**plan, key: old[key]}
    details = state.get("details") or {}
    if details.get("seniority") and not plan.get("seniority"):
        plan = {**plan, "seniority": details["seniority"]}
    if details.get("work_mode") and not plan.get("work_mode"):
        plan = {**plan, "work_mode": details["work_mode"]}
    notes = [f"Too few postings — broadening search (retry {attempt}/2): {plan.get('title_variants')}"]
    return {"fetch_attempt": attempt, "search_plan": plan, "assumptions": notes}


def fanout_sends(state: ScoutState):
    postings: list = list(state.get("postings") or [])
    # chunk 50; >200 postings => 5+ parallel batches via Send
    chunk = 50
    batches = [postings[i:i + chunk] for i in range(0, max(1, len(postings)), chunk)] or [[]]
    return [Send("analyze_one", {"batch_input": b}) for b in batches]


def analyze_one(state: ScoutState) -> dict:
    batch: list = list(state.get("batch_input") or [])
    summary = analyze_batch(batch)
    return {"batch_summaries": [summary]}


def write_brief(state: ScoutState) -> dict:
    postings: list = list(state.get("postings") or [])
    summaries: list = list(state.get("batch_summaries") or [])
    if not summaries:
        summaries = [analyze_batch(postings)]
    merged = merge_batches(summaries, len(postings))
    questions = list(state.get("clarification_questions") or [])
    answers = dict(state.get("clarification_answers") or {})
    assumptions = list(state.get("assumptions") or []) + list(state.get("fetch_notes") or [])
    if len(postings) < 20:
        assumptions.append(f"Small sample ({len(postings)} postings) — treat outlook as directional.")
    # currency pref: only fill gaps — never overwrite a posting's own currency
    details = state.get("details") or {}
    if details.get("currency"):
        for p in postings:
            if not p.get("currency"):
                p["currency"] = details["currency"]

    fallback_data = dict(role=state.get("role", ""), location=state.get("location", ""),
                         postings=postings, merged=merged, questions_asked=questions,
                         answers_given=answers, assumptions=assumptions)
    prompt = (f"Write a talent market brief for {state.get('role')} in {state.get('location')}. "
              f"Postings: {len(postings)}. Top skills: {merged.get('top_skills')}. Comp: {merged.get('comp')}. "
              f"Return MarketBrief JSON.")
    brief: MarketBrief = L.robust_brief(prompt, fallback_data)
    rule_brief = build_brief_rule_based(**fallback_data)
    brief = enrich_brief(brief, rule_brief)
    # Remember preferences for the next run (LangGraph Store): the currency
    # the brief settled on, plus any seniority/work pattern the user chose.
    try:
        user_id = state.get("user_id", "default")
        prefs = load_prefs(user_id)
        if brief.compensation.currency:
            prefs["currency"] = brief.compensation.currency
        for key in ("seniority", "work_mode"):
            if details.get(key):
                prefs[key] = details[key]
        prefs["last_role"] = state.get("role", "")
        prefs["last_location"] = state.get("location", "")
        save_prefs(user_id, prefs)
    except Exception:
        pass
    md = brief_to_markdown(brief)
    return {"brief_json": brief.model_dump(), "brief_markdown": md}


def _fanout_passthrough(state: ScoutState) -> dict:
    return {}


def build_graph():
    g = StateGraph(ScoutState)
    g.add_node("intake", intake)
    g.add_node("check_clarity", check_clarity)
    g.add_node("ask_clarify", ask_clarify)
    g.add_node("make_plan", make_plan)
    g.add_node("review_plan", review_plan)
    g.add_node("fetch", fetch)
    g.add_node("check_volume", check_volume)
    g.add_node("broaden", broaden)
    g.add_node("fanout", _fanout_passthrough)
    g.add_node("analyze_one", analyze_one)
    g.add_node("write_brief", write_brief)

    g.add_edge(START, "intake")
    g.add_edge("intake", "check_clarity")
    g.add_conditional_edges("check_clarity", route_clarity, {"ask_clarify": "ask_clarify", "make_plan": "make_plan"})
    g.add_edge("ask_clarify", "make_plan")
    g.add_edge("make_plan", "review_plan")
    g.add_edge("review_plan", "fetch")
    g.add_edge("fetch", "check_volume")
    g.add_conditional_edges("check_volume", route_volume, {"broaden": "broaden", "fanout": "fanout"})
    g.add_edge("broaden", "fetch")
    # Send fan-out: one node fans to N parallel analyze_one workers
    g.add_conditional_edges("fanout", fanout_sends, ["analyze_one"])
    g.add_edge("analyze_one", "write_brief")
    g.add_edge("write_brief", END)
    return g.compile(checkpointer=checkpointer, store=get_store())


graph = build_graph()
