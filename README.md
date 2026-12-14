# Talent Market Scout

I built this for answering the same three questions I kept hearing from hiring folks: how competitive is this role here, what should we pay, and what should the JD actually say. You give it a role + location, it asks when you're vague, pulls real postings, and hands back a short brief with numbers you can trace.

No magic. Just LangGraph + a jobs API + some counting.

## What it does

- Takes `role, location` (e.g. `Data Analyst, Bangalore`)
- Pauses if that's vague (`Engineer, Texas` → asks 1-3 questions), resumes where it left off
- Shows you the search plan before fetching — you can approve or edit it
- Fetches postings (JSearch via RapidAPI if you have a key, else Arbeitnow, else local sample data so it never crashes)
- Retries up to 2x with a broader search if it finds too little
- Analyzes in parallel batches, merges skills/pay/employers
- Outputs JSON + Markdown brief with confidence tags and an outlook (Favourable / Competitive / Hard to fill)

Samples are in `samples/` — one clear run, one ambiguous run. Each has the full brief (executive summary, skills/compensation tables, recommendations, risks), the questions asked, and `postings.json` so every number can be traced. They're generated offline from a deterministic JD-realistic sample dataset (fictional employers, labelled as such in the brief) so they stay stable without API keys; re-run `python scripts/make_samples.py` to regenerate, or run live with a JSearch key for real adverts.

## Jobs API used

JSearch (via RapidAPI) is primary. Subscribe to JSearch on rapidapi.com, copy the `X-RapidAPI-Key`, and put it in `.env`:
```
JSEARCH_API_KEY=xxx
# RAPIDAPI_KEY=xxx also works
# JSEARCH_COUNTRY=us   # optional — country is inferred from the location otherwise
```
Pagination is cursor-based: each page (~10 postings) consumes one RapidAPI credit, so the app fetches one page at a time and stops as soon as it has your target. Target maps directly to pages at 10 jobs/page: 20 postings = 2 pages, up to the app's maximum target of 200 postings = 20 pages (JSearch's limit). Broadening retries spend more credits, and the brief's run notes say how many postings were dropped for wrong location or wrong role. `date_posted=month` keeps the brief to the last 30 days. JSearch returns salary fields on some postings (with period, e.g. HOUR/YEAR); when those are null, pay is recovered from description text (e.g. ₹ LPA ranges), and disclosure rates are reported honestly when it's absent.
If those are empty it falls back to Arbeitnow (`job-board-api`, no key needed). That API is remote-heavy and junior-skewed, so I note the bias in the brief. If both fail (offline, rate limit), it uses a seeded mock so the graph still completes — the brief says so explicitly in run notes. I did this because I wanted `pytest` and the sample script to work without keys.

## Setup

Tested on Python 3.11+. LangGraph 1.x dropped 3.10, so 3.10 no longer works. My conda here is 3.13, Dockerfile uses 3.11-slim. Verified Dec 2026 on langgraph 1.3.3 / langchain-core 1.9.4.

```bash
pip install -r requirements.txt
cp .env.example .env
# fill OPENAI_API_KEY if you have one — without it, heuristic mode runs (still works, just dumber)
python -m src.scout.cli --role "Data Analyst" --location "Bangalore"
python -m src.scout.cli --role "Engineer" --location "Texas"
streamlit run app/streamlit_app.py
pytest -q
python scripts/make_samples.py
```

I used GROQ as default because it's available for developers. Any OpenAI chat model works. Anthropic also works if you set `ANTHROPIC_API_KEY` instead, and Groq works with `GROQ_API_KEY` (free at console.groq.com, default model `llama-3.3-70b-versatile` — the web UI has a sidebar to paste keys and pick provider without touching `.env`). Set `LLM_MODEL` to change it, or `LLM_PROVIDER=groq` to force Groq.

Deploy: there's a `Dockerfile` and `render.yaml`. I ran it locally with Streamlit; on Render/Streamlit Cloud just set the same env vars. Live link: add yours after deploying (I left it out — didn't want to push a dead URL).

## Rate limits, quirks

- JSearch/RapidAPI: quota depends on your plan (free tier is limited) and **each page (~10 postings) costs one credit**. The app paginates by cursor, stops at your target, retries once on 429/5xx, and broadening retries (up to 2) spend extra credits — that's deliberate, and noted in the brief's run notes.
- Arbeitnow: single endpoint, no paging. I filter locally by keywords, so counts are rough. Fine for demo, don't quote it to a client.
- LLM structured output sometimes comes back malformed (extra prose around JSON). I retry once with fallback model, then fall back to rule-based counting. That path gets hit a lot without keys — by design.

## Design trade-offs (honest version)

- Short-term memory (pauses) uses a SQLite checkpointer and long-term preferences (currency, seniority, work pattern) persist in a local SQLite file under `.runs/` — both survive restarts, no server needed. There are no accounts: a user id is just a label (CLI `--user-id`, an optional web profile name, or an anonymous browser-session id), so prefs recall is a convenience, not identity. Real multi-user use needs auth + Postgres, which I didn't build.
- Skills are ~40 hardcoded tokens with alias merging (Postgres→PostgreSQL etc). Fast and testable, misses niche skills. LLM extraction would be better when you have budget.
- Salary normalization is naive (hourly×2080). Misses part-time. I left a TODO in `AGENTS.md`.
- The model-bound tool call is real (`bind_tools`), but if no LLM key I call the `@tool` directly. Same function, just no model in the middle. Keeps offline runs working.
- Batch size 50, `Send` fan-out. Over 200 postings you get 5+ parallel workers. Merging is just counters + medians — simple, but traceable.

## Known limitations

- Small towns / niche roles often return <10 postings. It still writes a brief but flags Low confidence. That's intentional.
- Currency mixing (USD + INR in one search) — I take the first seen currency and note it. Needs a proper FX step.
- The plan-approval pause can feel annoying for clear requests. I kept it because the spec asked for two pauses; `--auto-approve` skips it in CLI.

## Repo

- `src/scout/graph.py` — start here
- `AGENTS.md` — notes for anyone (or any agent) continuing this
- `WRITEUP.md` — one-pager on architecture and what breaks
