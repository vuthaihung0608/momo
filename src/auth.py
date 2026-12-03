"""Google OAuth 2.0 + Social Email/Password Auth + Hashed Session Management for CapyGo.

Security architecture:
1. Session tokens are generated with 256-bit entropy (`secrets.token_urlsafe(32)`) and ONLY their SHA-256 hash
   is persisted in `user_sessions.token_hash` (zero raw tokens in SQLite).
2. Sessions track `created_at`, `last_seen_at`, `expires_at` (30-day sliding when `remember_me=True`, 12h otherwise),
   `device_label` (parsed User-Agent), and `revoked_at`.
3. Email/Password accounts use PBKDF2-HMAC-SHA256 (200,000 iterations) + constant-time `hmac.compare_digest`
   + per-account brute-force rate limiting.
4. Recent Accounts ("Tài khoản gần đây") are strictly scoped to accounts previously signed in on the current
   browser (`cg_recent` cookie) and require either an active unrevoked device session token or credential re-verification.
"""

from __future__ import annotations

from datetime import datetime, timedelta
import hashlib
import hmac
import os
from pathlib import Path
import re
import secrets
import sqlite3
import time
from typing import Any
from urllib.parse import urlencode

import requests

from src.data_processing import DEFAULT_DB_PATH, init_db, seed_user_demo_transactions

EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")

REMEMBER_SESSION_DAYS = 30
EPHEMERAL_SESSION_HOURS = 12
MAX_LOGIN_FAILURES = 5
LOGIN_WINDOW_SECONDS = 300.0
LOGIN_LOCKOUT_SECONDS = 60.0

# In-memory brute-force tracker: email -> {"fails": [ts, ...], "locked_until": float}
_LOGIN_ATTEMPTS: dict[str, dict[str, Any]] = {}

USER_SELECT_COLS = """
    id, email, full_name, plan, monthly_budget,
    auth_provider, google_sub, avatar_url, occupation,
    monthly_income, financial_goal, preferred_banks,
    onboarding_completed, webhook_token, webhook_secret, created_at,
    avatar_path, avatar_preset
"""


def _resolve_db(db_path: Path | None) -> Path:
    return db_path if db_path is not None else DEFAULT_DB_PATH


def ensure_auth_schema(db_path: Path | None = None) -> None:
    """Idempotently migrate `user_sessions` to hashed tokens + device metadata and hash any legacy plaintext rows."""
    target_db = _resolve_db(db_path)
    target_db.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(target_db) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS user_sessions (
                token TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )
        existing_cols = {r[1] for r in conn.execute("PRAGMA table_info(user_sessions)").fetchall()}
        additions = [
            ("token_hash", "TEXT NOT NULL DEFAULT ''"),
            ("last_seen_at", "TEXT NOT NULL DEFAULT ''"),
            ("expires_at", "TEXT NOT NULL DEFAULT ''"),
            ("device_label", "TEXT NOT NULL DEFAULT ''"),
            ("remember_me", "INTEGER NOT NULL DEFAULT 1"),
            ("revoked_at", "TEXT NOT NULL DEFAULT ''"),
        ]
        for col_name, col_ddl in additions:
            if col_name not in existing_cols:
                conn.execute(f"ALTER TABLE user_sessions ADD COLUMN {col_name} {col_ddl}")

        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_user_sessions_token_hash ON user_sessions(token_hash)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_user_sessions_user_id ON user_sessions(user_id)"
        )

        # Migrate any legacy plaintext tokens in-place so zero raw tokens remain in SQLite
        legacy_rows = conn.execute(
            "SELECT token, created_at FROM user_sessions WHERE token_hash = '' OR token_hash IS NULL"
        ).fetchall()
        now_dt = datetime.now()
        default_exp = (now_dt + timedelta(days=REMEMBER_SESSION_DAYS)).isoformat(timespec="seconds")
        for raw_tok, created_at in legacy_rows:
            raw_str = str(raw_tok or "")
            if not raw_str:
                continue
            th = hashlib.sha256(raw_str.encode("utf-8")).hexdigest()
            new_pk = f"sid_{th[:24]}"
            seen = str(created_at or now_dt.isoformat(timespec="seconds"))
            conn.execute(
                """
                UPDATE user_sessions
                SET token = ?, token_hash = ?, last_seen_at = ?, expires_at = ?, device_label = 'Trình duyệt web'
                WHERE token = ?
                """,
                (new_pk, th, seen, default_exp, raw_str),
            )
        conn.commit()


