"""Screen 1 – Financial Overview (Full-Width Commercial Shell, Period Filter, Sticky Totals & Inline Bill Viewer)."""

from __future__ import annotations

from datetime import date
import html
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from ui.components import (
    build_printable_report_html,
    render_ai_banner,
    render_budget_progress_card,
    render_kpi_card,
    render_section_header,
)
from ui.i18n import cat_label, fmt_count_unit, fmt_month_label, localize_profile_field, t
from ui.icons import icon_svg
from ui.layout import open_quick_capture_modal
from ui.service_adapter import (
    analyze_spending,
    can_view_bill_for_row,
    compute_overview_metrics,
    delete_transaction,
    effective_period_budget,
    filter_by_month,
    filter_transactions_by_period,
    forecast_cashflow,
    load_fixed_expenses,
    resolve_period,
    resolve_user_bill_image_path,
    summarize_transaction_totals,
)
from ui.theme import (
    apply_date_axis,
    apply_plotly_theme,
    apply_vnd_axis,
    build_clean_donut_figure,
    format_date,
    format_date_full,
    format_vnd,
    format_year_month_short,
    get_category_color,
    get_palette,
)

TX_PAGE_SIZE = 25

_ROW_ACTION_JS = """
export default function(component) {
    const { setTriggerValue, parentElement } = component;
    if (parentElement && parentElement.style) {
        parentElement.style.display = 'none';
    }
    const handleClick = (e) => {
        if (!e.target || !e.target.closest) return;
        const billLink = e.target.closest('a[href^="#bill-"]');
        if (billLink) {
            e.preventDefault();
            e.stopPropagation();
            const raw = billLink.getAttribute('href') || '';
            const txId = raw.replace('#bill-', '').trim();
            if (txId) {
                setTriggerValue('clicked_action', `bill:${txId}:${Date.now()}`);
            }
            return;
        }
        const delLink = e.target.closest('a[href^="#del-"]');
        if (delLink) {
            e.preventDefault();
            e.stopPropagation();
            const raw = delLink.getAttribute('href') || '';
            const txId = raw.replace('#del-', '').trim();
            if (txId) {
                setTriggerValue('clicked_action', `del:${txId}:${Date.now()}`);
            }
        }
    };
    document.addEventListener('click', handleClick, true);
    return () => {
        document.removeEventListener('click', handleClick, true);
    };
}
"""

_row_action_trigger = st.components.v2.component(
    "ml_tx_row_action_trigger",
    js=_ROW_ACTION_JS,
    isolate_styles=False,
)


def _dismiss_bill_modal() -> None:
    st.session_state.pop("active_bill_modal_tx", None)


def _dismiss_delete_tx_modal() -> None:
    st.session_state.pop("pending_delete_tx_id", None)


