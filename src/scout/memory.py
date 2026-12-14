"""Long-term preference memory.

Storage, honestly:
- Preferences are persisted in a local SQLite database
  (``<repo>/.runs/scout_prefs.sqlite3``, override with ``SCOUT_DATA_DIR``).
  It survives app restarts. There is no server DB and no login system:
  a ``user_id`` is just a caller-supplied label (CLI ``--user-id``, web
  profile name, or an anonymous per-session id) used as the row key.
- ``get_store()`` returns LangGraph's InMemoryStore, passed to the compiled
  graph as its runtime store. The durable copy of prefs lives in SQLite;
  if SQLite is unavailable we degrade to an in-process dict.
"""
from __future__ import annotations
import json
import os
import sqlite3
from pathlib import Path

_store = None
_fallback: dict[str, dict] = {}


def data_dir() -> Path:
    d = Path(os.getenv("SCOUT_DATA_DIR", "") or Path(__file__).resolve().parents[2] / ".runs")
    try:
        d.mkdir(parents=True, exist_ok=True)
    except Exception:
        pass
    return d


def _prefs_db() -> Path:
    return data_dir() / "scout_prefs.sqlite3"


def get_store():
    """LangGraph runtime store (process-local), passed to graph.compile."""
    global _store
    if _store is not None:
        return _store
    try:
        from langgraph.store.memory import InMemoryStore
        _store = InMemoryStore()
    except Exception:
        _store = None
    return _store


def _load_sqlite(user_id: str) -> dict | None:
    try:
        with sqlite3.connect(_prefs_db()) as conn:
            conn.execute("CREATE TABLE IF NOT EXISTS prefs (user_id TEXT PRIMARY KEY, data TEXT NOT NULL)")
            row = conn.execute("SELECT data FROM prefs WHERE user_id = ?", (user_id,)).fetchone()
        return json.loads(row[0]) if row else {}
    except Exception:
        return None


def _save_sqlite(user_id: str, prefs: dict) -> bool:
    try:
        with sqlite3.connect(_prefs_db()) as conn:
            conn.execute("CREATE TABLE IF NOT EXISTS prefs (user_id TEXT PRIMARY KEY, data TEXT NOT NULL)")
            conn.execute("INSERT INTO prefs (user_id, data) VALUES (?, ?) "
                         "ON CONFLICT(user_id) DO UPDATE SET data = excluded.data",
                         (user_id, json.dumps(prefs)))
        return True
    except Exception:
        return False


def load_prefs(user_id: str) -> dict:
    if not user_id:
        return {}
    data = _load_sqlite(user_id)
    if data is not None:
        return data
    return dict(_fallback.get(user_id, {}))


def save_prefs(user_id: str, prefs: dict) -> None:
    if not user_id:
        return
    if not _save_sqlite(user_id, prefs):
        _fallback[user_id] = dict(prefs)
