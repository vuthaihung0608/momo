"""AI Financial Advisor Integration & Data-Grounded Q&A (MoneyLens AI)."""

from __future__ import annotations

import json
import os
import re
from typing import Any

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from dotenv import load_dotenv

from src.analysis import CATEGORY_VI_NAMES, _resolve_analysis_months, analyze_spending
from src.data_processing import compute_current_balance
from src.forecasting import forecast_cashflow
from src.formatting import compute_vnd_ticks, format_date, format_vnd, format_vnd_short
from src.llm_client import generate_universal_reply

load_dotenv()

PRO_COLORS = {
    "primary": "#C2185B",
    "primary_light": "#DB2777",
    "success": "#059669",
    "danger": "#DC2626",
    "warning": "#D97706",
    "ink": "#18181B",
    "muted": "#52525B",
    "border": "#EAE4EE",
}

CAT_COLORS = {
    "Food": "#F97316",
    "Shopping": "#D81B60",
    "Transport": "#0EA5E9",
    "Bills": "#8E24AA",
    "Entertainment": "#EC4899",
    "Other": "#64748B",
    "Income": "#059669",
}


CATEGORY_EN_NAMES = {
    "Food": "Food & Dining",
    "Shopping": "Shopping",
    "Transport": "Transport",
    "Bills": "Bills & Rent",
    "Entertainment": "Entertainment",
    "Other": "Other",
    "Income": "Income",
}


def _cat_vi(cat: str) -> str:
    return CATEGORY_VI_NAMES.get(cat, cat)


def _cat_lbl(cat: str, lang: str = "vi") -> str:
    if str(lang or "vi").strip().lower() == "en":
        return CATEGORY_EN_NAMES.get(cat, cat)
    return CATEGORY_VI_NAMES.get(cat, cat)


def _style_mini_fig(fig: go.Figure, height: int = 260, show_legend: bool = False) -> go.Figure:
    fig.update_layout(
        font=dict(family="IBM Plex Sans, sans-serif", color=PRO_COLORS["ink"], size=12),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        height=height,
        margin=dict(l=14, r=48, t=20, b=16),
        showlegend=show_legend,
        hoverlabel=dict(bgcolor="#18181B", font_color="#FFFFFF", font_size=12),
    )
    fig.update_xaxes(showgrid=False, linecolor=PRO_COLORS["border"], tickfont=dict(color=PRO_COLORS["muted"], size=11))
    fig.update_yaxes(showgrid=True, gridcolor="#EFEAF4", tickfont=dict(color=PRO_COLORS["muted"], size=11))
    return fig


def extract_vnd_amount(question: str) -> float | None:
    """Extract Vietnamese/English currency amounts like '15 triệu', '2.5tr', '15M', '500k', '15000000'."""
    q = question.lower().replace(",", ".")
    m_tr = re.search(r"(\d+(?:\.\d+)?)\s*(?:triệu|trieu|tr|m)\b", q)
    if m_tr:
        return float(m_tr.group(1)) * 1_000_000
    m_k = re.search(r"(\d+(?:\.\d+)?)\s*(?:nghìn|nghin|ngàn|k)\b", q)
    if m_k:
        return float(m_k.group(1)) * 1_000
    m_raw = re.search(r"\b(\d{6,10})\b", q)
    if m_raw:
        return float(m_raw.group(1))
    return None


def _build_category_chart(breakdown: pd.DataFrame, lang: str = "vi") -> go.Figure | None:
    if breakdown.empty:
        return None
    is_en = str(lang or "vi").strip().lower() == "en"
    top = breakdown.head(6).iloc[::-1]
    labels = [_cat_lbl(c, lang) for c in top["category"]]
    colors = [CAT_COLORS.get(c, "#64748B") for c in top["category"]]
    cd = [format_vnd(v) for v in top["amount"]]
    max_x = max(float(top["amount"].max()), 1.0)
    spend_lbl = "Spend" if is_en else "Chi tiêu"
    fig = go.Figure(
        go.Bar(
            x=top["amount"],
            y=labels,
            customdata=cd,
            orientation="h",
            marker=dict(color=colors, cornerradius=6),
            text=[format_vnd_short(v, lang=lang) for v in top["amount"]],
            textposition="outside",
            cliponaxis=False,
            hovertemplate=f"<b>%{{y}}</b><br>{spend_lbl}: %{{customdata}}<extra></extra>",
        )
    )
    _style_mini_fig(fig, height=255, show_legend=False)
    tv, tt = compute_vnd_ticks(top["amount"].tolist(), include_zero=True, lang=lang)
    fig.update_xaxes(tickmode="array", tickvals=tv, ticktext=tt, range=[0, max_x * 1.24], automargin=True)
    fig.update_yaxes(automargin=True)
    fig.update_layout(margin=dict(l=112, r=68, t=16, b=22))
    return fig


