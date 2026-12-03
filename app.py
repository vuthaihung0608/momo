"""CapyGo — Smart Personal Finance Web Application.

Run with:
    streamlit run app.py
"""

from __future__ import annotations

import os
from datetime import timedelta

import streamlit as st
from dotenv import load_dotenv

load_dotenv()

from pages import advisor as page_advisor
from pages import forecast as page_forecast
from pages import overview as page_overview
from pages import settings as page_settings
from pages import spending as page_spending
from src.data_processing import get_user_ai_config
from ui.browser_bridge import (
    queue_session_cookie_clear,
    read_session_cookie,
    read_ui_prefs_cookie,
    render_browser_bridge,
)
from ui.components import render_floating_help_chat
from ui.i18n import cat_label, t
from ui.icons import get_favicon_path
from ui.layout import (
    _reset_session_for_user,
    _sign_out_user,
    is_any_dialog_open,
    open_profile_dialog,
    render_bank_sync_preview_modal,
    render_google_signin_screen,
    render_logout_confirm_dialog,
    render_onboarding_screen,
    render_quick_capture_dialog,
    render_sidebar_navigation,
    render_top_header,
)
from ui.service_adapter import (
    can_view_bill_for_row,
    ensure_email_watcher_running,
    ensure_webhook_server_running,
    exchange_google_oauth_code,
    get_available_months,
    get_transactions_since_id,
    get_user_by_id,
    get_user_sync_signature,
    load_transactions_from_db,
    sign_in_with_google_profile,
    validate_session_token,
)
from ui.theme import format_vnd, inject_global_css

_init_lang_pref = str(
    st.session_state.get("lang") or read_ui_prefs_cookie().get("lang") or "vi"
).strip().lower()
_page_doc_title = (
    "CapyGo · Spend smart, stay chill"
    if _init_lang_pref == "en"
    else "CapyGo · Chi tiêu thông thái, tâm thái thảnh thơi"
)

st.set_page_config(
    page_title=_page_doc_title,
    page_icon=get_favicon_path(),
    layout="wide",
    initial_sidebar_state="expanded",
)


def _init_state() -> None:
    ui_prefs = read_ui_prefs_cookie()
    if "theme_mode" not in st.session_state:
        st.session_state["theme_mode"] = ui_prefs.get("theme", "light")
    if "lang" not in st.session_state:
        st.session_state["lang"] = ui_prefs.get("lang", "vi")
    if "active_page" not in st.session_state:
        st.session_state["active_page"] = ui_prefs.get("page", "overview")
    if "selected_month" not in st.session_state and ui_prefs.get("month"):
        st.session_state["selected_month"] = ui_prefs["month"]
    if "auto_sync_enabled" not in st.session_state:
        st.session_state["auto_sync_enabled"] = True
    if "force_reload_db" not in st.session_state:
        st.session_state["force_reload_db"] = True
    if "current_user" not in st.session_state:
        sid_str = read_session_cookie()
        if sid_str:
            restored, st_code = validate_session_token(sid_str)
            if st_code == "ok" and restored is not None:
                st.session_state["current_user"] = restored
                st.session_state["active_session_token"] = sid_str
                st.session_state["monthly_budget"] = int(restored["monthly_budget"])
                st.query_params.pop("sid", None)
            else:
                st.session_state["current_user"] = None
                queue_session_cookie_clear()
                if st_code in ("expired", "revoked"):
                    st.session_state["auth_notice_msg"] = t(
                        "auth_session_expired_msg",
                        str(st.session_state.get("lang", "vi")),
                    )
        else:
            st.session_state["current_user"] = None


