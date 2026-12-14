import os, sys
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from src.scout.analyze import analyze_batch, merge_batches, extract_skills, normalize_salary, clean_text


def _p(title="Data Analyst", desc="SQL Python", **kw):
    d = {"title": title, "company": "Acme", "location": "Bangalore", "description": desc,
         "salary_min": None, "salary_max": None, "currency": "INR", "posted_at": ""}
    d.update(kw)
    return d


def test_html_and_entities_stripped_before_skill_matching():
    p = _p(desc="<p>Strong <b>SQL</b> &amp; PostgreSQL, PowerBI dashboards</p>")
    skills = extract_skills(p)
    assert "SQL" in skills and "PostgreSQL" in skills and "Power BI" in skills
    assert clean_text("<p>A &amp; B</p>") == "a & b"


def test_alias_merged_and_counted_once_per_posting():
    batch = analyze_batch([_p(desc="Postgres, PostgreSQL and postgres again")])
    assert batch["skills"]["PostgreSQL"] == 1


def test_single_letter_skill_not_matched_inside_words():
    batch = analyze_batch([_p(desc="reporting, writing and stakeholder work")])
    assert "R" not in batch["skills"]


def test_salary_hourly_monthly_annual_and_bad_values():
    assert normalize_salary(50, "hourly") == 50 * 2080
    assert normalize_salary(5000, "monthly") == 60000
    assert normalize_salary(90000, "annual") == 90000
    assert normalize_salary(None) is None
    assert normalize_salary(0) is None and normalize_salary(-5) is None and normalize_salary("x") is None


def test_salary_midpoint_inverted_range_and_min_only():
    batch = analyze_batch([
        _p(salary_min=120000, salary_max=100000),  # inverted -> swapped
        _p(salary_min=80000, salary_max=None),
        _p(salary_min=None, salary_max=None),
        _p(salary_min=40, salary_max=50, salary_period="hourly"),
    ])
    s = merge_batches([batch], 4)
    assert s["comp"]["posting_count"] == 3
    assert s["comp"]["disclosure_rate"] == 0.75
    assert s["comp"]["median"] > 80000


def test_empty_and_missing_fields_do_not_crash():
    s = merge_batches([analyze_batch([])], 0)
    assert s["comp"]["median"] is None and s["top_skills"] == []
    s2 = merge_batches([analyze_batch([{}])], 1)
    assert s2["comp"]["posting_count"] == 0


def test_merge_over_200_postings_in_batches():
    postings = [_p(title=f"Data Analyst {i%3}", desc="SQL Python Excel Power BI",
                   salary_min=800000, salary_max=1000000, company=f"C{i%7}") for i in range(230)]
    summaries = [analyze_batch(postings[i:i+50]) for i in range(0, 230, 50)]
    assert len(summaries) == 5
    merged = merge_batches(summaries, 230)
    assert merged["skills"]["SQL"] == 230 and merged["comp"]["posting_count"] == 230
    assert merged["titles"] and sum(merged["employers"].values()) == 230


def test_work_mode_seniority_and_recency_extracted():
    from datetime import date, timedelta
    recent = (date.today() - timedelta(days=2)).isoformat()
    batch = analyze_batch([_p(title="Senior Data Analyst", desc="Hybrid role, SQL", posted_at=recent)])
    assert batch["seniority"].get("Senior") == 1
    assert batch["work_modes"].get("Hybrid") == 1
    assert batch["recent"]["last_7d"] == 1 and batch["recent"]["dated"] == 1