def _build_whatif_chart(current_bal: float, proj_before: float, proj_after: float, lang: str = "vi") -> go.Figure:
    is_en = str(lang or "vi").strip().lower() == "en"
    labels = (
        ["Current Balance", "30d Forecast (No Purchase)", "30d Forecast (With Purchase)"]
        if is_en
        else ["Số dư hiện tại", "Dự báo 30 ngày (Không mua)", "Dự báo 30 ngày (Nếu mua)"]
    )
    values = [current_bal, proj_before, proj_after]
    colors = [
        PRO_COLORS["primary"],
        PRO_COLORS["success"] if proj_before >= 0 else PRO_COLORS["danger"],
        PRO_COLORS["success"] if proj_after >= 0 else PRO_COLORS["danger"],
    ]
    cd = [format_vnd(v) for v in values]
    fig = go.Figure(
        go.Bar(
            x=labels,
            y=values,
            customdata=cd,
            marker=dict(color=colors, cornerradius=8),
            text=[format_vnd_short(v, lang=lang) for v in values],
            textposition="outside",
            cliponaxis=False,
            hovertemplate="<b>%{x}</b><br>%{customdata}<extra></extra>",
        )
    )
    fig.add_hline(y=0, line_dash="dash", line_color=PRO_COLORS["danger"], line_width=1.4)
    _style_mini_fig(fig, height=270, show_legend=False)
    tv, tt = compute_vnd_ticks(values, include_zero=True, lang=lang)
    fig.update_yaxes(tickmode="array", tickvals=tv, ticktext=tt, automargin=True)
    fig.update_xaxes(automargin=True)
    fig.update_layout(margin=dict(l=60, r=20, t=34, b=24))
    return fig


def _build_mom_chart(breakdown: pd.DataFrame, lang: str = "vi") -> go.Figure | None:
    if breakdown.empty or breakdown["prev_amount"].sum() <= 0:
        return None
    is_en = str(lang or "vi").strip().lower() == "en"
    sub = breakdown.head(6)
    labels = [_cat_lbl(c, lang) for c in sub["category"]]
    prev_cd = [format_vnd(v) for v in sub["prev_amount"]]
    cur_cd = [format_vnd(v) for v in sub["amount"]]
    prev_name = "Previous Period" if is_en else "Kỳ trước"
    cur_name = "Current Period" if is_en else "Kỳ hiện tại"
    fig = go.Figure()
    fig.add_trace(
        go.Bar(
            name=prev_name,
            x=labels,
            y=sub["prev_amount"],
            customdata=prev_cd,
            marker=dict(color="#CBD5E1", cornerradius=6),
            hovertemplate=f"<b>%{{x}}</b><br>{prev_name}: %{{customdata}}<extra></extra>",
        )
    )
    fig.add_trace(
        go.Bar(
            name=cur_name,
            x=labels,
            y=sub["amount"],
            customdata=cur_cd,
            marker=dict(
                color=[PRO_COLORS["danger"] if (pd.notna(c) and c >= 20) else PRO_COLORS["primary"] for c in sub["change_pct"]],
                cornerradius=6,
            ),
            hovertemplate=f"<b>%{{x}}</b><br>{cur_name}: %{{customdata}}<extra></extra>",
        )
    )
    fig.update_layout(barmode="group")
    _style_mini_fig(fig, height=260, show_legend=True)
    tv, tt = compute_vnd_ticks(list(sub["prev_amount"]) + list(sub["amount"]), include_zero=True, lang=lang)
    fig.update_yaxes(tickmode="array", tickvals=tv, ticktext=tt)
    fig.update_layout(legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1))
    return fig


def _build_recurring_chart(recurring_df: pd.DataFrame, lang: str = "vi") -> go.Figure | None:
    if recurring_df.empty:
        return None
    is_en = str(lang or "vi").strip().lower() == "en"
    amts = recurring_df["avg_amount"][::-1]
    cd = [format_vnd(v) for v in amts]
    max_x = max(float(amts.max()), 1.0)
    per_mo = "/month" if is_en else "/tháng"
    fig = go.Figure(
        go.Bar(
            x=amts,
            y=recurring_df["merchant"][::-1],
            customdata=cd,
            orientation="h",
            marker=dict(color=PRO_COLORS["primary_light"], cornerradius=6),
            text=[format_vnd_short(v, lang=lang) for v in amts],
            textposition="outside",
            cliponaxis=False,
            hovertemplate=f"<b>%{{y}}</b><br>%{{customdata}}{per_mo}<extra></extra>",
        )
    )
    _style_mini_fig(fig, height=255, show_legend=False)
    tv, tt = compute_vnd_ticks(amts.tolist(), include_zero=True, lang=lang)
    fig.update_xaxes(tickmode="array", tickvals=tv, ticktext=tt, range=[0, max_x * 1.24], automargin=True)
    fig.update_yaxes(automargin=True)
    fig.update_layout(margin=dict(l=120, r=68, t=16, b=22))
    return fig


def _build_category_forecast_chart(cat_fc_df: pd.DataFrame, lang: str = "vi") -> go.Figure | None:
    if cat_fc_df is None or cat_fc_df.empty:
        return None
    is_en = str(lang or "vi").strip().lower() == "en"
    top = cat_fc_df.head(6).iloc[::-1]
    labels = [_cat_lbl(c, lang) for c in top["category"]]
    colors = [CAT_COLORS.get(c, "#64748B") for c in top["category"]]
    cd = [format_vnd(v) for v in top["predicted_expense"]]
    max_x = max(float(top["predicted_expense"].max()), 1.0)
    fc_lbl = "Next Month Forecast" if is_en else "Dự báo tháng tới"
    fig = go.Figure(
        go.Bar(
            x=top["predicted_expense"],
            y=labels,
            customdata=cd,
            orientation="h",
            marker=dict(color=colors, cornerradius=6),
            text=[format_vnd_short(v, lang=lang) for v in top["predicted_expense"]],
            textposition="outside",
            cliponaxis=False,
            hovertemplate=f"<b>%{{y}}</b><br>{fc_lbl}: %{{customdata}}<extra></extra>",
        )
    )
    _style_mini_fig(fig, height=255, show_legend=False)
    tv, tt = compute_vnd_ticks(top["predicted_expense"].tolist(), include_zero=True, lang=lang)
    fig.update_xaxes(tickmode="array", tickvals=tv, ticktext=tt, range=[0, max_x * 1.24], automargin=True)
    fig.update_yaxes(automargin=True)
    fig.update_layout(margin=dict(l=112, r=68, t=16, b=22))
    return fig


