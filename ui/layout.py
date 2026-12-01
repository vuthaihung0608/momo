"""Shared Shell Layout: Top Utility Header, Sidebar Navigation, Auth/Onboarding & Quick Capture Dialog."""

from __future__ import annotations

from datetime import date
import hashlib
import html
import os
import secrets

import pandas as pd
import streamlit as st

from src.auth import (
    authenticate_user,
    complete_user_onboarding,
    create_user_session,
    delete_user_session,
    get_google_oauth_url,
    is_google_oauth_configured,
    list_google_accounts,
    regenerate_webhook_token,
    register_user,
    sign_in_with_google_profile,
    update_user_profile,
)
from src.capture import (
    SAMPLE_BANK_NOTIFICATIONS,
    parse_bank_notification,
    parse_bill_image,
    parse_quick_text,
)
from src.data_processing import (
    get_email_sync_config,
    get_recent_webhook_events,
    get_user_ai_config,
    insert_transaction,
    is_dev_mode,
    save_user_bill_image,
)
from src.email_bank_sync import (
    SAMPLE_BANK_EMAILS,
    import_selected_bank_transactions,
    preview_user_bank_emails,
    save_and_test_email_config,
    simulate_bank_email_preview,
)
from src.webhook_server import (
    get_webhook_base_url,
    send_live_test_webhook,
)
from ui.i18n import cat_label, fmt_month_label, t
from ui.icons import brand_logo_svg, capygo_logo_html, google_logo_svg, icon_svg
from ui.theme import EXPENSE_CATEGORIES, format_relative_time_vi, format_vnd, get_palette

OCCUPATION_OPTIONS = {
    "vi": [
        "Sinh viên đại học",
        "Người trẻ mới đi làm",
        "Làm việc tự do",
        "Nhân viên văn phòng",
        "Kinh doanh cá nhân",
        "Khác",
    ],
    "en": [
        "University Student",
        "Young Professional",
        "Freelancer",
        "Office Staff / Manager",
        "Small Business Owner",
        "Other",
    ],
}

GOAL_OPTIONS = {
    "vi": [
        "Kiểm soát chi tiêu cuối tháng và tránh thiếu hụt",
        "Xây quỹ dự phòng (3–6 tháng chi phí)",
        "Tiết kiệm cho mục tiêu lớn (mua máy tính, xe, du lịch)",
        "Cắt giảm khoản chi nhỏ lặp lại và gói định kỳ thừa",
    ],
    "en": [
        "Control month-end spending & stay within budget",
        "Build a 3–6 month emergency fund",
        "Save for a big purchase (Laptop, vehicle, travel)",
        "Cut micro-spending leaks & unused subscriptions",
    ],
}

BANK_CHOICES = [
    "MBBank",
    "Vietcombank",
    "Techcombank",
    "ACB",
    "TPBank",
    "VPBank",
    "BIDV",
    "VietinBank",
    "MoMo",
    "ZaloPay",
]

AVATAR_GRADIENTS = [
    "linear-gradient(135deg, #EC4899, #9D174D)",
    "linear-gradient(135deg, #D81B60, #880E4F)",
    "linear-gradient(135deg, #9333EA, #6B21A8)",
    "linear-gradient(135deg, #E11D48, #9F1239)",
    "linear-gradient(135deg, #C026D3, #86198F)",
    "linear-gradient(135deg, #059669, #065F46)",
]


def _avatar_gradient_for(email: str) -> str:
    idx = int(hashlib.md5(email.encode("utf-8")).hexdigest()[:8], 16) % len(AVATAR_GRADIENTS)
    return AVATAR_GRADIENTS[idx]


def _initials_for(full_name: str, email: str) -> str:
    words = [w for w in str(full_name or "").strip().split() if w]
    if len(words) >= 2:
        return (words[0][0] + words[-1][0]).upper()
    if len(words) == 1:
        return words[0][:2].upper()
    return (str(email or "ML")[:2]).upper()


def is_any_dialog_open() -> bool:
    """Return True whenever any modal dialog is active so background fragments pause cleanly."""
    return bool(
        st.session_state.get("show_quick_capture_modal")
        or st.session_state.get("show_bank_preview_modal")
        or st.session_state.get("show_profile_modal")
        or st.session_state.get("active_bill_modal_tx") is not None
        or st.session_state.get("pending_delete_tx_id") is not None
    )


def _set_language(new_lang: str) -> None:
    """Immediately update UI language before next script run and refresh untouched welcome messages."""
    target = "en" if str(new_lang or "").strip().lower() == "en" else "vi"
    st.session_state["lang"] = target

    # Refresh untouched initial Help greeting so floating help widget switches language immediately
    help_msgs = st.session_state.get("help_messages")
    if isinstance(help_msgs, list) and len(help_msgs) == 1 and help_msgs[0].get("role") == "assistant":
        st.session_state["help_messages"] = [{"role": "assistant", "content": t("help_welcome", target)}]

    # Refresh untouched initial AI Advisor greeting if user hasn't sent any messages yet
    chat_msgs = st.session_state.get("chat_messages")
    cur_user = st.session_state.get("current_user")
    if (
        isinstance(chat_msgs, list)
        and len(chat_msgs) == 1
        and chat_msgs[0].get("role") == "assistant"
        and cur_user
    ):
        disp_name = cur_user.get("full_name") or cur_user.get("email") or "User"
        st.session_state["chat_messages"] = [
            {
                "role": "assistant",
                "content": (
                    f"Xin chào **{disp_name}**! Mình là **CapyGo** — trợ lý tài chính cá nhân dựa trực tiếp trên dữ liệu giao dịch thực tế của bạn.\n\n"
                    "Bạn có thể bấm câu hỏi gợi ý bên trên hoặc hỏi tự nhiên, ví dụ:\n"
                    "- *\"Tôi tiêu nhiều nhất vào đâu?\"*\n"
                    "- *\"Nếu tháng sau tôi mua laptop 15 triệu thì sao?\"*"
                    if target == "vi"
                    else f"Hello **{disp_name}**! I'm **CapyGo** — your personal finance advisor grounded in your own live data."
                ),
                "chart": None,
                "source": "CapyGo",
            }
        ]


def _toggle_language() -> None:
    cur = str(st.session_state.get("lang", "vi")).lower()
    _set_language("en" if cur == "vi" else "vi")


def _set_theme_mode(new_theme: str) -> None:
    """Immediately update UI theme ('light' | 'dark') before next script run."""
    target = "dark" if str(new_theme or "").strip().lower() == "dark" else "light"
    st.session_state["theme_mode"] = target


def _toggle_theme_mode() -> None:
    cur = str(st.session_state.get("theme_mode", "light")).lower()
    _set_theme_mode("dark" if cur == "light" else "light")


def open_quick_capture_modal(tab: str = "quick") -> None:
    """Open the `+ Ghi nhanh` dialog on the requested tab ('quick' | 'bill' | 'bank') without nesting."""
    clean_tab = tab if tab in ("quick", "bill", "bank") else "quick"
    st.session_state["pending_qc_tab"] = clean_tab
    st.session_state["show_bank_preview_modal"] = False
    st.session_state["show_profile_modal"] = False
    st.session_state.pop("active_bill_modal_tx", None)
    st.session_state.pop("pending_delete_tx_id", None)
    st.session_state["show_quick_capture_modal"] = True


def _dismiss_quick_capture_modal() -> None:
    st.session_state["show_quick_capture_modal"] = False


def _dismiss_bank_preview_modal() -> None:
    st.session_state["show_bank_preview_modal"] = False


def _dismiss_profile_modal() -> None:
    st.session_state["show_profile_modal"] = False


def _reset_session_for_user(user: dict, lang: str) -> None:
    st.session_state["current_user"] = user
    st.session_state["monthly_budget"] = int(user["monthly_budget"])
    ai_cfg = get_user_ai_config(int(user["id"]))
    st.session_state["gemini_api_key"] = ai_cfg["api_key"]
    st.session_state["ai_provider"] = ai_cfg["provider"]
    st.session_state["force_reload_db"] = True
    st.session_state["selected_month"] = None
    for k in (
        "db_sync_sig",
        "pending_bill",
        "pending_bill_bytes",
        "pending_bank",
        "bank_sync_preview",
        "active_bill_modal_tx",
        "settings_budget_text",
        "pending_settings_budget_text",
        "settings_ai_test_feedback",
    ):
        st.session_state.pop(k, None)
    st.session_state["show_bank_preview_modal"] = False
    st.session_state["show_quick_capture_modal"] = False
    st.session_state["show_profile_modal"] = False
    st.query_params["sid"] = create_user_session(user["id"])
    display = user["full_name"] or user["email"]
    st.session_state["chat_messages"] = [
        {
            "role": "assistant",
            "content": (
                f"Xin chào **{display}**! Mình là **CapyGo** — trợ lý tài chính cá nhân phân tích trực tiếp trên dữ liệu giao dịch của riêng bạn.\n\n"
                "Bạn có thể chọn nhanh câu hỏi gợi ý bên trên hoặc nhập câu hỏi về chi tiêu, ngân sách và kế hoạch tiết kiệm ở bên dưới."
                if lang == "vi"
                else f"Hello **{display}**! I'm **CapyGo** — your personal finance advisor grounded in your own transaction data."
            ),
            "chart": None,
            "source": "CapyGo",
        }
    ]


def _sign_out_user() -> None:
    sid = st.query_params.get("sid")
    sid_str = sid[0] if isinstance(sid, list) else str(sid or "")
    if sid_str:
        delete_user_session(sid_str)
    st.query_params.pop("sid", None)
    for k in (
        "current_user",
        "transactions_df",
        "selected_month",
        "db_sync_sig",
        "gemini_api_key",
        "ai_provider",
        "pending_bill",
        "pending_bill_bytes",
        "pending_bank",
        "bank_sync_preview",
        "show_bank_preview_modal",
        "show_quick_capture_modal",
        "show_profile_modal",
        "active_bill_modal_tx",
        "settings_budget_text",
        "pending_settings_budget_text",
        "settings_ai_test_feedback",
        "chat_messages",
        "last_capture_feedback",
    ):
        st.session_state.pop(k, None)
    st.session_state["force_reload_db"] = True
    st.session_state["active_page"] = "overview"


