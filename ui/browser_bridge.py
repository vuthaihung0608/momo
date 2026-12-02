"""Zero-Dependency Browser Cookie, URL Sanitizer & Spellcheck Guard Bridge (Streamlit 1.67).

Uses `st.context.cookies` & `st.context.headers` for reading, and a hidden 0px
`st.components.v1.html` script to:
1. Write/clear `SameSite=Lax` cookies (`cg_sid`, `cg_recent`) on `window.parent.document.cookie`.
2. Strip any legacy `?sid=...` parameter from the browser address bar (`history.replaceState`)
   so session tokens never leak in URLs or screenshots.
3. Disable browser spellcheck red squiggles (`spellcheck="false"`) on Vietnamese financial inputs.
"""

from __future__ import annotations

import base64
import json
from typing import Any

import streamlit as st

SID_COOKIE_NAME = "cg_sid"
RECENT_COOKIE_NAME = "cg_recent"


def get_request_user_agent() -> str:
    """Safely read HTTP User-Agent from `st.context.headers`."""
    try:
        headers = st.context.headers
        if headers:
            return str(headers.get("User-Agent") or headers.get("user-agent") or "")
    except Exception:
        pass
    return ""


def read_session_cookie() -> str:
    """Read `cg_sid` cookie from `st.context.cookies`, with legacy `?sid=` fallback."""
    try:
        cookies = st.context.cookies
        if cookies and SID_COOKIE_NAME in cookies:
            val = str(cookies.get(SID_COOKIE_NAME) or "").strip()
            if val:
                return val
    except Exception:
        pass

    sid = st.query_params.get("sid")
    sid_str = sid[0] if isinstance(sid, list) else str(sid or "")
    return sid_str.strip()


def read_recent_accounts_cookie() -> list[dict[str, Any]]:
    """Read browser-scoped recent accounts (`[{"uid": int, "tok": str}]`) from `cg_recent` cookie + session cache."""
    cached = st.session_state.get("_cg_recent_accounts_override")
    if isinstance(cached, list):
        return cached

    try:
        cookies = st.context.cookies
        raw = str(cookies.get(RECENT_COOKIE_NAME) or "").strip() if cookies else ""
        if raw:
            decoded = base64.urlsafe_b64decode(raw.encode("ascii") + b"===").decode("utf-8", errors="ignore")
            parsed = json.loads(decoded)
            if isinstance(parsed, list):
                return [x for x in parsed if isinstance(x, dict)][:5]
    except Exception:
        pass
    return []


def encode_recent_accounts_cookie(entries: list[dict[str, Any]]) -> str:
    clean = []
    seen: set[int] = set()
    for it in (entries or []):
        if not isinstance(it, dict):
            continue
        try:
            uid = int(it.get("uid") or 0)
        except (TypeError, ValueError):
            continue
        if uid <= 0 or uid in seen:
            continue
        seen.add(uid)
        clean.append({"uid": uid, "tok": str(it.get("tok") or "").strip()})
        if len(clean) >= 5:
            break
    payload = json.dumps(clean, separators=(",", ":")).encode("utf-8")
    return base64.urlsafe_b64encode(payload).decode("ascii").rstrip("=")


def upsert_recent_account_entry(user_id: int, device_token: str = "") -> None:
    """Add or update `user_id` at the top of this browser's `cg_recent` list and queue cookie sync."""
    cur = read_recent_accounts_cookie()
    uid = int(user_id)
    updated: list[dict[str, Any]] = [{"uid": uid, "tok": str(device_token or "").strip()}]
    for it in cur:
        try:
            if int(it.get("uid") or 0) != uid:
                updated.append({"uid": int(it["uid"]), "tok": str(it.get("tok") or "").strip()})
        except (TypeError, ValueError):
            continue
    updated = updated[:5]
    st.session_state["_cg_recent_accounts_override"] = updated
    st.session_state["_cg_pending_recent_cookie"] = encode_recent_accounts_cookie(updated)


def clear_recent_account_token(user_id: int) -> None:
    """Keep `user_id` in Recent Accounts on Sign Out (unless forgotten), but strip its active `tok` so re-login requires verification."""
    cur = read_recent_accounts_cookie()
    uid = int(user_id)
    updated: list[dict[str, Any]] = []
    for it in cur:
        try:
            item_uid = int(it.get("uid") or 0)
        except (TypeError, ValueError):
            continue
        if item_uid <= 0:
            continue
        if item_uid == uid:
            updated.append({"uid": item_uid, "tok": ""})
        else:
            updated.append({"uid": item_uid, "tok": str(it.get("tok") or "").strip()})
    st.session_state["_cg_recent_accounts_override"] = updated
    st.session_state["_cg_pending_recent_cookie"] = encode_recent_accounts_cookie(updated)