def _period_text(selected_month: str, lang: str = "vi") -> str:
    is_en = str(lang or "vi").strip().lower() == "en"
    if selected_month == "ALL":
        return "All months" if is_en else "Tất cả các tháng"
    if selected_month == "LAST3":
        return "Last 3 months" if is_en else "3 tháng gần nhất"
    parts = str(selected_month).split("-")
    if len(parts) == 2:
        if is_en:
            en_m = {
                "01": "Jan", "02": "Feb", "03": "Mar", "04": "Apr", "05": "May", "06": "Jun",
                "07": "Jul", "08": "Aug", "09": "Sep", "10": "Oct", "11": "Nov", "12": "Dec",
            }
            return f"{en_m.get(parts[1], parts[1])} {parts[0]}"
        return f"Tháng {parts[1]}/{parts[0]}"
    return str(selected_month)


def _choose_chart_and_facts(
    question: str,
    df: pd.DataFrame,
    selected_month: str,
    monthly_budget: float,
    fixed_expenses: list[dict[str, Any]] | None = None,
    lang: str = "vi",
) -> tuple[dict[str, Any], go.Figure | None, str]:
    """Compute verified financial facts and select a relevant inline chart."""
    is_en = str(lang or "vi").strip().lower() == "en"
    q = question.lower().strip()
    if df is None or df.empty:
        fixed_list = list(fixed_expenses or [])
        fixed_total = sum(float(x.get("amount") or 0) for x in fixed_list)
        empty_facts = {
            "has_transactions": False,
            "period": "No transactions" if is_en else "Chưa có giao dịch",
            "income_vnd": 0,
            "expense_vnd": 0,
            "net_balance_vnd": 0,
            "cumulative_balance_vnd": 0,
            "savings_rate_pct": 0.0,
            "monthly_budget_vnd": round(monthly_budget),
            "tx_count": 0,
            "recurring_monthly_total_vnd": round(fixed_total),
            "recurring_items": [
                {"merchant": str(x.get("name", "")), "category": _cat_lbl(str(x.get("category", "Bills")), lang), "monthly_vnd": round(float(x.get("amount") or 0))}
                for x in fixed_list
            ],
            "whatif_simulation": None,
            "_spending_raw": None,
            "_forecast_raw": None,
        }
        return empty_facts, None, "general"

    active_months, _ = _resolve_analysis_months(df, selected_month)
    cur_df = df.copy() if active_months is None else df.loc[df["year_month"].isin(active_months)].copy()
    income = float(cur_df.loc[cur_df["type"] == "income", "amount"].sum())
    expense = float(cur_df.loc[cur_df["type"] == "expense", "amount"].sum())
    net_balance = income - expense
    cumulative_balance = compute_current_balance(df)

    spending = analyze_spending(df, selected_month, fixed_expenses=fixed_expenses)
    forecast = forecast_cashflow(df, monthly_budget=monthly_budget, fixed_expenses=fixed_expenses)
    breakdown = spending["category_breakdown"]
    recurring_df = spending["recurring"]
    anomalies_df = spending["anomalies"]
    micro = spending.get("micro_spending", {})

    cost = extract_vnd_amount(q)
    intent = "general"
    chart: go.Figure | None = None
    whatif_data = None

    if cost is not None and any(k in q for k in ["mua", "nếu", "laptop", "máy tính", "điện thoại", "xe", "iphone", "macbook", "chi thêm", "tốn", "trả góp", "buy", "what if"]):
        intent = "whatif"
        proj_before = forecast["balance_30d_base"]
        proj_after = proj_before - cost
        monthly_inc = float(df.loc[df["type"] == "income"].groupby("year_month")["amount"].sum().mean()) if not df.loc[df["type"] == "income"].empty else 0.0
        monthly_exp = float(df.loc[df["type"] == "expense"].groupby("year_month")["amount"].sum().mean()) if not df.loc[df["type"] == "expense"].empty else 0.0
        avg_saving = max(monthly_inc - monthly_exp, 0.0)
        months_needed = int(np.ceil(cost / avg_saving)) if avg_saving > 100_000 else 12
        whatif_data = {
            "purchase_cost": cost,
            "current_balance": forecast["current_balance"],
            "projected_30d_before": proj_before,
            "projected_30d_after": proj_after,
            "deficit": abs(proj_after) if proj_after < 0 else 0.0,
            "avg_monthly_saving": avg_saving,
            "months_to_save": months_needed,
            "installment_6m": cost / 6.0,
        }
        chart = _build_whatif_chart(forecast["current_balance"], proj_before, proj_after, lang=lang)
    elif any(k in q for k in ["nhiều nhất", "top", "vào đâu", "danh mục nào nhiều", "tiêu gì", "chi nhiều", "spend the most", "most money"]):
        intent = "top_category"
        chart = _build_category_chart(breakdown, lang=lang)
    elif any(k in q for k in ["định kỳ", "cố định", "gói", "spotify", "netflix", "tự động", "quên", "đăng ký", "recurring", "forget"]):
        intent = "recurring"
        chart = _build_recurring_chart(recurring_df, lang=lang)
    elif any(k in q for k in ["bất thường", "tăng", "đột biến", "thất thoát", "lạ", "vọt", "spiking", "anomal"]):
        intent = "anomaly"
        chart = _build_mom_chart(breakdown, lang=lang) or _build_category_chart(breakdown, lang=lang)
    elif any(k in q for k in ["tiết kiệm", "cắt giảm", "giảm chi", "ngân sách", "save an extra", "budget"]):
        intent = "savings"
        chart = _build_category_chart(breakdown, lang=lang)
    elif any(k in q for k in ["dự báo", "tháng tới", "tháng sau", "tương lai", "forecast", "next month"]):
        intent = "forecast"
        chart = _build_category_forecast_chart(forecast.get("category_forecast"), lang=lang) or _build_category_chart(breakdown, lang=lang)
    elif any(k in q for k in ["sức khỏe tài chính", "tóm tắt", "tổng quan", "số dư của tôi", "chi tiêu của tôi", "financial health", "summarize my"]):
        intent = "summary"
        chart = _build_category_chart(breakdown, lang=lang)

    monthly_wma = forecast.get("monthly_wma_forecast") or {}
    cat_fc_df = forecast.get("category_forecast")
    cat_fc_items = (
        [
            {
                "category": _cat_lbl(str(r["category"]), lang),
                "predicted_expense_vnd": round(float(r["predicted_expense"])),
            }
            for _, r in cat_fc_df.iterrows()
        ]
        if isinstance(cat_fc_df, pd.DataFrame) and not cat_fc_df.empty
        else []
    )

    en_status_map = {
        "danger": "Overrun Risk",
        "warning": "Needs Attention",
        "success": "On Track",
    }
    fc_status = en_status_map.get(forecast["status_variant"], forecast["status_label"]) if is_en else forecast["status_label"]

    facts = {
        "period": _period_text(selected_month, lang=lang),
        "income_vnd": round(income),
        "expense_vnd": round(expense),
        "net_balance_vnd": round(net_balance),
        "cumulative_balance_vnd": round(cumulative_balance),
        "savings_rate_pct": round((net_balance / income * 100.0) if income > 0 else 0.0, 1),
        "monthly_budget_vnd": round(monthly_budget),
        "tx_count": int(len(cur_df)),
        "top_category": _cat_lbl(spending["top_category"], lang),
        "top_category_amount_vnd": round(spending["top_category_amount"]),
        "top_category_share_pct": round(spending["top_category_share"], 1),
        "categories": [
            {
                "category": _cat_lbl(r["category"], lang),
                "amount_vnd": round(float(r["amount"])),
                "share_pct": round(float(r["share_pct"]), 1),
                "tx_count": int(r["tx_count"]),
                "mom_change_pct": round(float(r["change_pct"]), 1) if pd.notna(r["change_pct"]) else None,
            }
            for _, r in breakdown.iterrows()
        ],
        "spikes": [
            {
                "category": _cat_lbl(s["category"], lang),
                "change_pct": round(s["change_pct"], 1),
                "diff_vnd": round(s["diff"]),
            }
            for s in spending["spikes"]
        ],
        "anomalies": [
            {
                "description": str(a["description"]),
                "date": format_date(a["date"]),
                "amount_vnd": round(float(a["amount"])),
                "ratio_vs_avg": float(a["ratio"]),
            }
            for _, a in anomalies_df.head(5).iterrows()
        ],
        "recurring_monthly_total_vnd": round(spending["recurring_monthly_total"]),
        "recurring_items": [
            {
                "merchant": str(r["merchant"]),
                "category": _cat_lbl(r["category"], lang),
                "monthly_vnd": round(float(r["avg_amount"])),
                "annual_vnd": round(float(r["annual_cost"])),
                "next_due": format_date(r["next_due_date"]),
            }
            for _, r in recurring_df.iterrows()
        ],
        "micro_spending": {
            "count": int(micro.get("count", 0)),
            "total_vnd": round(float(micro.get("total", 0.0))),
            "share_pct": round(float(micro.get("share_pct", 0.0)), 1),
        },
        "forecast": {
            "eom_balance_vnd": round(forecast["eom_scenario_balance"]),
            "next_month_expense_vnd": round(forecast["next_month_expense_scen"]),
            "overrun_risk_pct": int(forecast["overrun_risk"]),
            "status": fc_status,
            "balance_30d_vnd": round(forecast["balance_30d_base"]),
            "wma_forecast_month": str(monthly_wma.get("forecast_month", "")),
            "wma_predicted_income_vnd": round(float(monthly_wma.get("predicted_income", 0.0))),
            "wma_predicted_expense_vnd": round(float(monthly_wma.get("predicted_expense", 0.0))),
            "wma_predicted_net_cashflow_vnd": round(float(monthly_wma.get("predicted_net_cashflow", 0.0))),
            "wma_history_months_used": int(monthly_wma.get("history_months_used", 0)),
            "wma_warning": monthly_wma.get("warning"),
            "category_forecast": cat_fc_items,
        },
        "whatif_simulation": whatif_data,
        "_spending_raw": spending,
        "_forecast_raw": forecast,
    }
    return facts, chart, intent


