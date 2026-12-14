# Write-up: Talent Market Scout

## Architecture

State first. `ScoutState` (TypedDict) holds the request (role, location, seniority, work pattern, currency, target count), clarification Q&A, the search plan, postings, fetch attempt, batch summaries, and the final brief. Accumulating lists use reducers (`operator.add`); everything else is overwritten per node. I kept it flat so I can explain every field — no nested blobs except `details` and `search_plan`.

Graph:
`intake → check_clarity → [ask_clarify | make_plan] → review_plan → fetch → check_volume → [broaden → fetch | fanout(Send) → analyze_one ×N → write_brief]`

- `check_clarity` routes clarify vs skip (LLM, heuristic fallback). `check_volume` routes retry vs continue: enough means ≥80% of the user's target, max 2 broadening retries. The target is a cap, not a floor — asking for 10 postings analyses at most 10.
- Jobs tool: `search_jobs` is a LangChain `@tool`, bound via `model.bind_tools(TOOLS)` in `fetch`; without an LLM key the same tool is called directly. The primary source is JSearch on RapidAPI (`/search-v2`; the old `/search` 404s). Parameters follow the docs: query carries title + location ("Data Analyst jobs in India"), `country` is the 2-letter code, `num_pages` maps to the target at ~10 jobs per page (1–20, one credit per page), `cursor` continues when a response comes back short, `date_posted=month`, and `language` is left empty unless configured. Country is inferred from the location, and a bare country code passed as a location ("in") is expanded before it can poison the query.
- What comes back is filtered before it counts as evidence: location (a Bangalore brief drops Gurgaon and London, keeps Bengaluru and India-remote), role (a front-end query drops backend/data titles, however good their descriptions look), seniority and work pattern (a Junior request drops Senior/Lead/Principal titles), then deduplication. Dropped counts and API errors are written into the brief's run notes — filtering is visible, not silent.
- Analysis: `fanout` chunks postings into 50s and returns `Send` calls; each worker counts skills once per posting (aliases merged, HTML stripped) and salary stats, then `write_brief` merges counters and medians. JSearch's structured salary fields are usually null and occasionally empty strings, so pay is also recovered from description text (₹ LPA ranges, monthly stipends, $k bands) with guards against parsing "2–6 years experience" as money.
- Structured output: `model.with_structured_output(MarketBrief)`, one retry with a fallback model (OpenAI, Anthropic, or Groq — `openai/gpt-oss-120b` included), then a rule-based builder. Whichever path produced the brief, the evidence sections (skills, pay, employers, counts) are overwritten with the counted values, so no number in the brief is LLM-invented. Pydantic is the gate throughout.

## Human-in-the-loop

Two pauses, both `interrupt()` + `Command(resume=...)`:

1. Clarify: payload `{"type":"clarify","questions":[...]}`. Resume with `{question: answer}`. Answers fold into state and details (seniority/work-mode sniffing). Vague answers continue with an explicit caveat rather than blocking.
2. Plan review: payload `{"type":"plan_review","plan":{...}}`. Resume with `{"approved":bool,"plan":{...},"feedback":str}`. One button in the UI — whatever is in the fields (titles, location, target, seniority, work pattern) is what gets fetched; there is no separate save step.

Memory is two-tier and now durable. Short-term: a SQLite checkpointer (`SqliteSaver`, in `.runs/`), so a run paused at a question survives an app restart and resumes on the same thread. Long-term: preferences (currency, seniority, work pattern, last role/location) persist in a local SQLite file, keyed by user id. There are no accounts — the id is an unauthenticated label (CLI `--user-id`, an optional web profile name, or an anonymous browser-session id), recalled only to fill gaps and shown in the plan review before use. Anyone sharing the label shares the prefs; real multi-user memory needs auth plus a server database, which I did not build.

## Failure modes (what actually goes wrong)

Each of these was hit during development, not imagined:

- The LLM tool-caller passed `"in"` as the location ("Data Analyst in in") and titles it preferred over the plan. Canonicalisation and title filters contain this, but model-chosen arguments are still the least predictable part of the fetch.
- JSearch returns empty strings instead of null salary fields; `float('')` killed every fetch until empty values were treated as missing everywhere. Pay disclosure stays low (~7% on a real Bangalore run) even with description parsing, so most salary bands rest on few postings and are flagged as such.
- A salary range that survives parsing can still be wrong (monthly vs annual ambiguity, part-time treated as ×2080 full-time equivalent). The brief reports the disclosure rate alongside every band so a weak band looks weak.
- Vague answers ("not sure") keep the search generic and the outlook directional. I capped clarification at one round to keep the flow short.
- Niche requests and strict filters (Junior + small city) can end with 0–4 postings after two broadens. The agent writes that brief honestly — thin and Low confidence — rather than padding with irrelevant or invented postings.
- Rate limits: RapidAPI quota is per page and the free tier is small; broadening retries spend more credits. 429s retry once, then degrade to fallback/empty with the reason in run notes. Groq's daily model limit bit the same way during testing — direct tool calls kept the run alive.
- Skill extraction is a fixed vocabulary with aliases. Counts are correct for what it knows and blind to anything outside it.

## What's next (with more time)

1. Real accounts (auth) plus Postgres for checkpointer and preferences, replacing label-keyed local SQLite.
2. LLM-based skill extraction under the same count-once-per-posting contract, keeping the vocabulary counter as fallback and cross-check.
3. Salary handling with explicit period/currency detection and FX conversion, instead of first-currency-wins.
4. An evaluation set — 20 role/location pairs with known-good outcomes, run on every change — so filter and prompt changes are measured, not vibes.
5. A second live source fetched in parallel for coverage, weighed against the extra quota cost.