def _handle_google_oauth_callback() -> None:
    """Complete Google OAuth 2.0 redirect if `?code=...` is present in query params."""
    code = st.query_params.get("code")
    if not code:
        return
    code_str = code[0] if isinstance(code, list) else str(code)
    st.query_params.clear()
    profile, err = exchange_google_oauth_code(code_str)
    if err or profile is None:
        st.session_state["oauth_error_msg"] = err or "Đăng nhập Google không thành công."
        return
    user, u_err = sign_in_with_google_profile(
        email=profile["email"],
        full_name=profile.get("full_name", ""),
        avatar_url=profile.get("avatar_url", ""),
        google_sub=profile.get("google_sub", ""),
    )
    if u_err or user is None:
        st.session_state["oauth_error_msg"] = u_err or "Không thể khởi tạo tài khoản."
        return
    _reset_session_for_user(
        user,
        str(st.session_state.get("lang", "vi")),
        remember_me=True,
    )


@st.fragment(run_every=timedelta(seconds=4))
def _live_bank_sync_watcher(user_id: int, lang: str) -> None:
    """Lightweight 4-second poller — pauses whenever any dialog is open so open modals never close mid-entry."""
    if not st.session_state.get("auto_sync_enabled", True) or is_any_dialog_open():
        return
    cur_sig = get_user_sync_signature(user_id)
    prev_sig = st.session_state.get("db_sync_sig")
    if prev_sig is None:
        st.session_state["db_sync_sig"] = cur_sig
        return
    if cur_sig != prev_sig:
        prev_max_id = int(prev_sig[1])
        new_rows = get_transactions_since_id(user_id, prev_max_id)
        st.session_state["db_sync_sig"] = cur_sig
        st.session_state["force_reload_db"] = True
        if new_rows:
            latest = new_rows[-1]
            signed_amt = float(latest["amount"]) if latest["type"] == "income" else -float(latest["amount"])
            msg = (
                f"Đã đồng bộ {len(new_rows)} giao dịch mới: **{latest['description']}** "
                f"({format_vnd(signed_amt, show_sign=True)} → {cat_label(latest['category'], lang)})"
                if lang == "vi"
                else f"Synced {len(new_rows)} new transaction(s): **{latest['description']}** "
                f"({format_vnd(signed_amt, show_sign=True)} → {cat_label(latest['category'], lang)})"
            )
            st.session_state["incoming_sync_toast"] = msg
        st.rerun(scope="app")


webhook_ok, _webhook_port = ensure_webhook_server_running()
ensure_email_watcher_running()

_init_state()
_handle_google_oauth_callback()

theme_mode: str = st.session_state["theme_mode"]
lang: str = st.session_state["lang"]

user: dict | None = st.session_state.get("current_user")
if user is not None:
    active_tok = str(st.session_state.get("active_session_token") or "").strip()
    if active_tok:
        _, tok_status = validate_session_token(active_tok)
        if tok_status != "ok":
            _sign_out_user(all_devices=False, keep_recent=True)
            st.session_state["auth_notice_msg"] = t("auth_session_expired_msg", lang)
            user = None

if user is not None:
    fresh_user = get_user_by_id(user["id"])
    if fresh_user is not None:
        user = fresh_user
        st.session_state["current_user"] = user
    # Load per-user encrypted AI key & provider (isolates credentials across accounts)
    if st.session_state.get("_loaded_ai_uid") != int(user["id"]):
        ai_cfg = get_user_ai_config(int(user["id"]))
        st.session_state["gemini_api_key"] = ai_cfg["api_key"] or os.getenv("GEMINI_API_KEY", "")
        st.session_state["ai_provider"] = ai_cfg["provider"]
        st.session_state["_loaded_ai_uid"] = int(user["id"])

show_sidebar = bool(user is not None and user.get("onboarding_completed", False))
inject_global_css(theme_mode, show_sidebar=show_sidebar)

if st.session_state.get("oauth_error_msg"):
    st.error(st.session_state.pop("oauth_error_msg"))

# ---------------------------------------------------------------------------
# STATE A: Signed Out → Sign-In Gate
# ---------------------------------------------------------------------------
if user is None:
    render_top_header(user=None, theme_mode=theme_mode, lang=lang)
    render_google_signin_screen(theme_mode=theme_mode, lang=lang)
    render_floating_help_chat(lang=lang, api_key="", active_page="signin")
    render_browser_bridge()
    st.stop()