def _row_to_user(row: tuple[Any, ...]) -> dict[str, Any]:
    return {
        "id": int(row[0]),
        "email": str(row[1]),
        "full_name": str(row[2] or ""),
        "plan": str(row[3] or "Personal"),
        "monthly_budget": float(row[4] or 8_000_000),
        "auth_provider": str(row[5] or "google"),
        "google_sub": str(row[6] or ""),
        "avatar_url": str(row[7] or ""),
        "occupation": str(row[8] or ""),
        "monthly_income": float(row[9] or 0),
        "financial_goal": str(row[10] or ""),
        "preferred_banks": [b.strip() for b in str(row[11] or "").split(",") if b.strip()],
        "onboarding_completed": bool(int(row[12] or 0)),
        "webhook_token": str(row[13] or ""),
        "webhook_secret": str(row[14] or ""),
        "created_at": str(row[15] or ""),
        "avatar_path": str(row[16] or "") if len(row) > 16 else "",
        "avatar_preset": str(row[17] or "") if len(row) > 17 else "",
    }


def _hash_password(password: str, salt: str) -> str:
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 200_000)
    return dk.hex()


def _hash_session_token(raw_token: str) -> str:
    return hashlib.sha256(str(raw_token or "").encode("utf-8")).hexdigest()


def _new_webhook_token() -> str:
    return f"ml_{secrets.token_urlsafe(16)}"


def mask_email(email: str) -> str:
    """Mask email for Facebook-style Recent Account cards (e.g. `du••••38@gmail.com`)."""
    raw = str(email or "").strip()
    if "@" not in raw:
        return raw
    local, domain = raw.split("@", 1)
    if len(local) <= 2:
        masked_local = f"{local[:1]}•••"
    elif len(local) <= 5:
        masked_local = f"{local[:1]}•••{local[-1:]}"
    else:
        masked_local = f"{local[:2]}••••{local[-2:]}"
    return f"{masked_local}@{domain}"


def parse_device_label(user_agent: str) -> str:
    """Convert raw HTTP User-Agent into a concise device label (e.g. `Chrome · Windows`)."""
    ua = str(user_agent or "").strip()
    if not ua:
        return "Trình duyệt web · Thiết bị cá nhân"
    ua_l = ua.lower()

    if "edg/" in ua_l or "edga/" in ua_l or "edgios/" in ua_l:
        browser = "Edge"
    elif "opr/" in ua_l or "opera" in ua_l:
        browser = "Opera"
    elif "firefox/" in ua_l or "fxios/" in ua_l:
        browser = "Firefox"
    elif "chrome/" in ua_l or "crios/" in ua_l:
        browser = "Chrome"
    elif "safari/" in ua_l:
        browser = "Safari"
    else:
        browser = "Web Browser"

    if "iphone" in ua_l:
        os_name = "iPhone"
    elif "ipad" in ua_l:
        os_name = "iPad"
    elif "android" in ua_l:
        os_name = "Android"
    elif "windows" in ua_l:
        os_name = "Windows"
    elif "mac os x" in ua_l or "macintosh" in ua_l:
        os_name = "macOS"
    elif "linux" in ua_l:
        os_name = "Linux"
    else:
        os_name = "Desktop"

    return f"{browser} · {os_name}"


def clear_login_rate_limits() -> None:
    """Clear in-memory failed login counters (used in unit tests)."""
    _LOGIN_ATTEMPTS.clear()


def _check_rate_limit(email_clean: str, lang: str = "vi") -> str | None:
    now = time.monotonic()
    rec = _LOGIN_ATTEMPTS.get(email_clean)
    if not rec:
        return None
    locked_until = float(rec.get("locked_until", 0.0))
    if now < locked_until:
        wait_s = max(1, int(round(locked_until - now)))
        if str(lang or "vi").strip().lower() == "en":
            return f"Account temporarily locked due to too many failed attempts. Please try again in {wait_s}s."
        return f"Tài khoản tạm khóa đăng nhập do nhập sai nhiều lần. Vui lòng thử lại sau {wait_s} giây."
    return None


def _record_login_failure(email_clean: str) -> None:
    now = time.monotonic()
    rec = _LOGIN_ATTEMPTS.setdefault(email_clean, {"fails": [], "locked_until": 0.0})
    recent = [t for t in rec["fails"] if (now - t) <= LOGIN_WINDOW_SECONDS]
    recent.append(now)
    rec["fails"] = recent
    if len(recent) >= MAX_LOGIN_FAILURES:
        rec["locked_until"] = now + LOGIN_LOCKOUT_SECONDS
        rec["fails"] = []


def _record_login_success(email_clean: str) -> None:
    _LOGIN_ATTEMPTS.pop(email_clean, None)


# ---------------------------------------------------------------------------
# Google OAuth 2.0 Helpers (Live Production Flow when configured in .env)
# ---------------------------------------------------------------------------
def is_google_oauth_configured() -> bool:
    """Return True when real Google Cloud OAuth 2.0 credentials are set in environment."""
    return bool(os.getenv("GOOGLE_CLIENT_ID", "").strip() and os.getenv("GOOGLE_CLIENT_SECRET", "").strip())


