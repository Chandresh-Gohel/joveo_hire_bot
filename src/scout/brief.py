"""Rule-based brief builder (fallback when LLM missing/malformed) + Markdown renderer."""
from __future__ import annotations
import re
from collections import Counter
from src.scout.schemas import (MarketBrief, Insight, Compensation, SkillStat,
                               EmployerStat, DemandStats, SamplePosting)

_LOCATION_CURRENCY = [
    (("bangalore", "bengaluru", "india", "mumbai", "delhi", "hyderabad", "pune", "chennai", "kolkata"), "INR"),
    (("texas", "austin", "dallas", "houston", "united states", "usa", "us", "new york", "california", "seattle"), "USD"),
    (("london", "united kingdom", "uk", "england"), "GBP"),
    (("berlin", "germany", "munich", "europe", "amsterdam", "dublin"), "EUR"),
    (("toronto", "canada", "vancouver"), "CAD"),
    (("sydney", "australia", "melbourne"), "AUD"),
    (("singapore",), "SGD"), (("dubai", "uae"), "AED"),
]


def infer_currency(location: str, postings: list[dict]) -> tuple[str, bool]:
    """Posting currency first; otherwise infer from location. Second value = inferred."""
    for p in postings:
        if p.get("currency"):
            return str(p["currency"]).upper(), False
    loc = (location or "").strip().lower()
    _CODE_CURRENCY = {"in": "INR", "us": "USD", "gb": "GBP", "de": "EUR", "nl": "EUR", "ie": "EUR",
                      "fr": "EUR", "es": "EUR", "sg": "SGD", "ae": "AED", "ca": "CAD", "au": "AUD"}
    if loc in _CODE_CURRENCY:
        return _CODE_CURRENCY[loc], True
    for keys, curr in _LOCATION_CURRENCY:
        if any(k in loc for k in keys):
            return curr, True
    return "USD", True


def _conf(count: int, total: int) -> tuple[str, str]:
    if total == 0 or count == 0:
        return "Low", "no postings behind it"
    share = count / max(1, total)
    if count >= 15 and share >= 0.3:
        return "High", f"seen in {count}/{total} postings ({share:.0%})"
    if count >= 5 or share >= 0.25:
        return "Medium", f"seen in {count}/{total} postings ({share:.0%})"
    return "Low", f"only {count}/{total} postings ({share:.0%})"


def _fmt_money(value, currency: str) -> str:
    if value is None:
        return "not disclosed"
    return f"{currency} {float(value):,.0f}"


