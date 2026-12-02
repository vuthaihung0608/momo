"""Persistent Per-User AI Advisor Conversation Store (`chat_sessions` & `chat_messages`).

Features:
- Additive SQLite schema with `(user_id, pinned DESC, updated_at DESC)` & `(session_id, id)` indexes.
- Strict `user_id` ownership checks on every read/write/rename/pin/delete operation (zero IDOR).
- Lazy session creation on the first user message (never creates empty sessions on `+ New Chat`).
- Automatic concise session title (`<= 48` chars) derived from the first question without extra LLM calls.
- Safe Plotly `chart_json` serialization (`fig.to_json()`) and fault-tolerant deserialization (`pio.from_json()`).
- Search across both `chat_sessions.title` and `chat_messages.content`, grouped into
  `pinned | today | yesterday | 7d | older`.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from pathlib import Path
import re
import sqlite3
from typing import Any

import plotly.io as pio


def _resolve_db(db_path: Path | None = None) -> Path:
    if db_path is not None:
        return db_path
    from src.data_processing import DEFAULT_DB_PATH

    return DEFAULT_DB_PATH


def ensure_chat_schema(db_path: Path | None = None) -> None:
    """Idempotently create `chat_sessions`, `chat_messages`, and performance indexes."""
    target_db = _resolve_db(db_path)
    target_db.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(target_db) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS chat_sessions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                title TEXT NOT NULL,
                pinned INTEGER NOT NULL DEFAULT 0,
                archived INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS chat_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                role TEXT NOT NULL CHECK(role IN ('user', 'assistant')),
                content TEXT NOT NULL,
                source TEXT,
                chart_json TEXT,
                created_at TEXT NOT NULL,
                FOREIGN KEY (session_id) REFERENCES chat_sessions(id)
            )
            """
        )
        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_chat_sessions_user_updated
            ON chat_sessions(user_id, pinned DESC, updated_at DESC)
            """
        )
        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_chat_messages_session_id
            ON chat_messages(session_id, id)
            """
        )
        conn.commit()


def generate_chat_title(first_question: str, max_len: int = 48) -> str:
    """Derive a clean, single-line conversation title (`<= 48` chars) from the first user prompt."""
    cleaned = re.sub(r"[\r\n\t]+", " ", str(first_question or "")).strip()
    cleaned = re.sub(r"[#*`_>~]+", "", cleaned)
    cleaned = re.sub(r"\s{2,}", " ", cleaned).strip(" -–—·•")
    if not cleaned:
        return "Cuộc trò chuyện mới"
    if len(cleaned) <= max_len:
        return cleaned
    cut = cleaned[: max_len - 1].rsplit(" ", 1)[0].strip()
    if len(cut) < max_len // 2:
        cut = cleaned[: max_len - 1].strip()
    return f"{cut}…"


def serialize_plotly_chart(chart: Any) -> str | None:
    """Safely convert a Plotly Figure to JSON string (or `None`)."""
    if chart is None:
        return None
    try:
        if hasattr(chart, "to_json"):
            return str(chart.to_json())
    except Exception:
        return None
    return None


def deserialize_plotly_chart(chart_json: str | None) -> Any:
    """Safely restore a Plotly Figure from JSON string; degrades to `None` if corrupted."""
    raw = str(chart_json or "").strip()
    if not raw:
        return None
    try:
        return pio.from_json(raw)
    except Exception:
        return None


def _time_bucket_for(updated_iso: str, pinned: bool, today_ref: date | None = None) -> str:
    if pinned:
        return "pinned"
    ref = today_ref or date.today()
    try:
        dt_d = datetime.fromisoformat(str(updated_iso).strip()).date()
    except Exception:
        return "older"
    delta_days = (ref - dt_d).days
    if delta_days <= 0:
        return "today"
    if delta_days == 1:
        return "yesterday"
    if delta_days <= 7:
        return "7d"
    return "older"