def get_google_redirect_uri() -> str:
    return os.getenv("GOOGLE_REDIRECT_URI", "http://localhost:8501").strip()


def get_google_oauth_url(state: str, login_hint: str = "") -> str:
    """Build official Google OAuth 2.0 consent URL (supports `login_hint` for Recent Accounts)."""
    params = {
        "client_id": os.getenv("GOOGLE_CLIENT_ID", "").strip(),
        "redirect_uri": get_google_redirect_uri(),
        "response_type": "code",
        "scope": "openid email profile",
        "access_type": "online",
        "prompt": "select_account",
        "state": state,
    }
    if str(login_hint or "").strip():
        params["login_hint"] = str(login_hint).strip()
    return "https://accounts.google.com/o/oauth2/v2/auth?" + urlencode(params)


def exchange_google_oauth_code(code: str) -> tuple[dict[str, str] | None, str | None]:
    """Exchange Google OAuth authorization code for verified user email, name, sub & picture."""
    client_id = os.getenv("GOOGLE_CLIENT_ID", "").strip()
    client_secret = os.getenv("GOOGLE_CLIENT_SECRET", "").strip()
    if not client_id or not client_secret:
        return None, "Chưa cấu hình GOOGLE_CLIENT_ID / GOOGLE_CLIENT_SECRET."

    try:
        token_resp = requests.post(
            "https://oauth2.googleapis.com/token",
            data={
                "code": code,
                "client_id": client_id,
                "client_secret": client_secret,
                "redirect_uri": get_google_redirect_uri(),
                "grant_type": "authorization_code",
            },
            timeout=12,
        )
        token_data = token_resp.json()
        access_token = token_data.get("access_token")
        if not access_token:
            return None, f"Google OAuth lỗi xác thực: {token_data.get('error_description') or token_data.get('error') or 'unknown'}"

        info_resp = requests.get(
            "https://openidconnect.googleapis.com/v1/userinfo",
            headers={"Authorization": f"Bearer {access_token}"},
            timeout=10,
        )
        info = info_resp.json()
        email = str(info.get("email", "")).strip().lower()
        if not email:
            return None, "Không lấy được địa chỉ email từ Google."
        return {
            "email": email,
            "full_name": str(info.get("name", "")).strip(),
            "avatar_url": str(info.get("picture", "")).strip(),
            "google_sub": str(info.get("sub", "")).strip(),
        }, None
    except Exception as exc:
        return None, f"Lỗi kết nối Google OAuth: {exc}"


# ---------------------------------------------------------------------------
# User Lookups, Hashed Sessions & Device Management
# ---------------------------------------------------------------------------
def get_user_by_id(user_id: int, db_path: Path | None = None) -> dict[str, Any] | None:
    target_db = _resolve_db(db_path)
    init_db(target_db)
    with sqlite3.connect(target_db) as conn:
        row = conn.execute(f"SELECT {USER_SELECT_COLS} FROM users WHERE id = ?", (int(user_id),)).fetchone()
    return _row_to_user(row) if row else None


def get_user_by_webhook_token(webhook_token: str, db_path: Path | None = None) -> dict[str, Any] | None:
    """Resolve user account owning a personal auto-sync webhook token."""
    target_db = _resolve_db(db_path)
    init_db(target_db)
    tok = str(webhook_token or "").strip()
    if not tok:
        return None
    with sqlite3.connect(target_db) as conn:
        row = conn.execute(
            f"SELECT {USER_SELECT_COLS} FROM users WHERE webhook_token = ? LIMIT 1",
            (tok,),
        ).fetchone()
    return _row_to_user(row) if row else None


def create_user_session(
    user_id: int,
    db_path: Path | None = None,
    *,
    remember_me: bool = True,
    user_agent: str = "",
    device_label: str = "",
    ttl_seconds: int | None = None,
) -> str:
    """Create a persistent session using `secrets.token_urlsafe(32)`, storing ONLY SHA-256 hash in SQLite."""
    target_db = _resolve_db(db_path)
    init_db(target_db)
    ensure_auth_schema(target_db)

    raw_token = secrets.token_urlsafe(32)
    tok_hash = _hash_session_token(raw_token)
    session_pk = f"sid_{tok_hash[:24]}"

    now_dt = datetime.now()
    now_iso = now_dt.isoformat(timespec="seconds")
    if ttl_seconds is not None:
        exp_dt = now_dt + timedelta(seconds=int(ttl_seconds))
    elif remember_me:
        exp_dt = now_dt + timedelta(days=REMEMBER_SESSION_DAYS)
    else:
        exp_dt = now_dt + timedelta(hours=EPHEMERAL_SESSION_HOURS)
    exp_iso = exp_dt.isoformat(timespec="seconds")
    dev_lbl = str(device_label or "").strip() or parse_device_label(user_agent)

    with sqlite3.connect(target_db) as conn:
        conn.execute(
            """
            INSERT INTO user_sessions
            (token, user_id, created_at, token_hash, last_seen_at, expires_at, device_label, remember_me, revoked_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, '')
            """,
            (
                session_pk,
                int(user_id),
                now_iso,
                tok_hash,
                now_iso,
                exp_iso,
                dev_lbl[:80],
                1 if remember_me else 0,
            ),
        )
        conn.commit()
    return raw_token