def build_brief_rule_based(role, location, postings, merged, questions_asked, answers_given, assumptions, fetch_notes=None) -> MarketBrief:
    total = len(postings)
    skills: dict = merged.get("skills", {})
    comp_d: dict = merged.get("comp", {})
    top_skills: list = merged.get("top_skills", [])[:6]
    top_employers: list = merged.get("top_employers", [])[:5]
    employers_d: dict = merged.get("employers", {})
    titles_d: dict = merged.get("titles", {})
    recent: dict = merged.get("recent", {})
    work_modes: dict = merged.get("work_modes", {})
    seniority: dict = merged.get("seniority", {})

    currency, currency_inferred = infer_currency(location, postings)
    comp = Compensation(
        currency=currency, period="annual",
        median=comp_d.get("median"), p25=comp_d.get("p25"), p75=comp_d.get("p75"),
        disclosure_rate=round(float(comp_d.get("disclosure_rate", 0.0)), 2),
        posting_count=int(comp_d.get("posting_count", 0)),
    )
    skills_breakdown = []
    for s in merged.get("top_skills", [])[:8]:
        cnt = int(skills.get(s, 0))
        c, _ = _conf(cnt, total)
        skills_breakdown.append(SkillStat(skill=s, posting_count=cnt,
                                          share=round(cnt / total, 3) if total else 0.0, confidence=c))
    employer_breakdown = [EmployerStat(employer=e, posting_count=int(employers_d.get(e, 0)),
                                       share=round(int(employers_d.get(e, 0)) / total, 3) if total else 0.0)
                          for e in top_employers]
    demand = DemandStats(total_postings=total, unique_employers=len(employers_d),
                         posted_last_7d=int(recent.get("last_7d", 0)), posted_last_14d=int(recent.get("last_14d", 0)),
                         posted_last_30d=int(recent.get("last_30d", 0)), dated_postings=int(recent.get("dated", 0)),
                         work_modes=work_modes, seniority_mix=seniority,
                         top_titles=merged.get("top_titles", [])[:5])

    # Most common real title wins — not whatever posting happened to be first.
    recommended_title = Counter({k: v for k, v in titles_d.items()}).most_common(1)
    recommended_title = recommended_title[0][0] if recommended_title else role

    insights: list[Insight] = []
    c, r = ("High", f"{total} postings in scope") if total >= 20 else (("Medium", f"only {total} postings") if total >= 8 else ("Low", f"thin sample ({total})"))
    recency_txt = ""
    if demand.dated_postings:
        recency_txt = (f" {demand.posted_last_7d} were posted in the last 7 days and "
                       f"{demand.posted_last_30d} in the last 30 days, so this is current demand, not stale inventory.")
    elif total:
        recency_txt = " Posting dates were not consistently available from the source, so recency should be treated with caution."
    insights.append(Insight(
        text=f"Demand: {total} relevant postings across {demand.unique_employers} employers for {role} in {location}.{recency_txt}",
        confidence=c, posting_count=total, reason=r))
    for s in top_skills[:3]:
        cnt = skills.get(s, 0)
        c2, r2 = _conf(cnt, total)
        share_txt = f"{cnt/total:.0%}" if total else "0%"
        insights.append(Insight(
            text=f"Skills: {s} appears in {cnt} of {total} postings ({share_txt}). "
                 f"{'This is a core requirement — put it in the first three bullet points of the JD and screen for it early.' if c2 == 'High' else 'Worth listing, but do not make it a hard filter without checking the fuller breakdown below.'}",
            confidence=c2, posting_count=cnt, reason=r2))
    if comp.median:
        c3, r3 = _conf(comp.posting_count, total)
        insights.append(Insight(
            text=(f"Compensation: median advertised pay is {_fmt_money(comp.median, currency)} per year across the "
                  f"{comp.posting_count} postings that disclose pay ({comp.disclosure_rate:.0%} disclosure). The middle 50% "
                  f"sit between {_fmt_money(comp.p25, currency)} and {_fmt_money(comp.p75, currency)}; offers below the median "
                  f"are likely to lose candidates who are comparing live adverts."),
            confidence=c3, posting_count=comp.posting_count, reason=r3))
    else:
        insights.append(Insight(
            text=("Compensation: none of the analysed postings disclose a usable salary. Do not anchor the band to these adverts — "
                  "benchmark from internal bands or candidate expectations at first screen, and consider disclosing a band in the advert to stand out."),
            confidence="Low", posting_count=0, reason="no salary fields in source data"))
    if top_employers and total:
        top_n = sum(int(employers_d.get(e, 0)) for e in top_employers[:3])
        insights.append(Insight(
            text=(f"Competition: the most active advertisers are {', '.join(top_employers[:3])}. Together they account for "
                  f"{top_n} of {total} postings ({top_n/total:.0%}), {'so competition is concentrated — expect overlap in candidate pools.' if top_n/total >= 0.3 else 'so demand is spread across employers rather than dominated by one hirer.'}"),
            confidence="Medium" if total >= 10 else "Low", posting_count=total, reason="employer concentration"))
    if work_modes:
        mode_txt = ", ".join(f"{k} {v}" for k, v in sorted(work_modes.items(), key=lambda x: -x[1])[:3])
        insights.append(Insight(text=f"Working pattern: {mode_txt} (of postings that state a pattern). Match this in the advert or call out explicitly why yours differs.",
                                confidence="Medium" if total >= 10 else "Low", posting_count=sum(work_modes.values()), reason="work-mode mentions"))
    if demand.top_titles:
        insights.append(Insight(text=f"Title usage: employers most often advertise this as {', '.join(demand.top_titles[:3])}. Using the dominant title improves search matching on job boards.",
                                confidence="Medium" if total >= 10 else "Low", posting_count=total, reason="title frequency"))

    if total >= 30:
        outlook, reason = "Competitive", f"{total} live postings across {demand.unique_employers} employers means candidates have options; pay, title accuracy and advert quality will decide response."
    elif total >= 12:
        outlook, reason = "Competitive", f"Steady demand ({total} postings). Not a scarce market, but not quiet either — a median-or-better offer and a clear JD should compete."
    elif total >= 5:
        outlook, reason = "Favourable", f"Only {total} comparable postings, so a well-priced, well-written advert faces limited direct competition."
    else:
        outlook, reason = "Hard to fill", f"Only {total} comparable postings found after broadening the search. Either the role is niche, the title differs in-market, or supply is genuinely thin — expect a longer time-to-hire."

    salary_band = "Not disclosed in source postings — set from internal band and validate at first screen"
    if comp.median and comp.p25 and comp.p75:
        salary_band = f"{_fmt_money(comp.p25, currency)}–{_fmt_money(comp.p75, currency)} per year (median {_fmt_money(comp.median, currency)})"

    summary = (
        f"For {role} in {location}, we analysed {total} relevant postings from {demand.unique_employers} employers. "
        f"The hiring outlook is {outlook.lower()}: {reason} "
        + (f"Advertised pay centres on {_fmt_money(comp.median, currency)} per year (middle 50%: {_fmt_money(comp.p25, currency)}–{_fmt_money(comp.p75, currency)}), based on the {comp.disclosure_rate:.0%} of postings that disclose salary. "
           if comp.median else "Salary is not disclosed in the source postings, so pay competitiveness cannot be judged from adverts alone. ")
        + (f"Employers are consistently asking for {', '.join(top_skills[:4])}; the JD should lead with those and use the title '{recommended_title}'."
           if top_skills else "Skill signals were weak in the available descriptions, so validate requirements with the hiring manager before advertising.")
    )

    lead = ", ".join(top_skills[:3]) if top_skills else "the hiring manager's validated must-haves"
    recommendations = [
        f"Advertise as '{recommended_title}' — this is the most-used title in the market sample, which helps job-board search matching.",
        f"Set the advertised band at {salary_band}. {'Aim at or above the median if the role is business-critical; the p75 level is the safer anchor for faster hiring.' if comp.median else 'Disclosing any band is likely to differentiate the advert, since competitors here do not.'}",
        f"Lead the JD with {lead}. Put them in the title-adjacent summary and first requirements bullets, and mirror the exact spellings used in postings.",
        f"Screen in two stages: must-haves ({lead}) at CV review, then validate depth with a practical exercise or structured questions — skill mentions in adverts show demand, not proficiency level.",
    ]
    if demand.work_modes:
        main_mode = max(work_modes, key=work_modes.get)
        recommendations.append(f"State the working pattern plainly. The market norm in this sample is {main_mode}; hiding it tends to cost applications.")
    if top_employers:
        recommendations.append(f"Benchmark the advert against the most active employers ({', '.join(top_employers[:3])}) — same candidate pool, so title, band and lead skills should compare favourably at a glance.")
    recommendations.append(f"Expected difficulty: {outlook}. {reason}")

    risks = []
    if total < 20:
        risks.append(f"Small sample ({total} postings even after broadening). Percentages can move sharply if a few postings are added or removed — treat this brief as directional, not definitive.")
    if comp.disclosure_rate < 0.4:
        risks.append(f"Only {comp.disclosure_rate:.0%} of postings disclose pay, so the salary view may be biased toward employers willing to publish bands.")
    if currency_inferred:
        risks.append(f"Currency ({currency}) was inferred from the location because postings did not carry a consistent currency field.")
    if not demand.dated_postings and total:
        risks.append("Posting dates were missing for much of the sample, so freshness of demand could not be fully verified.")
    blob = " ".join(assumptions or []).lower()
    if "mock" in blob or "sample fixture" in blob:
        risks.append("This run uses the deterministic sample dataset for offline demonstration. Re-run with a live jobs API key before sharing numbers with a client.")
    if "vague" in blob:
        risks.append("Clarifying answers were vague, so the search used a generic interpretation of the role. Confirm the specialism before advertising.")
    if "arbeitnow" in blob:
        risks.append("The fallback jobs source is remote-heavy and does not disclose salary, so location fit and pay evidence are weaker than the primary source.")
    if not risks:
        risks.append("No major caveats beyond normal sampling variation; still validate the band with live candidate data before offer stage.")

    notes = list(fetch_notes or [])
    def _fmt_posted(v):
        s = str(v or "")
        if s.isdigit() and int(s) > 1_000_000_000:  # epoch seconds from some boards
            from datetime import datetime, timezone
            try:
                ts = int(s) / 1000 if int(s) > 1_000_000_000_000 else int(s)
                return datetime.fromtimestamp(ts, tz=timezone.utc).date().isoformat()
            except Exception:
                return s
        return s[:10]
    samples = [SamplePosting(title=str(p.get("title", "")), company=str(p.get("company", "")),
                             location=str(p.get("location", "")), url=str(p.get("url", "")),
                             posted_at=_fmt_posted(p.get("posted_at", "")), source=str(p.get("source", ""))) for p in postings[:5]]
    return MarketBrief(
        role=role, location=location, summary=summary, insights=insights,
        recommended_title=recommended_title,
        salary_band=salary_band, top_skills=top_skills, compensation=comp,
        hiring_outlook=outlook, outlook_reason=reason,
        questions_asked=questions_asked, answers_given=answers_given,
        postings_analyzed=total, assumptions=list(assumptions or []) + notes, top_employers=top_employers,
        skills_breakdown=skills_breakdown, employer_breakdown=employer_breakdown, demand=demand,
        recommendations=recommendations, risks=risks, sample_postings=samples,
    )


