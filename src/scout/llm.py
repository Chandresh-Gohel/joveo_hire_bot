"""LLM picker + prompts + retry wrapper. Runs fine with no keys (heuristic mode)."""
from __future__ import annotations
import os
from pathlib import Path
from dotenv import load_dotenv

# Only the project folder's .env (repo root/.env). Never search parent
# directories — an env file at a drive root must not be picked up.
load_dotenv(Path(__file__).resolve().parents[2] / ".env")

from src.scout.schemas import MarketBrief

_model_cache = {}


def has_llm_key() -> bool:
    return bool(os.getenv("OPENAI_API_KEY") or os.getenv("ANTHROPIC_API_KEY")
                or os.getenv("GOOGLE_API_KEY") or os.getenv("GROQ_API_KEY"))


GROQ_DEFAULT_MODEL = "llama-3.3-70b-versatile"
GROQ_MODEL_HINTS = ("llama", "mixtral", "mistral", "gemma", "qwen", "deepseek", "groq", "gpt-oss", "openai/gpt-oss")


def _is_groq_model(name: str) -> bool:
    nl = (name or "").strip().lower()
    return nl.startswith(GROQ_MODEL_HINTS) or "groq" in nl


def _pick_provider(name: str) -> str:
    explicit = os.getenv("LLM_PROVIDER", "auto").strip().lower()
    if explicit in ("openai", "anthropic", "groq"):
        return explicit
    if _is_groq_model(name) and os.getenv("GROQ_API_KEY"):
        return "groq"
    if os.getenv("OPENAI_API_KEY"):
        return "openai"
    if os.getenv("ANTHROPIC_API_KEY"):
        return "anthropic"
    if os.getenv("GROQ_API_KEY"):
        return "groq"
    return "openai"  # default; get_chat_model returns None below when no key exists


def get_chat_model(name: str | None = None):
    """Return a chat model or None if no keys. No exception — caller falls back."""
    if name is None:
        name = os.getenv("LLM_MODEL", "gpt-4o-mini")
    provider = _pick_provider(name)
    key_fp = ""
    if provider == "groq":
        key_fp = (os.getenv("GROQ_API_KEY") or "")[-4:]
    elif provider == "openai":
        key_fp = (os.getenv("OPENAI_API_KEY") or "")[-4:]
    elif provider == "anthropic":
        key_fp = (os.getenv("ANTHROPIC_API_KEY") or "")[-4:]
    cache_key = f"{provider}:{name}:{key_fp}"
    if cache_key in _model_cache:
        return _model_cache[cache_key]
    try:
        if provider == "groq" and os.getenv("GROQ_API_KEY"):
            from langchain_groq import ChatGroq
            model_name = name if _is_groq_model(name) else os.getenv("GROQ_MODEL", GROQ_DEFAULT_MODEL)
            m = ChatGroq(model=model_name, temperature=0.2, max_retries=2, timeout=30)
            _model_cache[cache_key] = m
            return m
        if provider == "openai" and os.getenv("OPENAI_API_KEY"):
            from langchain_openai import ChatOpenAI
            m = ChatOpenAI(model=name, temperature=0.2, max_retries=2, timeout=30)
            _model_cache[cache_key] = m
            return m
        if provider == "anthropic" and os.getenv("ANTHROPIC_API_KEY"):
            from langchain_anthropic import ChatAnthropic
            m = ChatAnthropic(model="claude-3-5-haiku-latest", temperature=0.2, timeout=30)
            _model_cache[cache_key] = m
            return m
    except Exception:
        return None
    return None


AMBIGUOUS_ROLES = {"engineer", "developer", "manager", "consultant", "analyst", "designer", "associate"}
STATE_LIKE = {"texas", "california", "india", "usa", "uk", "germany"}


def heuristic_clarity(role: str, location: str, details: dict) -> tuple[bool, list[str]]:
    """Cheap check used when no LLM key, and as pre-filter before asking LLM."""
    r = (role or "").strip().lower()
    loc = (location or "").strip().lower()
    questions: list[str] = []
    # vague role: single generic word, no seniority/skill hint
    words = [w for w in r.split() if w]
    if len(words) <= 1 and r in AMBIGUOUS_ROLES:
        questions.append(f"'{role.strip()}' covers a few different jobs — which one do you mean (e.g. software vs civil vs mechanical for Engineer)?")
        questions.append("What seniority should I assume (junior / mid / senior)?")
    if loc in STATE_LIKE or loc in ("", "remote"):
        questions.append(f"'{location.strip()}' is broad — which city/area, or whole region? And remote, on-site, or hybrid?")
    questions = questions[:3]
    return (len(questions) > 0, questions)


