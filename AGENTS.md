# Talent Market Scout — agent playbook

This file is for coding agents (and humans) picking up this repo mid-way.
If you are an agent, read this first, then README.md, then `src/scout/graph.py`.

## What this is

A LangGraph agent that takes `role + location`, asks follow-ups when vague,
pulls real job postings, and writes a short market brief (JSON + Markdown).
Built for the Joveo intern assessment, but kept generic enough to reuse.

No confidential docs in this repo. Don't add any.

## Repo layout

- `src/scout/state.py` — typed graph state. Change here if you add fields.
- `src/scout/schemas.py` — Pydantic brief models. Source of truth for output.
- `src/scout/tools.py` — jobs API as `@tool`. JSearch (RapidAPI) if a key exists, else Arbeitnow (no key), else local sample fixture.
- `src/scout/llm.py` — model picker + retry wrapper. Works with no keys (heuristic fallback).
- `src/scout/graph.py` — the StateGraph. Nodes, two conditional edges, two `interrupt()` pauses, `Send` fan-out, MemorySaver + Store.
- `src/scout/memory.py` — long-term prefs (currency etc) via LangGraph Store.
- `src/scout/brief.py` — JSON -> Markdown rendering.
- `src/scout/cli.py` — terminal runner that handles pauses with `input()`.
- `app/streamlit_app.py` — minimal web UI that handles both pauses.
- `samples/` — two committed runs. Don't edit by hand, regenerate with script.
- `scripts/make_samples.py` — regenerates samples offline (no API key needed).
- `tests/` — pytest suite (62 tests: analysis, brief, tools/LLM, JSearch, relevance/UI, seniority, memory, graph edge cases incl. >200 postings, niche/vague, salary messiness, API timeout/429). Run them before pushing.

## How to run (quick)

Python 3.11+ (LangGraph 1.x dropped 3.10 — I run 3.13 here, Dockerfile uses 3.11-slim).
Verified on langgraph 1.3.3 / langchain-core 1.9.4, Dec 2026.
```bash
pip install -r requirements.txt
cp .env.example .env   # then fill keys if you have them
# CLI, no keys needed:
python -m src.scout.cli --role "Data Analyst" --location "Bangalore"
# ambiguous case (triggers pause):
python -m src.scout.cli --role "Engineer" --location "Texas"
# web:
streamlit run app/streamlit_app.py
# tests:
pytest -q
```

Env vars that matter:
- `OPENAI_API_KEY` (or `ANTHROPIC_API_KEY`, or `GROQ_API_KEY`) — if empty, agent uses heuristic mode. Still runs, just less clever.
- `LLM_PROVIDER` — `auto` (default) picks from set keys, or force `openai` / `anthropic` / `groq`.
- `GROQ_MODEL` — Groq model name (default `llama-3.3-70b-versatile`). Used when provider is groq, or when `LLM_MODEL` isn't a Groq model name. Free keys at console.groq.com.
- `JSEARCH_API_KEY` (or `RAPIDAPI_KEY`) — JSearch via RapidAPI. If empty, falls back to Arbeitnow API (no key, rate-limited ~ light use). `JSEARCH_COUNTRY` forces a 2-letter country; otherwise it's inferred from the location (Bangalore→in, Texas→us).
- `LLM_MODEL`, `LLM_FALLBACK_MODEL` — defaults are `gpt-4o-mini`.

## Jobs API notes

- Primary: JSearch via RapidAPI (`jsearch.p.rapidapi.com/search-v2`, header `X-RapidAPI-Key`; old `/search` 404s and is only a fallback). Cursor pagination, one page (~10 postings, up to 20 pages = 200 postings max target) per credit, stops at target, `date_posted=month`. Quota varies by RapidAPI plan — free tier is small, so don't loop it. Timeout 30s, one retry on 429/5xx with backoff. Country is inferred from location in `tools.infer_country` (a stale plan hint must not win over "Texas").
- Fallback: Arbeitnow `https://www.arbeitnow.com/api/job-board-api`. No key, but only ~ remote/junior skewed, and filtering is keyword-local. Fine for demo, note the bias in brief.
- Dedupe is by normalized `(title, company, location)` — see `tools.dedupe_postings`.

If you swap in another API (SerpApi, Remotive), just add a `@tool` in `tools.py` and add it to `TOOLS`. Keep the return shape: `{title, company, location, salary_min, salary_max, salary_period, currency, description, skills, url, posted_at, source}`.

## Graph recap (so you don't have to reverse-engineer)

```
intake -> check_clarity -> [clarify | make_plan]
clarify (interrupt) -> make_plan
make_plan -> review_plan (interrupt for approval/edit) -> fetch
fetch -> check_volume -> [broaden (max 2x) -> fetch | analyze]
analyze (Send fan-out by 50-posting batches) -> merge/write_brief -> END
```

- `interrupt()` payloads are dicts like `{"questions": [...]}` and `{"plan": {...}}`. Resume with `Command(resume={...})`.
- Checkpointer is SQLite (`SqliteSaver`, falls back to `MemorySaver`): paused runs survive restarts. Thread id = run id. Long-term memory: preferences are persisted in SQLite at `.runs/scout_prefs.sqlite3` (checkpoints in `.runs/scout_checkpoints.sqlite3`; override with `SCOUT_DATA_DIR`), and the graph is also compiled with LangGraph's runtime `store=`. `write_brief` saves currency/seniority/work-mode/last role+location per user_id, `intake` recalls them only to fill gaps (explicit choices win). There is NO login/auth: user_id is a caller-supplied label (CLI `--user-id`, web profile name, or an anonymous per-session id in the browser). Anyone using the same label shares prefs — do not treat it as identity.
- Structured output: `llm.with_structured_output(MarketBrief)`. If that throws / validates badly, we retry once with fallback model, then use rule-based builder in `brief.py`. See `llm.py:robust_brief`.
- Batching: >200 postings split into 50-chunks, fanned with `Send`. Merged by counting skills once per posting, median pay.

## Tasks agents can pick up

1. [small] Add salary normalizer for hourly->annual (currently naive x2080, misses part-time). File: `src/scout/analyze.py`.
2. [small] Better skill list — right now ~40 hardcoded tokens. Swap for LLM extraction when key present, keep counter same.
3. [medium] Add real accounts/auth and a server DB (Postgres) for multi-user memory. Currently prefs/checkpoints are local SQLite files keyed by an unauthenticated user label.
4. [medium] Add second jobs source in parallel and merge. Watch RapidAPI/JSearch quota.
5. [large] Deploy config — `Dockerfile` + `render.yaml` exist but I haven't actually pushed to Render. Needs env vars set in dashboard.

When you change state or schemas, update: `tests/test_graph.py`, `scripts/make_samples.py`, and this file. Keep README honest about what works.

## Style rules for this repo

- NEVER read, open, print, grep, or copy any `.env` file (in this folder or any parent folder) or any API key/secret. Keys are user-managed; the app loads them at runtime. Do not verify keys by inspecting env files.
- Keep it plain. No fancy abstractions. One function per node, keep prompts in `llm.py` not scattered.
- Don't add dependencies without asking — Streamlit + LangGraph already heavy.
- Sample briefs must trace to postings: every insight needs `posting_count`. No invented employers.
- Write like a human in docs. Short sentences. Say what broke.