def _call_advisor_llm(
    question: str,
    facts: dict[str, Any],
    api_key: str,
    history: list[dict[str, Any]] | None = None,
    lang: str = "vi",
    provider: str = "auto",
) -> tuple[str | None, str]:
    """Call the user's configured LLM grounded strictly in verified financial facts."""
    if not str(api_key or "").strip():
        return None, ""
    serializable_facts = {k: v for k, v in facts.items() if not k.startswith("_")}
    lang_rule = (
        "Trả lời bằng Tiếng Việt tự nhiên, rõ ràng, định dạng Markdown đẹp, định dạng tiền tệ kiểu 10.500.000 đ."
        if lang == "vi"
        else "Respond in clear Markdown English, formatting VND amounts cleanly."
    )
    system_instruction = (
        "Bạn là CapyGo — cố vấn tài chính cá nhân cho người dùng Việt Nam.\n"
        "QUY TẮC:\n"
        "1. Dựa CHÍNH XÁC vào số liệu trong ngữ cảnh tài chính đính kèm bên dưới (tuyệt đối không bịa số).\n"
        "2. Nếu người dùng chưa có giao dịch nào (`tx_count == 0`), hãy nói rõ chưa có dữ liệu giao dịch và hướng dẫn bấm `+ Ghi nhanh`.\n"
        f"3. {lang_rule}\n"
        "4. Không nhắc tới chữ JSON, tên thư viện hay chi tiết kỹ thuật nội bộ.\n\n"
        f"[Ngữ cảnh tài chính cá nhân]:\n{json.dumps(serializable_facts, ensure_ascii=False)}"
    )
    return generate_universal_reply(
        user_message=question,
        system_instruction=system_instruction,
        history=history,
        api_key=api_key,
        max_tokens=900,
        temperature=0.45,
        provider=provider,
        allow_public_gateway=False,
    )