def validate_session_token(
    token: str,
    db_path: Path | None = None,
) -> tuple[dict[str, Any] | None, str]:
    """Validate raw session token against SHA-256 `token_hash`, enforcing expiry & revocation.

    Returns `(user_dict_or_None, status)` where `status` is `'ok' | 'expired' | 'revoked' | 'invalid'`.
    """
    tok = str(token or "").strip()
    if not tok:
        return None, "invalid"
    target_db = _resolve_db(db_path)
    init_db(target_db)
    ensure_auth_schema(target_db)

    tok_hash = _hash_session_token(tok)
    now_dt = datetime.now()
    now_iso = now_dt.isoformat(timespec="seconds")

    with sqlite3.connect(target_db) as conn:
        sess_row = conn.execute(
            """
            SELECT token, user_id, token_hash, expires_at, remember_me, revoked_at
            FROM user_sessions
            WHERE token_hash = ?
            LIMIT 1
            """,
            (tok_hash,),
        ).fetchone()

        if not sess_row:
            return None, "invalid"

        sess_pk, uid, stored_hash, expires_at, remember_me, revoked_at = sess_row
        if not hmac.compare_digest(str(stored_hash or ""), tok_hash):
            return None, "invalid"

        if str(revoked_at or "").strip():
            return None, "revoked"

        exp_str = str(expires_at or "").strip()
        if exp_str:
            try:
                exp_dt = datetime.fromisoformat(exp_str)
                if now_dt >= exp_dt:
                    return None, "expired"
            except ValueError:
                pass

        # Sliding window refresh for remembered sessions
        if int(remember_me or 0) == 1:
            new_exp = (now_dt + timedelta(days=REMEMBER_SESSION_DAYS)).isoformat(timespec="seconds")
            conn.execute(
                "UPDATE user_sessions SET last_seen_at = ?, expires_at = ? WHERE token = ?",
                (now_iso, new_exp, str(sess_pk)),
            )
        else:
            conn.execute(
                "UPDATE user_sessions SET last_seen_at = ? WHERE token = ?",
                (now_iso, str(sess_pk)),
            )
        conn.commit()

        u_row = conn.execute(
            f"SELECT {USER_SELECT_COLS} FROM users WHERE id = ? LIMIT 1",
            (int(uid),),
        ).fetchone()
    if not u_row:
        return None, "invalid"
    return _row_to_user(u_row), "ok"


def get_user_by_session_token(token: str, db_path: Path | None = None) -> dict[str, Any] | None:
    """Restore signed-in user from a valid, non-expired, non-revoked session token."""
    user, status = validate_session_token(token, db_path=db_path)
    return user if status == "ok" else None


def delete_user_session(token: str, db_path: Path | None = None) -> bool:
    """Revoke a persisted session token on Sign Out (`revoked_at` timestamped)."""
    tok = str(token or "").strip()
    if not tok:
        return False
    target_db = _resolve_db(db_path)
    init_db(target_db)
    ensure_auth_schema(target_db)
    tok_hash = _hash_session_token(tok)
    now_iso = datetime.now().isoformat(timespec="seconds")
    with sqlite3.connect(target_db) as conn:
        cur = conn.execute(
            "UPDATE user_sessions SET revoked_at = ? WHERE token_hash = ? AND (revoked_at = '' OR revoked_at IS NULL)",
            (now_iso, tok_hash),
        )
        conn.commit()
        return cur.rowcount > 0