def _open_bank_preview_batch(preview_res: dict) -> None:
    """Close any open dialog (`+ Ghi nhanh` / Profile / Bill) and queue Bank Sync Preview modal for next run."""
    batch_id = int(st.session_state.get("bank_preview_batch_id", 0)) + 1
    st.session_state["bank_preview_batch_id"] = batch_id
    st.session_state["bank_sync_preview"] = preview_res
    for idx in range(len(preview_res.get("candidates") or [])):
        st.session_state[f"bs_chk_{batch_id}_{idx}"] = True
    st.session_state["show_quick_capture_modal"] = False
    st.session_state["show_profile_modal"] = False
    st.session_state.pop("active_bill_modal_tx", None)
    st.session_state["show_bank_preview_modal"] = True


def _set_all_preview_checks(batch_id: int, total: int, checked: bool) -> None:
    for idx in range(total):
        st.session_state[f"bs_chk_{batch_id}_{idx}"] = checked


def _fmt_preview_ts(ts: str, fallback_date: str = "") -> str:
    raw = str(ts or fallback_date or "").strip()
    if len(raw) >= 19 and raw[4] == "-" and raw[7] == "-":
        return f"{raw[8:10]}/{raw[5:7]}/{raw[0:4]} {raw[11:19]}"
    if len(raw) >= 10 and raw[4] == "-" and raw[7] == "-":
        return f"{raw[8:10]}/{raw[5:7]}/{raw[0:4]}"
    return raw