def enrich_brief(brief: MarketBrief, rule: MarketBrief) -> MarketBrief:
    """Evidence sections always come from counted data, never LLM invention.

    The LLM may write the narrative (summary/insights/outlook), but skills,
    pay, employers, demand and sample postings are replaced with the
    rule-based counts so every number traces to a posting. Risks are merged
    so factual caveats (small sample, vague answers, sample data) survive.
    """
    data = brief.model_dump()
    fallback = rule.model_dump()
    for field in ("skills_breakdown", "employer_breakdown", "demand", "sample_postings",
                  "compensation", "top_employers", "top_skills", "salary_band", "recommended_title"):
        data[field] = fallback[field]
    if not data.get("recommendations"):
        data["recommendations"] = fallback["recommendations"]
    merged_risks = list(dict.fromkeys(list(fallback.get("risks") or []) + list(data.get("risks") or [])))
    data["risks"] = merged_risks
    # Run notes (questions, fetch attempts, source/filter diagnostics) are
    # factual — the LLM's own assumptions must not replace them.
    data["assumptions"] = list(fallback.get("assumptions") or [])
    data["postings_analyzed"] = rule.postings_analyzed
    return MarketBrief.model_validate(data)


def _money_cell(v, currency):
    return _fmt_money(v, currency) if v is not None else "—"


