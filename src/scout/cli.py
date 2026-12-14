"""Terminal runner. Handles both interrupts with input()."""
from __future__ import annotations
import argparse
import json
import os
import uuid
from langgraph.types import Command

from src.scout.graph import graph


def _ask_questions(qs: list[str]) -> dict:
    print("\nAgent needs clarification (type answer, Enter to skip):")
    out = {}
    for i, q in enumerate(qs):
        print(f"\nQ{i+1}: {q}")
        try:
            ans = input("> ").strip()
        except EOFError:
            ans = ""
        out[q] = ans
    return out


def _review_plan(plan: dict) -> dict:
    print("\nProposed search plan:")
    print(json.dumps(plan, indent=2))
    print("\nApprove? [Enter=yes / n=no + edit titles comma-separated]")
    try:
        raw = input("> ").strip()
    except EOFError:
        raw = ""
    if raw.lower().startswith("n"):
        print("Enter edited title variants (comma-separated, or Enter to keep):")
        edited = input("> ").strip()
        if edited:
            plan = {**plan, "title_variants": [t.strip() for t in edited.split(",") if t.strip()]}
        return {"approved": True, "plan": plan, "feedback": f"user edited: {raw}"}
    return {"approved": True, "plan": plan, "feedback": ""}


def run(role: str, location: str, auto_approve: bool = False, answer_map: dict | None = None, details: dict | None = None, user_id: str = "cli-user"):
    thread_id = f"cli-{uuid.uuid4().hex[:8]}"
    cfg = {"configurable": {"thread_id": thread_id}}
    init = {"role": role, "location": location, "details": dict(details or {}), "user_id": user_id}
    current_cfg = cfg
    current_input: dict | Command | None = init
    final: dict = {}
    for _ in range(10):  # max pauses
        out = graph.invoke(current_input, config=current_cfg)
        # check if interrupted: get state
        snap = graph.get_state(current_cfg)
        if snap.next:  # paused, waiting on interrupt
            intr = snap.tasks[0].interrupts[0] if snap.tasks and snap.tasks[0].interrupts else None
            payload = intr.value if intr else {}
            if isinstance(payload, dict) and payload.get("type") == "clarify":
                qs = payload.get("questions", [])
                if answer_map is not None:
                    resume_val = {q: answer_map.get(q, answer_map.get(f"q{qs.index(q)}", "")) for q in qs}
                else:
                    resume_val = _ask_questions(qs)
                current_input = Command(resume=resume_val)
                continue
            if isinstance(payload, dict) and payload.get("type") == "plan_review":
                if auto_approve or answer_map is not None:
                    resume_val = {"approved": True, "plan": payload.get("plan", {}), "feedback": ""}
                else:
                    resume_val = _review_plan(payload.get("plan", {}))
                current_input = Command(resume=resume_val)
                continue
            # unknown pause — resume empty
            current_input = Command(resume={})
            continue
        else:
            final = out
            break
    md = (final.get("brief_markdown") or "")
    js = (final.get("brief_json") or {})
    print("\n" + "=" * 60 + "\n" + md + "\n" + "=" * 60)
    return {"brief_json": js, "brief_markdown": md, "postings": final.get("postings", []),
            "questions": final.get("clarification_questions", []), "answers": final.get("clarification_answers", {})}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--role", required=True)
    ap.add_argument("--location", required=True)
    ap.add_argument("--auto-approve", action="store_true", help="skip plan pause (for scripts)")
    ap.add_argument("--answer", action="append", default=[], help="pre-answer clarifications as k=v (repeatable)")
    ap.add_argument("--out", default="", help="write brief json to file")
    ap.add_argument("--target", type=int, default=0, help="how many postings to analyse (10-200, default 40)")
    ap.add_argument("--seniority", default="", help="junior / mid-level / senior / lead")
    ap.add_argument("--work-mode", default="", help="remote / hybrid / on-site")
    ap.add_argument("--currency", default="", help="preferred currency, e.g. INR or USD")
    ap.add_argument("--user-id", default="", help="preference identity (recalls currency/seniority across runs; not a login)")
    args = ap.parse_args()
    am = {}
    for a in args.answer:
        if "=" in a:
            k, v = a.split("=", 1)
            am[k] = v
    if args.answer:
        # map positionally too
        pass
    # quick path: if role is ambiguous and no answers given, CLI will prompt.
    # For non-interactive sample gen, caller passes answer_map via --answer q0=...
    # Convert q0/q1 to positional after first pause? Handled: run() maps q0 by index.
    details = {}
    if args.target:
        details["target_postings"] = args.target
    if args.seniority:
        details["seniority"] = args.seniority
    if args.work_mode:
        details["work_mode"] = args.work_mode
    if args.currency:
        details["currency"] = args.currency
    res = run(args.role, args.location, auto_approve=args.auto_approve, answer_map=am or None,
              details=details, user_id=args.user_id or os.getenv("SCOUT_USER_ID", "") or "cli-user")
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump(res["brief_json"], f, indent=2)


if __name__ == "__main__":
    main()
