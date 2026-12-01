"""Screen 5 – Settings & Budget (Free-Text Monthly Budget, Per-User Encrypted AI Key & Dev Mode)."""

from __future__ import annotations

import html
import pandas as pd
import streamlit as st

from src.auth import regenerate_webhook_token, update_user_budget
from src.capture import parse_budget_input
from src.data_processing import (
    DEFAULT_DB_PATH,
    get_user_ai_config,
    is_dev_mode,
    save_user_ai_config,
)
from src.llm_client import (
    check_ai_connection,
    clean_api_key,
    describe_active_ai_runtime,
    test_ai_connection,
    validate_key_provider_match,
)
from ui.components import render_budget_progress_card, render_section_header
from ui.i18n import cat_label, fmt_month_label, t
from ui.service_adapter import (
    compute_overview_metrics,
    effective_period_budget,
    forecast_cashflow,
    get_ml_evaluation,
    get_webhook_port,
    is_webhook_server_healthy,
    load_fixed_expenses,
)
from ui.theme import format_budget_approx, format_daily_rate, format_vnd, get_palette


def render(
    df: pd.DataFrame,
    selected_month: str,
    monthly_budget: float,
    theme_mode: str = "light",
    lang: str = "vi",
    user: dict | None = None,
) -> None:
    p = get_palette(theme_mode)
    period_label = fmt_month_label(selected_month, lang=lang)
    metrics = compute_overview_metrics(df, selected_month) if not df.empty else {"expense": 0.0}

    st.markdown(
        f"""
        <h1 class="ml-page-title">{html.escape(t('settings_title', lang))}</h1>
        <div class="ml-page-subtitle">{html.escape(t('settings_sub', lang))}</div>
        <div style="height:14px;"></div>
        """,
        unsafe_allow_html=True,
    )

    if user is None:
        return

    uid = int(user["id"])

    # ------------------------------------------------------------------
    # Section 1: Free-Text Monthly Budget Input + Live Progress Preview
    # ------------------------------------------------------------------
    b_col, p_col = st.columns([1.35, 1.0], gap="medium")

    with b_col:
        with st.container(border=True):
            render_section_header(
                t("budget_title", lang),
                (
                    "Gõ tự do số tiền bằng số hoặc tiếng Việt đời thường (ví dụ: 3.000.000, 3tr, 3 triệu, 5 củ, 5tr5) — nhấn Enter hoặc bấm Lưu để áp dụng."
                    if lang == "vi"
                    else "Type any amount using numbers or shorthand (e.g. 3,000,000, 3tr, 5tr5) — press Enter or click Save."
                ),
                icon_name="target",
                theme_mode=theme_mode,
            )

            default_budget_str = f"{int(round(monthly_budget)):,}".replace(",", ".")
            pending_norm_bud = st.session_state.pop("pending_settings_budget_text", None)
            if pending_norm_bud is not None:
                st.session_state["settings_budget_text"] = pending_norm_bud
            elif "settings_budget_text" not in st.session_state:
                st.session_state["settings_budget_text"] = default_budget_str

            preset_map = {
                "3tr": 3_000_000,
                "5tr": 5_000_000,
                "8tr": 8_000_000,
                "12tr": 12_000_000,
                "20tr": 20_000_000,
            }
            cur_preset = next((k for k, v in preset_map.items() if abs(float(monthly_budget) - v) < 1), None)
            picked_preset = st.pills(
                "Chọn nhanh mức phổ biến" if lang == "vi" else "Quick Presets",
                options=list(preset_map.keys()),
                default=cur_preset,
                key="settings_budget_pills",
            )
            if picked_preset and picked_preset != cur_preset:
                val_num = preset_map[picked_preset]
                update_user_budget(uid, float(val_num))
                st.session_state["monthly_budget"] = int(val_num)
                st.session_state["pending_settings_budget_text"] = f"{val_num:,}".replace(",", ".")
                user["monthly_budget"] = float(val_num)
                st.toast(f"{t('budget_saved_msg', lang)} ({format_vnd(val_num)})")
                st.rerun()

            with st.form("settings_free_budget_form"):
                raw_bud = st.text_input(
                    t("budget_input_lbl", lang),
                    placeholder=t("budget_input_ph", lang),
                    key="settings_budget_text",
                )
                preview_val, _ = parse_budget_input(raw_bud, lang=lang)
                shown_bud_for_sub = preview_val if preview_val is not None else monthly_budget
                st.markdown(
                    f"<div class='ml-num' style='font-size:0.82rem;color:{p['muted']};margin:-4px 0 8px 0;font-weight:600;'>"
                    f"{html.escape(format_budget_approx(shown_bud_for_sub, lang=lang))}</div>",
                    unsafe_allow_html=True,
                )
                save_bud = st.form_submit_button(
                    t("budget_save_btn", lang),
                    icon=":material/check_circle:",
                    type="primary",
                    width="stretch",
                )

            if save_bud:
                parsed_b, err_b = parse_budget_input(raw_bud, lang=lang)
                if err_b or parsed_b is None:
                    st.error(err_b)
                else:
                    norm_str = f"{int(round(parsed_b)):,}".replace(",", ".")
                    update_user_budget(uid, float(parsed_b))
                    st.session_state["monthly_budget"] = int(round(parsed_b))
                    st.session_state["pending_settings_budget_text"] = norm_str
                    user["monthly_budget"] = float(parsed_b)
                    st.toast(f"{t('budget_saved_msg', lang)} ({format_vnd(parsed_b)})")
                    st.rerun()

    with p_col:
        eff_budget = effective_period_budget(df, selected_month, monthly_budget)
        render_budget_progress_card(
            spent=float(metrics.get("expense", 0.0)),
            budget=float(eff_budget),
            theme_mode=theme_mode,
            lang=lang,
        )
        st.markdown("<div style='height:10px;'></div>", unsafe_allow_html=True)
        with st.container(border=True):
            daily_safe = monthly_budget / 30.0
            st.markdown(
                f"""
                <div class="ml-card-title">{'Định mức an toàn mỗi ngày' if lang == 'vi' else 'Safe Daily Allowance'}</div>
                <div class="ml-num" style="font-size:1.25rem;font-weight:700;color:{p['primary']};margin:4px 0;">
                    {html.escape(format_daily_rate(daily_safe, lang=lang))}
                </div>
                <div style="font-size:0.78rem;color:{p['muted']};line-height:1.45;">
                    {'Kỳ đang xem' if lang == 'vi' else 'Active period'}: <strong>{html.escape(period_label)}</strong> ·
                    {'Hạn mức từ 100.000 đ đến 10 tỷ đ.' if lang == 'vi' else 'Range: 100,000 đ to 10B đ.'}
                </div>
                """,
                unsafe_allow_html=True,
            )

    st.markdown("<div style='height:12px;'></div>", unsafe_allow_html=True)

    # ------------------------------------------------------------------
    # Section 2: Per-User Encrypted AI Connection & Personal Profile
    # ------------------------------------------------------------------
    k_col, u_col = st.columns([1.18, 1.0], gap="medium")

    with k_col:
        with st.container(border=True):
            render_section_header(
                t("ai_conn_title", lang),
                t("ai_conn_sub", lang),
                icon_name="cpu",
                theme_mode=theme_mode,
            )

            ai_cfg = get_user_ai_config(uid)
            saved_key = ai_cfg["api_key"]
            saved_prov = ai_cfg["provider"]
            masked_key = ai_cfg["masked"]
            st.session_state["gemini_api_key"] = saved_key
            st.session_state["ai_provider"] = saved_prov

            provider_options = ["auto", "gemini", "openai", "groq", "openrouter"]
            provider_labels = {
                "auto": t("ai_provider_auto", lang),
                "gemini": "Gemini",
                "openai": "OpenAI",
                "groq": "Groq",
                "openrouter": "OpenRouter",
            }

            if masked_key:
                st.markdown(
                    f"<div style='margin-bottom:8px;'><span class='ml-pill ml-pill-success'>"
                    f"<span class='ml-live-dot'></span>{html.escape(t('ai_saved_prefix', lang))}: "
                    f"<strong>{html.escape(masked_key)}</strong></span></div>",
                    unsafe_allow_html=True,
                )
            else:
                empty_badge = "Chưa lưu khóa cá nhân" if lang == "vi" else "No personal key saved"
                st.markdown(
                    f"<div style='margin-bottom:8px;'><span class='ml-pill ml-pill-neutral'>{html.escape(empty_badge)}</span></div>",
                    unsafe_allow_html=True,
                )

            key_ver = int(st.session_state.get("settings_ai_key_ver", 0))
            prov_idx = provider_options.index(saved_prov) if saved_prov in provider_options else 0
            chosen_prov = st.selectbox(
                t("ai_provider_lbl", lang),
                options=provider_options,
                index=prov_idx,
                format_func=lambda k: provider_labels[k],
                key="settings_ai_provider_select",
            )
            typed_key = st.text_input(
                t("ai_key_input_lbl", lang),
                value="",
                type="password",
                placeholder=(
                    f"{t('ai_saved_prefix', lang)}: {masked_key} (nhập khóa mới nếu muốn thay đổi)"
                    if (masked_key and lang == "vi")
                    else (
                        f"{t('ai_saved_prefix', lang)}: {masked_key} (enter a new key to replace)"
                        if masked_key
                        else ("Dán khóa AI của bạn..." if lang == "vi" else "Paste your AI API key...")
                    )
                ),
                key=f"settings_ai_key_input_{key_ver}",
            )

            btn_c1, btn_c2 = st.columns(2)
            with btn_c1:
                save_k_clicked = st.button(
                    t("ai_key_save_btn", lang),
                    icon=":material/key:",
                    type="primary",
                    width="stretch",
                    key="settings_save_ai_key_btn",
                )
            with btn_c2:
                test_k_clicked = st.button(
                    t("ai_key_test_btn", lang),
                    icon=":material/wifi_tethering:",
                    type="secondary",
                    width="stretch",
                    key="settings_test_ai_key_btn",
                )

            if save_k_clicked:
                effective_key = clean_api_key(typed_key) or saved_key
                if not effective_key:
                    st.error(
                        "Vui lòng nhập khóa kết nối trước khi lưu."
                        if lang == "vi"
                        else "Please enter an API key to save."
                    )
                else:
                    prefix_err = validate_key_provider_match(effective_key, provider=chosen_prov, lang=lang)
                    if prefix_err:
                        st.session_state["settings_ai_test_feedback"] = ("error", prefix_err)
                    else:
                        with st.spinner("Đang kiểm tra & lưu khóa..." if lang == "vi" else "Verifying & saving key..."):
                            res = check_ai_connection(
                                api_key=effective_key,
                                provider=chosen_prov,
                                lang=lang,
                            )
                        if res["ok"]:
                            new_cfg = save_user_ai_config(uid, api_key=effective_key, provider=chosen_prov)
                            st.session_state["gemini_api_key"] = new_cfg["api_key"]
                            st.session_state["ai_provider"] = new_cfg["provider"]
                            st.session_state["settings_ai_key_ver"] = key_ver + 1
                            ok_saved_msg = (
                                f"{res['message']} — đã lưu khóa ({new_cfg['masked']})."
                                if lang == "vi"
                                else f"{res['message']} — key saved ({new_cfg['masked']})."
                            )
                            st.session_state["settings_ai_test_feedback"] = ("success", ok_saved_msg)
                            st.toast(ok_saved_msg, icon=":material/check_circle:")
                            st.rerun()
                        elif res["kind"] in ("quota", "offline", "service_error"):
                            new_cfg = save_user_ai_config(uid, api_key=effective_key, provider=chosen_prov)
                            st.session_state["gemini_api_key"] = new_cfg["api_key"]
                            st.session_state["ai_provider"] = new_cfg["provider"]
                            st.session_state["settings_ai_key_ver"] = key_ver + 1
                            warn_saved_msg = (
                                f"Đã lưu khóa ({new_cfg['masked']}), nhưng tạm thời: {res['message']}"
                                if lang == "vi"
                                else f"Saved key ({new_cfg['masked']}), with warning: {res['message']}"
                            )
                            st.session_state["settings_ai_test_feedback"] = ("warning", warn_saved_msg)
                            st.rerun()
                        else:
                            st.session_state["settings_ai_test_feedback"] = ("error", res["message"])

            if test_k_clicked:
                typed_clean = clean_api_key(typed_key)
                candidate_key = typed_clean or saved_key
                with st.spinner("Đang kiểm tra kết nối..." if lang == "vi" else "Testing connection..."):
                    res = check_ai_connection(
                        api_key=candidate_key,
                        provider=chosen_prov,
                        lang=lang,
                    )
                if res["ok"]:
                    if typed_clean or (saved_key and chosen_prov != saved_prov):
                        new_cfg = save_user_ai_config(uid, api_key=candidate_key, provider=chosen_prov)
                        st.session_state["gemini_api_key"] = new_cfg["api_key"]
                        st.session_state["ai_provider"] = new_cfg["provider"]
                        st.session_state["settings_ai_key_ver"] = key_ver + 1
                        ok_saved_msg = (
                            f"{res['message']} — đã tự động lưu khóa ({new_cfg['masked']})."
                            if lang == "vi"
                            else f"{res['message']} — automatically saved key ({new_cfg['masked']})."
                        )
                        st.session_state["settings_ai_test_feedback"] = ("success", ok_saved_msg)
                        st.toast(ok_saved_msg, icon=":material/check_circle:")
                        st.rerun()
                    else:
                        st.session_state["settings_ai_test_feedback"] = ("success", res["message"])
                else:
                    fb_level = "warning" if res["kind"] in ("quota", "offline", "service_error") else "error"
                    st.session_state["settings_ai_test_feedback"] = (fb_level, res["message"])

            test_fb = st.session_state.get("settings_ai_test_feedback")
            if test_fb is not None:
                lvl_fb, msg_fb = test_fb
                if lvl_fb is True or lvl_fb == "success":
                    st.success(msg_fb)
                elif lvl_fb == "warning":
                    st.warning(msg_fb)
                else:
                    st.error(msg_fb)

            if saved_key:
                if st.button(
                    "Xóa khóa đã lưu" if lang == "vi" else "Remove saved key",
                    icon=":material/delete_outline:",
                    key="settings_clear_ai_key_btn",
                ):
                    save_user_ai_config(uid, api_key="", provider="auto")
                    st.session_state["gemini_api_key"] = ""
                    st.session_state["ai_provider"] = "auto"
                    st.session_state["settings_ai_key_ver"] = key_ver + 1
                    st.session_state.pop("settings_ai_test_feedback", None)
                    st.rerun()

    with u_col:
        with st.container(border=True):
            render_section_header(
                "Hồ sơ cá nhân" if lang == "vi" else "Personal Profile",
                user.get("email", ""),
                icon_name="shield_check",
                theme_mode=theme_mode,
            )
            st.markdown(
                f"""
                <div style="font-size:0.84rem;color:{p['ink_secondary']};line-height:1.65;margin-bottom:10px;">
                    <div><strong>{'Họ và tên' if lang == 'vi' else 'Full Name'}:</strong> {html.escape(user.get('full_name') or '—')}</div>
                    <div><strong>{'Nghề nghiệp' if lang == 'vi' else 'Occupation'}:</strong> {html.escape(user.get('occupation') or '—')}</div>
                    <div><strong>{'Thu nhập dự kiến' if lang == 'vi' else 'Monthly Income'}:</strong> <span class="ml-num">{html.escape(format_vnd(user.get('monthly_income') or 0))}</span></div>
                    <div><strong>{'Mục tiêu ưu tiên' if lang == 'vi' else 'Primary Goal'}:</strong> {html.escape(user.get('financial_goal') or '—')}</div>
                </div>
                """,
                unsafe_allow_html=True,
            )
            if st.button(
                "Chỉnh sửa hồ sơ" if lang == "vi" else "Edit Profile",
                icon=":material/manage_accounts:",
                key="settings_edit_profile_btn",
                width="stretch",
            ):
                st.session_state["show_quick_capture_modal"] = False
                st.session_state["show_bank_preview_modal"] = False
                st.session_state.pop("active_bill_modal_tx", None)
                st.session_state.pop("pending_delete_tx_id", None)
                st.session_state["show_profile_modal"] = True
                st.rerun()

    # ------------------------------------------------------------------
    # Section 3: Developer Diagnostics (STRICTLY gated by MONEYLENS_DEV=1)
    # ------------------------------------------------------------------
    if is_dev_mode():
        st.markdown("<div style='height:14px;'></div>", unsafe_allow_html=True)
        with st.expander(t("dev_info_expander", lang), icon=":material/terminal:"):
            wh_port = get_webhook_port()
            wh_healthy = is_webhook_server_healthy()
            ai_runtime = describe_active_ai_runtime(
                st.session_state.get("gemini_api_key", ""),
                st.session_state.get("ai_provider", "auto"),
            )
            ev = get_ml_evaluation()
            fixed_list = load_fixed_expenses(uid)
            fc_info = (
                forecast_cashflow(df, monthly_budget=monthly_budget, fixed_expenses=fixed_list)
                if not df.empty
                else {"model_name": "Chưa có dữ liệu", "backtest_metrics": {"mae_daily": 0, "rmse_daily": 0}}
            )
            bt = fc_info.get("backtest_metrics", {})

            st.markdown(
                f"- **Đường dẫn cơ sở dữ liệu:** `{DEFAULT_DB_PATH}`\n"
                f"- **Cổng Webhook nội bộ:** `:{wh_port}` ({'Đang chạy' if wh_healthy else 'Không phản hồi'})\n"
                f"- **Nhà cung cấp / Mô hình AI:** `{ai_runtime}`\n"
                f"- **Mô hình dự báo dòng tiền:** `{fc_info.get('model_name', '')}` · "
                f"Backtest MAE `{format_daily_rate(bt.get('mae_daily', 0), lang=lang)}`"
            )

            m1, m2, m3, m4 = st.columns(4)
            m1.metric("Scikit-learn 5-Fold CV", f"{ev['accuracy_pct']}%")
            m2.metric("Macro F1", f"{ev['macro_f1_pct']}%")
            m3.metric("Random Forest CV", f"{ev['rf_comparison_accuracy_pct']}%")
            m4.metric("Mẫu huấn luyện", f"{ev['corpus_size']}")

            per_df = pd.DataFrame(ev["per_class"])
            per_df["category"] = per_df["category"].map(lambda c: cat_label(c, lang))
            st.dataframe(per_df, hide_index=True)

            if st.button(
                "Đổi mã khóa đồng bộ cá nhân",
                icon=":material/sync_lock:",
                key="dev_rotate_webhook_tok_btn",
            ):
                updated = regenerate_webhook_token(uid)
                if updated:
                    st.session_state["current_user"] = updated
                    st.toast("Đã tạo mã khóa đồng bộ mới!")
                    st.rerun()
