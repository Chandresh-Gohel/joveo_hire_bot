"""Keep tests hermetic: never call real LLMs or jobs APIs in the suite.

Empty strings (not deletes) so python-dotenv's load_dotenv() in llm.py
cannot re-populate real keys from a developer's local .env.
Individual tests that need a provider set keys explicitly via monkeypatch.
"""
import os

for _k in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY", "GROQ_API_KEY", "GOOGLE_API_KEY",
           "JSEARCH_API_KEY", "RAPIDAPI_KEY"):
    os.environ[_k] = ""
os.environ["SCOUT_FORCE_MOCK"] = "1"
os.environ["LLM_PROVIDER"] = "auto"