# ---------------------------------------------------------------------------
# STATE B: First-Time Sign-In → Mandatory Personal Onboarding
# ---------------------------------------------------------------------------
if not user.get("onboarding_completed", False):
    render_top_header(user=user, theme_mode=theme_mode, lang=lang)
    render_onboarding_screen(user=user, theme_mode=theme_mode, lang=lang)
    render_floating_help_chat(lang=lang, api_key="", active_page="onboarding")
    render_browser_bridge()
    st.stop()

# ---------------------------------------------------------------------------
# STATE C: Authenticated & Onboarded → Full-Width Commercial Workspace
# ---------------------------------------------------------------------------
if st.session_state.get("incoming_sync_toast"):
    st.toast(st.session_state.pop("incoming_sync_toast"), icon=":material/sync:")

if "monthly_budget" not in st.session_state:
    st.session_state["monthly_budget"] = int(user["monthly_budget"])

if "chat_messages" not in st.session_state:
    disp_name = user["full_name"] or user["email"]
    st.session_state["chat_messages"] = [
        {
            "role": "assistant",
            "content": (
                f"Xin chào **{disp_name}**! Mình là **CapyGo** — trợ lý tài chính cá nhân dựa trực tiếp trên dữ liệu giao dịch thực tế của bạn.\n\n"
                "Bạn có thể bấm câu hỏi gợi ý bên trên hoặc hỏi tự nhiên, ví dụ:\n"
                "- *\"Tôi tiêu nhiều nhất vào đâu?\"*\n"
                "- *\"Nếu tháng sau tôi mua laptop 15 triệu thì sao?\"*"
                if lang == "vi"
                else f"Hello **{disp_name}**! I'm **CapyGo** — your personal finance advisor grounded in your own live data."
            ),
            "chart": None,
            "source": "CapyGo",
        }
    ]

cur_db_sig = get_user_sync_signature(user["id"])
if (
    st.session_state.get("force_reload_db", True)
    or "transactions_df" not in st.session_state
    or st.session_state.get("db_sync_sig") != cur_db_sig
):
    st.session_state["transactions_df"] = load_transactions_from_db(user_id=user["id"])
    st.session_state["db_sync_sig"] = get_user_sync_signature(user["id"])
    st.session_state["force_reload_db"] = False

df = st.session_state["transactions_df"]
avail_months = get_available_months(df)
cur_sel_m = st.session_state.get("selected_month")
if not cur_sel_m or (cur_sel_m not in ("ALL", "LAST3") and cur_sel_m not in avail_months):
    st.session_state["selected_month"] = avail_months[0] if avail_months else "ALL"

pending_bill_sync = st.session_state.pop("pending_bill_sync_target", None)
if pending_bill_sync:
    target_ym = str(pending_bill_sync.get("year_month") or "")
    if st.session_state.get("selected_month") not in ("ALL", "LAST3") and target_ym in avail_months:
        st.session_state["selected_month"] = target_ym
    st.session_state["sb_month_selector"] = st.session_state["selected_month"]
    st.session_state["ov_period_mode"] = "all"
    st.session_state["ov_period_mode_vi"] = "all"
    st.session_state["ov_period_mode_en"] = "all"
    st.session_state["ov_search"] = ""
    for _fk in ("ov_type_f", "ov_type_f_vi", "ov_type_f_en", "ov_cat_f", "ov_cat_f_vi", "ov_cat_f_en"):
        st.session_state.pop(_fk, None)
    st.session_state["ov_tx_page"] = 1
    st.session_state["highlight_bill_tx_id"] = int(pending_bill_sync["tx_id"])

selected_month: str = st.session_state["selected_month"]
monthly_budget: int = int(st.session_state.get("monthly_budget", user["monthly_budget"]))
active_page: str = st.session_state["active_page"]
has_gemini = bool(str(st.session_state.get("gemini_api_key", "")).strip())