def list_user_sessions(
    user_id: int,
    current_token: str = "",
    db_path: Path | None = None,
) -> list[dict[str, Any]]:
    """Return active (non-revoked, non-expired) sessions strictly owned by `user_id`."""
    target_db = _resolve_db(db_path)
    init_db(target_db)
    ensure_auth_schema(target_db)
    cur_hash = _hash_session_token(current_token) if str(current_token or "").strip() else ""
    now_iso = datetime.now().isoformat(timespec="seconds")

    with sqlite3.connect(target_db) as conn:
        rows = conn.execute(
            """
            SELECT token, token_hash, created_at, last_seen_at, expires_at, device_label, remember_me
            FROM user_sessions
            WHERE user_id = ?
              AND (revoked_at = '' OR revoked_at IS NULL)
              AND (expires_at = '' OR expires_at > ?)
            ORDER BY last_seen_at DESC, created_at DESC
            """,
            (int(user_id), now_iso),
        ).fetchall()

    items: list[dict[str, Any]] = []
    for sess_pk, th, created_at, last_seen_at, expires_at, device_label, remember_me in rows:
        is_cur = bool(cur_hash and hmac.compare_digest(str(th or ""), cur_hash))
        items.append(
            {
                "session_id": str(sess_pk),
                "device_label": str(device_label or "Trình duyệt web"),
                "created_at": str(created_at or ""),
                "last_seen_at": str(last_seen_at or created_at or ""),
                "expires_at": str(expires_at or ""),
                "remember_me": bool(int(remember_me or 0)),
                "is_current": is_cur,
            }
        )
    items.sort(key=lambda s: (0 if s["is_current"] else 1, s["last_seen_at"]), reverse=False)
    # Put current first, then newest last_seen_at
    cur_items = [x for x in items if x["is_current"]]
    other_items = sorted([x for x in items if not x["is_current"]], key=lambda s: s["last_seen_at"], reverse=True)
    return cur_items + other_items


def revoke_session_by_id(
    user_id: int,
    session_id: str,
    db_path: Path | None = None,
) -> bool:
    """Revoke a specific session strictly owned by `user_id` (cross-user safe)."""
    sid = str(session_id or "").strip()
    if not sid:
        return False
    target_db = _resolve_db(db_path)
    init_db(target_db)
    ensure_auth_schema(target_db)
    now_iso = datetime.now().isoformat(timespec="seconds")
    with sqlite3.connect(target_db) as conn:
        cur = conn.execute(
            """
            UPDATE user_sessions
            SET revoked_at = ?
            WHERE user_id = ? AND token = ? AND (revoked_at = '' OR revoked_at IS NULL)
            """,
            (now_iso, int(user_id), sid),
        )
        conn.commit()
        return cur.rowcount > 0


def revoke_all_user_sessions(
    user_id: int,
    except_token: str = "",
    db_path: Path | None = None,
) -> int:
    """Revoke all active sessions belonging strictly to `user_id` (optionally sparing `except_token`)."""
    target_db = _resolve_db(db_path)
    init_db(target_db)
    ensure_auth_schema(target_db)
    now_iso = datetime.now().isoformat(timespec="seconds")
    spare_hash = _hash_session_token(except_token) if str(except_token or "").strip() else ""

    with sqlite3.connect(target_db) as conn:
        if spare_hash:
            cur = conn.execute(
                """
                UPDATE user_sessions
                SET revoked_at = ?
                WHERE user_id = ?
                  AND token_hash != ?
                  AND (revoked_at = '' OR revoked_at IS NULL)
                """,
                (now_iso, int(user_id), spare_hash),
            )
        else:
            cur = conn.execute(
                """
                UPDATE user_sessions
                SET revoked_at = ?
                WHERE user_id = ?
                  AND (revoked_at = '' OR revoked_at IS NULL)
                """,
                (now_iso, int(user_id)),
            )
        conn.commit()
        return int(cur.rowcount)


def resolve_recent_device_accounts(
    recent_entries: list[dict[str, Any]],
    db_path: Path | None = None,
) -> list[dict[str, Any]]:
    """Resolve Facebook-style 'Recent Accounts' strictly from this browser's `cg_recent` entries.

    Never lists arbitrary database users that never signed in on this browser.
    An account only gets 1-click sign-in (`has_valid_session=True`) if its `tok` in `recent_entries`
    is an active, unrevoked, non-expired session belonging to that exact `uid`.
    """
    target_db = _resolve_db(db_path)
    init_db(target_db)
    ensure_auth_schema(target_db)

    resolved: list[dict[str, Any]] = []
    seen_uids: set[int] = set()
    for item in (recent_entries or [])[:6]:
        if not isinstance(item, dict):
            continue
        try:
            uid = int(item.get("uid") or 0)
        except (TypeError, ValueError):
            continue
        if uid <= 0 or uid in seen_uids:
            continue
        user = get_user_by_id(uid, db_path=target_db)
        if not user or not user.get("onboarding_completed"):
            continue
        seen_uids.add(uid)

        cand_tok = str(item.get("tok") or "").strip()
        valid_tok = ""
        if cand_tok:
            tok_user, status = validate_session_token(cand_tok, db_path=target_db)
            if status == "ok" and tok_user and int(tok_user["id"]) == uid:
                valid_tok = cand_tok

        resolved.append(
            {
                "id": uid,
                "full_name": user["full_name"] or user["email"].split("@")[0],
                "masked_email": mask_email(user["email"]),
                "email": user["email"],
                "auth_provider": user["auth_provider"],
                "avatar_url": user.get("avatar_url", ""),
                "avatar_path": user.get("avatar_path", ""),
                "avatar_preset": user.get("avatar_preset", ""),
                "has_valid_session": bool(valid_tok),
                "device_token": valid_tok,
            }
        )
    return resolved


