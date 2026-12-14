# Talent Market Brief — Data Analyst in Bangalore

## Executive summary

For Data Analyst in Bangalore, we analysed 40 relevant postings from 8 employers. The hiring outlook is competitive: 40 live postings across 8 employers means candidates have options; pay, title accuracy and advert quality will decide response. Advertised pay centres on INR 1,045,498 per year (middle 50%: INR 838,818–INR 1,307,036), based on the 65% of postings that disclose salary. Employers are consistently asking for SQL, Python, Excel, Power BI; the JD should lead with those and use the title 'Data Analyst'.

**Hiring outlook: Competitive** — 40 live postings across 8 employers means candidates have options; pay, title accuracy and advert quality will decide response.

## At a glance

| Item | Detail |
|---|---|
| Postings analysed | 40 |
| Employers seen | 8 |
| Suggested job title | Data Analyst |
| Salary band (middle 50%) | INR 838,818–INR 1,307,036 per year (median INR 1,045,498) |
| Pay disclosure | 65% of postings (26 with pay) |
| Lead skills | SQL, Python, Excel, Power BI, Communication |

## Key insights

- **[High]** Demand: 40 relevant postings across 8 employers for Data Analyst in Bangalore. 14 were posted in the last 7 days and 40 in the last 30 days, so this is current demand, not stale inventory. *(evidence: 40 postings — 40 postings in scope)*
- **[High]** Skills: SQL appears in 34 of 40 postings (85%). This is a core requirement — put it in the first three bullet points of the JD and screen for it early. *(evidence: 34 postings — seen in 34/40 postings (85%))*
- **[High]** Skills: Python appears in 28 of 40 postings (70%). This is a core requirement — put it in the first three bullet points of the JD and screen for it early. *(evidence: 28 postings — seen in 28/40 postings (70%))*
- **[High]** Skills: Excel appears in 27 of 40 postings (68%). This is a core requirement — put it in the first three bullet points of the JD and screen for it early. *(evidence: 27 postings — seen in 27/40 postings (68%))*
- **[High]** Compensation: median advertised pay is INR 1,045,498 per year across the 26 postings that disclose pay (65% disclosure). The middle 50% sit between INR 838,818 and INR 1,307,036; offers below the median are likely to lose candidates who are comparing live adverts. *(evidence: 26 postings — seen in 26/40 postings (65%))*
- **[Medium]** Competition: the most active advertisers are TravelNest India, ShopKart Retail, FinEdge Payments. Together they account for 17 of 40 postings (42%), so competition is concentrated — expect overlap in candidate pools. *(evidence: 40 postings — employer concentration)*
- **[Medium]** Working pattern: Hybrid 22, On-Site 12, Remote 6 (of postings that state a pattern). Match this in the advert or call out explicitly why yours differs. *(evidence: 40 postings — work-mode mentions)*
- **[Medium]** Title usage: employers most often advertise this as Data Analyst, Senior Data Analyst, Business Data Analyst. Using the dominant title improves search matching on job boards. *(evidence: 40 postings — title frequency)*

## Skills employers are asking for

| Skill | Postings | Share of postings | Confidence |
|---|---:|---:|---|
| SQL | 34 | 85% | High |
| Python | 28 | 70% | High |
| Excel | 27 | 68% | High |
| Power BI | 25 | 62% | High |
| Communication | 24 | 60% | High |
| Statistics | 17 | 42% | High |
| Stakeholder Management | 16 | 40% | High |
| Tableau | 14 | 35% | Medium |

Skills are counted once per posting, with spelling variants merged (for example Postgres / PostgreSQL).

## Compensation

- Median advertised pay: **INR 1,045,498** per year
- Middle 50%: INR 838,818 – INR 1,307,036
- Based on 26 postings with pay (65% disclosure). Disclosure is high enough to use as an advert anchor.

## Who else is hiring

| Employer | Postings | Share |
|---|---:|---:|
| TravelNest India | 6 | 15% |
| ShopKart Retail | 6 | 15% |
| FinEdge Payments | 5 | 12% |
| LearnLoop Education | 5 | 12% |
| FleetIQ Logistics | 5 | 12% |

Recency: 14 postings from the last 7 days, 31 from the last 14 days, 40 from the last 30 days (of 40 dated postings).

Working patterns stated: Hybrid (22), On-Site (12), Remote (6).

## Recommendations

1. Advertise as 'Data Analyst' — this is the most-used title in the market sample, which helps job-board search matching.
2. Set the advertised band at INR 838,818–INR 1,307,036 per year (median INR 1,045,498). Aim at or above the median if the role is business-critical; the p75 level is the safer anchor for faster hiring.
3. Lead the JD with SQL, Python, Excel. Put them in the title-adjacent summary and first requirements bullets, and mirror the exact spellings used in postings.
4. Screen in two stages: must-haves (SQL, Python, Excel) at CV review, then validate depth with a practical exercise or structured questions — skill mentions in adverts show demand, not proficiency level.
5. State the working pattern plainly. The market norm in this sample is Hybrid; hiding it tends to cost applications.
6. Benchmark the advert against the most active employers (TravelNest India, ShopKart Retail, FinEdge Payments) — same candidate pool, so title, band and lead skills should compare favourably at a glance.
7. Expected difficulty: Competitive. 40 live postings across 8 employers means candidates have options; pay, title accuracy and advert quality will decide response.

## Risks and caveats

- This run uses the deterministic sample dataset for offline demonstration. Re-run with a live jobs API key before sharing numbers with a client.

## Evidence and run notes

- Postings analysed: 40
- Questions asked: none — the request was clear enough to proceed
- Method and assumptions:
  - fetch attempt 1: query='Data Analyst' in 'Bangalore' -> 40 raw, 40 after dedupe (direct tool call (no LLM key))
  - Jobs source(s): sample_fixture (40).
  - Jobs source: deterministic sample fixture (SCOUT_FORCE_MOCK or no live API reachable/keys set). Companies and adverts are illustrative sample data, not live client evidence — re-run with a JSearch (RapidAPI) key for a client-facing brief.
- Method: postings were deduplicated by title/company/location, split into batches for analysis, skills counted once per posting, and pay summarised as median and middle 50% where disclosed.

### Sample postings behind this brief (first 5 — illustrative sample data, not live adverts)

- Data Analyst — FinEdge Payments, Bangalore, Karnataka — 2026-12-10 (https://example.com/jobs/8517) [sample_fixture]
- Senior Data Analyst — LearnLoop Education, Bengaluru (Hybrid) — 2026-12-12 (https://example.com/jobs/86526) [sample_fixture]
- Business Data Analyst — AgriSense Technologies, Bangalore - Whitefield — 2026-12-06 (https://example.com/jobs/33025) [sample_fixture]
- Data Analyst — MediKart Health, Bangalore - Koramangala — 2026-12-01 (https://example.com/jobs/27591) [sample_fixture]
- Analytics Associate — FleetIQ Logistics, Bangalore, Karnataka — 2026-11-25 (https://example.com/jobs/22459) [sample_fixture]