def _build_offline_grounded_answer(
    question: str,
    df: pd.DataFrame,
    selected_month: str,
    facts: dict[str, Any],
    intent: str,
    lang: str = "vi",
) -> str:
    """Deterministic data-grounded financial response (Vietnamese or English)."""
    is_en = str(lang or "vi").strip().lower() == "en"
    period_text = facts["period"]
    spending = facts.get("_spending_raw")
    if spending is None:
        if is_en:
            return (
                "Your account doesn't have any recorded transactions yet. "
                "Click **+ Quick Log** in the top-right corner to add your first entry, or connect your personal AI key in **Settings & Budget**!"
            )
        return (
            "Hiện tài khoản của bạn chưa có giao dịch nào để phân tích. "
            "Bạn hãy bấm **+ Ghi nhanh** ở góc phải trên cùng để ghi giao dịch đầu tiên, hoặc kết nối khóa AI trong trang **Cài đặt & Ngân sách** nhé!"
        )
    breakdown = spending["category_breakdown"]
    recurring_df = spending["recurring"]
    anomalies_df = spending["anomalies"]

    if intent == "whatif" and facts["whatif_simulation"]:
        w = facts["whatif_simulation"]
        cost = w["purchase_cost"]
        if is_en:
            if w["projected_30d_after"] < 0:
                return (
                    f"### Purchase Scenario Analysis: **{format_vnd(cost)}**\n\n"
                    f"Grounded in your live data:\n"
                    f"- **Current Balance:** `{format_vnd(w['current_balance'])}`\n"
                    f"- **30-Day Projected Balance (No purchase):** `{format_vnd(w['projected_30d_before'])}`\n"
                    f"- **Projected Balance After {format_vnd(cost)}:** **`{format_vnd(w['projected_30d_after'])}`** *(shortfall of **{format_vnd(w['deficit'])}**)*\n\n"
                    f"#### Actionable Recommendations:\n"
                    f"1. **Hold off on paying upfront right now** since your projected balance would turn negative.\n"
                    f"2. At your average monthly savings pace of **{format_vnd(w['avg_monthly_saving'])}/month**, save for about **{w['months_to_save']} month(s)** (or cut Shopping & Food by 20%).\n"
                    f"3. If needed urgently for work or study, consider a **0% 6-month installment plan** (~**{format_vnd(w['installment_6m'])}/month**)."
                )
            return (
                f"### You Can Comfortably Afford **{format_vnd(cost)}**\n\n"
                f"- **Current Balance:** `{format_vnd(w['current_balance'])}`\n"
                f"- **30-Day Forecast (Before purchase):** `{format_vnd(w['projected_30d_before'])}`\n"
                f"- **30-Day Forecast (After purchase):** **`{format_vnd(w['projected_30d_after'])}`** *(safely positive)*.\n\n"
                f"Tip: Keep an emergency buffer of at least 1 month of fixed expenses (**{format_vnd(facts['recurring_monthly_total_vnd'])}**)."
            )
        if w["projected_30d_after"] < 0:
            return (
                f"### Phân tích kịch bản mua sắm **{format_vnd(cost)}**\n\n"
                f"Dựa trên số liệu thực tế của bạn:\n"
                f"- **Số dư hiện tại:** `{format_vnd(w['current_balance'])}`\n"
                f"- **Dự báo số dư 30 ngày tới (không mua):** `{format_vnd(w['projected_30d_before'])}`\n"
                f"- **Dự báo nếu chi ngay {format_vnd(cost)}:** **`{format_vnd(w['projected_30d_after'])}`** *(thiếu hụt **{format_vnd(w['deficit'])}**)*\n\n"
                f"#### Gợi ý hành động:\n"
                f"1. **Chưa nên thanh toán 1 lần ngay lúc này** vì số dư dự kiến sẽ bị âm.\n"
                f"2. Với mức tích lũy trung bình khoảng **{format_vnd(w['avg_monthly_saving'])}/tháng**, bạn nên để dành thêm khoảng **{w['months_to_save']} tháng** (hoặc giảm 20% Mua sắm & Ăn uống).\n"
                f"3. Nếu cần mua sớm cho học tập hoặc công việc, cân nhắc **trả góp 0% trong 6 tháng** (~**{format_vnd(w['installment_6m'])}/tháng**)."
            )
        return (
            f"### Bạn đủ khả năng chi trả khoản **{format_vnd(cost)}**\n\n"
            f"- **Số dư hiện tại:** `{format_vnd(w['current_balance'])}`\n"
            f"- **Dự báo 30 ngày tới (trước khi mua):** `{format_vnd(w['projected_30d_before'])}`\n"
            f"- **Dự báo 30 ngày tới (sau khi mua):** **`{format_vnd(w['projected_30d_after'])}`** *(vẫn dương an toàn)*.\n\n"
            f"Gợi ý: Hãy giữ lại quỹ dự phòng tối thiểu bằng 1 tháng chi phí cố định (**{format_vnd(facts['recurring_monthly_total_vnd'])}**)."
        )

    if intent == "top_category" and not breakdown.empty:
        top1 = breakdown.iloc[0]
        top2 = breakdown.iloc[1] if len(breakdown) > 1 else None
        active_months, _ = _resolve_analysis_months(df, selected_month)
        cur_exp = df.loc[df["type"] == "expense"]
        if active_months is not None:
            cur_exp = cur_exp.loc[cur_exp["year_month"].isin(active_months)]
        top_tx = cur_exp.loc[cur_exp["category"] == top1["category"]].sort_values("amount", ascending=False).head(3)
        merchants_md = "\n".join(
            f"  - `{r['description']}` ({format_date(r['date'])}): **{format_vnd(r['amount'])}**"
            for _, r in top_tx.iterrows()
        )
        if is_en:
            cnt1 = int(top1["tx_count"])
            tx_w = "transaction" if cnt1 == 1 else "transactions"
            second_en = (
                f"\n- Second highest is **{_cat_lbl(top2['category'], 'en')}** at **{format_vnd(top2['amount'])}** ({top2['share_pct']:.1f}%)."
                if top2 is not None
                else ""
            )
            return (
                f"### Your Top Spending Category ({period_text})\n\n"
                f"- You spent the most on **{_cat_lbl(top1['category'], 'en')}** totaling **{format_vnd(top1['amount'])}**, "
                f"accounting for **{top1['share_pct']:.1f}%** of total spend ({cnt1} {tx_w}).{second_en}\n\n"
                f"**Largest expenses in {_cat_lbl(top1['category'], 'en')}:**\n{merchants_md}\n\n"
                f"**Actionable Tip:** Trimming 15% from this category next period would save **{format_vnd(float(top1['amount']) * 0.15)}**."
            )
        second = (
            f"\n- Xếp thứ 2 là **{_cat_vi(top2['category'])}** với **{format_vnd(top2['amount'])}** ({top2['share_pct']:.1f}%)."
            if top2 is not None
            else ""
        )
        return (
            f"### Danh mục bạn chi nhiều nhất ({period_text})\n\n"
            f"- Bạn chi nhiều nhất vào **{_cat_vi(top1['category'])}** với tổng **{format_vnd(top1['amount'])}**, "
            f"chiếm **{top1['share_pct']:.1f}%** tổng chi tiêu ({int(top1['tx_count'])} giao dịch).{second}\n\n"
            f"**Các khoản chi lớn nhất trong nhóm {_cat_vi(top1['category'])}:**\n{merchants_md}\n\n"
            f"**Gợi ý hành động:** Nếu đặt mục tiêu giảm 15% cho nhóm này ở kỳ tới, bạn sẽ tiết kiệm thêm **{format_vnd(float(top1['amount']) * 0.15)}**."
        )

    if intent == "recurring":
        if recurring_df.empty:
            return (
                "No recurring bills or subscriptions detected in your current data."
                if is_en
                else "Chưa phát hiện khoản chi định kỳ lặp lại trong dữ liệu hiện tại."
            )
        if is_en:
            items_md = "\n".join(
                f"- **{r['merchant']}** ({_cat_lbl(r['category'], 'en')}): **{format_vnd(r['avg_amount'])}/month** "
                f"*(~{format_vnd(r['annual_cost'])}/year · next due {format_date(r['next_due_date'])})*"
                for _, r in recurring_df.iterrows()
            )
            subs = recurring_df.loc[recurring_df["category"] == "Entertainment"]
            sub_note = ""
            if not subs.empty:
                sub_note = (
                    f"\n\n**Subscription Note:** {', '.join(subs['merchant'].tolist())} costs "
                    f"**{format_vnd(float(subs['avg_amount'].sum()))}/month** (~**{format_vnd(float(subs['annual_cost'].sum()))}/year**). "
                    "Review unused plans to optimize recurring commitments."
                )
            return (
                f"### Recurring Bills & Subscriptions\n\n"
                f"Your total monthly recurring commitment is **{format_vnd(facts['recurring_monthly_total_vnd'])}** "
                f"(**{format_vnd(facts['recurring_monthly_total_vnd'] * 12)}/year**):\n\n{items_md}{sub_note}"
            )
        items_md = "\n".join(
            f"- **{r['merchant']}** ({_cat_vi(r['category'])}): **{format_vnd(r['avg_amount'])}/tháng** "
            f"*(~{format_vnd(r['annual_cost'])}/năm · kỳ tới dự kiến {format_date(r['next_due_date'])})*"
            for _, r in recurring_df.iterrows()
        )
        subs = recurring_df.loc[recurring_df["category"] == "Entertainment"]
        sub_note = ""
        if not subs.empty:
            sub_note = (
                f"\n\n**Lưu ý gói định kỳ:** Riêng {', '.join(subs['merchant'].tolist())} đang tiêu tốn "
                f"**{format_vnd(float(subs['avg_amount'].sum()))}/tháng** (~**{format_vnd(float(subs['annual_cost'].sum()))}/năm**). "
                "Hãy rà soát xem gói nào ít dùng để tối ưu chi phí."
            )
        return (
            f"### Các khoản chi cố định và gói định kỳ\n\n"
            f"Tổng chi phí cố định & định kỳ mỗi tháng là **{format_vnd(facts['recurring_monthly_total_vnd'])}** "
            f"(**{format_vnd(facts['recurring_monthly_total_vnd'] * 12)}/năm**):\n\n{items_md}{sub_note}"
        )

    if intent == "anomaly":
        micro = facts["micro_spending"]
        if is_en:
            spike_md = "\n".join(
                f"- **{_cat_lbl(s['category'], 'en')}**: up **+{s['change_pct']:.1f}%** (+**{format_vnd(s['diff'])}** vs. previous period)."
                for s in spending["spikes"]
            ) or "- No category spiked over 20%."
            anom_md = "\n".join(
                f"- `{a['description']}` ({format_date(a['date'])}): **{format_vnd(a['amount'])}** — *{float(a['ratio']):.1f}x higher than {_cat_lbl(str(a['category']), 'en')} average*."
                for _, a in anomalies_df.head(4).iterrows()
            ) or "- No unusual outlier transactions detected."
            m_cnt = int(micro["count"])
            m_word = "transaction" if m_cnt == 1 else "transactions"
            return (
                f"### Spending Spikes & Unusual Transactions ({period_text})\n\n"
                f"**Categories spiking vs. last period:**\n{spike_md}\n\n"
                f"**Notable unusual transactions:**\n{anom_md}\n\n"
                f"**Frequent micro-spending (<= 100,000 VND):** **{m_cnt} small {m_word}** totaling **{format_vnd(micro['total_vnd'])}** ({micro['share_pct']}% of spend)."
            )
        spike_md = "\n".join(
            f"- **{_cat_vi(s['category'])}**: tăng **+{s['change_pct']:.1f}%** (tăng thêm **{format_vnd(s['diff'])}** so với kỳ trước)."
            for s in spending["spikes"]
        ) or "- Không có danh mục nào tăng đột biến trên 20%."
        anom_md = "\n".join(
            f"- `{a['description']}` ({format_date(a['date'])}): **{format_vnd(a['amount'])}** — *{a['reason']}*."
            for _, a in anomalies_df.head(4).iterrows()
        ) or "- Chưa ghi nhận giao dịch đột biến bất thường."
        return (
            f"### Cảnh báo tăng chi tiêu & giao dịch bất thường ({period_text})\n\n"
            f"**Danh mục tăng mạnh so với kỳ trước:**\n{spike_md}\n\n"
            f"**Giao dịch bất thường nổi bật:**\n{anom_md}\n\n"
            f"**Khoản chi nhỏ lặp lại (<= 100.000 đ):** Có **{micro['count']} giao dịch nhỏ** cộng dồn thành **{format_vnd(micro['total_vnd'])}** ({micro['share_pct']}% tổng chi)."
        )

    if intent == "savings":
        target = extract_vnd_amount(question) or 2_000_000
        disc = breakdown.loc[breakdown["category"].isin(["Shopping", "Food", "Entertainment"])].copy()
        disc_total = float(disc["amount"].sum()) if not disc.empty else 1.0
        lines = []
        for _, r in disc.iterrows():
            cut = min(float(r["amount"]) * 0.35, target * (float(r["amount"]) / disc_total))
            pct = (cut / float(r["amount"]) * 100.0) if float(r["amount"]) > 0 else 0.0
            if is_en:
                lines.append(
                    f"- **{_cat_lbl(r['category'], 'en')}**: trim ~**{pct:.0f}%** (~**{format_vnd(cut)}/month**) from {format_vnd(r['amount'])}."
                )
            else:
                lines.append(
                    f"- **{_cat_vi(r['category'])}**: giảm khoảng **{pct:.0f}%** (~**{format_vnd(cut)}/tháng**) từ mức {format_vnd(r['amount'])}."
                )
        if is_en:
            plan_md = "\n".join(lines) if lines else "- Trim 15% from daily variable spending."
            return (
                f"### Savings Plan for **+{format_vnd(target)}/month**\n\n"
                f"Discretionary spending (Shopping, Food & Dining, Entertainment) in {period_text} is **{format_vnd(disc_total)}**. Suggested allocation:\n\n"
                f"{plan_md}\n\n"
                "Tip: Open **Financial Forecast** to test category cut sliders and see your projected month-end balance update live."
            )
        plan_md = "\n".join(lines) if lines else "- Cắt giảm 15% tốc độ chi biến đổi hàng ngày."
        return (
            f"### Kế hoạch tiết kiệm thêm **{format_vnd(target)}/tháng**\n\n"
            f"Tổng chi linh hoạt (Mua sắm, Ăn uống, Giải trí) trong {period_text} là **{format_vnd(disc_total)}**. Đề xuất phân bổ cắt giảm:\n\n"
            f"{plan_md}\n\n"
            "Mẹo: Bạn có thể vào trang **Dự báo tài chính** để kéo thử thanh trượt cắt giảm từng nhóm và xem số dư cuối tháng thay đổi ngay lập tức."
        )

    if intent == "forecast":
        fc = facts["forecast"]
        if is_en:
            cat_fc_lines = "\n".join(
                f"- **{item['category']}**: projected **{format_vnd(item['predicted_expense_vnd'])}**"
                for item in fc.get("category_forecast", [])[:6]
            ) or "- Not enough historical months yet to split category projections."
            warn_note = f"\n\n*Data note:* {fc['wma_warning']}" if fc.get("wma_warning") else ""
            fc_mo = fc.get("wma_forecast_month") or "next month"
            return (
                f"### Cashflow & Category Spending Forecast ({fc_mo})\n\n"
                f"- **Projected Income ({fc.get('wma_history_months_used', 0)}-month trend):** `{format_vnd(fc.get('wma_predicted_income_vnd', 0))}`\n"
                f"- **Projected Expense:** `{format_vnd(fc.get('wma_predicted_expense_vnd', 0))}`\n"
                f"- **Projected Net Cashflow:** **`{format_vnd(fc.get('wma_predicted_net_cashflow_vnd', 0), show_sign=True)}`**\n"
                f"- **Current Month-End Projected Balance:** `{format_vnd(fc['eom_balance_vnd'])}` (*{fc['status']}*)\n\n"
                f"**Projected Next-Month Spend by Category:**\n{cat_fc_lines}{warn_note}"
            )
        cat_fc_lines = "\n".join(
            f"- **{item['category']}**: dự kiến **{format_vnd(item['predicted_expense_vnd'])}**"
            for item in fc.get("category_forecast", [])[:6]
        ) or "- Chưa đủ dữ liệu lịch sử để tách dự báo theo từng danh mục."
        warn_note = f"\n\n*Lưu ý dữ liệu:* {fc['wma_warning']}" if fc.get("wma_warning") else ""
        fc_mo = fc.get("wma_forecast_month") or "tháng tới"
        return (
            f"### Dự báo dòng tiền & chi tiêu theo danh mục ({fc_mo})\n\n"
            f"- **Thu nhập dự kiến (WMA {fc.get('wma_history_months_used', 0)} tháng):** `{format_vnd(fc.get('wma_predicted_income_vnd', 0))}`\n"
            f"- **Chi tiêu dự kiến (WMA):** `{format_vnd(fc.get('wma_predicted_expense_vnd', 0))}`\n"
            f"- **Dòng tiền ròng dự kiến:** **`{format_vnd(fc.get('wma_predicted_net_cashflow_vnd', 0), show_sign=True)}`**\n"
            f"- **Dự báo số dư cuối tháng hiện tại:** `{format_vnd(fc['eom_balance_vnd'])}` (*{fc['status']}*)\n\n"
            f"**Dự báo chi tiêu tháng tới theo từng danh mục:**\n{cat_fc_lines}{warn_note}"
        )

    fc = facts["forecast"]
    if is_en:
        tx_n = int(facts["tx_count"])
        tx_w = "transaction" if tx_n == 1 else "transactions"
        return (
            f"### Financial Health Summary ({period_text})\n\n"
            f"- **Total Income:** `{format_vnd(facts['income_vnd'])}`\n"
            f"- **Total Expenses:** `{format_vnd(facts['expense_vnd'])}` ({tx_n} {tx_w})\n"
            f"- **Current Balance:** **`{format_vnd(facts['cumulative_balance_vnd'])}`**\n"
            f"- **Top Spending Category:** **{facts['top_category']}** ({format_vnd(facts['top_category_amount_vnd'])} · {facts['top_category_share_pct']}%)\n"
            f"- **Projected Month-End Balance:** `{format_vnd(fc['eom_balance_vnd'])}` (*{fc['status']}*)\n\n"
            "Try asking a specific question such as *\"Where do I spend the most money?\"* or *\"What if I buy a 15M laptop next month?\"*."
        )
    return (
        f"### Tóm tắt tình hình tài chính ({period_text})\n\n"
        f"- **Tổng thu nhập:** `{format_vnd(facts['income_vnd'])}`\n"
        f"- **Tổng chi tiêu:** `{format_vnd(facts['expense_vnd'])}` ({facts['tx_count']} giao dịch)\n"
        f"- **Số dư hiện tại:** **`{format_vnd(facts['cumulative_balance_vnd'])}`**\n"
        f"- **Danh mục chi lớn nhất:** **{facts['top_category']}** ({format_vnd(facts['top_category_amount_vnd'])} · {facts['top_category_share_pct']}%)\n"
        f"- **Dự báo số dư cuối tháng:** `{format_vnd(fc['eom_balance_vnd'])}` (*{fc['status']}*)\n\n"
        "Bạn có thể hỏi cụ thể hơn, ví dụ: *\"Tôi tiêu nhiều nhất vào đâu?\"* hoặc *\"Nếu tháng sau tôi mua laptop 15 triệu thì sao?\"*."
    )