def list_google_accounts(db_path: Path | None = None) -> list[dict[str, Any]]:
    """Backward-compatible helper kept for test suite fixtures (NOT used for unauthenticated 1-click login)."""
    target_db = _resolve_db(db_path)
    init_db(target_db)
    with sqlite3.connect(target_db) as conn:
        rows = conn.execute(
            f"""
            SELECT {USER_SELECT_COLS}
            FROM users
            WHERE email != 'demo@moneylens.vn' AND onboarding_completed = 1
            ORDER BY id DESC
            LIMIT 8
            """
        ).fetchall()
    return [_row_to_user(r) for r in rows]


def sign_in_with_google_profile(
    email: str,
    full_name: str = "",
    avatar_url: str = "",
    google_sub: str = "",
    db_path: Path | None = None,
    *,
    lang: str = "vi",
) -> tuple[dict[str, Any] | None, str | None]:
    """Sign in or create a distinct per-Google-account user."""
    is_en = str(lang or "vi").strip().lower() == "en"
    target_db = _resolve_db(db_path)
    init_db(target_db)
    email_clean = str(email).strip().lower()
    if not email_clean:
        return None, (
            "Please enter your Gmail address (e.g. you@\u200bgmail.com)."
            if is_en
            else "Vui lòng nhập địa chỉ Gmail (VD: tenban@\u200bgmail.com)."
        )
    if not EMAIL_RE.match(email_clean):
        return None, (
            "Invalid Google email address (e.g. you@\u200bgmail.com)."
            if is_en
            else "Địa chỉ email Google không hợp lệ (VD: tenban@\u200bgmail.com)."
        )

    with sqlite3.connect(target_db) as conn:
        existing = None
        if google_sub and str(google_sub).strip():
            existing = conn.execute(
                f"SELECT {USER_SELECT_COLS} FROM users WHERE google_sub = ? LIMIT 1",
                (str(google_sub).strip(),),
            ).fetchone()
        if existing is None:
            existing = conn.execute(
                f"SELECT {USER_SELECT_COLS} FROM users WHERE LOWER(TRIM(email)) = ? LIMIT 1",
                (email_clean,),
            ).fetchone()
        if existing:
            user = _row_to_user(existing)
            # If the account was registered with a password and has NOT linked Google OAuth sub,
            # do not allow unverified local email-only Google form to bypass password!
            if user["auth_provider"] == "password" and not google_sub and not user.get("google_sub"):
                return None, (
                    "This email was registered with a password. Please sign in using Email & Password."
                    if is_en
                    else "Email này đã đăng ký bằng mật khẩu. Vui lòng đăng nhập bằng mật khẩu ở khung Đăng nhập."
                )
            tok = user["webhook_token"] or _new_webhook_token()
            new_avatar = avatar_url or user["avatar_url"]
            new_sub = google_sub or user["google_sub"]
            has_saved_name = len(str(user.get("full_name", "")).strip()) >= 2
            done_flag = 1 if (user["onboarding_completed"] or has_saved_name) else 0
            conn.execute(
                """
                UPDATE users
                SET avatar_url = ?,
                    google_sub = ?,
                    webhook_token = ?,
                    onboarding_completed = ?
                WHERE id = ?
                """,
                (new_avatar, new_sub, tok, done_flag, user["id"]),
            )
            conn.commit()
            refreshed = conn.execute(
                f"SELECT {USER_SELECT_COLS} FROM users WHERE id = ?",
                (user["id"],),
            ).fetchone()
            return _row_to_user(refreshed), None

        now_iso = datetime.now().isoformat(timespec="seconds")
        tok = _new_webhook_token()
        cur = conn.execute(
            """
            INSERT INTO users
            (email, full_name, password_hash, salt, plan, monthly_budget,
             auth_provider, google_sub, avatar_url, occupation, monthly_income,
             financial_goal, preferred_banks, onboarding_completed, webhook_token, webhook_secret, created_at)
            VALUES (?, ?, '', '', 'Google Account', 8000000, 'google', ?, ?, '', 0, '', '', 0, ?, '', ?)
            """,
            (email_clean, str(full_name).strip(), str(google_sub).strip(), str(avatar_url).strip(), tok, now_iso),
        )
        conn.commit()
        uid = int(cur.lastrowid)
        row = conn.execute(f"SELECT {USER_SELECT_COLS} FROM users WHERE id = ?", (uid,)).fetchone()
    return _row_to_user(row), None