def brief_to_markdown(b: MarketBrief) -> str:
    curr = b.compensation.currency
    lines = [
        f"# Talent Market Brief — {b.role} in {b.location}", "",
        "## Executive summary", "", b.summary, "",
        f"**Hiring outlook: {b.hiring_outlook}** — {b.outlook_reason}", "",
        "## At a glance", "",
        "| Item | Detail |", "|---|---|",
        f"| Postings analysed | {b.postings_analyzed} |",
        f"| Employers seen | {b.demand.unique_employers} |",
        f"| Suggested job title | {b.recommended_title} |",
        f"| Salary band (middle 50%) | {b.salary_band} |",
        f"| Pay disclosure | {b.compensation.disclosure_rate:.0%} of postings ({b.compensation.posting_count} with pay) |",
        f"| Lead skills | {', '.join(b.top_skills[:5]) if b.top_skills else 'Not clear from sample'} |",
        "",
        "## Key insights", "",
    ]
    for ins in b.insights:
        lines.append(f"- **[{ins.confidence}]** {ins.text} *(evidence: {ins.posting_count} postings — {ins.reason})*")
    lines += ["", "## Skills employers are asking for", ""]
    if b.skills_breakdown:
        lines += ["| Skill | Postings | Share of postings | Confidence |", "|---|---:|---:|---|"]
        for s in b.skills_breakdown:
            lines.append(f"| {s.skill} | {s.posting_count} | {s.share:.0%} | {s.confidence} |")
        lines += ["", "Skills are counted once per posting, with spelling variants merged (for example Postgres / PostgreSQL)."]
    else:
        lines.append("Skill signals were too weak in the available descriptions to rank reliably.")
    lines += ["", "## Compensation", "",
              f"- Median advertised pay: **{_money_cell(b.compensation.median, curr)}** per year",
              f"- Middle 50%: {_money_cell(b.compensation.p25, curr)} – {_money_cell(b.compensation.p75, curr)}",
              f"- Based on {b.compensation.posting_count} postings with pay ({b.compensation.disclosure_rate:.0%} disclosure). "
              + ("Treat this as a guide only because disclosure is low." if b.compensation.disclosure_rate < 0.4 else "Disclosure is high enough to use as an advert anchor."),
              "", "## Who else is hiring", ""]
    if b.employer_breakdown:
        lines += ["| Employer | Postings | Share |", "|---|---:|---:|"]
        for e in b.employer_breakdown:
            lines.append(f"| {e.employer} | {e.posting_count} | {e.share:.0%} |")
    else:
        lines.append("Employer information was not available in the sample.")
    if b.demand.dated_postings:
        lines += ["", f"Recency: {b.demand.posted_last_7d} postings from the last 7 days, {b.demand.posted_last_14d} from the last 14 days, "
                      f"{b.demand.posted_last_30d} from the last 30 days (of {b.demand.dated_postings} dated postings)."]
    if b.demand.work_modes:
        lines += ["", "Working patterns stated: " + ", ".join(f"{k} ({v})" for k, v in sorted(b.demand.work_modes.items(), key=lambda x: -x[1])) + "."]
    lines += ["", "## Recommendations", ""]
    for i, rec in enumerate(b.recommendations, 1):
        lines.append(f"{i}. {rec}")
    lines += ["", "## Risks and caveats", ""]
    for risk in b.risks:
        lines.append(f"- {risk}")
    lines += ["", "## Evidence and run notes", "",
              f"- Postings analysed: {b.postings_analyzed}",
              f"- Questions asked: {'; '.join(b.questions_asked) if b.questions_asked else 'none — the request was clear enough to proceed'}"]
    if b.answers_given:
        lines.append("- Answers given:")
        for k, v in b.answers_given.items():
            lines.append(f"  - Q: {k}\n    A: {v if v else '(no answer — proceeded on assumption)'}")
    if b.assumptions:
        lines.append("- Method and assumptions:")
        for a in b.assumptions:
            lines.append(f"  - {a}")
    lines += ["- Method: postings were deduplicated by title/company/location, split into batches for analysis, "
              "skills counted once per posting, and pay summarised as median and middle 50% where disclosed."]
    if b.sample_postings:
        is_sample = any(p.source == "sample_fixture" for p in b.sample_postings)
        heading = ("### Sample postings behind this brief (first 5 — illustrative sample data, not live adverts)"
                   if is_sample else "### Sample postings behind this brief (first 5)")
        lines += ["", heading, ""]
        for p in b.sample_postings:
            suffix = f" — {p.posted_at}" if p.posted_at else ""
            link = f" ({p.url})" if p.url else ""
            src = f" [{p.source}]" if p.source else ""
            lines.append(f"- {p.title} — {p.company}, {p.location}{suffix}{link}{src}")
    return "\n".join(lines)