def ask_advisor(
    question: str,
    df: pd.DataFrame,
    context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Answer personal finance questions grounded in the user's verified data."""
    ctx = context or {}
    selected_month = str(ctx.get("selected_month", "ALL"))
    monthly_budget = float(ctx.get("monthly_budget", 8_000_000))
    api_key = str(ctx.get("api_key") or os.getenv("GEMINI_API_KEY") or "").strip()
    provider = str(ctx.get("provider", "auto"))
    history = ctx.get("history")
    lang = str(ctx.get("lang", "vi"))
    fixed_expenses = ctx.get("fixed_expenses")

    facts, chart, intent = _choose_chart_and_facts(
        question, df, selected_month, monthly_budget, fixed_expenses=fixed_expenses, lang=lang
    )

    llm_answer, _ = _call_advisor_llm(
        question, facts, api_key, history=history, lang=lang, provider=provider
    )
    tx_cnt_i = int(facts["tx_count"])
    if str(lang or "vi").strip().lower() == "en":
        tx_word = "transaction" if tx_cnt_i == 1 else "transactions"
        source_chip = f"{facts['period']} · {tx_cnt_i} {tx_word}"
    else:
        source_chip = f"{facts['period']} · {tx_cnt_i} giao dịch"
    if llm_answer:
        return {
            "answer": llm_answer,
            "chart": chart,
            "source": source_chip,
        }

    offline_answer = _build_offline_grounded_answer(question, df, selected_month, facts, intent, lang=lang)
    return {
        "answer": offline_answer,
        "chart": chart,
        "source": source_chip,
    }