def complete_user_onboarding(
    user_id: int,
    full_name: str,
    occupation: str,
    monthly_income: float,
    monthly_budget: float,
    financial_goal: str,
    preferred_banks: list[str] | None = None,
    seed_sample_data: bool = False,
    db_path: Path | None = None,
) -> tuple[dict[str, Any] | None, str | None]:
    """Save mandatory personal onboarding details and unlock the user's personalized workspace."""
    target_db = _resolve_db(db_path)
    init_db(target_db)
    name_clean = str(full_name).strip()
    if len(name_clean) < 2:
        return None, "Vui lòng nhập Họ và tên đầy đủ (tối thiểu 2 ký tự)."

    banks_csv = ", ".join(b.strip() for b in (preferred_banks or []) if b.strip())
    budget_val = max(float(monthly_budget), 500_000.0)
    income_val = max(float(monthly_income), 0.0)

    with sqlite3.connect(target_db) as conn:
        conn.execute(
            """
            UPDATE users
            SET full_name = ?,
                occupation = ?,
                monthly_income = ?,
                monthly_budget = ?,
                financial_goal = ?,
                preferred_banks = ?,
                plan = ?,
                onboarding_completed = 1
            WHERE id = ?
            """,
            (
                name_clean,
                str(occupation).strip(),
                income_val,
                budget_val,
                str(financial_goal).strip(),
                banks_csv,
                str(occupation).strip() or "Personal",
                int(user_id),
            ),
        )
        conn.commit()
        tx_cnt = conn.execute(
            "SELECT COUNT(*) FROM transactions WHERE user_id = ?",
            (int(user_id),),
        ).fetchone()[0]

    if seed_sample_data and int(tx_cnt or 0) == 0:
        seed_user_demo_transactions(int(user_id), db_path=target_db)

    return get_user_by_id(int(user_id), db_path=target_db), None


def update_user_profile(
    user_id: int,
    full_name: str,
    occupation: str,
    monthly_income: float,
    monthly_budget: float,
    financial_goal: str,
    preferred_banks: list[str] | None = None,
    webhook_secret: str | None = None,
    db_path: Path | None = None,
) -> tuple[dict[str, Any] | None, str | None]:
    """Allow an onboarded user to update their personal profile & webhook secret anytime."""
    target_db = _resolve_db(db_path)
    init_db(target_db)
    name_clean = str(full_name).strip()
    if len(name_clean) < 2:
        return None, "Họ và tên cần tối thiểu 2 ký tự."
    banks_csv = ", ".join(b.strip() for b in (preferred_banks or []) if b.strip())

    with sqlite3.connect(target_db) as conn:
        if webhook_secret is not None:
            conn.execute(
                """
                UPDATE users
                SET full_name = ?, occupation = ?, monthly_income = ?, monthly_budget = ?,
                    financial_goal = ?, preferred_banks = ?, plan = ?, webhook_secret = ?
                WHERE id = ?
                """,
                (
                    name_clean,
                    str(occupation).strip(),
                    max(float(monthly_income), 0.0),
                    max(float(monthly_budget), 500_000.0),
                    str(financial_goal).strip(),
                    banks_csv,
                    str(occupation).strip() or "Personal",
                    str(webhook_secret).strip(),
                    int(user_id),
                ),
            )
        else:
            conn.execute(
                """
                UPDATE users
                SET full_name = ?, occupation = ?, monthly_income = ?, monthly_budget = ?,
                    financial_goal = ?, preferred_banks = ?, plan = ?
                WHERE id = ?
                """,
                (
                    name_clean,
                    str(occupation).strip(),
                    max(float(monthly_income), 0.0),
                    max(float(monthly_budget), 500_000.0),
                    str(financial_goal).strip(),
                    banks_csv,
                    str(occupation).strip() or "Personal",
                    int(user_id),
                ),
            )
        conn.commit()
    return get_user_by_id(int(user_id), db_path=target_db), None


def regenerate_webhook_token(user_id: int, db_path: Path | None = None) -> dict[str, Any] | None:
    """Rotate the user's personal auto-sync webhook token."""
    target_db = _resolve_db(db_path)
    init_db(target_db)
    new_tok = _new_webhook_token()
    with sqlite3.connect(target_db) as conn:
        conn.execute("UPDATE users SET webhook_token = ? WHERE id = ?", (new_tok, int(user_id)))
        conn.commit()
    return get_user_by_id(int(user_id), db_path=target_db)


