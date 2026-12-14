# Sample runs

Two end-to-end runs, regenerated with `python scripts/make_samples.py`.

| Folder | Request | What it shows |
|---|---|---|
| `clear_request/` | Data Analyst, Bangalore | No clarifying pause. Straight to plan review, fetch, analysis and brief. |
| `ambiguous_request/` | Engineer, Texas | Clarifying pause (specialism, seniority, city/work pattern), then plan review, then brief. |

Each folder contains:

- `input.json` — role, location and any pre-supplied answers
- `questions.json` — questions the agent asked and the answers it received
- `postings.json` — the postings behind the brief, so every number can be traced
- `brief.json` — structured brief (Pydantic `MarketBrief`)
- `brief.md` — the same brief as a client-readable document

**Important:** samples are generated offline with `SCOUT_FORCE_MOCK=1`, so the
postings are a deterministic, JD-realistic sample dataset with fictional
employers — not live adverts. That is stated in each brief under
*Risks and caveats*. It keeps the samples stable and reproducible without API
keys. For a client-facing brief, unset that flag and add a JSearch (RapidAPI) key in `.env`;
the graph, analysis and brief format are identical on live data.