def decide_clarity(role: str, location: str, details: dict) -> tuple[bool, list[str]]:
    """Returns (needs_clarification, questions). Tries LLM, falls back to heuristic."""
    need, qs = heuristic_clarity(role, location, details)
    llm = get_chat_model()
    if llm is None:
        return need, qs
    # If heuristic already says clear and role+location look specific, skip LLM call to save cost.
    if not need and len(role.split()) >= 2 and len(location.split()) >= 1 and location.lower() not in STATE_LIKE:
        return False, []
    try:
        from langchain_core.prompts import ChatPromptTemplate
        prompt = ChatPromptTemplate.from_messages([
            ("system", "You triage hiring requests. Reply with 1-3 short clarifying questions if role or location is ambiguous, else reply CLEAR. Be strict: single-word roles like 'Engineer' or state-level locations like 'Texas' are ambiguous."),
            ("human", "Role: {role}\nLocation: {location}\nDetails: {details}"),
        ])
        out = (prompt | llm).invoke({"role": role, "location": location, "details": str(details)})
        text = getattr(out, "content", str(out))
        if isinstance(text, list):  # some providers return blocks
            text = " ".join(str(b) for b in text)
        text = str(text).strip()
        if text.upper().startswith("CLEAR"):
            return False, []
        # parse questions: split lines, keep ? lines
        lines = [l.strip("-•* ").strip() for l in text.split("\n") if l.strip()]
        qlines = [l for l in lines if "?" in l][:3]
        return True, qlines or [text[:280]]
    except Exception:
        return need, qs


def build_plan(role: str, location: str, answers: dict, attempt: int = 0) -> dict:
    """Draft search plan. LLM if available, else simple variants + broaden on retry."""
    base_titles = [role]
    rl = role.lower()
    if "data analyst" in rl:
        base_titles = ["Data Analyst", "Business Data Analyst", "Senior Data Analyst", "Analytics Associate"]
    elif rl.strip() == "engineer":
        # after clarification answers may specify; keep generic + common branches
        spec = " ".join(answers.values()).lower()
        if "software" in spec:
            base_titles = ["Software Engineer", "Backend Engineer", "Full Stack Engineer"]
        elif "civil" in spec:
            base_titles = ["Civil Engineer", "Site Engineer", "Structural Engineer"]
        elif "mechanical" in spec:
            base_titles = ["Mechanical Engineer", "Design Engineer", "Maintenance Engineer"]
        else:
            base_titles = ["Software Engineer", "Civil Engineer", "Mechanical Engineer"]
    elif len(role.split()) == 1:
        base_titles = [role, f"Senior {role}", f"{role} Associate"]

    if attempt >= 1:
        # broaden: drop seniority words, add associate/junior variants
        base_titles = list(dict.fromkeys(base_titles + [f"{role} Associate", f"Junior {role}", role.split()[-1]]))
    loc = location.strip()
    if attempt >= 1 and "," not in loc:
        loc = loc  # keep, but caller may widen country in tool call

    llm = get_chat_model()
    if llm is not None:
        try:
            from langchain_core.prompts import ChatPromptTemplate
            p = ChatPromptTemplate.from_messages([
                ("system", "Draft a job search plan as 3-6 title variants + location. Reply as comma-separated titles on first line, location on second. Keep it short."),
                ("human", "Role {role} in {loc}. Context: {answers}. Attempt {att} (if >0, broaden)."),
            ])
            out = (p | llm).invoke({"role": role, "loc": loc, "answers": str(answers), "att": attempt})
            t = str(getattr(out, "content", out)).strip().split("\n")
            if t and "," in t[0]:
                cands = [x.strip() for x in t[0].split(",") if x.strip()]
                if len(cands) >= 2:
                    base_titles = cands[:6]
        except Exception:
            pass
    # Country for JSearch: inferred from location in tools.infer_country; keep an
    # explicit JSEARCH_COUNTRY override if set, otherwise leave blank to infer.
    country = os.getenv("JSEARCH_COUNTRY", "")
    return {
        "title_variants": base_titles[:6],
        "location_query": loc,
        "country": country,
        "target_count": int(os.getenv("TARGET_POSTINGS", "40")),
        "date_range": "last 30 days",
    }


def robust_brief(prompt_text: str, fallback_data: dict) -> MarketBrief:
    """Try LLM structured output, retry with fallback model, else rule-based.
    Never raises — always returns a valid MarketBrief."""
    from src.scout.brief import build_brief_rule_based
    llm = get_chat_model()
    if llm is None:
        return build_brief_rule_based(**fallback_data)
    # attempt 1: primary with structured output
    for model_name in [os.getenv("LLM_MODEL", "gpt-4o-mini"), os.getenv("LLM_FALLBACK_MODEL", "gpt-4o-mini")]:
        try:
            m = get_chat_model(model_name)
            if m is None:
                continue
            structured = m.with_structured_output(MarketBrief)
            res = structured.invoke(prompt_text)
            if isinstance(res, MarketBrief):
                return res
            return MarketBrief.model_validate(res)
        except Exception:
            continue
    return build_brief_rule_based(**fallback_data)
