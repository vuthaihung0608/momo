"""Screen 3 – Financial Forecast (Dual Theme, VI/EN, 30-Day Projection & Scenario Simulator)."""

from __future__ import annotations

import html
import re
import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from src.data_processing import is_dev_mode
from ui.components import (
    render_ai_banner,
    render_alert_item,
    render_kpi_card,
    render_section_header,
)
from ui.i18n import cat_label, fmt_count_unit, fmt_month_label, t
from ui.icons import icon_svg
from ui.layout import open_quick_capture_modal
from ui.service_adapter import forecast_cashflow, load_fixed_expenses
from ui.theme import (
    apply_date_axis,
    apply_plotly_theme,
    apply_vnd_axis,
    format_daily_rate,
    format_date,
    format_vnd,
    get_palette,
)


def render(
    df: pd.DataFrame,
    selected_month: str,
    monthly_budget: float,
    theme_mode: str = "light",
    lang: str = "vi",
    user: dict | None = None,
) -> None:
    _ = selected_month
    p = get_palette(theme_mode)

    for k, default in (
        ("scen_cut_food", 0),
        ("scen_cut_shopping", 0),
        ("scen_cut_ent", 0),
        ("scen_cancel_subs", False),
        ("scen_extra_cost", 0),
        ("scen_extra_name", ""),
    ):
        if k not in st.session_state:
            st.session_state[k] = default

    st.markdown(
        f"""
        <h1 class="ml-page-title">{html.escape(t('fc_title', lang))}</h1>
        <div class="ml-page-subtitle">{html.escape(t('fc_sub', lang))}</div>
        <div style="height:12px;"></div>
        """,
        unsafe_allow_html=True,
    )

    if df.empty:
        with st.container(border=True):
            st.info(
                "Chưa có dữ liệu giao dịch để chạy dự báo. Hãy bấm **+ Ghi nhanh** để bắt đầu ghi nhận thu chi!"
                if lang == "vi"
                else "No transactions yet for forecasting. Click **+ Quick Log** to record your first transaction!"
            )
            if st.button(
                t("quick_capture_cta", lang),
                type="primary",
                key="fc_empty_quick_capture_btn",
            ):
                open_quick_capture_modal("quick")
                st.rerun()
        return

    scen_name_raw = str(st.session_state["scen_extra_name"] or "").strip()
    extra_lbl_arg = scen_name_raw or ("Khoản chi dự kiến" if lang == "vi" else "Planned purchase")
    fixed_expenses = load_fixed_expenses(user["id"]) if user else []
    forecast = forecast_cashflow(
        df=df,
        monthly_budget=monthly_budget,
        cut_food_pct=int(st.session_state["scen_cut_food"]),
        cut_shopping_pct=int(st.session_state["scen_cut_shopping"]),
        cut_entertainment_pct=int(st.session_state["scen_cut_ent"]),
        extra_one_time_expense=float(st.session_state["scen_extra_cost"]),
        extra_expense_label=extra_lbl_arg,
        cancel_subscriptions=bool(st.session_state["scen_cancel_subs"]),
        fixed_expenses=fixed_expenses,
    )

    k1, k2, k3, k4 = st.columns(4)
    with k1:
        st_lbl_map = {
            "danger": t("status_overrun_risk", lang),
            "warning": t("status_watch", lang),
            "success": t("status_on_track", lang),
        }
        eom_pill = st_lbl_map.get(forecast["status_variant"], forecast["status_label"])
        render_kpi_card(
            label=t("kpi_eom", lang),
            value=format_vnd(forecast["eom_scenario_balance"]),
            icon_name="trending_up",
            icon_color=p["success"] if forecast["eom_scenario_balance"] >= 0 else p["danger"],
            icon_bg=p["success_soft"] if forecast["eom_scenario_balance"] >= 0 else p["danger_soft"],
            pill_text=eom_pill,
            pill_variant=forecast["status_variant"],
            footer_note=format_date(forecast["eom_date"]),
            sparkline="up" if forecast["eom_scenario_balance"] >= 0 else "down",
        )
    with k2:
        render_kpi_card(
            label=t("kpi_next_mo", lang),
            value=format_vnd(forecast["next_month_expense_scen"]),
            icon_name="calendar",
            icon_color=p["primary"],
            icon_bg=p["primary_soft"],
            pill_text=format_daily_rate(forecast["adj_daily_var"], lang=lang),
            pill_variant="primary",
            footer_note=f"{t('base_lbl', lang)}: {format_vnd(forecast['next_month_expense_base'], compact=True, lang=lang)}",
        )
    with k3:
        risk = int(forecast["overrun_risk"])
        rv = "danger" if risk >= 75 else ("warning" if risk >= 45 else "success")
        risk_pill = (
            t("status_high_risk", lang)
            if risk >= 75
            else (t("status_watch", lang) if risk >= 45 else t("status_on_track", lang))
        )
        render_kpi_card(
            label=t("kpi_risk", lang),
            value=f"{risk}%",
            icon_name="alert_triangle",
            icon_color=p[rv],
            icon_bg=p[f"{rv}_soft"],
            pill_text=risk_pill,
            pill_variant=rv,
            footer_note=f"{t('budget_lbl', lang)}: {format_vnd(monthly_budget, compact=True, lang=lang)}",
        )
    with k4:
        bills_df = forecast["upcoming_bills"]
        bills_cnt_lbl = fmt_count_unit(len(bills_df), "khoản", "item", "items", lang=lang)
        bills_pill = f"{bills_cnt_lbl} / {'30 ngày' if lang == 'vi' else '30 days'}"
        render_kpi_card(
            label=t("kpi_upcoming", lang),
            value=format_vnd(forecast["upcoming_bills_total"]),
            icon_name="receipt",
            icon_color=p["warning"],
            icon_bg=p["warning_soft"],
            pill_text=bills_pill,
            pill_variant="warning",
            footer_note=t("auto_deducted", lang),
        )

    st.markdown("<div style='height:12px;'></div>", unsafe_allow_html=True)

    col_chart, col_lab = st.columns([1.42, 1.05])
    with col_chart:
        with st.container(border=True):
            bt = forecast.get("backtest_metrics", {})
            dev_active = is_dev_mode()
            chart_caption = (
                f"{forecast.get('model_name', '')} · Backtest MAE ~{format_daily_rate(bt.get('mae_daily', 0), lang=lang)}"
                if dev_active
                else (
                    "Ước tính số dư dựa trên nhịp thu chi thực tế và lịch khoản chi định kỳ."
                    if lang == "vi"
                    else "Projected balance grounded in daily spending pace and scheduled bills."
                )
            )
            render_section_header(
                "Biểu đồ dự báo số dư dòng tiền (30 ngày)" if lang == "vi" else "Projected Cash Balance (30 Days)",
                chart_caption,
                icon_name="trending_up",
                theme_mode=theme_mode,
            )

            tl = forecast["timeline"].copy()
            hist = tl.loc[tl["segment"] == "historical"]
            fut = tl.loc[tl["segment"] == "forecast"]
            today_dt = forecast["latest_date"]
            fut_c = pd.concat([hist.tail(1), fut], ignore_index=True)

            pos_y = np.maximum(fut_c["scenario_balance"].to_numpy(), 0.0)
            neg_y = np.minimum(fut_c["scenario_balance"].to_numpy(), 0.0)

            fig = go.Figure()
            fig.add_trace(
                go.Scatter(
                    x=pd.concat([fut_c["date"], fut_c["date"][::-1]]),
                    y=pd.concat([fut_c["upper_band"], fut_c["lower_band"][::-1]]),
                    fill="toself",
                    fillcolor="rgba(216, 27, 96, 0.10)",
                    line=dict(color="rgba(0,0,0,0)"),
                    hoverinfo="skip",
                    showlegend=dev_active,
                    name="Khoảng dự kiến (90% CI)" if dev_active else "",
                )
            )

            hist_cd = [[format_date(d), format_vnd(v)] for d, v in zip(hist["date"], hist["base_balance"])]
            fig.add_trace(
                go.Scatter(
                    x=hist["date"],
                    y=hist["base_balance"],
                    customdata=hist_cd,
                    mode="lines",
                    name=t("history_lbl", lang),
                    line=dict(color=p["success"], width=2.4),
                    fill="tozeroy",
                    fillcolor="rgba(16, 185, 129, 0.18)",
                    hovertemplate=f"<b>%{{customdata[0]}}</b><br>{t('history_lbl', lang)}: %{{customdata[1]}}<extra></extra>",
                )
            )
            fig.add_trace(
                go.Scatter(
                    x=fut_c["date"],
                    y=pos_y,
                    mode="lines",
                    line=dict(width=0),
                    fill="tozeroy",
                    fillcolor="rgba(16, 185, 129, 0.25)",
                    hoverinfo="skip",
                    showlegend=False,
                )
            )
            if (neg_y < 0).any():
                fig.add_trace(
                    go.Scatter(
                        x=fut_c["date"],
                        y=neg_y,
                        mode="lines",
                        line=dict(width=0),
                        fill="tozeroy",
                        fillcolor="rgba(239, 68, 68, 0.35)",
                        hoverinfo="skip",
                        name=t("deficit_lbl", lang),
                    )
                )

            fut_cd = [[format_date(d), format_vnd(v)] for d, v in zip(fut_c["date"], fut_c["scenario_balance"])]
            fig.add_trace(
                go.Scatter(
                    x=fut_c["date"],
                    y=fut_c["scenario_balance"],
                    customdata=fut_cd,
                    mode="lines",
                    name=t("forecast_lbl", lang),
                    line=dict(color=p["ink"], width=2.6),
                    hovertemplate=f"<b>%{{customdata[0]}}</b><br>{t('forecast_lbl', lang)}: %{{customdata[1]}}<extra></extra>",
                )
            )

            scen_active = (
                st.session_state["scen_cut_food"] > 0
                or st.session_state["scen_cut_shopping"] > 0
                or st.session_state["scen_cut_ent"] > 0
                or st.session_state["scen_cancel_subs"]
                or st.session_state["scen_extra_cost"] > 0
            )
            if scen_active:
                base_cd = [[format_date(d), format_vnd(v)] for d, v in zip(fut_c["date"], fut_c["base_balance"])]
                fig.add_trace(
                    go.Scatter(
                        x=fut_c["date"],
                        y=fut_c["base_balance"],
                        customdata=base_cd,
                        mode="lines",
                        name=t("base_lbl", lang),
                        line=dict(color="#94A3B8", width=2, dash="dot"),
                        hovertemplate=f"<b>%{{customdata[0]}}</b><br>{t('base_lbl', lang)}: %{{customdata[1]}}<extra></extra>",
                    )
                )

            fig.add_hline(y=0, line_color="#94A3B8", line_width=1.2)
            today_iso = pd.Timestamp(today_dt).strftime("%Y-%m-%d")
            fig.add_shape(
                type="line",
                x0=today_iso,
                x1=today_iso,
                y0=0,
                y1=1,
                xref="x",
                yref="paper",
                line=dict(color=p["primary"], width=1.6, dash="dash"),
            )
            fig.add_annotation(
                x=today_iso,
                y=1.04,
                xref="x",
                yref="paper",
                text=f"<b>{t('today_lbl', lang)} ({format_date(today_dt)})</b>",
                showarrow=False,
                font=dict(size=11, color=p["primary"]),
            )

            all_band_vals = (
                tl["base_balance"].tolist()
                + tl["scenario_balance"].tolist()
                + fut_c["upper_band"].tolist()
                + fut_c["lower_band"].tolist()
            )
            apply_plotly_theme(fig, height=340, theme_mode=theme_mode)
            apply_date_axis(fig, tl["date"])
            apply_vnd_axis(fig, all_band_vals, axis="y", lang=lang)
            st.plotly_chart(fig, theme=None, config={"displayModeBar": False})

        if str(lang or "vi").strip().lower() == "en":
            hist_days = int(bt.get("history_days", 0))
            rem_days = max(0, (pd.Timestamp(forecast["eom_date"]).date() - pd.Timestamp(today_dt).date()).days)
            eom_ym = pd.Timestamp(forecast["eom_date"]).strftime("%m/%Y")
            rec_scen = max(0.0, float(forecast["next_month_expense_scen"]) - float(forecast["adj_daily_var"]) * 30.0 - float(st.session_state["scen_extra_cost"]))
            if dev_active:
                en_p1 = (
                    f"Model **{forecast.get('model_name', '')}** estimates variable daily spend at **{format_daily_rate(forecast['base_daily_var'], lang='en')}** "
                    f"(backtest MAE ~{format_daily_rate(bt.get('mae_daily', 0), lang='en')} across {hist_days} history days)."
                )
            else:
                en_p1 = (
                    f"Average variable daily spending is currently **{format_daily_rate(forecast['base_daily_var'], lang='en')}** "
                    f"(grounded in your latest {hist_days} days of activity)."
                )
            raw_points = [
                en_p1,
                f"Over the remaining {rem_days} day(s) of {eom_ym}, total monthly spend is projected to reach **{format_vnd(forecast['proj_cur_month_expense_scen'])}** against your **{format_vnd(monthly_budget)}** budget target.",
                f"Next month's spending is projected around **{format_vnd(forecast['next_month_expense_scen'])}** (including **{format_vnd(rec_scen)}** in fixed bills and subscriptions).",
            ]
            if float(st.session_state["scen_extra_cost"]) > 0:
                raw_points.append(
                    f"Planned purchase **{extra_lbl_arg} ({format_vnd(float(st.session_state['scen_extra_cost']))})** brings your 30-day projected balance to **{format_vnd(forecast['balance_30d_scenario'])}**."
                )
            elif float(forecast["savings_vs_base_30d"]) > 50_000:
                raw_points.append(
                    f"Your active savings scenario retains an extra **{format_vnd(forecast['savings_vs_base_30d'])}** over the next 30 days!"
                )
        else:
            raw_points = list(forecast["explanation_points"])

        clean_points: list[str] = []
        for pt in raw_points:
            txt_pt = str(pt)
            if not dev_active:
                txt_pt = re.sub(
                    r"Mô hình\s+\*\*[^*]+\*\*",
                    f"**{t('fc_pace_model_lbl', lang)}**",
                    txt_pt,
                )
                for tech_tok in ("Moving Average Baseline", "Moving Average", "Statsmodels", "SES", "WMA"):
                    txt_pt = txt_pt.replace(tech_tok, t("fc_pace_model_lbl", lang))
            escaped_pt = html.escape(txt_pt)
            bold_pt = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", escaped_pt)
            clean_points.append(f"<li style='margin-bottom:4px;'>{bold_pt}</li>")
        bullets_html = "".join(clean_points)
        render_ai_banner(
            title="Giải thích xu hướng dự báo" if lang == "vi" else "Forecast Insights",
            body_html=f"<ul style='margin:6px 0 0 18px;padding:0;'>{bullets_html}</ul>",
            icon_name="cpu",
            theme_mode=theme_mode,
        )

    with col_lab:
        with st.container(border=True):
            render_section_header(
                t("what_if_title", lang),
                t("what_if_sub", lang),
                icon_name="target",
                theme_mode=theme_mode,
            )
            st.markdown(
                """
                <style>
                .st-key-fc_presets_row button {
                    padding: 0.25rem 0.5rem !important;
                    font-size: 0.77rem !important;
                    white-space: nowrap !important;
                }
                .st-key-fc_presets_row button p {
                    font-size: 0.77rem !important;
                    white-space: nowrap !important;
                    overflow: visible !important;
                    text-overflow: clip !important;
                }
                </style>
                """,
                unsafe_allow_html=True,
            )
            with st.container(key="fc_presets_row"):
                p1, p2, p3 = st.columns([1.05, 1.28, 0.95], gap="small")
                with p1:
                    if st.button("Tiết kiệm" if lang == "vi" else "Save", icon=":material/savings:", key="fc_p_save", width="stretch"):
                        st.session_state["scen_cut_food"] = 20
                        st.session_state["scen_cut_shopping"] = 35
                        st.session_state["scen_cut_ent"] = 20
                        st.session_state["scen_cancel_subs"] = True
                        st.session_state["scen_extra_cost"] = 0
                        st.session_state["scen_extra_name"] = ""
                        st.rerun()
                with p2:
                    if st.button("Mua 15tr" if lang == "vi" else "Buy 15M", icon=":material/laptop_mac:", key="fc_p_lap", width="stretch"):
                        st.session_state["scen_cut_food"] = 0
                        st.session_state["scen_cut_shopping"] = 0
                        st.session_state["scen_cut_ent"] = 0
                        st.session_state["scen_cancel_subs"] = False
                        st.session_state["scen_extra_cost"] = 15_000_000
                        st.session_state["scen_extra_name"] = "Mua máy tính 15 triệu" if lang == "vi" else "New Laptop 15M"
                        st.rerun()
                with p3:
                    if st.button("Đặt lại" if lang == "vi" else "Reset", icon=":material/restart_alt:", key="fc_p_rst", width="stretch"):
                        st.session_state["scen_cut_food"] = 0
                        st.session_state["scen_cut_shopping"] = 0
                        st.session_state["scen_cut_ent"] = 0
                        st.session_state["scen_cancel_subs"] = False
                        st.session_state["scen_extra_cost"] = 0
                        st.session_state["scen_extra_name"] = ""
                        st.rerun()

            st.slider("Giảm Ăn uống (%)" if lang == "vi" else "Cut Food (%)", 0, 50, key="scen_cut_food", step=5)
            st.slider("Giảm Mua sắm (%)" if lang == "vi" else "Cut Shopping (%)", 0, 70, key="scen_cut_shopping", step=5)
            st.slider("Giảm Giải trí (%)" if lang == "vi" else "Cut Entertainment (%)", 0, 60, key="scen_cut_ent", step=5)
            st.toggle("Tạm hủy gói giải trí định kỳ" if lang == "vi" else "Pause Entertainment Subscriptions", key="scen_cancel_subs")
            st.divider()
            st.text_input(
                "Khoản mua lớn dự kiến" if lang == "vi" else "Planned Purchase",
                placeholder="Ví dụ: Mua máy tính mới" if lang == "vi" else "Ex: New laptop",
                key="scen_extra_name",
            )
            st.number_input("Số tiền (đ)" if lang == "vi" else "Amount (VND)", min_value=0, max_value=100_000_000, step=500_000, key="scen_extra_cost")

            is_dark = str(theme_mode).lower() == "dark"
            d30 = forecast["savings_vs_base_30d"]
            dc = (p["success"] if is_dark else p["success_dark"]) if d30 >= 0 else (p["danger"] if is_dark else p["danger_dark"])
            dbg = p["success_soft"] if d30 >= 0 else p["danger_soft"]
            dbd = p["success_border"] if d30 >= 0 else p["danger_border"]
            after_lbl = "Số dư sau 30 ngày" if lang == "vi" else "Balance after 30 days"
            st.markdown(
                f"""
                <div style="background:{dbg};border:1px solid {dbd};border-radius:12px;padding:12px 14px;margin-top:8px;">
                    <div style="font-size:0.76rem;font-weight:600;color:{p['ink_secondary']};">{'Tác động sau 30 ngày' if lang == 'vi' else '30-Day Scenario Impact'}</div>
                    <div class="ml-num" style="font-size:1.22rem;font-weight:700;color:{dc};margin-top:2px;">{html.escape(format_vnd(d30, show_sign=True))}</div>
                    <div style="font-size:0.75rem;color:{p['muted']};margin-top:3px;">{html.escape(after_lbl)}: <strong>{html.escape(format_vnd(forecast['balance_30d_scenario']))}</strong></div>
                </div>
                """,
                unsafe_allow_html=True,
            )

    with st.container(border=True):
        render_section_header("Lịch hóa đơn định kỳ sắp tới (30 ngày)" if lang == "vi" else "Upcoming Recurring Bills (30 Days)", "", icon_name="calendar", theme_mode=theme_mode)
        bills_df = forecast["upcoming_bills"]
        if bills_df.empty:
            st.info("Chưa có hóa đơn dự kiến." if lang == "vi" else "No upcoming bills scheduled.")
        else:
            bc1, bc2 = st.columns(2)
            for idx, r in bills_df.iterrows():
                col = bc1 if idx % 2 == 0 else bc2
                due = format_date(r["due_date"])
                with col:
                    render_alert_item(
                        title=str(r["merchant"]),
                        subtitle=f"{due} · {cat_label(r['category'], lang)}",
                        amount_str=format_vnd(r["amount"]),
                        badge_text=t("subscription_lbl", lang) if r["is_subscription"] else ("Cố định" if lang == "vi" else "Fixed"),
                        variant="warning" if r["is_subscription"] else "primary",
                        theme_mode=theme_mode,
                    )

    cat_fc_df = forecast.get("category_forecast")
    wma_fc = forecast.get("monthly_wma_forecast") or {}
    if isinstance(cat_fc_df, pd.DataFrame) and not cat_fc_df.empty:
        st.markdown("<div style='height:12px;'></div>", unsafe_allow_html=True)
        with st.container(border=True):
            raw_fm = str(wma_fc.get("forecast_month") or "").strip()
            fc_month_lbl = fmt_month_label(raw_fm, lang=lang) if raw_fm else t("fc_next_month_fallback", lang)
            months_used = int(wma_fc.get("history_months_used", 0))
            sub_txt = t("fc_cat_pred_sub_tpl", lang).format(m=fc_month_lbl, n=months_used)
            if dev_active:
                sub_txt = f"{sub_txt} · Weighted Moving Average"
            render_section_header(
                t("fc_cat_pred_title", lang),
                sub_txt,
                icon_name="pie_chart",
                theme_mode=theme_mode,
            )
            pred_inc_v = float(wma_fc.get("predicted_income", 0.0))
            pred_exp_v = float(wma_fc.get("predicted_expense", 0.0))
            pred_net_v = float(wma_fc.get("predicted_net_cashflow", 0.0))
            net_c = p["success"] if pred_net_v >= 0 else p["danger"]
            st.markdown(
                f"""
                <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(168px,1fr));gap:10px;margin:8px 0 10px 0;">
                    <div style="padding:10px 13px;border-radius:11px;border:1px solid {p['border']};background:{p['surface_alt']};">
                        <div style="font-size:0.73rem;font-weight:600;color:{p['muted']};">{html.escape(t('fc_pred_inc_lbl', lang))}</div>
                        <div class="ml-num" style="font-size:clamp(0.96rem,1.2vw,1.18rem);font-weight:700;color:{p['success']};margin-top:3px;">{html.escape(format_vnd(pred_inc_v))}</div>
                    </div>
                    <div style="padding:10px 13px;border-radius:11px;border:1px solid {p['border']};background:{p['surface_alt']};">
                        <div style="font-size:0.73rem;font-weight:600;color:{p['muted']};">{html.escape(t('fc_pred_exp_lbl', lang))}</div>
                        <div class="ml-num" style="font-size:clamp(0.96rem,1.2vw,1.18rem);font-weight:700;color:{p['danger']};margin-top:3px;">{html.escape(format_vnd(pred_exp_v))}</div>
                    </div>
                    <div style="padding:10px 13px;border-radius:11px;border:1px solid {p['border']};background:{p['surface_alt']};">
                        <div style="font-size:0.73rem;font-weight:600;color:{p['muted']};">{html.escape(t('fc_pred_net_lbl', lang))}</div>
                        <div class="ml-num" style="font-size:clamp(0.96rem,1.2vw,1.18rem);font-weight:700;color:{net_c};margin-top:3px;">{html.escape(format_vnd(pred_net_v, show_sign=True))}</div>
                    </div>
                </div>
                """,
                unsafe_allow_html=True,
            )
            raw_warn = str(wma_fc.get("warning") or "").strip()
            if raw_warn:
                m_cnt = re.search(r"Only\s+(\d+)\s+complete", raw_warn, flags=re.I)
                if "partial-month" in raw_warn.lower():
                    warn_disp = t("fc_warn_partial", lang)
                elif m_cnt:
                    warn_disp = t("fc_warn_short_tpl", lang).format(n=m_cnt.group(1))
                elif "no valid" in raw_warn.lower():
                    warn_disp = t("fc_warn_no_data", lang)
                else:
                    warn_disp = raw_warn if (lang == "en" or dev_active) else t("fc_warn_partial", lang)
                w_ic = icon_svg("alert_triangle", color=p["warning"], size=14)
                st.markdown(
                    f"<div style='display:flex;align-items:center;gap:6px;font-size:0.79rem;color:{p['muted']};margin:6px 0 10px 0;'>"
                    f"{w_ic}<span>{html.escape(warn_disp)}</span></div>",
                    unsafe_allow_html=True,
                )

            total_cat_fc = float(cat_fc_df["predicted_expense"].sum())
            rows_html = []
            for _, row in cat_fc_df.iterrows():
                cat_name = html.escape(cat_label(str(row["category"]), lang))
                pred_val = float(row["predicted_expense"])
                share_pct = (pred_val / total_cat_fc * 100.0) if total_cat_fc > 0 else 0.0
                bar_w = max(2.0, min(100.0, share_pct))
                rows_html.append(
                    f"<div style='padding:10px 12px;border:1px solid {p['border']};border-radius:10px;background:{p['surface_alt']};margin-bottom:8px;'>"
                    f"<div style='display:flex;justify-content:space-between;align-items:center;gap:8px;'>"
                    f"<span style='font-weight:600;color:{p['ink']};font-size:0.9rem;'>{cat_name}</span>"
                    f"<span class='ml-num' style='font-weight:700;color:{p['primary']};font-size:0.92rem;'>{html.escape(format_vnd(pred_val))} "
                    f"<span style='font-weight:500;color:{p['muted']};font-size:0.8rem;'>({share_pct:.1f}%)</span></span>"
                    f"</div>"
                    f"<div style='height:6px;border-radius:999px;background:{p['border']};margin-top:6px;overflow:hidden;'>"
                    f"<div style='height:100%;width:{bar_w:.1f}%;background:{p['primary']};border-radius:999px;'></div>"
                    f"</div>"
                    f"</div>"
                )
            st.markdown("".join(rows_html), unsafe_allow_html=True)