# 1. Left Sidebar Navigation + Month Selector + User Preferences Popover
render_sidebar_navigation(
    user=user,
    avail_months=avail_months,
    selected_month=selected_month,
    active_page=active_page,
    theme_mode=theme_mode,
    lang=lang,
)

# 2. Clean Commercial Top Header (Page Title | Sync Status Chip | 36px Refresh | + Ghi nhanh)
render_top_header(
    user=user,
    theme_mode=theme_mode,
    lang=lang,
    active_page=active_page,
    total_tx=len(df),
    selected_month=selected_month,
    has_gemini=has_gemini,
    webhook_ok=webhook_ok,
)

# 3. Full-Width Top-Level Page Content (NOT wrapped in st.columns/container so st.chat_input pins to bottom)
if active_page == "overview":
    page_overview.render(df, selected_month, float(monthly_budget), theme_mode=theme_mode, lang=lang, user=user)
elif active_page == "spending":
    page_spending.render(df, selected_month, float(monthly_budget), theme_mode=theme_mode, lang=lang, user=user)
elif active_page == "forecast":
    page_forecast.render(df, selected_month, float(monthly_budget), theme_mode=theme_mode, lang=lang, user=user)
elif active_page == "advisor":
    page_advisor.render(df, selected_month, float(monthly_budget), theme_mode=theme_mode, lang=lang, user=user)
elif active_page == "settings":
    page_settings.render(df, selected_month, float(monthly_budget), theme_mode=theme_mode, lang=lang, user=user)
else:
    page_overview.render(df, selected_month, float(monthly_budget), theme_mode=theme_mode, lang=lang, user=user)

# 4. Centralized Top-Level Dialog Dispatcher (Strictly 1 @st.dialog per run — zero dialog nesting!)
if st.session_state.get("show_bank_preview_modal"):
    render_bank_sync_preview_modal(user=user, theme_mode=theme_mode, lang=lang)
elif st.session_state.get("show_quick_capture_modal"):
    render_quick_capture_dialog(
        user=user,
        monthly_budget=monthly_budget,
        theme_mode=theme_mode,
        lang=lang,
    )
elif st.session_state.get("show_profile_modal"):
    open_profile_dialog(user=user, lang=lang)
elif st.session_state.get("show_logout_confirm_modal"):
    render_logout_confirm_dialog(user=user, theme_mode=theme_mode, lang=lang)
elif st.session_state.get("active_bill_modal_tx") is not None and "id" in df.columns:
    bill_tid = int(st.session_state["active_bill_modal_tx"])
    match_df = df.loc[df["id"] == bill_tid]
    if not match_df.empty and can_view_bill_for_row(match_df.iloc[0], user_id=int(user["id"])):
        page_overview.render_bill_viewer_modal(
            tx_row=match_df.iloc[0],
            user_id=int(user["id"]),
            theme_mode=theme_mode,
            lang=lang,
        )
    else:
        st.session_state.pop("active_bill_modal_tx", None)
elif st.session_state.get("pending_delete_tx_id") is not None and "id" in df.columns:
    del_tid = int(st.session_state["pending_delete_tx_id"])
    del_match = df.loc[df["id"] == del_tid]
    if not del_match.empty:
        page_overview.render_delete_tx_confirm_modal(
            tx_row=del_match.iloc[0],
            user_id=int(user["id"]),
            theme_mode=theme_mode,
            lang=lang,
        )
    else:
        st.session_state.pop("pending_delete_tx_id", None)

# 5. Browser Cookie & Spellcheck Bridge (placed after state updates so theme/lang/page/month sync atomically)
render_browser_bridge()

# 6. Background 4-Second Live Sync Fragment (paused automatically while any dialog is open)
_live_bank_sync_watcher(user["id"], lang)

# 7. Bottom-Right Floating Help Widget (automatically hidden on `advisor`)
if active_page != "advisor":
    render_floating_help_chat(
        lang=lang,
        api_key=str(st.session_state.get("gemini_api_key", "")),
        active_page=active_page,
    )
