import os, sys
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from src.scout.brief import build_brief_rule_based, brief_to_markdown, infer_currency
from src.scout.analyze import analyze_batch, merge_batches


def _brief(role="Data Analyst", location="Bangalore", postings=None, **kw):
    postings = postings if postings is not None else []
    merged = merge_batches([analyze_batch(postings)], len(postings))
    return build_brief_rule_based(role, location, postings, merged, kw.get("q", []), kw.get("a", {}), kw.get("assumptions", []))


def _posting(title="Data Analyst", company="Acme", salary=(800000, 1000000), desc="SQL Python Excel Power BI"):
    return {"title": title, "company": company, "location": "Bangalore", "description": desc,
            "salary_min": salary[0] if salary else None, "salary_max": salary[1] if salary else None,
            "currency": "INR", "posted_at": "2026-12-01", "url": "https://x/1"}


def test_proper_brief_has_all_real_world_sections():
    postings = [_posting(company=f"C{i%4}") for i in range(24)]
    b = _brief(postings=postings)
    md = brief_to_markdown(b)
    for section in ("## Executive summary", "## At a glance", "## Key insights",
                    "## Skills employers are asking for", "## Compensation",
                    "## Who else is hiring", "## Recommendations", "## Risks and caveats",
                    "## Evidence and run notes"):
        assert section in md, section
    assert b.skills_breakdown and b.skills_breakdown[0].share > 0
    assert b.recommendations and b.demand.total_postings == 24
    assert b.compensation.median == 900000


def test_recommended_title_is_most_common_not_first():
    postings = [_posting(title="Rare Title")] + [_posting() for _ in range(5)]
    assert _brief(postings=postings).recommended_title == "Data Analyst"


def test_currency_inferred_from_location_when_postings_silent():
    assert infer_currency("Austin, Texas", [{"currency": ""}])[0] == "USD"
    assert infer_currency("Bangalore", [{"currency": ""}])[0] == "INR"
    assert infer_currency("London", [{}])[0] == "GBP"
    assert infer_currency("Bangalore", [{"currency": "EUR"}])[0] == "EUR"  # explicit wins
    assert infer_currency("in", [])[0] == "INR"  # bare country code, not USD default
    assert infer_currency("us", [])[0] == "USD"


def test_empty_postings_brief_is_honest_not_crashy():
    b = _brief(postings=[])
    assert b.hiring_outlook == "Hard to fill" and b.postings_analyzed == 0
    assert "Not disclosed" in b.salary_band
    assert any("Small sample" in r for r in b.risks)
    assert "Salary" not in b.summary or "not disclosed" in b.summary


def test_outlook_thresholds_and_low_disclosure_risk_flagged():
    few = [_posting(salary=None) for _ in range(6)]
    b = _brief(postings=few)
    assert b.hiring_outlook == "Favourable"
    assert any("disclose pay" in r for r in b.risks)
    many = [_posting() for _ in range(35)]
    assert _brief(postings=many).hiring_outlook == "Competitive"


def test_every_insight_traces_to_a_count():
    b = _brief(postings=[_posting() for _ in range(10)])
    assert b.insights and all(i.posting_count >= 0 and i.reason for i in b.insights)
    assert all(0 <= s.share <= 1 for s in b.skills_breakdown)