# ---------------------------------------------------------------------------
# Classic Email / Password Registration & Login (PBKDF2-SHA256 + Rate Limit)
# ---------------------------------------------------------------------------
def register_user(
    full_name: str,
    email: str,
    password: str,
    seed_sample_data: bool = False,
    db_path: Path | None = None,
    *,
    lang: str = "vi",
) -> tuple[dict[str, Any] | None, str | None]:
    """Register a new email/password account with required full name, email format, and password length checks."""
    is_en = str(lang or "vi").strip().lower() == "en"
    target_db = _resolve_db(db_path)
    init_db(target_db)
    name_clean = str(full_name or "").strip()
    email_clean = str(email or "").strip().lower()
    pw_str = str(password or "")

    if not name_clean or not email_clean or not pw_str:
        return None, (
            "Please fill in all required fields (Full Name, Email, and Password)."
            if is_en
            else "Vui lòng nhập đầy đủ Họ và tên, Email và Mật khẩu."
        )
    if len(name_clean) < 2:
        return None, (
            "Full name must be at least 2 characters."
            if is_en
            else "Họ và tên cần tối thiểu 2 ký tự."
        )
    if not EMAIL_RE.match(email_clean):
        return None, (
            "Invalid email format (e.g. you@\u200bgmail.com)."
            if is_en
            else "Email không đúng định dạng (VD: ban@\u200bgmail.com)."
        )
    if len(pw_str) < 6:
        return None, (
            "Password must be at least 6 characters."
            if is_en
            else "Mật khẩu cần tối thiểu 6 ký tự."
        )

    salt = secrets.token_hex(16)
    pw_hash = _hash_password(pw_str, salt)
    now_iso = datetime.now().isoformat(timespec="seconds")
    tok = _new_webhook_token()

    try:
        with sqlite3.connect(target_db) as conn:
            cur = conn.execute(
                """
                INSERT INTO users
                (email, full_name, password_hash, salt, plan, monthly_budget,
                 auth_provider, onboarding_completed, webhook_token, created_at)
                VALUES (?, ?, ?, ?, 'Standard', 8000000, 'password', 0, ?, ?)
                """,
                (email_clean, name_clean, pw_hash, salt, tok, now_iso),
            )
            conn.commit()
            uid = int(cur.lastrowid)
    except sqlite3.IntegrityError:
        return None, (
            "This email is already registered. Please switch to the Sign In tab."
            if is_en
            else "Email này đã được đăng ký. Vui lòng chuyển sang tab Đăng nhập."
        )

    if seed_sample_data:
        seed_user_demo_transactions(uid, db_path=target_db)

    return get_user_by_id(uid, db_path=target_db), None


def authenticate_user(
    email: str,
    password: str,
    db_path: Path | None = None,
    *,
    lang: str = "vi",
) -> tuple[dict[str, Any] | None, str | None]:
    """Verify email/password credentials using constant-time HMAC comparison & brute-force rate limiting."""
    is_en = str(lang or "vi").strip().lower() == "en"
    target_db = _resolve_db(db_path)
    init_db(target_db)
    email_clean = str(email or "").strip().lower()
    if not email_clean or not password:
        return None, (
            "Please enter both email and password."
            if is_en
            else "Vui lòng nhập đầy đủ email và mật khẩu."
        )
    if not EMAIL_RE.match(email_clean):
        return None, (
            "Invalid email format (e.g. you@\u200bgmail.com)."
            if is_en
            else "Email không đúng định dạng (VD: ban@\u200bgmail.com)."
        )

    lock_msg = _check_rate_limit(email_clean, lang=lang)
    if lock_msg:
        return None, lock_msg

    with sqlite3.connect(target_db) as conn:
        row = conn.execute(
            "SELECT id, password_hash, salt, auth_provider FROM users WHERE LOWER(TRIM(email)) = ?",
            (email_clean,),
        ).fetchone()
    if not row:
        _record_login_failure(email_clean)
        return None, (
            "Incorrect email or password."
            if is_en
            else "Email hoặc mật khẩu không chính xác."
        )

    uid, stored_hash, salt, _provider = row
    if not stored_hash or not salt:
        return None, (
            "This account uses Google Sign-In. Please click 'Continue with Google Account'."
            if is_en
            else "Tài khoản này đăng nhập bằng Google. Vui lòng chọn 'Tiếp tục với Google'."
        )
    calc_hash = _hash_password(password, salt)
    if not hmac.compare_digest(stored_hash, calc_hash):
        _record_login_failure(email_clean)
        return None, (
            "Incorrect email or password."
            if is_en
            else "Email hoặc mật khẩu không chính xác."
        )

    _record_login_success(email_clean)
    return get_user_by_id(int(uid), db_path=target_db), None


def update_user_budget(user_id: int, monthly_budget: float, db_path: Path | None = None) -> None:
    """Persist updated monthly budget target for the logged-in user."""
    target_db = _resolve_db(db_path)
    init_db(target_db)
    with sqlite3.connect(target_db) as conn:
        conn.execute(
            "UPDATE users SET monthly_budget = ? WHERE id = ?",
            (float(monthly_budget), int(user_id)),
        )
        conn.commit()