@st.dialog(
    "Xem trước & Chọn giao dịch đồng bộ ngân hàng",
    width="large",
    icon=":material/fact_check:",
    on_dismiss=_dismiss_bank_preview_modal,
)
def render_bank_sync_preview_modal(user: dict, theme_mode: str, lang: str) -> None:
    """Step 2 Interactive Preview Modal: Select/Deselect newly scanned or previously deleted bank transactions."""
    p = get_palette(theme_mode)
    preview_data = st.session_state.get("bank_sync_preview") or {}
    candidates: list[dict] = list(preview_data.get("candidates") or [])
    scanned_n = int(preview_data.get("scanned") or 0)
    skipped_active = int(preview_data.get("skipped_active") or 0)
    lookback_days = int(preview_data.get("lookback_days") or 7)
    batch_id = int(st.session_state.get("bank_preview_batch_id", 0))

    st.markdown(
        f"""
        <div style="display:flex;flex-wrap:wrap;gap:10px;align-items:center;justify-content:space-between;
                    padding:10px 14px;border-radius:10px;border:1px solid {p['border']};
                    background:{p['surface_alt']};margin-bottom:12px;font-size:0.84rem;color:{p['ink']};">
            <div>
                <strong>{('Đã quét' if lang == 'vi' else 'Scanned')}:</strong> {scanned_n} email ({lookback_days} {('ngày' if lang == 'vi' else 'days')})
                &nbsp;·&nbsp;
                <strong>{('Đang có trong sổ (bỏ qua)' if lang == 'vi' else 'Active in ledger (skipped)')}:</strong> {skipped_active}
            </div>
            <div style="font-weight:700;color:{p['primary']};">
                {len(candidates)} {('giao dịch sẵn sàng thêm' if lang == 'vi' else 'ready to import')}
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    if not candidates:
        st.info(
            f"Tất cả giao dịch hợp lệ trong **{lookback_days} ngày** gần nhất đều đã có trong dữ liệu hiện tại của bạn. "
            "Nếu giao dịch bạn muốn khôi phục cũ hơn, hãy mở **+ Ghi nhanh → Bank Sync**, chọn phạm vi **14 ngày** hoặc **30 ngày** rồi quét lại."
            if lang == "vi"
            else f"All bank transactions from the past **{lookback_days} days** are already active in your data."
        )
        if st.button("Đóng" if lang == "vi" else "Close", width="stretch", key=f"bs_empty_close_{batch_id}"):
            st.session_state["show_bank_preview_modal"] = False
            st.rerun()
        return

    for idx in range(len(candidates)):
        chk_k = f"bs_chk_{batch_id}_{idx}"
        if chk_k not in st.session_state:
            st.session_state[chk_k] = True

    tb_c1, tb_c2, tb_c3 = st.columns([1.2, 1.35, 3.0], vertical_alignment="center")
    with tb_c1:
        st.button(
            "Chọn tất cả" if lang == "vi" else "Select All",
            icon=":material/select_all:",
            key=f"bs_sel_all_{batch_id}",
            width="stretch",
            on_click=_set_all_preview_checks,
            args=(batch_id, len(candidates), True),
        )
    with tb_c2:
        st.button(
            "Bỏ chọn tất cả" if lang == "vi" else "Deselect All",
            icon=":material/deselect:",
            key=f"bs_desel_all_{batch_id}",
            width="stretch",
            on_click=_set_all_preview_checks,
            args=(batch_id, len(candidates), False),
        )
    with tb_c3:
        st.caption(
            "Tích chọn các giao dịch bạn muốn lưu vào sổ giao dịch (bao gồm giao dịch mới và giao dịch bạn đã xóa trước đó)."
            if lang == "vi"
            else "Check the transactions you want to import into your active ledger."
        )

    st.markdown(
        f"""
        <div style="display:grid;grid-template-columns:42px 1.25fr 0.72fr 1.0fr 2.0fr 0.88fr;gap:12px;
                    padding:8px 10px;border-radius:8px;background:{p['surface_alt']};
                    border:1px solid {p['border']};font-size:0.74rem;font-weight:700;
                    color:{p['muted']};text-transform:uppercase;letter-spacing:0.03em;margin:6px 0 4px 0;">
            <div></div>
            <div>{('Thời gian' if lang == 'vi' else 'Timestamp')}</div>
            <div>{('Loại' if lang == 'vi' else 'Type')}</div>
            <div style="text-align:right;padding-right:10px;">{('Số tiền' if lang == 'vi' else 'Amount')}</div>
            <div>{('Nội dung' if lang == 'vi' else 'Content / Memo')}</div>
            <div>{('Danh mục' if lang == 'vi' else 'Category')}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    list_box = st.container(height=360, border=True) if len(candidates) > 4 else st.container(border=True)
    selected_indices: list[int] = []
    with list_box:
        for idx, item in enumerate(candidates):
            chk_key = f"bs_chk_{batch_id}_{idx}"
            r_chk, r_ts, r_type, r_amt, r_memo, r_cat = st.columns(
                [0.42, 1.25, 0.72, 1.0, 2.0, 0.88],
                vertical_alignment="center",
            )
            with r_chk:
                checked = st.checkbox(
                    f"select_{idx}",
                    key=chk_key,
                    label_visibility="collapsed",
                )
            if checked:
                selected_indices.append(idx)

            is_inc = str(item.get("type", "")).lower() == "income"
            ts_disp = _fmt_preview_ts(str(item.get("tx_timestamp") or ""), str(item.get("date") or ""))
            bank_disp = str(item.get("bank_name") or ("Ngân hàng" if lang == "vi" else "Bank"))
            amt_val = float(item.get("amount") or 0)
            amt_signed = amt_val if is_inc else -amt_val
            amt_col = p["success"] if is_inc else p["danger"]
            type_lbl = ("+ Thu" if lang == "vi" else "+ In") if is_inc else ("− Chi" if lang == "vi" else "− Out")
            type_bg = "rgba(16,185,129,0.14)" if is_inc else "rgba(239,68,68,0.14)"
            memo_txt = str(item.get("transfer_memo") or item.get("description") or "—").strip()
            meta_parts: list[str] = []
            if item.get("counterparty"):
                meta_parts.append(str(item["counterparty"]))
            if item.get("reference_code"):
                ref_lbl = "Mã GD" if lang == "vi" else "Ref"
                meta_parts.append(f"{ref_lbl}: {item['reference_code']}")
            meta_sub = " · ".join(meta_parts)

            with r_ts:
                st.markdown(
                    f"<div style='font-size:0.80rem;font-weight:600;color:{p['ink']};line-height:1.25;'>{html.escape(ts_disp)}</div>"
                    f"<div style='font-size:0.71rem;color:{p['muted']};margin-top:2px;'>{html.escape(bank_disp)}</div>",
                    unsafe_allow_html=True,
                )
            with r_type:
                st.markdown(
                    f"<span style='display:inline-block;padding:2px 9px;border-radius:999px;font-size:0.74rem;"
                    f"font-weight:700;color:{amt_col};background:{type_bg};'>{html.escape(type_lbl)}</span>",
                    unsafe_allow_html=True,
                )
            with r_amt:
                st.markdown(
                    f"<div class='ml-num' style='text-align:right;padding-right:10px;font-size:0.84rem;font-weight:700;color:{amt_col};'>"
                    f"{html.escape(format_vnd(amt_signed, show_sign=True))}</div>",
                    unsafe_allow_html=True,
                )
            with r_memo:
                sub_html = (
                    f"<div style='font-size:0.71rem;color:{p['muted']};margin-top:2px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;'>{html.escape(meta_sub)}</div>"
                    if meta_sub
                    else ""
                )
                st.markdown(
                    f"<div style='font-size:0.81rem;color:{p['ink']};font-weight:500;line-height:1.3;'>{html.escape(memo_txt)}</div>{sub_html}",
                    unsafe_allow_html=True,
                )
            with r_cat:
                cat_disp = cat_label(str(item.get("category") or "Other"), lang)
                st.markdown(
                    f"<span style='display:inline-block;padding:2px 8px;border-radius:7px;font-size:0.73rem;"
                    f"border:1px solid {p['border']};background:{p['surface_alt']};color:{p['ink_secondary']};'>"
                    f"{html.escape(cat_disp)}</span>",
                    unsafe_allow_html=True,
                )
            if idx < len(candidates) - 1:
                st.markdown(
                    f"<hr style='margin:5px 0;border:none;border-top:1px solid {p['border']};opacity:0.65;'/>",
                    unsafe_allow_html=True,
                )

    sel_items = [candidates[i] for i in selected_indices]
    sel_inc = sum(float(it.get("amount") or 0) for it in sel_items if str(it.get("type", "")).lower() == "income")
    sel_exp = sum(float(it.get("amount") or 0) for it in sel_items if str(it.get("type", "")).lower() != "income")
    inc_disp = format_vnd(sel_inc, show_sign=True) if sel_inc > 0 else "0 đ"
    exp_disp = format_vnd(-sel_exp, show_sign=True) if sel_exp > 0 else "0 đ"
    st.markdown(
        f"""
        <div style="display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:8px;
                    padding:9px 12px;margin:8px 0 12px 0;border-radius:9px;border:1px solid {p['border']};
                    background:{p['surface_alt']};font-size:0.82rem;color:{p['ink']};">
            <div><strong>{('Đã chọn' if lang == 'vi' else 'Selected')}:</strong> {len(sel_items)} / {len(candidates)} {html.escape(t('tx_short', lang))}</div>
            <div class="ml-num">
                <span style="color:{p['success']};font-weight:700;">{html.escape(inc_disp)}</span>
                &nbsp;|&nbsp;
                <span style="color:{p['danger']};font-weight:700;">{html.escape(exp_disp)}</span>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    f_c1, f_c2 = st.columns([2.2, 1.0])
    with f_c1:
        confirm_lbl = (
            f"Thêm {len(sel_items)} giao dịch vào dữ liệu"
            if lang == "vi"
            else f"Import {len(sel_items)} Selected Transaction(s)"
        )
        if st.button(
            confirm_lbl,
            type="primary",
            icon=":material/download_done:",
            width="stretch",
            disabled=(len(sel_items) == 0),
            key=f"bs_import_confirm_{batch_id}",
        ):
            imp_res = import_selected_bank_transactions(user_id=user["id"], selected_items=sel_items)
            remaining = [candidates[i] for i in range(len(candidates)) if i not in set(selected_indices)]
            if remaining:
                next_batch_id = batch_id + 1
                st.session_state["bank_preview_batch_id"] = next_batch_id
                preview_data["candidates"] = remaining
                preview_data["skipped_active"] = skipped_active + int(imp_res.get("inserted", 0))
                st.session_state["bank_sync_preview"] = preview_data
                for r_idx in range(len(remaining)):
                    st.session_state[f"bs_chk_{next_batch_id}_{r_idx}"] = True
            else:
                st.session_state.pop("bank_sync_preview", None)
            st.session_state["show_bank_preview_modal"] = False
            st.session_state.pop("transactions_df", None)
            st.session_state.pop("db_sync_sig", None)
            st.session_state["force_reload_db"] = True
            added_cnt = int(imp_res.get("inserted", 0))
            st.toast(
                f"Đã thêm thành công {added_cnt} giao dịch đã chọn!"
                if lang == "vi"
                else f"Successfully imported {added_cnt} selected transaction(s)!"
            )
            st.rerun()
    with f_c2:
        if st.button(
            "Đóng" if lang == "vi" else "Close",
            icon=":material/close:",
            width="stretch",
            key=f"bs_cancel_modal_{batch_id}",
        ):
            st.session_state["show_bank_preview_modal"] = False
            st.rerun()


# Keep underscore alias for backward compatibility with any external imports
_render_bank_sync_preview_modal = render_bank_sync_preview_modal


@st.dialog("Hồ sơ cá nhân", on_dismiss=_dismiss_profile_modal)
def open_profile_dialog(user: dict, lang: str = "vi") -> None:
    """Allow signed-in users to edit their personal financial profile."""
    st.caption(f"Email: **{user['email']}**")
    occ_opts = OCCUPATION_OPTIONS.get(lang, OCCUPATION_OPTIONS["vi"])
    goal_opts = GOAL_OPTIONS.get(lang, GOAL_OPTIONS["vi"])

    cur_occ = user.get("occupation") or occ_opts[0]
    if cur_occ not in occ_opts:
        occ_opts = [cur_occ] + occ_opts
    cur_goal = user.get("financial_goal") or goal_opts[0]
    if cur_goal not in goal_opts:
        goal_opts = [cur_goal] + goal_opts

    with st.form("ml_edit_profile_form"):
        new_name = st.text_input(t("onboard_name_lbl", lang), value=user.get("full_name", ""))
        new_occ = st.selectbox(t("onboard_occ_lbl", lang), options=occ_opts, index=occ_opts.index(cur_occ))
        c1, c2 = st.columns(2)
        with c1:
            new_inc = st.number_input(
                t("onboard_inc_lbl", lang),
                min_value=0,
                max_value=500_000_000,
                value=int(user.get("monthly_income") or 10_000_000),
                step=500_000,
            )
        with c2:
            new_bud = st.number_input(
                t("onboard_bud_lbl", lang),
                min_value=100_000,
                max_value=10_000_000_000,
                value=max(100_000, int(user.get("monthly_budget") or 8_000_000)),
                step=500_000,
            )
        new_goal = st.selectbox(t("onboard_goal_lbl", lang), options=goal_opts, index=goal_opts.index(cur_goal))
        cur_banks = [b for b in (user.get("preferred_banks") or []) if b in BANK_CHOICES]
        new_banks = st.multiselect(t("onboard_banks_lbl", lang), options=BANK_CHOICES, default=cur_banks)

        if is_dev_mode():
            new_secret = st.text_input(
                "Mã bảo mật Webhook (tùy chọn)" if lang == "vi" else "Optional Webhook Secret",
                value=user.get("webhook_secret", ""),
            )
        else:
            new_secret = user.get("webhook_secret", "")

        saved = st.form_submit_button(
            "Lưu thay đổi hồ sơ" if lang == "vi" else "Save Profile Changes",
            type="primary",
            width="stretch",
        )

    if saved:
        updated, err = update_user_profile(
            user_id=user["id"],
            full_name=new_name,
            occupation=new_occ,
            monthly_income=float(new_inc),
            monthly_budget=float(new_bud),
            financial_goal=new_goal,
            preferred_banks=new_banks,
            webhook_secret=new_secret,
        )
        if err or updated is None:
            st.error(err)
        else:
            st.session_state["current_user"] = updated
            st.session_state["monthly_budget"] = int(updated["monthly_budget"])
            st.session_state["pending_settings_budget_text"] = f"{int(updated['monthly_budget']):,}".replace(",", ".")
            st.session_state["show_profile_modal"] = False
            st.toast("Đã cập nhật hồ sơ cá nhân!" if lang == "vi" else "Profile updated!")
            st.rerun()

    if is_dev_mode():
        st.divider()
        if st.button(
            "Đổi mã Webhook Token mới" if lang == "vi" else "Rotate Webhook Token",
            icon=":material/key:",
            width="stretch",
        ):
            updated = regenerate_webhook_token(user["id"])
            if updated:
                st.session_state["current_user"] = updated
                st.toast("Đã tạo mã mới!" if lang == "vi" else "Token rotated!")
                st.rerun()


def _on_sidebar_month_change() -> None:
    chosen = st.session_state.get("sb_month_selector")
    if chosen:
        st.session_state["selected_month"] = chosen
        st.session_state["ov_tx_page"] = 1


def render_sidebar_navigation(
    user: dict,
    avail_months: list[str],
    selected_month: str,
    active_page: str,
    theme_mode: str,
    lang: str,
) -> None:
    """Render Region 1: Full-Height Left Sidebar (Brand + 5-Item Nav + Month Selector + User Preferences + Profile/Logout)."""
    with st.sidebar:
        st.markdown(
            f"""
            <div class="ml-sb-brand">
                {capygo_logo_html(100, variant="sidebar_hero", theme_mode=theme_mode)}
                <div class="ml-sb-brand-title">
                    <span>CapyGo</span>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        nav_defs = [
            ("overview", t("nav_overview", lang), ":material/home:"),
            ("spending", t("nav_spending", lang), ":material/trending_up:"),
            ("forecast", t("nav_forecast", lang), ":material/insights:"),
            ("advisor", t("nav_advisor", lang), ":material/auto_awesome:"),
            ("settings", t("nav_settings", lang), ":material/settings:"),
        ]
        for key, label, ic in nav_defs:
            btn_type = "primary" if active_page == key else "tertiary"
            if st.button(label, icon=ic, key=f"sb_nav_{key}", type=btn_type, width="stretch"):
                st.session_state["active_page"] = key
                st.rerun()

        st.markdown("<hr/>", unsafe_allow_html=True)

        month_choices = list(avail_months)
        if avail_months:
            month_choices.append("LAST3")
        month_choices.append("ALL")

        if selected_month in month_choices:
            st.session_state["sb_month_selector"] = selected_month
        elif month_choices:
            st.session_state["sb_month_selector"] = month_choices[0]

        st.selectbox(
            t("history_title", lang),
            options=month_choices,
            format_func=lambda m: fmt_month_label(m, lang=lang),
            key="sb_month_selector",
            on_change=_on_sidebar_month_change,
        )

        st.markdown("<div style='height:22px;'></div>", unsafe_allow_html=True)

        display_name = user.get("full_name") or user.get("email") or "Người dùng"
        role_lbl = user.get("occupation") or ("Cá nhân" if lang == "vi" else "Personal")
        initials = _initials_for(display_name, user.get("email", "ML"))
        grad = _avatar_gradient_for(user.get("email", "ML"))
        avatar_html = (
            f'<img src="{html.escape(user["avatar_url"])}" alt="avatar"/>'
            if user.get("avatar_url")
            else html.escape(initials)
        )
        st.markdown(
            f"""
            <div class="ml-sb-user-card" title="{html.escape(user.get('email', ''))}">
                <div class="ml-avatar-circle" style="background:{grad};">{avatar_html}</div>
                <div style="min-width:0;flex:1;">
                    <div class="ml-sb-user-name">{html.escape(display_name)}</div>
                    <div class="ml-sb-user-role">({html.escape(role_lbl[:28])})</div>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        # User Preferences Popover ("Ngôn ngữ" & "Giao diện") placed directly above Profile / Logout
        with st.popover(t("user_prefs_btn", lang), icon=":material/tune:", width="stretch"):
            st.markdown(f"**{t('pref_language', lang)}**")
            l_c1, l_c2 = st.columns(2, gap="small")
            with l_c1:
                st.button(
                    "Tiếng Việt (VI)",
                    key="sb_pref_lang_vi",
                    type="primary" if lang == "vi" else "secondary",
                    on_click=_set_language,
                    args=("vi",),
                    width="stretch",
                )
            with l_c2:
                st.button(
                    "English (EN)",
                    key="sb_pref_lang_en",
                    type="primary" if lang == "en" else "secondary",
                    on_click=_set_language,
                    args=("en",),
                    width="stretch",
                )

            st.markdown(f"**{t('pref_theme', lang)}**")
            t_c1, t_c2 = st.columns(2, gap="small")
            with t_c1:
                st.button(
                    t("theme_light", lang),
                    icon=":material/light_mode:",
                    key="sb_pref_theme_light",
                    type="primary" if theme_mode == "light" else "secondary",
                    on_click=_set_theme_mode,
                    args=("light",),
                    width="stretch",
                )
            with t_c2:
                st.button(
                    t("theme_dark", lang),
                    icon=":material/dark_mode:",
                    key="sb_pref_theme_dark",
                    type="primary" if theme_mode == "dark" else "secondary",
                    on_click=_set_theme_mode,
                    args=("dark",),
                    width="stretch",
                )

        u_c1, u_c2 = st.columns([0.88, 1.12], gap="small")
        with u_c1:
            if st.button(
                t("edit_profile", lang),
                icon=":material/manage_accounts:",
                key="sb_btn_profile",
                type="secondary",
                width="stretch",
            ):
                st.session_state["show_quick_capture_modal"] = False
                st.session_state["show_bank_preview_modal"] = False
                st.session_state.pop("active_bill_modal_tx", None)
                st.session_state.pop("pending_delete_tx_id", None)
                st.session_state["show_profile_modal"] = True
                st.rerun()
        with u_c2:
            if st.button(
                t("logout", lang),
                icon=":material/logout:",
                key="sb_btn_logout",
                type="secondary",
                width="stretch",
            ):
                _sign_out_user()
                st.rerun()


def render_top_header(
    user: dict | None,
    theme_mode: str,
    lang: str,
    active_page: str = "overview",
    total_tx: int = 0,
    selected_month: str = "ALL",
    has_gemini: bool = False,
    webhook_ok: bool = True,
) -> None:
    """Render Commercial Top Header:
    - Signed out / Onboarding (no sidebar): Brand left | VI/EN + Sáng/Tối (+ Đăng xuất) right.
    - Signed in & Onboarded: Page Title left | Real Sync Status Chip + 36px Refresh icon + `+ Ghi nhanh` right.
    """
    _ = (total_tx, selected_month, has_gemini)  # Kept for signature backward compatibility
    p = get_palette(theme_mode)

    with st.container():
        st.markdown('<div class="ml-topbar-marker"></div>', unsafe_allow_html=True)

        # Signed-Out Minimal Header
        if user is None:
            c_brand, _, c_lang, c_theme = st.columns(
                [2.8, 4.6, 1.25, 1.25], vertical_alignment="center"
            )
            with c_brand:
                st.markdown(
                    f"""
                    <div style="display:flex;align-items:center;gap:10px;">
                        {capygo_logo_html(36, variant="squircle", theme_mode=theme_mode)}
                        <span style="font-size:1.16rem;font-weight:700;color:{p['ink']};letter-spacing:-0.02em;">CapyGo</span>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
            with c_lang:
                lang_btn_lbl = "EN" if lang == "vi" else "VI"
                st.button(
                    lang_btn_lbl,
                    icon=":material/translate:",
                    key="btn_toggle_lang_guest",
                    on_click=_toggle_language,
                    width="stretch",
                )
            with c_theme:
                theme_lbl = t("theme_dark", lang) if theme_mode == "light" else t("theme_light", lang)
                theme_ic = ":material/dark_mode:" if theme_mode == "light" else ":material/light_mode:"
                st.button(
                    theme_lbl,
                    icon=theme_ic,
                    key="btn_toggle_theme",
                    on_click=_toggle_theme_mode,
                    width="stretch",
                )
            return

        # Onboarding Minimal Header
        if not user.get("onboarding_completed", False):
            c_brand, _, c_lang, c_theme, c_logout = st.columns(
                [2.6, 2.7, 1.25, 1.25, 1.4], vertical_alignment="center"
            )
            with c_brand:
                st.markdown(
                    f"""
                    <div style="display:flex;align-items:center;gap:10px;">
                        {capygo_logo_html(36, variant="squircle", theme_mode=theme_mode)}
                        <span style="font-size:1.16rem;font-weight:700;color:{p['ink']};letter-spacing:-0.02em;">CapyGo</span>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
            with c_lang:
                lang_btn_lbl = "EN" if lang == "vi" else "VI"
                st.button(
                    lang_btn_lbl,
                    icon=":material/translate:",
                    key="btn_toggle_lang_onb",
                    on_click=_toggle_language,
                    width="stretch",
                )
            with c_theme:
                theme_lbl = t("theme_dark", lang) if theme_mode == "light" else t("theme_light", lang)
                theme_ic = ":material/dark_mode:" if theme_mode == "light" else ":material/light_mode:"
                st.button(
                    theme_lbl,
                    icon=theme_ic,
                    key="btn_toggle_theme",
                    on_click=_toggle_theme_mode,
                    width="stretch",
                )
            with c_logout:
                if st.button(t("logout", lang), icon=":material/logout:", key="btn_logout", width="stretch"):
                    _sign_out_user()
                    st.rerun()
            return

        # Signed-In & Onboarded Commercial Header
        page_title_map = {
            "overview": t("nav_overview", lang),
            "spending": t("nav_spending", lang),
            "forecast": t("nav_forecast", lang),
            "advisor": t("nav_advisor", lang),
            "settings": t("nav_settings", lang),
        }
        cur_page_title = page_title_map.get(active_page, t("nav_overview", lang))

        email_cfg = get_email_sync_config(int(user["id"]))
        email_connected = bool(
            email_cfg
            and str(email_cfg.get("email_address", "")).strip()
            and str(email_cfg.get("app_password_enc", "")).strip()
        )
        last_error = str(email_cfg.get("last_error", "")).strip() if email_cfg else ""
        last_checked_at = str(email_cfg.get("last_checked_at", "")).strip() if email_cfg else ""

        c_title, c_sync, c_refresh, c_quick = st.columns(
            [3.8, 1.85, 0.42, 1.18], gap="small", vertical_alignment="center"
        )
        with c_title:
            st.markdown(
                f'<div class="ml-topbar-page-title" title="{html.escape(cur_page_title)}">{html.escape(cur_page_title)}</div>',
                unsafe_allow_html=True,
            )

        with c_sync:
            if not email_connected:
                st.markdown('<span class="ml-sync-neutral-marker"></span>', unsafe_allow_html=True)
                if st.button(
                    t("sync_not_connected", lang),
                    key="topbar_sync_connect_btn",
                    help=t("sync_not_connected_help", lang),
                    width="stretch",
                ):
                    open_quick_capture_modal("bank")
                    st.rerun()
            elif last_error or not webhook_ok or not last_checked_at:
                st.markdown('<span class="ml-sync-warn-marker"></span>', unsafe_allow_html=True)
                if st.button(
                    t("sync_unhealthy", lang),
                    key="topbar_sync_retry_btn",
                    help=last_error or t("sync_unhealthy_help", lang),
                    width="stretch",
                ):
                    api_k = str(st.session_state.get("gemini_api_key", "")).strip()
                    with st.spinner("Đang quét lại hộp thư ngân hàng..." if lang == "vi" else "Retrying bank email scan..."):
                        res_retry = preview_user_bank_emails(
                            user_id=int(user["id"]),
                            api_key=api_k,
                            lookback_days=int(st.session_state.get("bank_scan_lookback_days", 7)),
                        )
                    if res_retry.get("ok"):
                        _open_bank_preview_batch(res_retry)
                        st.rerun()
                    else:
                        st.toast(str(res_retry.get("error") or t("sync_unhealthy", lang)))
                        st.rerun()
            else:
                rel_txt = format_relative_time_vi(last_checked_at, lang=lang)
                sync_lbl = f"{t('sync_connected_prefix', lang)} · {rel_txt}"
                st.markdown(
                    f"""
                    <div style="display:flex;justify-content:flex-end;overflow:hidden;">
                        <span class="ml-pill ml-pill-success" style="padding:5px 12px;font-size:0.75rem;" title="{html.escape(sync_lbl)}">
                            <span class="ml-live-dot" style="background:#10B981;flex-shrink:0;"></span>
                            <span style="overflow:hidden;text-overflow:ellipsis;">{html.escape(sync_lbl)}</span>
                        </span>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )

        with c_refresh:
            st.markdown('<span class="ml-refresh-btn-marker"></span>', unsafe_allow_html=True)
            if st.button(
                "",
                icon=":material/refresh:",
                help=t("refresh_data", lang),
                key="topbar_refresh",
            ):
                st.session_state.pop("transactions_df", None)
                st.session_state.pop("db_sync_sig", None)
                st.session_state["force_reload_db"] = True
                st.toast(t("refresh_done_toast", lang))
                st.rerun()

        with c_quick:
            st.markdown('<span class="ml-quick-cta-marker"></span>', unsafe_allow_html=True)
            if st.button(
                t("quick_capture_cta", lang),
                icon=":material/bolt:",
                type="primary",
                key="topbar_quick_capture_btn",
                width="stretch",
            ):
                open_quick_capture_modal("quick")
                st.rerun()


def render_google_signin_screen(theme_mode: str, lang: str) -> None:
    """Render commercial Sign-In screen (zero leaked library names or developer jargon)."""
    p = get_palette(theme_mode)
    st.markdown("<div style='height:28px;'></div>", unsafe_allow_html=True)

    _, col_hero, col_card, _ = st.columns([0.06, 1.08, 0.96, 0.06], gap="large", vertical_alignment="top")

    with col_hero:
        hero_badge = (
            "Smart Personal Finance · Safe Bank Sync"
            if lang == "en"
            else "Quản lý Tài chính Cá nhân · Đồng bộ Ngân hàng An toàn"
        )
        hero_h1 = (
            "Your money, understood.<br/>Your future, planned."
            if lang == "en"
            else "Hiểu trọn dòng tiền.<br/>Chủ động kế hoạch tài chính."
        )
        hero_p = (
            "Sign in with your Google account to manage your personal budget, log daily spending in seconds, scan receipts, and track upcoming bills in one private workspace."
            if lang == "en"
            else "Đăng nhập bằng tài khoản Google của riêng bạn để sở hữu không gian quản lý tài chính độc lập: theo dõi thu chi, thiết lập ngân sách tháng, chụp hóa đơn và dự báo dòng tiền."
        )
        f1_t = "Safe Read-Only Bank Alert Sync" if lang == "en" else "Đồng bộ biến động số dư an toàn (chỉ đọc)"
        f1_d = (
            "Automatically preview and import balance alert emails without ever sharing your banking password."
            if lang == "en"
            else "Tự động quét xem trước email thông báo biến động số dư và lọc trùng thông minh — tuyệt đối không dùng mật khẩu ngân hàng."
        )
        f2_t = "3-Second Quick Log & Receipt Scan" if lang == "en" else 'Ghi nhanh "Xăng 100k" & Chụp ảnh hóa đơn'
        f2_d = (
            "Type natural everyday notes or snap a receipt photo; amounts and 6 spending categories are recognized automatically."
            if lang == "en"
            else "Gõ câu ngắn đời thường hoặc chụp ảnh biên lai, hệ thống tự động nhận diện số tiền, lưu ảnh hóa đơn và phân loại vào 6 danh mục."
        )
        f3_t = "30-Day Cash Flow Forecast & Personal Advisor" if lang == "en" else "Dự báo dòng tiền 30 ngày & Trợ lý cá nhân hóa"
        f3_d = (
            "Track upcoming recurring bills, test savings or big-purchase scenarios, and detect unusual spending spikes."
            if lang == "en"
            else "Theo dõi hóa đơn định kỳ sắp tới, thử kịch bản mua sắm lớn và nhận cảnh báo sớm khi chi tiêu vượt hạn mức ngân sách."
        )
        hero_html = (
            f'<div style="padding:12px 6px;">'
            f'<div style="display:inline-flex;align-items:center;gap:8px;padding:4px 12px;border-radius:999px;background:{p["primary_soft"]};border:1px solid {p["primary_border"]};color:{p["primary"]};font-size:0.78rem;font-weight:700;margin-bottom:14px;">'
            f'<span class="ml-live-dot"></span>{hero_badge}</div>'
            f'<h1 style="font-size:2.15rem;font-weight:700;line-height:1.2;letter-spacing:-0.03em;margin:0 0 12px 0;color:{p["ink"]};">{hero_h1}</h1>'
            f'<p style="font-size:0.96rem;color:{p["muted"]};line-height:1.6;margin-bottom:20px;">{hero_p}</p>'
            f'<div class="ml-feature-row"><div class="ml-kpi-icon" style="background:{p["success_soft"]};">{icon_svg("shield_check", color=p["success"], size=17)}</div>'
            f'<div><div style="font-weight:700;font-size:0.9rem;color:{p["ink"]};">{f1_t}</div>'
            f'<div style="font-size:0.81rem;color:{p["muted"]};margin-top:2px;">{f1_d}</div></div></div>'
            f'<div class="ml-feature-row"><div class="ml-kpi-icon" style="background:{p["primary_soft"]};">{icon_svg("zap", color=p["primary"], size=17)}</div>'
            f'<div><div style="font-weight:700;font-size:0.9rem;color:{p["ink"]};">{f2_t}</div>'
            f'<div style="font-size:0.81rem;color:{p["muted"]};margin-top:2px;">{f2_d}</div></div></div>'
            f'<div class="ml-feature-row"><div class="ml-kpi-icon" style="background:{p["warning_soft"]};">{icon_svg("trending_up", color=p["warning"], size=17)}</div>'
            f'<div><div style="font-weight:700;font-size:0.9rem;color:{p["ink"]};">{f3_t}</div>'
            f'<div style="font-size:0.81rem;color:{p["muted"]};margin-top:2px;">{f3_d}</div></div></div>'
            f'</div>'
        )
        st.markdown(hero_html, unsafe_allow_html=True)

    with col_card:
        with st.container(border=True):
            st.markdown(
                f"""
                <div style="display:flex;align-items:center;gap:13px;margin-bottom:10px;">
                    {capygo_logo_html(52, variant="hero", theme_mode=theme_mode)}
                    <div>
                        <div style="font-size:1.22rem;font-weight:700;color:{p['ink']};line-height:1.25;">{html.escape(t('auth_title', lang))}</div>
                        <div style="font-size:0.82rem;font-weight:600;color:{p['primary']};margin-top:2px;">{html.escape(t('brand_slogan', lang))}</div>
                        <div style="font-size:0.78rem;color:{p['muted']};margin-top:2px;">{html.escape(t('demo_hint', lang))}</div>
                    </div>
                </div>
                """,
                unsafe_allow_html=True,
            )

            if is_google_oauth_configured():
                if "oauth_state" not in st.session_state:
                    st.session_state["oauth_state"] = secrets.token_urlsafe(16)
                auth_url = get_google_oauth_url(st.session_state["oauth_state"])
                st.markdown(
                    f"""
                    <a class="ml-google-oauth-link" href="{html.escape(auth_url)}" target="_self">
                        {google_logo_svg(20)}
                        <span>{html.escape(t('google_oauth_btn', lang))}</span>
                    </a>
                    <div style="text-align:center;font-size:0.76rem;color:{p['muted']};margin:12px 0 8px 0;">
                        {'hoặc đăng nhập nhanh bằng địa chỉ Gmail' if lang == 'vi' else 'or quick Gmail sign-in'}
                    </div>
                    """,
                    unsafe_allow_html=True,
                )

            with st.form("ml_google_quick_signin"):
                g_email = st.text_input(
                    t("google_email_label", lang),
                    placeholder=t("google_email_ph", lang),
                )
                g_sub = st.form_submit_button(
                    t("google_signin_btn", lang),
                    icon=":material/account_circle:",
                    type="primary",
                    width="stretch",
                )
            if g_sub:
                user, err = sign_in_with_google_profile(g_email)
                if err or user is None:
                    st.error(err)
                else:
                    _reset_session_for_user(user, lang)
                    if user["onboarding_completed"]:
                        st.toast(f"Chào mừng trở lại, {user['full_name']}!" if lang == "vi" else f"Welcome back, {user['full_name']}!")
                    else:
                        st.toast("Đăng nhập thành công! Hãy hoàn tất hồ sơ cá nhân." if lang == "vi" else "Signed in! Please complete your profile.")
                    st.rerun()

            saved_accounts = list_google_accounts()
            if saved_accounts:
                st.markdown(
                    f"<div style='font-size:0.8rem;font-weight:600;color:{p['muted']};margin:12px 0 6px 0;'>{html.escape(t('google_saved_title', lang))}</div>",
                    unsafe_allow_html=True,
                )
                for acc in saved_accounts[:4]:
                    lbl_name = acc["full_name"] or ("(Chưa thiết lập tên)" if lang == "vi" else "(Pending profile)")
                    if st.button(
                        f"{lbl_name}  ·  {acc['email']}",
                        icon=":material/person:",
                        key=f"pick_google_{acc['id']}",
                        width="stretch",
                    ):
                        _reset_session_for_user(acc, lang)
                        st.rerun()

            st.markdown("<div style='height:8px;'></div>", unsafe_allow_html=True)

            with st.expander(t("email_pw_expander", lang), icon=":material/mail:"):
                t_in, t_up = st.tabs([t("login_tab", lang), t("register_tab", lang)])
                with t_in:
                    with st.form("ml_email_login_form"):
                        em_in = st.text_input(t("email_label", lang), placeholder="ban@gmail.com")
                        pw_in = st.text_input(t("password_label", lang), type="password", placeholder="••••••••")
                        sub_in = st.form_submit_button(t("login_btn", lang), type="primary", width="stretch")
                    if sub_in:
                        u, err = authenticate_user(em_in, pw_in)
                        if err or u is None:
                            st.error(err)
                        else:
                            _reset_session_for_user(u, lang)
                            st.rerun()
                with t_up:
                    with st.form("ml_email_reg_form"):
                        em_up = st.text_input(t("email_label", lang), placeholder="ban@gmail.com")
                        pw_up = st.text_input(t("password_label", lang), type="password", placeholder="Tối thiểu 6 ký tự" if lang == "vi" else "Min 6 chars")
                        sub_up = st.form_submit_button(t("register_btn", lang), type="primary", width="stretch")
                    if sub_up:
                        u, err = register_user("", em_up, pw_up, seed_sample_data=False)
                        if err or u is None:
                            st.error(err)
                        else:
                            _reset_session_for_user(u, lang)
                            st.rerun()

            if is_dev_mode() and not is_google_oauth_configured():
                with st.expander(
                    "Cấu hình Google OAuth 2.0 (Chế độ nhà phát triển)" if lang == "vi" else "Configure Live Google OAuth 2.0",
                    icon=":material/settings:",
                ):
                    st.caption(
                        "Thiết lập `GOOGLE_CLIENT_ID` và `GOOGLE_CLIENT_SECRET` trong `.env` để bật luồng xác thực Google Cloud OAuth 2.0."
                    )


def render_onboarding_screen(user: dict, theme_mode: str, lang: str) -> None:
    """Mandatory first-time personal onboarding asking Full Name & financial profile before entering dashboard."""
    p = get_palette(theme_mode)
    st.markdown("<div style='height:24px;'></div>", unsafe_allow_html=True)

    _, center, _ = st.columns([0.18, 0.64, 0.18])
    with center:
        with st.container(border=True):
            st.markdown(
                f"""
                <div style="display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:10px;margin-bottom:10px;">
                    <span class="ml-pill ml-pill-success">
                        {google_logo_svg(14)}
                        <span>{'Tài khoản:' if lang == 'vi' else 'Account:'} <strong>{html.escape(user['email'])}</strong></span>
                    </span>
                    <span class="ml-pill ml-pill-primary">{'Bước 1 / 1 · Thiết lập hồ sơ cá nhân' if lang == 'vi' else 'Step 1 / 1 · Personal Profile Setup'}</span>
                </div>
                <h2 style="margin:4px 0 6px 0;font-size:1.55rem;font-weight:700;color:{p['ink']};">
                    {html.escape(t('onboard_title', lang))}
                </h2>
                <p style="font-size:0.88rem;color:{p['muted']};margin:0 0 16px 0;line-height:1.5;">
                    {html.escape(t('onboard_sub', lang))}
                </p>
                """,
                unsafe_allow_html=True,
            )

            occ_opts = OCCUPATION_OPTIONS.get(lang, OCCUPATION_OPTIONS["vi"])
            goal_opts = GOAL_OPTIONS.get(lang, GOAL_OPTIONS["vi"])

            with st.form("ml_onboarding_form"):
                full_name = st.text_input(
                    t("onboard_name_lbl", lang),
                    value=user.get("full_name", ""),
                    placeholder=t("onboard_name_ph", lang),
                )
                occupation = st.selectbox(t("onboard_occ_lbl", lang), options=occ_opts, index=0)

                c1, c2 = st.columns(2)
                with c1:
                    monthly_income = st.number_input(
                        t("onboard_inc_lbl", lang),
                        min_value=0,
                        max_value=500_000_000,
                        value=10_000_000,
                        step=500_000,
                    )
                with c2:
                    monthly_budget = st.number_input(
                        t("onboard_bud_lbl", lang),
                        min_value=500_000,
                        max_value=300_000_000,
                        value=8_000_000,
                        step=500_000,
                    )

                financial_goal = st.selectbox(t("onboard_goal_lbl", lang), options=goal_opts, index=0)
                preferred_banks = st.multiselect(
                    t("onboard_banks_lbl", lang),
                    options=BANK_CHOICES,
                    default=["MBBank", "MoMo"],
                )
                st.caption(
                    "Tài khoản mới bắt đầu với 0 giao dịch. Dữ liệu chỉ được ghi nhận khi bạn bấm + Ghi nhanh, chụp ảnh hóa đơn, thêm khoản cố định hoặc bật đồng bộ ngân hàng."
                    if lang == "vi"
                    else "New accounts start completely clean (0 transactions). Data is saved only when you log entries, scan receipts, add fixed bills, or sync bank emails."
                )

                confirm_btn = st.form_submit_button(
                    t("onboard_confirm_btn", lang),
                    icon=":material/check_circle:",
                    type="primary",
                    width="stretch",
                )

            if confirm_btn:
                updated, err = complete_user_onboarding(
                    user_id=user["id"],
                    full_name=full_name,
                    occupation=occupation,
                    monthly_income=float(monthly_income),
                    monthly_budget=float(monthly_budget),
                    financial_goal=financial_goal,
                    preferred_banks=preferred_banks,
                    seed_sample_data=False,
                )
                if err or updated is None:
                    st.error(err)
                else:
                    _reset_session_for_user(updated, lang)
                    st.toast(
                        f"Xin chào {updated['full_name']}! Không gian CapyGo của bạn đã sẵn sàng."
                        if lang == "vi"
                        else f"Welcome {updated['full_name']}! Your CapyGo workspace is ready."
                    )
                    st.rerun()


# ---------------------------------------------------------------------------
# 3 Reusable Capture Tab Renderers (Quick Text / Bill OCR / Bank Sync)
# ---------------------------------------------------------------------------
def _render_quick_text_tab(user: dict, api_key: str, theme_mode: str, lang: str) -> None:
    _ = theme_mode
    with st.form("quick_text_capture_form", clear_on_submit=True):
        raw_quick = st.text_area(
            "quick_input",
            placeholder=t("quick_placeholder", lang),
            height=105,
            label_visibility="collapsed",
        )
        st.caption(t("quick_hint", lang))
        sub_quick = st.form_submit_button(
            t("quick_btn", lang),
            icon=":material/bolt:",
            type="primary",
            width="stretch",
        )

    if sub_quick and raw_quick.strip():
        with st.spinner("Đang phân tích ngữ cảnh giao dịch..." if lang == "vi" else "Parsing transactions..."):
            parsed_list = parse_quick_text(raw_quick, api_key=api_key)
        if not parsed_list:
            st.error(
                "Chưa nhận diện được số tiền. Bạn có thể gõ tự nhiên như: `nay đi ăn phở hết 50k`, `bạn chuyển khoản trả nợ 2 củ`, `đổ xăng 70 nghìn`."
                if lang == "vi"
                else "Could not detect an amount. Try natural phrases like: `lunch pho 50k`, `friend repaid 2tr`, `gas 70k`."
            )
        else:
            for item in parsed_list:
                insert_transaction(
                    user_id=user["id"],
                    date_str=item["date"],
                    description=item["description"],
                    amount=item["amount"],
                    tx_type=item["type"],
                    category=item["category"],
                    is_auto_categorized=True,
                    category_confidence=item["confidence"],
                    source_type="quick_text",
                    ai_note=item["ai_note"],
                )
            st.session_state.pop("transactions_df", None)
            st.session_state.pop("db_sync_sig", None)
            st.session_state["force_reload_db"] = True
            st.session_state["show_quick_capture_modal"] = False
            summary_msg = (
                f"Đã lưu {len(parsed_list)} giao dịch: "
                + " · ".join(
                    f"{it['description']} ({format_vnd(it['amount'] if it['type'] == 'income' else -it['amount'], show_sign=True)} → {cat_label(it['category'], lang)})"
                    for it in parsed_list
                )
            )
            st.toast(summary_msg)
            st.rerun()


def _render_bill_ocr_tab(user: dict, api_key: str, theme_mode: str, lang: str) -> None:
    _ = theme_mode
    st.caption(
        "Hỗ trợ đọc hóa đơn in, biên lai chuyển khoản ngân hàng và sổ ghi chú viết tay."
        if lang == "vi"
        else "Reads printed receipts, bank transfer screenshots, and handwritten notes."
    )
    uploader_ver = int(st.session_state.get("bill_uploader_ver", 0))
    use_cam = st.toggle(t("bill_camera_toggle", lang), value=False, key="bill_cam_toggle")
    img_file = (
        st.camera_input(t("bill_upload_lbl", lang), key=f"bill_cam_input_{uploader_ver}")
        if use_cam
        else st.file_uploader(
            t("bill_upload_lbl", lang),
            type=["png", "jpg", "jpeg", "webp"],
            key=f"bill_file_upload_{uploader_ver}",
        )
    )
    if img_file is not None:
        raw_img_bytes = img_file.getvalue()
        img_sig = hashlib.md5(raw_img_bytes).hexdigest()[:16]
        prev_sig = st.session_state.get("pending_bill_img_sig")
        if prev_sig and prev_sig != img_sig:
            st.session_state.pop("pending_bill", None)
            st.session_state.pop("pending_bill_bytes", None)
            st.session_state.pop("pending_bill_img_sig", None)

        st.image(img_file, width="stretch")
        if st.button(t("bill_analyze_btn", lang), icon=":material/document_scanner:", type="primary", width="stretch"):
            with st.spinner("Đang đọc hóa đơn và chữ viết tay..." if lang == "vi" else "Scanning receipt & handwriting..."):
                parsed_bill = parse_bill_image(
                    image_bytes=raw_img_bytes,
                    filename=getattr(img_file, "name", "receipt.jpg"),
                    mime_type=getattr(img_file, "type", None) or "image/jpeg",
                    api_key=api_key,
                )
            next_scan_id = int(st.session_state.get("bill_scan_id", 0)) + 1
            st.session_state["bill_scan_id"] = next_scan_id
            st.session_state["pending_bill"] = parsed_bill
            st.session_state["pending_bill_bytes"] = raw_img_bytes
            st.session_state["pending_bill_img_sig"] = img_sig
            st.session_state["pending_qc_tab"] = "bill"
            st.rerun()

    pending_bill = st.session_state.get("pending_bill")
    if pending_bill:
        scan_id = int(st.session_state.get("bill_scan_id", 1))
        if pending_bill.get("used_vision_ai"):
            st.success(pending_bill["ai_note"])
        else:
            st.warning(pending_bill["ai_note"])

        today_dt = date.today()
        raw_ocr_dt = str(pending_bill.get("date") or "").strip()
        try:
            ocr_dt = pd.Timestamp(raw_ocr_dt).date() if raw_ocr_dt else today_dt
        except Exception:
            ocr_dt = today_dt

        ocr_outside_cur_month = (ocr_dt.year != today_dt.year or ocr_dt.month != today_dt.month or ocr_dt > today_dt)
        default_bill_dt = today_dt if ocr_outside_cur_month else ocr_dt

        with st.form(f"confirm_bill_form_{scan_id}"):
            b_desc = st.text_input(
                "Mô tả / Cửa hàng" if lang == "vi" else "Merchant",
                value=pending_bill["description"],
                key=f"bill_desc_{scan_id}",
            )
            b_amt = st.number_input(
                "Số tiền (đ)" if lang == "vi" else "Amount (VND)",
                min_value=1000,
                value=max(1000, int(round(float(pending_bill["amount"])))),
                step=1000,
                key=f"bill_amt_{scan_id}",
            )
            b_c1, b_c2 = st.columns(2)
            with b_c1:
                b_date = st.date_input(
                    "Ngày giao dịch" if lang == "vi" else "Transaction Date",
                    value=default_bill_dt,
                    format="DD/MM/YYYY",
                    key=f"bill_date_{scan_id}",
                )
            with b_c2:
                b_type_opts = ["expense", "income"]
                b_type = st.selectbox(
                    "Loại" if lang == "vi" else "Type",
                    options=b_type_opts,
                    index=0 if pending_bill.get("type", "expense") == "expense" else 1,
                    format_func=lambda x: t("expense_opt", lang) if x == "expense" else t("income_opt", lang),
                    key=f"bill_type_{scan_id}",
                )
            if ocr_outside_cur_month:
                st.caption(
                    f"Ngày in trên ảnh hóa đơn: **{ocr_dt.strftime('%d/%m/%Y')}** — đang mặc định ghi nhận vào hôm nay (**{today_dt.strftime('%d/%m/%Y')}**) để hiển thị ngay trong kỳ hiện tại (bạn có thể chọn lại ngày gốc ở ô Ngày nếu muốn)."
                    if lang == "vi"
                    else f"Date printed on receipt: **{ocr_dt.strftime('%d/%m/%Y')}** — defaulting to today (**{today_dt.strftime('%d/%m/%Y')}**)."
                )
            all_bill_cats = EXPENSE_CATEGORIES + ["Income"]
            cur_cat = pending_bill.get("category", "Other")
            b_cat = st.selectbox(
                "Danh mục" if lang == "vi" else "Category",
                options=all_bill_cats,
                index=all_bill_cats.index(cur_cat) if cur_cat in all_bill_cats else 5,
                format_func=lambda c: cat_label(c, lang),
                key=f"bill_cat_{scan_id}",
            )
            b_memo = st.text_area(
                "Nội dung đọc được (Nội dung chuyển khoản / Chữ viết tay)" if lang == "vi" else "Extracted Memo / Handwritten Text",
                value=pending_bill.get("transfer_memo", ""),
                height=76,
                key=f"bill_memo_{scan_id}",
            )
            b_save = st.form_submit_button(t("bill_save_btn", lang), type="primary", width="stretch")

        if b_save:
            raw_bytes_to_save = st.session_state.get("pending_bill_bytes") or (
                img_file.getvalue() if img_file is not None else b""
            )
            rel_bill_path = ""
            bill_img_err = None
            if raw_bytes_to_save:
                rel_bill_path, bill_img_err = save_user_bill_image(
                    user_id=user["id"],
                    image_bytes=raw_bytes_to_save,
                )
            if bill_img_err:
                st.error(bill_img_err)
            else:
                chosen_dt: date = b_date if isinstance(b_date, date) else today_dt
                saved_date_iso = chosen_dt.strftime("%Y-%m-%d")
                saved_ym = chosen_dt.strftime("%Y-%m")
                clean_desc = b_desc.strip() or pending_bill.get("description") or "Hóa đơn đã quét"
                final_cat = "Income" if b_type == "income" else (b_cat if b_cat != "Income" else "Other")

                new_tx_id = insert_transaction(
                    user_id=user["id"],
                    date_str=saved_date_iso,
                    description=clean_desc,
                    amount=float(b_amt),
                    tx_type=b_type,
                    category=final_cat,
                    is_auto_categorized=True,
                    category_confidence=pending_bill["confidence"],
                    source_type="bill_ocr",
                    transfer_memo=b_memo.strip(),
                    ai_note=pending_bill["ai_note"],
                    bill_image_path=rel_bill_path,
                )
                st.session_state.pop("pending_bill", None)
                st.session_state.pop("pending_bill_bytes", None)
                st.session_state.pop("pending_bill_img_sig", None)
                st.session_state["bill_uploader_ver"] = uploader_ver + 1
                st.session_state["pending_bill_sync_target"] = {
                    "tx_id": int(new_tx_id),
                    "year_month": saved_ym,
                    "date_iso": saved_date_iso,
                }
                st.session_state.pop("transactions_df", None)
                st.session_state.pop("db_sync_sig", None)
                st.session_state["force_reload_db"] = True
                st.session_state["show_quick_capture_modal"] = False
                signed_v = float(b_amt) if b_type == "income" else -float(b_amt)
                st.toast(
                    f"Đã lưu hóa đơn {clean_desc} ({format_vnd(signed_v, show_sign=True)})!"
                    if lang == "vi"
                    else f"Receipt saved: {clean_desc}!"
                )
                st.rerun()


def _render_bank_sync_tab(user: dict, monthly_budget: int, api_key: str, theme_mode: str, lang: str) -> None:
    p = get_palette(theme_mode)
    email_cfg = get_email_sync_config(user["id"])
    email_connected = bool(email_cfg and email_cfg.get("email_address") and email_cfg.get("app_password_enc"))
    email_auto_push = bool(email_cfg and email_cfg.get("enabled"))
    badge_cls = "ml-pill-success" if email_connected else "ml-pill-neutral"
    dot_col = p["success"] if email_connected else p["muted"]

    if email_connected and email_auto_push:
        badge_txt = "Đã kết nối · Tự động đồng bộ nền" if lang == "vi" else "Connected · Background Auto-Sync"
    elif email_connected:
        badge_txt = "Đã kết nối · Chế độ xem trước" if lang == "vi" else "Connected · Preview Mode"
    else:
        badge_txt = "Chưa kết nối hộp thư ngân hàng" if lang == "vi" else "Bank email not connected"

    st.markdown(
        f'<div style="margin-bottom:8px;"><span class="ml-pill {badge_cls}">'
        f'<span class="ml-live-dot" style="background:{dot_col};"></span>{html.escape(badge_txt)}</span></div>',
        unsafe_allow_html=True,
    )
    st.caption(
        "Bước 1: Quét hộp thư biến động số dư và lọc bỏ giao dịch đã có → Bước 2: Xem trước, tích chọn và thêm vào sổ."
        if lang == "vi"
        else "Step 1: Scan bank alert emails & filter out active entries → Step 2: Preview, select & import."
    )

    if email_connected:
        scan_days = st.selectbox(
            "Phạm vi quét email" if lang == "vi" else "Scan lookback window",
            options=[3, 7, 14, 30],
            index=1,
            format_func=lambda d: f"{d} ngày gần nhất" if lang == "vi" else f"Last {d} days",
            key="bank_scan_lookback_days",
        )
        if st.button(
            "Quét Email & Xem trước giao dịch" if lang == "vi" else "Scan & Preview Bank Transactions",
            icon=":material/manage_search:",
            type="primary",
            key="btn_scan_email_now",
            width="stretch",
        ):
            with st.spinner("Đang quét hộp thư và đối chiếu dữ liệu hiện có..." if lang == "vi" else "Scanning inbox..."):
                res_prev = preview_user_bank_emails(
                    user_id=user["id"],
                    api_key=api_key,
                    lookback_days=int(scan_days),
                )
            if res_prev.get("ok"):
                _open_bank_preview_batch(res_prev)
                st.rerun()
            else:
                st.error(res_prev.get("error", "Không thể quét email lúc này."))

        pending_prev = st.session_state.get("bank_sync_preview") or {}
        pending_cands = pending_prev.get("candidates") or []
        if pending_cands and not st.session_state.get("show_bank_preview_modal"):
            if st.button(
                (
                    f"Mở lại danh sách xem trước ({len(pending_cands)} giao dịch)"
                    if lang == "vi"
                    else f"Reopen Preview List ({len(pending_cands)} pending)"
                ),
                icon=":material/fact_check:",
                key="btn_reopen_bank_preview",
                width="stretch",
            ):
                st.session_state["show_quick_capture_modal"] = False
                st.session_state["show_bank_preview_modal"] = True
                st.rerun()

        if email_cfg.get("last_status"):
            rel_chk = format_relative_time_vi(email_cfg.get("last_checked_at", ""), lang=lang)
            st.caption(f"{'Trạng thái' if lang == 'vi' else 'Status'} ({rel_chk}): {email_cfg['last_status']}")
        if email_cfg.get("last_error"):
            st.warning(email_cfg["last_error"])

    with st.form("email_bank_sync_form"):
        em_addr = st.text_input(
            "Email nhận biến động số dư" if lang == "vi" else "Bank Alert Email",
            value=(email_cfg["email_address"] if email_cfg and email_cfg.get("email_address") else user["email"]),
            placeholder="tenban@gmail.com",
        )
        em_pw = st.text_input(
            "Mật khẩu ứng dụng (16 ký tự)" if lang == "vi" else "Email App Password (16 chars)",
            type="password",
            placeholder="xxxx xxxx xxxx xxxx" if not (email_cfg and email_cfg.get("app_password_enc")) else ("Đã lưu (để trống nếu giữ nguyên)" if lang == "vi" else "Saved (leave blank to keep)"),
        )
        em_host = st.text_input(
            "Máy chủ hộp thư (IMAP)" if lang == "vi" else "IMAP Server",
            value=(email_cfg["imap_host"] if email_cfg and email_cfg.get("imap_host") else "imap.gmail.com"),
        )
        em_enable = st.toggle(
            "Tự động ghi nhận khi có email biến động mới (bỏ qua bước xem trước)"
            if lang == "vi"
            else "Background auto-import new emails (skip preview)",
            value=email_auto_push if email_cfg else False,
        )
        save_em = st.form_submit_button(
            "Lưu kết nối & Quét xem trước" if lang == "vi" else "Save Connection & Preview Scan",
            icon=":material/mark_email_read:",
            type="secondary" if email_connected else "primary",
            width="stretch",
        )

    if save_em:
        with st.spinner("Đang kiểm tra kết nối hộp thư..." if lang == "vi" else "Testing inbox connection..."):
            ok_em, msg_em = save_and_test_email_config(
                user_id=user["id"],
                email_address=em_addr,
                raw_app_password=em_pw,
                imap_host=em_host,
                enabled=em_enable,
            )
        if ok_em:
            with st.spinner("Đang quét 7 ngày gần nhất để xem trước..." if lang == "vi" else "Scanning last 7 days..."):
                prev_res = preview_user_bank_emails(
                    user_id=user["id"],
                    api_key=api_key,
                    lookback_days=int(st.session_state.get("bank_scan_lookback_days", 7)),
                )
            if prev_res.get("ok"):
                _open_bank_preview_batch(prev_res)
            else:
                st.toast(msg_em)
            st.rerun()
        else:
            st.error(msg_em)

    with st.expander(
        "Hướng dẫn bật thông báo Email ngân hàng & tạo Mật khẩu ứng dụng (1 phút)"
        if lang == "vi"
        else "How to create a Gmail App Password (1 min)",
        icon=":material/help_outline:",
    ):
        st.markdown(
            "1. Trong ứng dụng ngân hàng (**MBBank, Vietcombank, Techcombank, ACB, TPBank, BIDV, MoMo...**), bật mục **Nhận thông báo biến động số dư qua Email**.\n"
            "2. Truy cập **myaccount.google.com/apppasswords** (cần bật Xác minh 2 bước) → tạo Mật khẩu ứng dụng 16 ký tự tên `CapyGo`.\n"
            "3. Dán mã 16 ký tự vào ô phía trên và bấm **Lưu kết nối**. Mật khẩu được mã hóa an toàn và chỉ đọc email thông báo, tuyệt đối không dùng mật khẩu ngân hàng."
            if lang == "vi"
            else "1. Enable bank balance alert emails inside your banking app.\n2. Create a 16-char Google App Password at **myaccount.google.com/apppasswords**.\n3. Paste it above — encrypted locally and opened in read-only mode."
        )

    with st.expander(
        "Thử quét Email ngân hàng mẫu (Xem trước & Chọn)" if lang == "vi" else "Try Sample Bank Email (Preview & Select)",
        icon=":material/science:",
    ):
        sim_idx = st.selectbox(
            "Chọn 1 email ngân hàng mẫu:" if lang == "vi" else "Choose a sample bank email:",
            options=list(range(len(SAMPLE_BANK_EMAILS))),
            format_func=lambda i: SAMPLE_BANK_EMAILS[i]["label"],
            key="email_sim_picker",
        )
        if st.button(
            "Quét thử Email mẫu (Xem trước)" if lang == "vi" else "Preview Sample Bank Email",
            icon=":material/auto_awesome:",
            key="btn_run_sim_email",
            width="stretch",
        ):
            with st.spinner("Đang đọc email và bóc tách giao dịch..." if lang == "vi" else "Extracting email..."):
                sim_prev = simulate_bank_email_preview(user=user, sample_index=sim_idx, api_key=api_key)
            if sim_prev.get("ok"):
                _open_bank_preview_batch(sim_prev)
                st.rerun()
            else:
                st.error(sim_prev.get("error", "Không bóc tách được email."))

    recent_ev = get_recent_webhook_events(user["id"], limit=3)
    if recent_ev:
        st.markdown(
            f"<div style='font-size:0.78rem;font-weight:700;color:{p['ink_secondary']};margin:8px 0 4px 0;'>{html.escape(t('autosync_feed_title', lang))}</div>",
            unsafe_allow_html=True,
        )
        for ev in recent_ev:
            signed_ev = float(ev["amount"]) if ev["tx_type"] == "income" else -float(ev["amount"])
            ts_short = str(ev["received_at"])[11:16]
            st.markdown(
                f'<div style="padding:7px 9px;border-radius:9px;border:1px solid {p["border"]};background:{p["surface_alt"]};margin-bottom:6px;font-size:0.75rem;">'
                f'<div style="display:flex;justify-content:space-between;align-items:center;gap:6px;">'
                f'<span style="font-weight:700;color:{p["primary"]};">{html.escape(ev["provider"])}</span>'
                f'<span class="ml-num" style="font-weight:700;color:{p["success"] if ev["tx_type"]=="income" else p["danger"]};">{html.escape(format_vnd(signed_ev, show_sign=True))}</span>'
                f'</div>'
                f'<div style="color:{p["muted"]};white-space:nowrap;overflow:hidden;text-overflow:ellipsis;margin-top:2px;">{ts_short} · {html.escape(ev["summary"])}</div>'
                f'</div>',
                unsafe_allow_html=True,
            )

    if is_dev_mode() or bool(os.getenv("WEBHOOK_PUBLIC_URL", "").strip()):
        with st.expander(
            "Kết nối nâng cao: Cổng SePay / Casso / PayOS" if lang == "vi" else "Advanced: SePay / Casso / PayOS Gateway",
            icon=":material/webhook:",
        ):
            wh_base = get_webhook_base_url()
            user_tok = user.get("webhook_token", "")
            channel_map = {
                "sepay": "SePay.vn (Chỉ đọc)",
                "casso": "Casso.vn (Chỉ đọc)",
                "payos": "PayOS (Chỉ đọc)",
                "forward": "Chuyển tiếp thông báo điện thoại",
            }
            chosen_ch = st.selectbox(
                "Kênh kết nối:" if lang == "vi" else "Channel:",
                options=list(channel_map.keys()),
                format_func=lambda k: channel_map[k],
                key="bank_autosync_channel",
            )
            st.code(f"{wh_base}/api/webhook/{chosen_ch}/{user_tok}", language="text")
            if st.button(t("autosync_test_btn", lang), icon=":material/sync:", key="btn_trigger_live_webhook", width="stretch"):
                ok_hit, res_data = send_live_test_webhook(
                    provider=chosen_ch,
                    webhook_token=user_tok,
                    secret=user.get("webhook_secret", ""),
                )
                if ok_hit and res_data.get("ok"):
                    st.session_state.pop("transactions_df", None)
                    st.session_state.pop("db_sync_sig", None)
                    st.session_state["force_reload_db"] = True
                    st.session_state["show_quick_capture_modal"] = False
                    st.toast(f"Đã nhận giao dịch mới từ {res_data.get('provider')}!")
                    st.rerun()
                else:
                    st.error(f"Không thể gửi thử: {res_data.get('error', 'Lỗi kết nối')}")

    with st.expander(t("autosync_manual_exp", lang), icon=":material/content_paste:"):
        placeholder_opt = "-- Chọn mẫu thử nhanh --" if lang == "vi" else "-- Choose a sample --"
        sample_choice = st.selectbox(
            t("bank_sample_lbl", lang),
            options=[placeholder_opt] + [s["label"] for s in SAMPLE_BANK_NOTIFICATIONS],
            key="bank_sample_picker",
        )
        default_alert = ""
        if sample_choice != placeholder_opt:
            for s in SAMPLE_BANK_NOTIFICATIONS:
                if s["label"] == sample_choice:
                    default_alert = s["text"]
                    break

        raw_alert = st.text_area(
            "bank_alert_input",
            value=default_alert,
            placeholder=t("bank_placeholder", lang),
            height=84,
            label_visibility="collapsed",
        )
        if st.button(t("bank_analyze_btn", lang), icon=":material/account_balance:", width="stretch"):
            if not raw_alert.strip():
                st.warning("Hãy dán tin nhắn biến động hoặc chọn 1 mẫu phía trên." if lang == "vi" else "Paste a bank alert first.")
            else:
                parsed_bank = parse_bank_notification(
                    raw_alert,
                    monthly_budget=float(monthly_budget),
                    api_key=api_key,
                )
                if parsed_bank is None:
                    st.error("Không tìm thấy số tiền trong thông báo chuyển khoản." if lang == "vi" else "Could not detect an amount.")
                else:
                    st.session_state["pending_bank"] = parsed_bank

        pending_bank = st.session_state.get("pending_bank")
        if pending_bank:
            signed_pb = float(pending_bank["amount"]) if pending_bank["type"] == "income" else -float(pending_bank["amount"])
            st.markdown(
                f'<div class="ml-ai-banner" style="margin:8px 0;padding:10px 12px;">'
                f'<div class="ml-ai-banner-title">{icon_svg("sparkles", color=p["primary"], size=14)} {html.escape(pending_bank["bank_name"])} · {html.escape(format_vnd(signed_pb, show_sign=True))}</div>'
                f'<div class="ml-ai-banner-body" style="font-size:0.79rem;"><strong>Danh mục:</strong> {html.escape(cat_label(pending_bank["category"], lang))}<br/><strong>Nội dung chuyển khoản:</strong> {html.escape(pending_bank["transfer_memo"])}<br/>{pending_bank["ai_note"]}</div>'
                f'</div>',
                unsafe_allow_html=True,
            )
            if st.button(t("bank_save_btn", lang), icon=":material/check_circle:", type="primary", width="stretch"):
                insert_transaction(
                    user_id=user["id"],
                    date_str=pending_bank["date"],
                    description=pending_bank["description"],
                    amount=pending_bank["amount"],
                    tx_type=pending_bank["type"],
                    category=pending_bank["category"],
                    is_auto_categorized=True,
                    category_confidence=pending_bank["confidence"],
                    source_type="bank_sync",
                    transfer_memo=pending_bank["transfer_memo"],
                    ai_note=pending_bank["ai_note"],
                )
                st.session_state.pop("pending_bank", None)
                st.session_state.pop("transactions_df", None)
                st.session_state.pop("db_sync_sig", None)
                st.session_state["force_reload_db"] = True
                st.session_state["show_quick_capture_modal"] = False
                st.toast("Đã lưu giao dịch chuyển khoản!" if lang == "vi" else "Bank transaction saved!")
                st.rerun()


@st.dialog(
    "Ghi nhanh giao dịch",
    width="large",
    icon=":material/bolt:",
    on_dismiss=_dismiss_quick_capture_modal,
)
def render_quick_capture_dialog(
    user: dict,
    monthly_budget: int,
    theme_mode: str,
    lang: str,
) -> None:
    """Wide modal dialog switching cleanly between Nhập nhanh / Chụp bill / Bank Sync via `st.segmented_control`."""
    api_key = str(st.session_state.get("gemini_api_key", "")).strip()
    tab_codes = ["quick", "bill", "bank"]
    tab_labels = {
        "quick": t("tab_quick", lang),
        "bill": t("tab_bill", lang),
        "bank": t("tab_bank", lang),
    }

    pending_tab = st.session_state.pop("pending_qc_tab", None)
    if pending_tab in tab_codes:
        st.session_state["qc_tab_seg"] = pending_tab
    elif st.session_state.get("qc_tab_seg") not in tab_codes:
        st.session_state["qc_tab_seg"] = "bill" if st.session_state.get("pending_bill") else "quick"

    st.caption(t("capture_sub", lang))
    chosen_tab = (
        st.segmented_control(
            "qc_mode_switcher",
            options=tab_codes,
            format_func=lambda k: tab_labels[k],
            label_visibility="collapsed",
            key="qc_tab_seg",
        )
        or "quick"
    )
    st.markdown("<div style='height:6px;'></div>", unsafe_allow_html=True)

    if chosen_tab == "bill":
        _render_bill_ocr_tab(user=user, api_key=api_key, theme_mode=theme_mode, lang=lang)
    elif chosen_tab == "bank":
        _render_bank_sync_tab(
            user=user,
            monthly_budget=monthly_budget,
            api_key=api_key,
            theme_mode=theme_mode,
            lang=lang,
        )
    else:
        _render_quick_text_tab(user=user, api_key=api_key, theme_mode=theme_mode, lang=lang)