@st.dialog(
    "Ảnh hóa đơn đã lưu",
    width="large",
    icon=":material/receipt_long:",
    on_dismiss=_dismiss_bill_modal,
)
def render_bill_viewer_modal(tx_row: pd.Series | dict, user_id: int, theme_mode: str, lang: str) -> None:
    """Display persisted receipt image & extracted metadata strictly for `bill_ocr` transactions."""
    p = get_palette(theme_mode)
    rel_path = str(tx_row.get("bill_image_path") or "").strip()
    img_path = resolve_user_bill_image_path(user_id=user_id, rel_path=rel_path)

    if img_path is None or not can_view_bill_for_row(tx_row, user_id=user_id):
        st.warning(
            "Không tìm thấy tệp ảnh hóa đơn trên hệ thống."
            if lang == "vi"
            else "Saved receipt image file could not be found."
        )
        if st.button("Đóng" if lang == "vi" else "Close", width="stretch", key="bill_modal_missing_close"):
            st.session_state.pop("active_bill_modal_tx", None)
            st.rerun()
        return

    c_img, c_meta = st.columns([1.22, 1.0], gap="medium")
    with c_img:
        st.image(str(img_path), width="stretch")

    with c_meta:
        is_inc = str(tx_row.get("type", "expense")) == "income"
        amt_val = float(tx_row.get("amount") or 0)
        amt_str = format_vnd(amt_val if is_inc else -amt_val, show_sign=True)
        amt_col = p["success"] if is_inc else p["danger"]
        dt_str = format_date_full(tx_row["date"])
        cat_raw = str(tx_row.get("category") or "Other")
        cat_str = cat_label(cat_raw, lang)
        memo_str = str(tx_row.get("transfer_memo") or "").strip() or "—"
        ai_note_str = str(tx_row.get("ai_note") or "").strip()

        st.markdown(
            f"""
            <div style="padding:14px 16px;border-radius:12px;border:1px solid {p['border']};background:{p['surface_alt']};">
                <div style="font-size:0.73rem;font-weight:700;text-transform:uppercase;letter-spacing:0.05em;color:{p['primary']};margin-bottom:4px;">
                    {'Giao dịch chụp hóa đơn' if lang == 'vi' else 'Scanned Receipt Transaction'}
                </div>
                <div style="font-size:1.08rem;font-weight:700;color:{p['ink']};margin-bottom:8px;">
                    {html.escape(str(tx_row.get('description') or 'Hóa đơn'))}
                </div>
                <div class="ml-num" style="font-size:1.38rem;font-weight:700;color:{amt_col};margin-bottom:12px;">
                    {html.escape(amt_str)}
                </div>
                <div style="font-size:0.83rem;color:{p['ink_secondary']};line-height:1.7;">
                    <div><strong>{'Ngày hóa đơn' if lang == 'vi' else 'Receipt Date'}:</strong> <span class="ml-num">{html.escape(dt_str)}</span></div>
                    <div><strong>{'Danh mục' if lang == 'vi' else 'Category'}:</strong> {html.escape(cat_str)}</div>
                    <div style="margin-top:6px;"><strong>{'Nội dung trích xuất / Ghi chú' if lang == 'vi' else 'Extracted Memo / Notes'}:</strong></div>
                    <div style="padding:8px 10px;margin-top:4px;border-radius:8px;background:{p['surface']};border:1px solid {p['border']};white-space:pre-wrap;font-size:0.80rem;color:{p['ink']};">{html.escape(memo_str)}</div>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        if ai_note_str:
            st.caption(ai_note_str)

        st.markdown("<div style='height:10px;'></div>", unsafe_allow_html=True)
        if st.button(
            "Đóng" if lang == "vi" else "Close",
            icon=":material/close:",
            type="primary",
            width="stretch",
            key="bill_modal_close_btn",
        ):
            st.session_state.pop("active_bill_modal_tx", None)
            st.rerun()


_render_bill_viewer_modal = render_bill_viewer_modal


def render_delete_tx_confirm_modal(tx_row: pd.Series | dict, user_id: int, theme_mode: str, lang: str) -> None:
    """Confirmation dialog before deleting a single transaction from SQLite."""

    @st.dialog(
        t("del_modal_title", lang),
        width="small",
        icon=":material/delete:",
        on_dismiss=_dismiss_delete_tx_modal,
    )
    def _dlg() -> None:
        p = get_palette(theme_mode)
        tx_id = int(tx_row["id"])
        is_inc = str(tx_row.get("type", "expense")) == "income"
        amt_val = float(tx_row.get("amount") or 0)
        amt_str = format_vnd(amt_val if is_inc else -amt_val, show_sign=True)
        amt_col = p["success"] if is_inc else p["danger"]
        dt_str = format_date_full(tx_row["date"])
        cat_raw = str(tx_row.get("category") or "Other")
        cat_str = cat_label(cat_raw, lang)
        desc_str = str(tx_row.get("description") or "")

        st.markdown(f"**{html.escape(t('del_modal_confirm_q', lang))}**")
        st.markdown(
            f"""
            <div style="padding:12px 14px;border-radius:11px;border:1px solid {p['border_strong']};background:{p['surface_alt']};margin:8px 0 14px 0;">
                <div style="font-size:0.95rem;font-weight:700;color:{p['ink']};margin-bottom:4px;">
                    {html.escape(desc_str)}
                </div>
                <div style="display:flex;justify-content:space-between;align-items:center;gap:10px;font-size:0.82rem;color:{p['muted']};">
                    <span><span class="ml-num">{html.escape(dt_str)}</span> · {html.escape(cat_str)}</span>
                    <strong class="ml-num" style="font-size:0.96rem;color:{amt_col};">{html.escape(amt_str)}</strong>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        c_confirm, c_cancel = st.columns(2, gap="small")
        with c_confirm:
            if st.button(
                t("del_confirm_btn", lang),
                icon=":material/delete_forever:",
                type="primary",
                width="stretch",
                key="del_tx_confirm_btn",
            ):
                delete_transaction(tx_id, user_id=int(user_id))
                st.session_state.pop("pending_delete_tx_id", None)
                st.session_state.pop("transactions_df", None)
                st.session_state.pop("db_sync_sig", None)
                st.session_state["force_reload_db"] = True
                st.toast(t("del_done_toast", lang), icon=":material/check_circle:")
                st.rerun()
        with c_cancel:
            if st.button(
                t("del_cancel_btn", lang),
                icon=":material/close:",
                type="secondary",
                width="stretch",
                key="del_tx_cancel_btn",
            ):
                st.session_state.pop("pending_delete_tx_id", None)
                st.rerun()

    _dlg()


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
    user_name = (user or {}).get("full_name", "Người dùng" if lang == "vi" else "User")

    metrics = compute_overview_metrics(df, selected_month)
    fixed_expenses = load_fixed_expenses(user["id"]) if user else []
    spending = analyze_spending(df, selected_month, fixed_expenses=fixed_expenses)
    forecast = (
        forecast_cashflow(df, monthly_budget=monthly_budget, fixed_expenses=fixed_expenses)
        if not df.empty
        else {"eom_scenario_balance": 0, "model_name": ""}
    )

    h_left, h_btn = st.columns([3.5, 1.0], vertical_alignment="center")
    with h_left:
        raw_goal = (user or {}).get("financial_goal", "")
        goal_hint = localize_profile_field(raw_goal, lang)
        sub_txt = (
            f"{t('ov_sub', lang)} · {user_name}"
            + (f" ({goal_hint})" if goal_hint else "")
        )
        st.markdown(
            f"""
            <h1 class="ml-page-title">{html.escape(t('ov_title', lang))} • {html.escape(period_label)}</h1>
            <div class="ml-page-subtitle">{html.escape(sub_txt)}</div>
            """,
            unsafe_allow_html=True,
        )
    with h_btn:
        report_bytes = build_printable_report_html(
            user_name=user_name,
            period_label=period_label,
            metrics=metrics,
            spending=spending,
            forecast=forecast,
            monthly_budget=monthly_budget,
            lang=lang,
        )
        st.download_button(
            label=t("export_report", lang),
            icon=":material/download:",
            data=report_bytes,
            file_name=f"CapyGo_Report_{selected_month}.html",
            mime="text/html",
            key="ov_export_pdf",
            width="stretch",
        )

    st.markdown("<div style='height:12px;'></div>", unsafe_allow_html=True)

    if df.empty:
        with st.container(border=True):
            st.info(
                "Tài khoản của bạn chưa có giao dịch nào. Hãy bấm **+ Ghi nhanh** để nhập câu ngắn (ví dụ `Xăng 100k`), chụp ảnh hóa đơn hoặc kết nối hộp thư biến động số dư ngân hàng!"
                if lang == "vi"
                else "No transactions yet. Click **+ Quick Log** to enter natural notes, scan a receipt, or connect bank alert emails!"
            )
            st.button(
                t("quick_capture_cta", lang),
                type="primary",
                key="ov_empty_quick_capture_btn",
                on_click=open_quick_capture_modal,
                args=("quick",),
            )
        return

    cur_df = filter_by_month(df, selected_month)
    inc_delta = metrics["income_delta_pct"]
    exp_delta = metrics["expense_delta_pct"]

    inc_cnt = len(cur_df[cur_df["type"] == "income"])
    exp_cnt = len(cur_df[cur_df["type"] == "expense"])
    inc_pill = (
        f"{inc_delta:+.1f}% {t('vs_prev', lang)}"
        if inc_delta is not None
        else fmt_count_unit(inc_cnt, "khoản thu", "income", "incomes", lang=lang)
    )
    inc_variant = "success" if (inc_delta is None or inc_delta >= 0) else "warning"

    exp_pill = (
        f"{exp_delta:+.1f}% {t('vs_prev', lang)}"
        if exp_delta is not None
        else fmt_count_unit(exp_cnt, "khoản chi", "expense", "expenses", lang=lang)
    )
    exp_variant = (
        "danger"
        if (exp_delta is not None and exp_delta > 10)
        else ("success" if (exp_delta is not None and exp_delta < 0) else "neutral")
    )

    net_pill = f"{t('saving_rate', lang)} {metrics['savings_rate']:.1f}%"
    net_variant = "success" if metrics["net_balance"] >= 0 else "danger"

    k1, k2, k3, k4 = st.columns(4)
    with k1:
        render_kpi_card(
            label=t("kpi_income", lang),
            value=format_vnd(metrics["income"]),
            icon_name="arrow_down_left",
            icon_color=p["success"],
            icon_bg=p["success_soft"],
            pill_text=inc_pill,
            pill_variant=inc_variant,
            footer_note=period_label,
            sparkline="up",
        )
    with k2:
        render_kpi_card(
            label=t("kpi_expense", lang),
            value=format_vnd(metrics["expense"]),
            icon_name="credit_card",
            icon_color=p["danger"],
            icon_bg=p["danger_soft"],
            pill_text=exp_pill,
            pill_variant=exp_variant,
            footer_note=f"{t('ml_tagged', lang)}: {fmt_count_unit(metrics['auto_cat_count'], 'giao dịch', 'transaction', 'transactions', lang=lang)}",
            sparkline="down",
        )
    with k3:
        render_kpi_card(
            label=t("kpi_balance", lang),
            value=format_vnd(metrics["cumulative_balance"]),
            icon_name="landmark",
            icon_color=p["primary"],
            icon_bg=p["primary_soft"],
            pill_text=net_pill,
            pill_variant=net_variant,
            footer_note=f"{t('net_period', lang)}: {format_vnd(metrics['net_balance'], show_sign=True, compact=True, lang=lang)}",
            sparkline="up" if metrics["net_balance"] >= 0 else "down",
        )
    with k4:
        eff_budget = effective_period_budget(df, selected_month, monthly_budget)
        render_budget_progress_card(spent=metrics["expense"], budget=eff_budget, theme_mode=theme_mode, lang=lang)

    top_cat_lbl = cat_label(spending["top_category"], lang)
    spike_txt = ""
    if spending["spikes"]:
        sp0 = spending["spikes"][0]
        if lang == "en":
            spike_txt = f" Notably, <strong>{cat_label(sp0['category'], lang)}</strong> surged <strong>+{sp0['change_pct']:.0f}%</strong> vs last period."
        else:
            spike_txt = f" Đáng chú ý, nhóm <strong>{cat_label(sp0['category'], lang)}</strong> tăng <strong>+{sp0['change_pct']:.0f}%</strong> so với kỳ trước."

    if lang == "en":
        banner_body = (
            f"In <strong>{html.escape(period_label)}</strong>, you spent <strong>{format_vnd(metrics['expense'])}</strong> "
            f"(net cash flow <strong>{format_vnd(metrics['net_balance'], show_sign=True)}</strong>). "
            f"Largest category: <strong>{html.escape(top_cat_lbl)}</strong> (<strong>{spending['top_category_share']:.1f}%</strong>).{spike_txt}"
        )
    else:
        banner_body = (
            f"Trong <strong>{html.escape(period_label)}</strong>, bạn đã chi <strong>{format_vnd(metrics['expense'])}</strong> "
            f"(dòng tiền ròng <strong>{format_vnd(metrics['net_balance'], show_sign=True)}</strong>). "
            f"Danh mục chiếm tỷ trọng lớn nhất là <strong>{html.escape(top_cat_lbl)}</strong> (<strong>{spending['top_category_share']:.1f}%</strong>).{spike_txt}"
        )

    render_ai_banner(title=t("ai_quick_title", lang), body_html=banner_body, icon_name="sparkles", theme_mode=theme_mode)

    c_left, c_right = st.columns([1.22, 1.0])

    with c_left:
        with st.container(border=True):
            render_section_header(t("chart_cf_title", lang), t("chart_cf_sub", lang), icon_name="trending_up", theme_mode=theme_mode)
            cf_codes = ["balance", "inc_exp"]
            cf_key = f"ov_cf_mode_{lang}"
            cur_cf_canon = st.session_state.get("ov_cf_mode_code", "balance")
            if cur_cf_canon not in cf_codes:
                cur_cf_canon = "balance"
            if cf_key not in st.session_state or st.session_state.get(cf_key) not in cf_codes:
                st.session_state[cf_key] = cur_cf_canon

            def _sync_cf_mode() -> None:
                val = st.session_state.get(cf_key)
                if val in cf_codes:
                    st.session_state["ov_cf_mode_code"] = val

            chart_mode = (
                st.segmented_control(
                    "cf_mode",
                    options=cf_codes,
                    format_func=lambda m: t("mode_inc_exp", lang) if m == "inc_exp" else t("mode_balance", lang),
                    label_visibility="collapsed",
                    key=cf_key,
                    on_change=_sync_cf_mode,
                )
                or cur_cf_canon
            )
            st.session_state["ov_cf_mode_code"] = chart_mode

            if chart_mode == "inc_exp":
                if selected_month in ("ALL", "LAST3"):
                    grouped = (
                        cur_df.groupby(["year_month", "type"], as_index=False)["amount"]
                        .sum()
                        .pivot(index="year_month", columns="type", values="amount")
                        .fillna(0)
                        .reset_index()
                    )
                    x_vals = [format_year_month_short(ym, lang=lang) for ym in grouped["year_month"]]
                else:
                    tmp = cur_df.copy()
                    wk_pfx = "W" if lang == "en" else "Tuần "
                    tmp["wk"] = wk_pfx + ((tmp["date"].dt.day - 1) // 7 + 1).astype(str)
                    grouped = (
                        tmp.groupby(["wk", "type"], as_index=False)["amount"]
                        .sum()
                        .pivot(index="wk", columns="type", values="amount")
                        .fillna(0)
                        .reset_index()
                    )
                    x_vals = grouped["wk"].tolist()
                inc_s = grouped["income"] if "income" in grouped.columns else pd.Series([0.0] * len(grouped))
                exp_s = grouped["expense"] if "expense" in grouped.columns else pd.Series([0.0] * len(grouped))
                inc_cd = [format_vnd(v) for v in inc_s]
                exp_cd = [format_vnd(v) for v in exp_s]

                fig_cf = go.Figure()
                fig_cf.add_trace(
                    go.Bar(
                        name=t("income_opt", lang),
                        x=x_vals,
                        y=inc_s,
                        customdata=inc_cd,
                        marker=dict(color=p["success"], cornerradius=6),
                        hovertemplate=f"<b>%{{x}}</b><br>{t('income_opt', lang)}: %{{customdata}}<extra></extra>",
                    )
                )
                fig_cf.add_trace(
                    go.Bar(
                        name=t("expense_opt", lang),
                        x=x_vals,
                        y=exp_s,
                        customdata=exp_cd,
                        marker=dict(color=p["danger"], cornerradius=6),
                        hovertemplate=f"<b>%{{x}}</b><br>{t('expense_opt', lang)}: %{{customdata}}<extra></extra>",
                    )
                )
                fig_cf.update_layout(barmode="group", bargap=0.28)
                apply_plotly_theme(fig_cf, height=275, show_legend=True, theme_mode=theme_mode)
                apply_vnd_axis(fig_cf, list(inc_s) + list(exp_s), axis="y", lang=lang)
                st.plotly_chart(fig_cf, theme=None, config={"displayModeBar": False})
            else:
                daily = cur_df.groupby("date", as_index=False)["signed_amount"].sum().sort_values("date")
                period_info = resolve_period(df, selected_month)
                start_ym = period_info.get("start_ym")
                opening = (
                    float(df.loc[df["year_month"] < start_ym, "signed_amount"].sum())
                    if start_ym
                    else 0.0
                )
                daily["balance"] = opening + daily["signed_amount"].cumsum()
                area_fill = "rgba(244, 114, 182, 0.16)" if theme_mode == "dark" else "rgba(194, 24, 91, 0.12)"
                bal_cd = [[format_date(d), format_vnd(v)] for d, v in zip(daily["date"], daily["balance"])]

                fig_bal = go.Figure()
                fig_bal.add_trace(
                    go.Scatter(
                        x=daily["date"],
                        y=daily["balance"],
                        customdata=bal_cd,
                        mode="lines+markers",
                        line=dict(color=p["primary"], width=2.6, shape="spline"),
                        marker=dict(size=6, color=p["primary"]),
                        fill="tozeroy",
                        fillcolor=area_fill,
                        hovertemplate="<b>%{customdata[0]}</b><br>%{customdata[1]}<extra></extra>",
                    )
                )
                apply_plotly_theme(fig_bal, height=275, show_legend=False, theme_mode=theme_mode)
                apply_date_axis(fig_bal, daily["date"])
                apply_vnd_axis(fig_bal, daily["balance"], axis="y", lang=lang)
                st.plotly_chart(fig_bal, theme=None, config={"displayModeBar": False})

    with c_right:
        with st.container(border=True):
            render_section_header(t("chart_donut_title", lang), t("chart_donut_sub", lang), icon_name="pie_chart", theme_mode=theme_mode)
            bd = spending["category_breakdown"]
            if bd.empty:
                st.info("Chưa có dữ liệu chi tiêu trong kỳ này." if lang == "vi" else "No expense data in this period.")
            else:
                fig_donut = build_clean_donut_figure(bd, spending["total_expense"], height=318, theme_mode=theme_mode, lang=lang)
                st.plotly_chart(fig_donut, theme=None, config={"displayModeBar": False})

    st.markdown("<div style='height:12px;'></div>", unsafe_allow_html=True)

    # ------------------------------------------------------------------
    # Recent Transactions Table + Day/Month/Year Filter + Sticky Totals + Inline Xem bill
    # ------------------------------------------------------------------
    with st.container(border=True):
        render_section_header(t("recent_tx_title", lang), t("recent_tx_sub", lang), icon_name="receipt", theme_mode=theme_mode)

        mode_codes = ["day", "month", "year", "all"]
        mode_label_map = {
            "day": t("period_day", lang),
            "month": t("period_month", lang),
            "year": t("period_year", lang),
            "all": t("period_all", lang),
        }
        latest_tx_dt: date = (
            pd.Timestamp(cur_df["date"].max()).date()
            if not cur_df.empty
            else pd.Timestamp(df["date"].max()).date()
        )
        all_years = sorted({int(y) for y in df["date"].dt.year.dropna().unique().tolist()} | {date.today().year}, reverse=True)

        if "ov_period_mode" not in st.session_state or st.session_state.get("ov_period_mode") not in mode_codes:
            st.session_state["ov_period_mode"] = "all"

        pm_key = f"ov_period_mode_{lang}"
        if pm_key not in st.session_state or st.session_state.get(pm_key) not in mode_codes:
            st.session_state[pm_key] = st.session_state["ov_period_mode"]

        def _sync_period_mode() -> None:
            val = st.session_state.get(pm_key)
            if val in mode_codes:
                st.session_state["ov_period_mode"] = val
                st.session_state["ov_tx_page"] = 1

        p_mode_col, p_pick_col = st.columns([2.05, 1.95], vertical_alignment="bottom")
        with p_mode_col:
            period_mode = (
                st.segmented_control(
                    t("period_mode_lbl", lang),
                    options=mode_codes,
                    format_func=lambda m: mode_label_map[m],
                    key=pm_key,
                    on_change=_sync_period_mode,
                )
                or st.session_state["ov_period_mode"]
            )
            st.session_state["ov_period_mode"] = period_mode

        target_period_val: object = None
        totals_label = f"{t('totals_all_prefix', lang)} ({period_label})"

        with p_pick_col:
            if period_mode == "day":
                picked_day = st.date_input(
                    t("pick_date_lbl", lang),
                    value=latest_tx_dt,
                    format="DD/MM/YYYY",
                    key="ov_pick_date",
                )
                target_period_val = picked_day
                day_fmt = format_date_full(picked_day)
                totals_label = f"{t('totals_day_prefix', lang)} {day_fmt}"
            elif period_mode == "month":
                p_m1, p_m2 = st.columns([1.18, 0.92])
                default_mo = int(selected_month.split("-")[1]) if "-" in selected_month else latest_tx_dt.month
                default_yr = int(selected_month.split("-")[0]) if "-" in selected_month else latest_tx_dt.year
                if st.session_state.get("ov_picked_mo") not in range(1, 13):
                    st.session_state["ov_picked_mo"] = min(max(default_mo, 1), 12)
                mo_key = f"ov_pick_month_num_{lang}"
                if st.session_state.get(mo_key) not in range(1, 13):
                    st.session_state[mo_key] = st.session_state["ov_picked_mo"]

                def _sync_picked_mo() -> None:
                    v_mo = st.session_state.get(mo_key)
                    if v_mo in range(1, 13):
                        st.session_state["ov_picked_mo"] = int(v_mo)
                        st.session_state["ov_tx_page"] = 1

                en_mo_short = {
                    1: "Jan (01)", 2: "Feb (02)", 3: "Mar (03)", 4: "Apr (04)",
                    5: "May (05)", 6: "Jun (06)", 7: "Jul (07)", 8: "Aug (08)",
                    9: "Sep (09)", 10: "Oct (10)", 11: "Nov (11)", 12: "Dec (12)",
                }
                with p_m1:
                    picked_mo = st.selectbox(
                        t("pick_month_lbl", lang),
                        options=list(range(1, 13)),
                        format_func=lambda m: f"Thg {m:02d}" if lang == "vi" else en_mo_short.get(m, f"M{m:02d}"),
                        key=mo_key,
                        on_change=_sync_picked_mo,
                    )
                    st.session_state["ov_picked_mo"] = int(picked_mo)
                with p_m2:
                    yr_idx = all_years.index(default_yr) if default_yr in all_years else 0
                    picked_yr = st.selectbox(
                        t("pick_year_lbl", lang),
                        options=all_years,
                        index=yr_idx,
                        key="ov_pick_month_yr",
                    )
                target_period_val = (int(picked_yr), int(picked_mo))
                totals_label = f"{t('totals_month_prefix', lang)} {int(picked_mo):02d}/{int(picked_yr)}"
            elif period_mode == "year":
                default_yr = int(selected_month.split("-")[0]) if "-" in selected_month else latest_tx_dt.year
                yr_idx = all_years.index(default_yr) if default_yr in all_years else 0
                picked_only_yr = st.selectbox(
                    t("pick_year_lbl", lang),
                    options=all_years,
                    index=yr_idx,
                    key="ov_pick_year_only",
                )
                target_period_val = int(picked_only_yr)
                totals_label = f"{t('totals_year_prefix', lang)} {int(picked_only_yr)}"
            else:
                st.caption(
                    f"Chế độ **Tất cả**: hiển thị theo kỳ đang chọn ở thanh bên trái (**{period_label}**)."
                    if lang == "vi"
                    else f"**All** mode: following active sidebar period (**{period_label}**)."
                )

        f1, f2, f3 = st.columns([1.85, 1.0, 1.15])
        with f1:
            search_q = st.text_input(
                t("search_tx", lang),
                placeholder=t("search_tx_ph", lang),
                key="ov_search",
            )
        with f2:
            type_codes = ["ALL", "expense", "income"]
            type_label_map = {
                "ALL": t("all_opt", lang),
                "expense": t("expense_opt", lang),
                "income": t("income_opt", lang),
            }
            if st.session_state.get("ov_type_f") not in type_codes:
                st.session_state["ov_type_f"] = "ALL"
            tf_key = f"ov_type_f_{lang}"
            if st.session_state.get(tf_key) not in type_codes:
                st.session_state[tf_key] = st.session_state["ov_type_f"]

            def _sync_type_f() -> None:
                st.session_state["ov_type_f"] = st.session_state.get(tf_key, "ALL")
                st.session_state["ov_tx_page"] = 1

            type_f = st.selectbox(
                t("filter_type", lang),
                options=type_codes,
                format_func=lambda k: type_label_map[k],
                key=tf_key,
                on_change=_sync_type_f,
            )
            st.session_state["ov_type_f"] = type_f
        with f3:
            avail_cats = sorted(df["category"].dropna().unique().tolist())
            cat_opts = ["ALL"] + avail_cats
            if st.session_state.get("ov_cat_f") not in cat_opts:
                st.session_state["ov_cat_f"] = "ALL"
            cf_cat_key = f"ov_cat_f_{lang}"
            if st.session_state.get(cf_cat_key) not in cat_opts:
                st.session_state[cf_cat_key] = st.session_state["ov_cat_f"]

            def _sync_cat_f() -> None:
                st.session_state["ov_cat_f"] = st.session_state.get(cf_cat_key, "ALL")
                st.session_state["ov_tx_page"] = 1

            cat_f = st.selectbox(
                t("filter_cat", lang),
                options=cat_opts,
                format_func=lambda c: t("all_opt", lang) if c == "ALL" else cat_label(c, lang),
                key=cf_cat_key,
                on_change=_sync_cat_f,
            )
            st.session_state["ov_cat_f"] = cat_f

        period_base_df = filter_transactions_by_period(
            df,
            mode=period_mode,
            target_value=target_period_val,
            fallback_month=selected_month,
        )
        filtered = period_base_df.copy()
        if search_q.strip():
            q_lit = search_q.strip()
            mask = filtered["description"].astype(str).str.contains(q_lit, case=False, na=False, regex=False)
            if "transfer_memo" in filtered.columns:
                mask = mask | filtered["transfer_memo"].astype(str).str.contains(q_lit, case=False, na=False, regex=False)
            filtered = filtered.loc[mask]
        if type_f == "expense":
            filtered = filtered.loc[filtered["type"] == "expense"]
        elif type_f == "income":
            filtered = filtered.loc[filtered["type"] == "income"]
        if cat_f != "ALL":
            filtered = filtered.loc[filtered["category"] == cat_f]

        sort_cols = ["date", "id"] if "id" in filtered.columns else ["date"]
        if not filtered.empty:
            filtered = filtered.sort_values(sort_cols, ascending=False)

        totals = summarize_transaction_totals(filtered)
        sum_inc_str = format_vnd(totals["total_income"], show_sign=True) if totals["total_income"] > 0 else "0 đ"
        sum_exp_str = format_vnd(-totals["total_expense"], show_sign=True) if totals["total_expense"] > 0 else "0 đ"
        sum_net_str = format_vnd(totals["net_amount"], show_sign=True)
        net_col = p["success"] if totals["net_amount"] >= 0 else p["danger"]

        total_rows = len(filtered)
        total_pages = max(1, (total_rows + TX_PAGE_SIZE - 1) // TX_PAGE_SIZE)
        cur_page = int(st.session_state.get("ov_tx_page", 1))
        if cur_page < 1 or cur_page > total_pages:
            cur_page = 1
            st.session_state["ov_tx_page"] = 1
        start_idx = (cur_page - 1) * TX_PAGE_SIZE
        page_df = filtered.iloc[start_idx : start_idx + TX_PAGE_SIZE]

        source_labels = (
            {
                "quick_text": "Nhập nhanh",
                "bill_ocr": "Chụp bill",
                "email_bank_sync": "Đồng bộ Email",
                "bank_sync": "Đồng bộ NH",
                "sepay_webhook": "Đồng bộ SePay",
                "casso_webhook": "Đồng bộ Casso",
                "payos_webhook": "Đồng bộ PayOS",
                "auto_forward": "Chuyển tiếp",
            }
            if lang == "vi"
            else {
                "quick_text": "Quick Text",
                "bill_ocr": "Scanned Bill",
                "email_bank_sync": "Email Sync",
                "bank_sync": "Bank Sync",
                "sepay_webhook": "SePay Sync",
                "casso_webhook": "Casso Sync",
                "payos_webhook": "PayOS Sync",
                "auto_forward": "Forwarded",
            }
        )

        uid_int = int(user["id"]) if user else 0
        highlight_tid = st.session_state.pop("highlight_bill_tx_id", None)
        rows_html_parts: list[str] = []

        if page_df.empty:
            empty_msg = t("empty_day_tx", lang) if period_mode == "day" else t("empty_period_tx", lang)
            rows_html_parts.append(
                f"<tr><td colspan='8' style='text-align:center;padding:24px 14px;color:{p['muted']};font-style:italic;'>"
                f"{html.escape(empty_msg)}</td></tr>"
            )
        else:
            del_tip = html.escape(t("del_tx_tooltip", lang))
            for _, row in page_df.iterrows():
                row_id_int = int(row["id"]) if "id" in row and pd.notna(row["id"]) else -1
                is_highlighted = highlight_tid is not None and row_id_int == int(highlight_tid)
                tr_style = f" style='background:{p['primary_soft']};'" if is_highlighted else ""
                dt_s = format_date(row["date"])
                desc_s = html.escape(str(row["description"]))
                src_k = str(row.get("source_type", "bank_sync"))
                src_s = html.escape(source_labels.get(src_k, "Đồng bộ" if lang == "vi" else "Sync"))
                src_pill = (
                    "success"
                    if src_k in {"email_bank_sync", "sepay_webhook", "casso_webhook", "payos_webhook", "auto_forward"}
                    else ("primary" if src_k in {"bill_ocr", "bank_sync"} else "neutral")
                )
                cat_raw = str(row["category"])
                cat_s = html.escape(cat_label(cat_raw, lang))
                cat_dot_col = get_category_color(cat_raw)
                memo_raw = str(row.get("transfer_memo", "") or "").strip()
                memo_s = html.escape(memo_raw[:46] + ("…" if len(memo_raw) > 46 else "")) if memo_raw else "—"
                is_inc = str(row["type"]) == "income"
                amt_s = html.escape(format_vnd(row["amount"] if is_inc else -row["amount"], show_sign=True))
                amt_col = p["success"] if is_inc else p["danger"]

                has_bill = bool(user and can_view_bill_for_row(row, user_id=uid_int))
                eye_ic = icon_svg("eye", color="currentColor", size=13)
                bill_cell_html = (
                    f"<a href='#bill-{row_id_int}' class='ml-view-bill-link' title='{html.escape(t('bill_modal_title', lang))}'>"
                    f"{eye_ic}<span>{html.escape(t('view_bill_btn', lang))}</span></a>"
                    if has_bill and row_id_int > 0
                    else f"<span style='color:{p['muted']};'>—</span>"
                )
                del_cell_html = (
                    f"<a href='#del-{row_id_int}' class='ml-del-tx-btn' title='{del_tip}' aria-label='{del_tip}'>&times;</a>"
                    if user and row_id_int > 0
                    else ""
                )
                rows_html_parts.append(
                    f"<tr{tr_style}>"
                    f"<td class='ml-num' style='white-space:nowrap;color:{p['muted']};font-size:0.78rem;'>{dt_s}</td>"
                    f"<td style='font-weight:500;color:{p['ink']};max-width:190px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;' title='{desc_s}'>{desc_s}</td>"
                    f"<td style='white-space:nowrap;'><span class='ml-pill ml-pill-{src_pill}'>{src_s}</span></td>"
                    f"<td style='white-space:nowrap;'><span class='ml-cat-dot' style='background:{cat_dot_col};'></span>{cat_s}</td>"
                    f"<td style='color:{p['muted']};font-size:0.77rem;max-width:195px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;' title='{html.escape(memo_raw)}'>{memo_s}</td>"
                    f"<td style='text-align:center;white-space:nowrap;'>{bill_cell_html}</td>"
                    f"<td class='ml-num' style='text-align:right;font-weight:600;white-space:nowrap;color:{amt_col};'>{amt_s}</td>"
                    f"<td style='text-align:center;width:32px;padding-left:4px;padding-right:8px;'>{del_cell_html}</td>"
                    f"</tr>"
                )

        h_date = "Ngày" if lang == "vi" else "Date"
        h_desc = "Mô tả" if lang == "vi" else "Description"
        h_src = "Nguồn" if lang == "vi" else "Channel"
        h_cat = "Danh mục" if lang == "vi" else "Category"
        h_memo = "Nội dung CK / Ghi chú" if lang == "vi" else "Memo"
        h_bill = html.escape(t("bill_col_hdr", lang))
        h_amt = "Số tiền" if lang == "vi" else "Amount"

        table_html = (
            f"<div class='ml-tx-table-wrap'><table class='ml-tx-table'>"
            f"<thead><tr><th>{h_date}</th><th>{h_desc}</th><th>{h_src}</th><th>{h_cat}</th><th>{h_memo}</th>"
            f"<th style='text-align:center;'>{h_bill}</th><th style='text-align:right;'>{h_amt}</th><th style='width:32px;'></th></tr></thead>"
            f"<tbody>{''.join(rows_html_parts)}</tbody>"
            f"</table></div>"
        )
        st.markdown(table_html, unsafe_allow_html=True)

        st.markdown(
            f"""
            <div class="ml-totals-bar">
                <div style="font-size:0.84rem;font-weight:700;color:{p['ink']};">
                    {html.escape(totals_label)}
                    <span class="ml-pill ml-pill-neutral" style="margin-left:6px;">{html.escape(fmt_count_unit(totals['tx_count'], 'giao dịch', 'transaction', 'transactions', lang=lang))}</span>
                </div>
                <div class="ml-num" style="display:flex;flex-wrap:wrap;gap:16px;align-items:center;font-size:0.85rem;">
                    <span><strong style="color:{p['muted']};font-weight:600;">{html.escape(t('sum_income_lbl', lang))}:</strong> <strong style="color:{p['success']};">{html.escape(sum_inc_str)}</strong></span>
                    <span><strong style="color:{p['muted']};font-weight:600;">{html.escape(t('sum_expense_lbl', lang))}:</strong> <strong style="color:{p['danger']};">{html.escape(sum_exp_str)}</strong></span>
                    <span><strong style="color:{p['muted']};font-weight:600;">{html.escape(t('sum_net_lbl', lang))}:</strong> <strong style="color:{net_col};">{html.escape(sum_net_str)}</strong></span>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        if total_pages > 1:
            pg1, pg2, pg3 = st.columns([1.0, 2.2, 1.0], vertical_alignment="center")
            with pg1:
                if st.button(
                    "← Trang trước" if lang == "vi" else "← Previous",
                    disabled=(cur_page <= 1),
                    key="ov_prev_page",
                    width="stretch",
                ):
                    st.session_state["ov_tx_page"] = cur_page - 1
                    st.rerun()
            with pg2:
                st.markdown(
                    f"<div style='text-align:center;font-size:0.79rem;color:{p['muted']};'>"
                    f"{'Trang' if lang == 'vi' else 'Page'} <strong>{cur_page} / {total_pages}</strong> "
                    f"({start_idx + 1}–{min(start_idx + TX_PAGE_SIZE, total_rows)} / {html.escape(fmt_count_unit(total_rows, 'giao dịch', 'transaction', 'transactions', lang=lang))})"
                    f"</div>",
                    unsafe_allow_html=True,
                )
            with pg3:
                if st.button(
                    "Trang sau →" if lang == "vi" else "Next →",
                    disabled=(cur_page >= total_pages),
                    key="ov_next_page",
                    width="stretch",
                ):
                    st.session_state["ov_tx_page"] = cur_page + 1
                    st.rerun()

        # Zero-height JS event bridge capturing clicks on inline `<a href="#bill-<id>">Xem bill</a>` & `<a href="#del-<id>">×</a>`
        trig = _row_action_trigger(key="ov_row_action_trigger", on_clicked_action_change=lambda: None)
        raw_action = getattr(trig, "clicked_action", None) if trig is not None else None
        if raw_action and isinstance(raw_action, str) and ":" in raw_action:
            parts = raw_action.split(":")
            act_kind = parts[0]
            act_id_str = parts[1] if len(parts) >= 2 else ""
            if act_id_str.isdigit():
                act_tid = int(act_id_str)
                if act_kind == "bill":
                    st.session_state["show_bank_preview_modal"] = False
                    st.session_state["show_quick_capture_modal"] = False
                    st.session_state["show_profile_modal"] = False
                    st.session_state.pop("pending_delete_tx_id", None)
                    st.session_state["active_bill_modal_tx"] = act_tid
                elif act_kind == "del":
                    st.session_state["show_bank_preview_modal"] = False
                    st.session_state["show_quick_capture_modal"] = False
                    st.session_state["show_profile_modal"] = False
                    st.session_state.pop("active_bill_modal_tx", None)
                    st.session_state["pending_delete_tx_id"] = act_tid