def remove_recent_account_entry(user_id: int) -> str:
    """Remove `user_id` completely from this browser's Recent Accounts and return any stored `tok` so caller can revoke it."""
    cur = read_recent_accounts_cookie()
    uid = int(user_id)
    removed_tok = ""
    updated: list[dict[str, Any]] = []
    for it in cur:
        try:
            item_uid = int(it.get("uid") or 0)
        except (TypeError, ValueError):
            continue
        if item_uid == uid:
            removed_tok = str(it.get("tok") or "").strip()
        elif item_uid > 0:
            updated.append({"uid": item_uid, "tok": str(it.get("tok") or "").strip()})
    st.session_state["_cg_recent_accounts_override"] = updated
    st.session_state["_cg_pending_recent_cookie"] = encode_recent_accounts_cookie(updated)
    return removed_tok


def queue_session_cookie_write(token: str, remember_me: bool = True) -> None:
    max_age = 30 * 86400 if remember_me else 12 * 3600
    st.session_state["_cg_pending_sid_cookie"] = ("set", str(token), int(max_age))
    # Clear legacy `?sid=` from server-side query_params as well
    if "sid" in st.query_params:
        st.query_params.pop("sid", None)


def queue_session_cookie_clear() -> None:
    st.session_state["_cg_pending_sid_cookie"] = ("clear", "", 0)
    if "sid" in st.query_params:
        st.query_params.pop("sid", None)


def render_browser_bridge() -> None:
    """Emit zero-height JS bridge for cookie sync, `?sid=` URL scrubbing, and `spellcheck='false'`."""
    sid_op = st.session_state.pop("_cg_pending_sid_cookie", None)
    recent_val = st.session_state.pop("_cg_pending_recent_cookie", None)

    js_statements: list[str] = []
    if sid_op is not None:
        action, tok_val, max_age = sid_op
        if action == "set" and tok_val:
            safe_tok = json.dumps(tok_val)
            js_statements.append(
                f"doc.cookie = '{SID_COOKIE_NAME}=' + encodeURIComponent({safe_tok}) + '; Path=/; Max-Age={int(max_age)}; SameSite=Lax';"
            )
        else:
            js_statements.append(
                f"doc.cookie = '{SID_COOKIE_NAME}=; Path=/; Max-Age=0; SameSite=Lax';"
            )

    if recent_val is not None:
        safe_rec = json.dumps(recent_val)
        js_statements.append(
            f"doc.cookie = '{RECENT_COOKIE_NAME}=' + {safe_rec} + '; Path=/; Max-Age={90 * 86400}; SameSite=Lax';"
        )

    cookie_js = "\n".join(js_statements)
    html_code = f"""<style>div[data-testid="stElementContainer"]:has(.cg-bridge-marker){{display:none!important;margin:0!important;height:0!important;}}</style><span class="cg-bridge-marker"></span><script>
    (function() {{
      try {{
        var win = window;
        var doc = document;
        {cookie_js}
        if (win.location && win.location.search && win.location.search.indexOf('sid=') !== -1) {{
          var url = new URL(win.location.href);
          url.searchParams.delete('sid');
          win.history.replaceState({{}}, '', url.pathname + url.search + url.hash);
        }}
        function applyNoSpell(root) {{
          if (!root || !root.querySelectorAll) return;
          var nodes = root.querySelectorAll('input, textarea');
          for (var i = 0; i < nodes.length; i++) {{
            if (nodes[i].getAttribute('spellcheck') !== 'false') {{
              nodes[i].setAttribute('spellcheck', 'false');
            }}
          }}
        }}
        applyNoSpell(doc);
        if (!win.__cgSpellObserver) {{
          win.__cgSpellObserver = new MutationObserver(function() {{ applyNoSpell(doc); }});
          win.__cgSpellObserver.observe(doc.body, {{ childList: true, subtree: true }});
        }}
      }} catch (e) {{}}
    }})();
    </script>"""
    st.html(html_code, unsafe_allow_javascript=True)