def create_chat_session(
    user_id: int,
    first_question: str,
    *,
    title: str | None = None,
    created_at: str | None = None,
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Create a new chat session strictly owned by `user_id`."""
    target_db = _resolve_db(db_path)
    ensure_chat_schema(target_db)
    uid = int(user_id)
    now_iso = str(created_at or datetime.now().isoformat(timespec="seconds"))
    final_title = generate_chat_title(title if title is not None else first_question)

    with sqlite3.connect(target_db) as conn:
        cur = conn.execute(
            """
            INSERT INTO chat_sessions (user_id, title, pinned, archived, created_at, updated_at)
            VALUES (?, ?, 0, 0, ?, ?)
            """,
            (uid, final_title, now_iso, now_iso),
        )
        sid = int(cur.lastrowid)
        conn.commit()

    return {
        "id": sid,
        "user_id": uid,
        "title": final_title,
        "pinned": False,
        "archived": False,
        "created_at": now_iso,
        "updated_at": now_iso,
        "bucket": _time_bucket_for(now_iso, pinned=False),
    }


def get_chat_session(
    user_id: int,
    session_id: int,
    db_path: Path | None = None,
) -> dict[str, Any] | None:
    """Return session metadata strictly if owned by `user_id` (and not archived)."""
    target_db = _resolve_db(db_path)
    ensure_chat_schema(target_db)
    with sqlite3.connect(target_db) as conn:
        row = conn.execute(
            """
            SELECT id, user_id, title, pinned, archived, created_at, updated_at
            FROM chat_sessions
            WHERE id = ? AND user_id = ? AND archived = 0
            LIMIT 1
            """,
            (int(session_id), int(user_id)),
        ).fetchone()
    if not row:
        return None
    pinned_b = bool(int(row[3] or 0))
    return {
        "id": int(row[0]),
        "user_id": int(row[1]),
        "title": str(row[2] or ""),
        "pinned": pinned_b,
        "archived": bool(int(row[4] or 0)),
        "created_at": str(row[5] or ""),
        "updated_at": str(row[6] or ""),
        "bucket": _time_bucket_for(str(row[6] or ""), pinned=pinned_b),
    }


def append_chat_message(
    user_id: int,
    session_id: int,
    role: str,
    content: str,
    *,
    source: str | None = None,
    chart: Any = None,
    created_at: str | None = None,
    db_path: Path | None = None,
) -> int | None:
    """Append a message (`user` or `assistant`) after verifying `session_id` belongs to `user_id`."""
    if role not in ("user", "assistant"):
        raise ValueError(f"Invalid chat role: {role!r}")
    target_db = _resolve_db(db_path)
    ensure_chat_schema(target_db)
    uid = int(user_id)
    sid = int(session_id)
    now_iso = str(created_at or datetime.now().isoformat(timespec="seconds"))
    chart_str = serialize_plotly_chart(chart)

    with sqlite3.connect(target_db) as conn:
        owner = conn.execute(
            "SELECT 1 FROM chat_sessions WHERE id = ? AND user_id = ? LIMIT 1",
            (sid, uid),
        ).fetchone()
        if not owner:
            return None
        cur = conn.execute(
            """
            INSERT INTO chat_messages (session_id, user_id, role, content, source, chart_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (sid, uid, role, str(content or ""), source, chart_str, now_iso),
        )
        msg_id = int(cur.lastrowid)
        conn.execute(
            "UPDATE chat_sessions SET updated_at = ? WHERE id = ? AND user_id = ?",
            (now_iso, sid, uid),
        )
        conn.commit()
    return msg_id


def list_chat_sessions(
    user_id: int,
    search_query: str = "",
    *,
    today_ref: date | None = None,
    db_path: Path | None = None,
) -> list[dict[str, Any]]:
    """List active sessions owned by `user_id`, optionally filtered by title OR message content."""
    target_db = _resolve_db(db_path)
    ensure_chat_schema(target_db)
    uid = int(user_id)
    q = str(search_query or "").strip()

    with sqlite3.connect(target_db) as conn:
        if q:
            like_pat = f"%{q}%"
            rows = conn.execute(
                """
                SELECT DISTINCT s.id, s.user_id, s.title, s.pinned, s.archived, s.created_at, s.updated_at
                FROM chat_sessions s
                LEFT JOIN chat_messages m
                  ON m.session_id = s.id AND m.user_id = s.user_id
                WHERE s.user_id = ?
                  AND s.archived = 0
                  AND (s.title LIKE ? COLLATE NOCASE OR m.content LIKE ? COLLATE NOCASE)
                ORDER BY s.pinned DESC, s.updated_at DESC, s.id DESC
                """,
                (uid, like_pat, like_pat),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT id, user_id, title, pinned, archived, created_at, updated_at
                FROM chat_sessions
                WHERE user_id = ? AND archived = 0
                ORDER BY pinned DESC, updated_at DESC, id DESC
                """,
                (uid,),
            ).fetchall()

    out: list[dict[str, Any]] = []
    for r in rows:
        pinned_b = bool(int(r[3] or 0))
        upd = str(r[6] or "")
        out.append(
            {
                "id": int(r[0]),
                "user_id": int(r[1]),
                "title": str(r[2] or ""),
                "pinned": pinned_b,
                "archived": bool(int(r[4] or 0)),
                "created_at": str(r[5] or ""),
                "updated_at": upd,
                "bucket": _time_bucket_for(upd, pinned=pinned_b, today_ref=today_ref),
            }
        )
    return out


def load_chat_messages(
    user_id: int,
    session_id: int,
    *,
    limit: int = 50,
    db_path: Path | None = None,
) -> tuple[list[dict[str, Any]], int]:
    """Load up to `limit` latest messages (in chronological order) + total count for `session_id` owned by `user_id`."""
    target_db = _resolve_db(db_path)
    ensure_chat_schema(target_db)
    uid = int(user_id)
    sid = int(session_id)
    lim = max(1, int(limit or 50))

    with sqlite3.connect(target_db) as conn:
        owner = conn.execute(
            "SELECT 1 FROM chat_sessions WHERE id = ? AND user_id = ? AND archived = 0 LIMIT 1",
            (sid, uid),
        ).fetchone()
        if not owner:
            return [], 0

        tot_row = conn.execute(
            "SELECT COUNT(*) FROM chat_messages WHERE session_id = ? AND user_id = ?",
            (sid, uid),
        ).fetchone()
        total_cnt = int(tot_row[0]) if tot_row else 0

        rows_desc = conn.execute(
            """
            SELECT id, role, content, source, chart_json, created_at
            FROM chat_messages
            WHERE session_id = ? AND user_id = ?
            ORDER BY id DESC
            LIMIT ?
            """,
            (sid, uid, lim),
        ).fetchall()

    rows_asc = list(reversed(rows_desc))
    messages: list[dict[str, Any]] = []
    for m_id, role, content, source, chart_json, created_at in rows_asc:
        messages.append(
            {
                "id": int(m_id),
                "role": str(role),
                "content": str(content or ""),
                "source": str(source) if source else None,
                "chart": deserialize_plotly_chart(chart_json),
                "created_at": str(created_at or ""),
            }
        )
    return messages, total_cnt


def rename_chat_session(
    user_id: int,
    session_id: int,
    new_title: str,
    db_path: Path | None = None,
) -> tuple[bool, str | None]:
    """Rename a session strictly owned by `user_id`."""
    clean = re.sub(r"[\r\n\t]+", " ", str(new_title or "")).strip()
    if not clean:
        return False, "Tiêu đề không được để trống."
    final_t = clean[:80]
    target_db = _resolve_db(db_path)
    ensure_chat_schema(target_db)
    with sqlite3.connect(target_db) as conn:
        cur = conn.execute(
            "UPDATE chat_sessions SET title = ? WHERE id = ? AND user_id = ?",
            (final_t, int(session_id), int(user_id)),
        )
        conn.commit()
        if cur.rowcount <= 0:
            return False, "Không tìm thấy cuộc trò chuyện."
    return True, None


def set_pin_chat_session(
    user_id: int,
    session_id: int,
    pinned: bool,
    db_path: Path | None = None,
) -> bool:
    """Pin or unpin a session strictly owned by `user_id`."""
    target_db = _resolve_db(db_path)
    ensure_chat_schema(target_db)
    with sqlite3.connect(target_db) as conn:
        cur = conn.execute(
            "UPDATE chat_sessions SET pinned = ? WHERE id = ? AND user_id = ?",
            (1 if pinned else 0, int(session_id), int(user_id)),
        )
        conn.commit()
        return cur.rowcount > 0


def delete_chat_session(
    user_id: int,
    session_id: int,
    db_path: Path | None = None,
) -> bool:
    """Permanently delete a session and all of its messages strictly owned by `user_id`."""
    target_db = _resolve_db(db_path)
    ensure_chat_schema(target_db)
    uid = int(user_id)
    sid = int(session_id)
    with sqlite3.connect(target_db) as conn:
        owner = conn.execute(
            "SELECT 1 FROM chat_sessions WHERE id = ? AND user_id = ? LIMIT 1",
            (sid, uid),
        ).fetchone()
        if not owner:
            return False
        conn.execute("DELETE FROM chat_messages WHERE session_id = ? AND user_id = ?", (sid, uid))
        cur = conn.execute("DELETE FROM chat_sessions WHERE id = ? AND user_id = ?", (sid, uid))
        conn.commit()
        return cur.rowcount > 0


def clear_all_user_chats(
    user_id: int,
    db_path: Path | None = None,
) -> int:
    """Delete ALL chat sessions and messages strictly belonging to `user_id`."""
    target_db = _resolve_db(db_path)
    ensure_chat_schema(target_db)
    uid = int(user_id)
    with sqlite3.connect(target_db) as conn:
        conn.execute("DELETE FROM chat_messages WHERE user_id = ?", (uid,))
        cur = conn.execute("DELETE FROM chat_sessions WHERE user_id = ?", (uid,))
        conn.commit()
        return int(cur.rowcount)
