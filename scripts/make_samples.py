"""Regenerate samples/ deterministically (offline, no API keys needed).

Uses SCOUT_FORCE_MOCK so the sample dataset is stable and reproducible.
The dataset is JD-realistic (full descriptions, weighted skills, ~65% pay
disclosure) but companies/adverts are fictional sample data — that is
labelled in every brief's risks/run notes. For client-facing numbers,
remove the force-mock flag and run with a JSearch (RapidAPI) key instead.
"""
import json, os, sys
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
os.environ["SCOUT_FORCE_MOCK"] = "1"
for _k in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY", "GROQ_API_KEY", "JSEARCH_API_KEY", "RAPIDAPI_KEY"):
    os.environ.pop(_k, None)

from src.scout.cli import run


def _dump(path, data):
    with open(path, "w", encoding="utf-8") as f:
        if isinstance(data, str):
            f.write(data)
        else:
            json.dump(data, f, indent=2, ensure_ascii=False)


def save(name, role, location, answer_map):
    print(f"\n=== {name}: {role} / {location} ===")
    res = run(role, location, auto_approve=True, answer_map=answer_map)
    d = os.path.join("samples", name)
    os.makedirs(d, exist_ok=True)
    _dump(os.path.join(d, "input.json"), {"role": role, "location": location, "answers": answer_map,
                                          "dataset": "deterministic sample fixture (SCOUT_FORCE_MOCK=1)"})
    _dump(os.path.join(d, "questions.json"), {"questions": res["questions"], "answers": res["answers"]})
    _dump(os.path.join(d, "brief.json"), res["brief_json"])
    _dump(os.path.join(d, "brief.md"), res["brief_markdown"])
    _dump(os.path.join(d, "postings.json"), res["postings"])
    print(f"wrote {d}/brief.json ({res['brief_json'].get('postings_analyzed')} postings, "
          f"{len(res['postings'])} in postings.json)")


if __name__ == "__main__":
    save("clear_request", "Data Analyst", "Bangalore", {})
    save("ambiguous_request", "Engineer", "Texas",
         {"q0": "Software engineering", "q1": "Mid-level (3-5 years)", "q2": "Austin, hybrid (2-3 days in office)"})
