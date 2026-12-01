"""Screen 4 – AI Advisor (Full-Width Top-Level Chat, Data-Grounded Insights & Inline Charts)."""

from __future__ import annotations

import html
import pandas as pd
import streamlit as st

from ui.components import render_ai_banner
from ui.i18n import fmt_month_label, t
from ui.layout import open_quick_capture_modal
from ui.service_adapter import (
    ask_advisor,
    compute_overview_metrics,
    effective_period_budget,
    load_fixed_expenses,
)
from ui.theme import apply_plotly_theme, format_vnd


def render(
    df: pd.DataFrame,
    selected_month: str,
    monthly_budget: float,
    theme_mode: str = "light",
    lang: str = "vi",
    user: dict | None = None,
) -> None:
    gemini_key = str(st.session_state.get("gemini_api_key", "")).strip()
    ai_provider = str(st.session_state.get("ai_provider", "auto"))
    period_label = fmt_month_label(selected_month, lang=lang)

    h1, h2 = st.columns([3.5, 1.0], vertical_alignment="center")
    with h1:
        st.markdown(
            f"""
            <h1 class="ml-page-title">{html.escape(t('adv_title', lang))}</h1>
            <div class="ml-page-subtitle">{html.escape(t('adv_sub', lang))}</div>
            """,
            unsafe_allow_html=True,
        )
    with h2:
        if st.button(t("new_chat", lang), icon=":material/refresh:", key="adv_reset_chat", width="stretch"):
            st.session_state["chat_messages"] = [
                {
                    "role": "assistant",
                    "content": (
                        "Đã làm mới hội thoại. Bạn muốn CapyGo phân tích điều gì từ dữ liệu tài chính của bạn?"
                        if lang == "vi"
                        else "Chat reset! What would you like CapyGo to analyze from your transactions?"
                    ),
                    "chart": None,
                    "source": None,
                }
            ]
            st.rerun()

    if df.empty:
        with st.container(border=True):
            st.info(
                "Tài khoản của bạn chưa có giao dịch nào. Hãy bấm **+ Ghi nhanh** để ghi nhận thu chi trước khi phân tích cùng Trợ lý AI!"
                if lang == "vi"
                else "No transactions yet. Click **+ Quick Log** to add transactions for AI analysis!"
            )
            if st.button(
                t("quick_capture_cta", lang),
                type="primary",
                key="adv_empty_quick_capture_btn",
            ):
                open_quick_capture_modal("quick")
                st.rerun()

    fixed_expenses = load_fixed_expenses(user["id"]) if user else []
    metrics = compute_overview_metrics(df, selected_month)
    eff_budget = effective_period_budget(df, selected_month, monthly_budget)
    render_ai_banner(
        title=f"{'Dữ liệu đang phân tích' if lang == 'vi' else 'Active Financial Context'} ({period_label})",
        body_html=(
            f"<strong>{metrics['tx_count']}</strong> {html.escape(t('tx_short', lang))} · "
            f"{html.escape(t('income_opt', lang))}: <strong class='ml-num'>{html.escape(format_vnd(metrics['income']))}</strong> · "
            f"{html.escape(t('expense_opt', lang))}: <strong class='ml-num'>{html.escape(format_vnd(metrics['expense']))}</strong> · "
            f"{html.escape(t('kpi_balance', lang))}: <strong class='ml-num'>{html.escape(format_vnd(metrics['cumulative_balance']))}</strong> · "
            f"{html.escape(t('budget_lbl', lang))}: <strong class='ml-num'>{html.escape(format_vnd(eff_budget))}</strong>"
        ),
        icon_name="database",
        theme_mode=theme_mode,
    )

    st.markdown(f"**{t('quick_prompts_lbl', lang)}**")

    quick_prompts = (
        [
            "Tôi tiêu nhiều nhất vào đâu?",
            "Nếu tháng sau tôi mua laptop 15 triệu thì sao?",
            "Tháng này tôi có khoản chi định kỳ nào dễ quên không?",
            "Danh mục nào của tôi đang tăng bất thường?",
            "Làm sao để tôi tiết kiệm thêm 2 triệu mỗi tháng?",
            "Tóm tắt tình hình tài chính của tôi hiện tại",
        ]
        if lang == "vi"
        else [
            "Where do I spend the most money?",
            "What if I buy a 15M laptop next month?",
            "Which recurring bills might I forget?",
            "Which spending category is spiking?",
            "How can I save an extra 2M per month?",
            "Summarize my current financial health",
        ]
    )

    pending_prompt: str | None = None
    row1 = st.columns(3)
    for idx, col in enumerate(row1):
        with col:
            if st.button(quick_prompts[idx], icon=":material/chat_bubble:", key=f"adv_qp_{idx}", width="stretch"):
                pending_prompt = quick_prompts[idx]

    row2 = st.columns(3)
    for idx, col in enumerate(row2, start=3):
        with col:
            if st.button(quick_prompts[idx], icon=":material/chat_bubble:", key=f"adv_qp_{idx}", width="stretch"):
                pending_prompt = quick_prompts[idx]

    st.markdown("<div style='height:8px;'></div>", unsafe_allow_html=True)

    for i, msg in enumerate(st.session_state["chat_messages"]):
        av = ":material/auto_awesome:" if msg["role"] == "assistant" else ":material/person:"
        with st.chat_message(msg["role"], avatar=av):
            st.markdown(msg["content"])
            if msg.get("chart") is not None:
                apply_plotly_theme(
                    msg["chart"],
                    height=int(msg["chart"].layout.height or 260),
                    show_legend=bool(msg["chart"].layout.showlegend),
                    theme_mode=theme_mode,
                )
                st.plotly_chart(msg["chart"], key=f"advisor_chart_{i}", theme=None, config={"displayModeBar": False})
            if msg["role"] == "assistant" and msg.get("source"):
                st.caption(f"{'Dựa trên' if lang == 'vi' else 'Grounded in'}: {msg['source']}")

    user_typed = st.chat_input(t("chat_placeholder", lang))
    final_prompt = pending_prompt or user_typed

    if final_prompt:
        prev_hist = list(st.session_state["chat_messages"])
        st.session_state["chat_messages"].append(
            {"role": "user", "content": final_prompt, "chart": None, "source": None}
        )
        with st.chat_message("user", avatar=":material/person:"):
            st.markdown(final_prompt)

        with st.chat_message("assistant", avatar=":material/auto_awesome:"):
            with st.spinner("Đang phân tích dữ liệu của bạn..." if lang == "vi" else "Analyzing your financial data..."):
                result = ask_advisor(
                    question=final_prompt,
                    df=df,
                    selected_month=selected_month,
                    monthly_budget=monthly_budget,
                    api_key=gemini_key,
                    history=prev_hist,
                    lang=lang,
                    fixed_expenses=fixed_expenses,
                    provider=ai_provider,
                )
            st.markdown(result["answer"])
            if result.get("chart") is not None:
                apply_plotly_theme(
                    result["chart"],
                    height=int(result["chart"].layout.height or 260),
                    show_legend=bool(result["chart"].layout.showlegend),
                    theme_mode=theme_mode,
                )
                c_idx = len(st.session_state["chat_messages"])
                st.plotly_chart(result["chart"], key=f"advisor_chart_live_{c_idx}", theme=None, config={"displayModeBar": False})
            if result.get("source"):
                st.caption(f"{'Dựa trên' if lang == 'vi' else 'Grounded in'}: {result['source']}")

        st.session_state["chat_messages"].append(
            {
                "role": "assistant",
                "content": result["answer"],
                "chart": result.get("chart"),
                "source": result.get("source"),
            }
        )
        if pending_prompt:
            st.rerun()
