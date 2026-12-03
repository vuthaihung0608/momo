"""Screen 2 – CapyGo Expense Analytics (Matched to Target Visual Design: Donut+Table, Two-Tone MoM Bars, Status Pill Banner & 3-Card Bottom Row)."""

from __future__ import annotations

import html
import time
from typing import Any

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from src.capture import parse_strict_vnd_input
from src.data_processing import is_dev_mode
from ui.components import (
    render_kpi_card,
    render_section_header,
)
from ui.i18n import cat_label, fmt_count_unit, fmt_month_label, habit_label, t
from ui.icons import icon_svg
from ui.layout import open_quick_capture_modal
from ui.service_adapter import (
    analyze_spending,
    compute_fixed_cashflow_summary,
    delete_fixed_expense,
    delete_fixed_income,
    filter_by_month,
    get_ignored_anomalies,
    get_ml_evaluation,
    insert_fixed_expense,
    insert_fixed_income,
    load_fixed_expenses,
    load_fixed_incomes,
    set_ignored_anomalies,
    update_fixed_expense,
    update_fixed_income,
    update_transaction_category,
)
from ui.theme import (
    EXPENSE_CATEGORIES,
    apply_plotly_theme,
    apply_vnd_axis,
    build_clean_donut_figure,
    category_color,
    format_date,
    format_vnd,
    format_year_month_short,
    get_palette,
)


# ---------------------------------------------------------------------------
# Scoped CSS strictly prefixed `.cg-sp-*` (zero bleed to other pages)
# ---------------------------------------------------------------------------
def _inject_spending_scoped_css(theme_mode: str) -> None:
    p = get_palette(theme_mode)
    is_dark = str(theme_mode).lower() == "dark"
    card_shadow = (
        "0 6px 20px -6px rgba(0, 0, 0, 0.48)"
        if is_dark
        else "0 1px 3px rgba(15, 23, 42, 0.04), 0 6px 16px -6px rgba(194, 24, 91, 0.04)"
    )
    row_hover_bg = "rgba(244, 114, 182, 0.08)" if is_dark else "#FDF8FB"
    active_row_bg = "rgba(244, 114, 182, 0.16)" if is_dark else "#FDF2F8"

    anom_outer_bg = "#231222" if is_dark else "#FFF5F8"
    anom_outer_border = "#831843" if is_dark else "#FBCFE8"
    anom_inner_bg = "#171226" if is_dark else "#FFFFFF"
    anom_inner_border = "#3B2248" if is_dark else "#F3E4EC"

    pink_soft_bg = "rgba(236, 72, 153, 0.16)" if is_dark else "#FFF1F6"
    pink_soft_hover = "rgba(236, 72, 153, 0.26)" if is_dark else "#FCE7F3"
    pink_soft_border = "rgba(244, 114, 182, 0.45)" if is_dark else "#F9A8D4"
    pink_soft_ink = "#F9A8D4" if is_dark else "#C2185B"

    seg_track_bg = "#1D162E" if is_dark else "#F8F6FA"
    seg_active_bg = "rgba(236, 72, 153, 0.22)" if is_dark else "#FFF1F6"
    seg_active_border = "#F472B6" if is_dark else "#F472B6"
    seg_active_ink = "#F9A8D4" if is_dark else "#C2185B"

    st.markdown(
        f"""
        <style>
        .cg-sp-head {{
            display: flex;
            align-items: baseline;
            justify-content: space-between;
            flex-wrap: wrap;
            gap: 4px 14px;
            margin-bottom: 12px;
        }}
        /* Hide structural CSS target markers cleanly */
        div[data-testid="stElementContainer"]:has(.cg-sp-marker) {{
            display: none !important;
            margin: 0 !important;
            height: 0 !important;
        }}

        /* 1. Spending Status Banner (2-line left + right status pill) */
        .cg-sp-status-banner {{
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 14px;
            padding: 10px 16px;
            border-radius: 13px;
            border: 1px solid {p['border']};
            margin: 12px 0 16px 0;
            box-shadow: {card_shadow};
        }}
        .cg-sp-status-stable {{
            background: {'#072E24' if is_dark else '#ECFDF5'};
            border-color: {'#059669' if is_dark else '#86EFAC'};
        }}
        .cg-sp-status-warn {{
            background: {p['warning_soft']};
            border-color: {p['warning_border']};
        }}
        .cg-sp-status-danger {{
            background: {p['danger_soft']};
            border-color: {p['danger_border']};
        }}
        .cg-sp-status-left {{
            display: flex;
            align-items: center;
            gap: 12px;
            min-width: 0;
            flex: 1;
        }}
        .cg-sp-status-circle {{
            width: 28px;
            height: 28px;
            border-radius: 50%;
            display: inline-flex;
            align-items: center;
            justify-content: center;
            flex-shrink: 0;
        }}
        .cg-sp-status-lines {{
            min-width: 0;
            display: flex;
            flex-direction: column;
            gap: 1px;
        }}
        .cg-sp-status-title {{
            font-size: 0.88rem;
            font-weight: 700;
            line-height: 1.3;
        }}
        .cg-sp-status-body {{
            font-size: 0.8rem;
            color: {p['ink_secondary']};
            line-height: 1.35;
        }}
        .cg-sp-status-pill {{
            display: inline-flex;
            align-items: center;
            gap: 5px;
            padding: 4px 12px;
            border-radius: 999px;
            font-size: 0.76rem;
            font-weight: 700;
            white-space: nowrap;
            flex-shrink: 0;
        }}
        .cg-sp-pill-pos {{
            background: {'rgba(16, 185, 129, 0.18)' if is_dark else '#D1FAE5'};
            border: 1px solid {'#10B981' if is_dark else '#6EE7B7'};
            color: {'#34D399' if is_dark else '#047857'};
        }}
        .cg-sp-pill-warn {{
            background: {'rgba(245, 158, 11, 0.18)' if is_dark else '#FEF3C7'};
            border: 1px solid {'#F59E0B' if is_dark else '#FCD34D'};
            color: {'#FBBF24' if is_dark else '#B45309'};
        }}
        .cg-sp-pill-danger {{
            background: {'rgba(239, 68, 68, 0.18)' if is_dark else '#FEE2E2'};
            border: 1px solid {'#EF4444' if is_dark else '#FCA5A5'};
            color: {'#F87171' if is_dark else '#B91C1C'};
        }}

        /* 2. Category Table & Pink-Active Trend Switcher */
        .cg-sp-cat-dot {{
            display: inline-block;
            width: 8.5px;
            height: 8.5px;
            border-radius: 50%;
            margin-right: 8px;
            vertical-align: middle;
            flex-shrink: 0;
        }}
        .cg-sp-table-wrap {{
            width: 100%;
            overflow-x: auto;
            overflow-y: auto;
            max-height: 270px;
            border: 1px solid {p['border']};
            border-radius: 10px;
            background: transparent;
            margin-top: 8px;
        }}
        .cg-sp-table {{
            width: 100%;
            border-collapse: separate;
            border-spacing: 0;
            font-size: 0.79rem;
        }}
        .cg-sp-table thead th {{
            position: sticky;
            top: 0;
            z-index: 2;
            background: {p['surface_alt']};
            color: {p['muted']};
            font-size: 0.64rem;
            font-weight: 700;
            text-transform: uppercase;
            letter-spacing: 0.025em;
            padding: 8px 6px;
            box-shadow: inset 0 -1px 0 {p['border']};
            text-align: left;
            white-space: normal;
            line-height: 1.25;
        }}
        .cg-sp-table tbody td {{
            padding: 8px 6px;
            border-bottom: 1px solid {p['border']};
            color: {p['ink']};
            vertical-align: middle;
            transition: background-color 140ms ease;
        }}
        .cg-sp-table tbody tr:last-child td {{
            border-bottom: none;
        }}
        .cg-sp-table tbody tr:hover td {{
            background: {row_hover_bg};
        }}
        .cg-sp-table tbody tr.cg-sp-row-active td {{
            background: {active_row_bg};
            font-weight: 600;
        }}

        /* Pink-bordered Segmented Control inside Trend Card (React Aria `role="radiogroup"` + `stButtonGroup`) */
        div[role="radiogroup"][aria-label="sp_trend_mode"],
        div[data-testid="stVerticalBlock"]:has(> div[data-testid="stElementContainer"] .cg-sp-trend-card-marker) div[data-testid="stButtonGroup"] {{
            background: {seg_track_bg} !important;
            padding: 3px !important;
            border-radius: 999px !important;
            border: 1px solid {p['border']} !important;
            width: fit-content !important;
            gap: 2px !important;
        }}
        div[role="radiogroup"][aria-label="sp_trend_mode"] button[role="radio"]:not([aria-checked="true"]):not([data-selected="true"]),
        div[data-testid="stVerticalBlock"]:has(> div[data-testid="stElementContainer"] .cg-sp-trend-card-marker) div[data-testid="stButtonGroup"] button[data-testid="stBaseButton-segmented_control"] {{
            border-radius: 999px !important;
            font-size: 0.78rem !important;
            padding: 4px 14px !important;
            min-height: 30px !important;
            border: 1px solid transparent !important;
            background: transparent !important;
            background-color: transparent !important;
            color: {p['ink_secondary']} !important;
        }}
        div[role="radiogroup"][aria-label="sp_trend_mode"] button[role="radio"]:not([aria-checked="true"]):not([data-selected="true"]) *,
        div[data-testid="stVerticalBlock"]:has(> div[data-testid="stElementContainer"] .cg-sp-trend-card-marker) div[data-testid="stButtonGroup"] button[data-testid="stBaseButton-segmented_control"] * {{
            color: {p['ink_secondary']} !important;
            font-weight: 500 !important;
        }}
        div[role="radiogroup"][aria-label="sp_trend_mode"] button[role="radio"][aria-checked="true"],
        div[role="radiogroup"][aria-label="sp_trend_mode"] button[data-selected="true"],
        div[data-testid="stVerticalBlock"]:has(> div[data-testid="stElementContainer"] .cg-sp-trend-card-marker) div[data-testid="stButtonGroup"] button[data-testid="stBaseButton-segmented_controlActive"],
        div[data-testid="stVerticalBlock"]:has(> div[data-testid="stElementContainer"] .cg-sp-trend-card-marker) div[data-testid="stButtonGroup"] button[aria-checked="true"] {{
            background: {seg_active_bg} !important;
            background-color: {seg_active_bg} !important;
            border: 1.5px solid {seg_active_border} !important;
            color: {seg_active_ink} !important;
            font-weight: 700 !important;
            font-size: 0.78rem !important;
            padding: 4px 14px !important;
            min-height: 30px !important;
            border-radius: 999px !important;
            box-shadow: 0 1px 2px rgba(194, 24, 91, 0.08) !important;
        }}
        div[role="radiogroup"][aria-label="sp_trend_mode"] button[role="radio"][aria-checked="true"] *,
        div[role="radiogroup"][aria-label="sp_trend_mode"] button[data-selected="true"] *,
        div[data-testid="stVerticalBlock"]:has(> div[data-testid="stElementContainer"] .cg-sp-trend-card-marker) div[data-testid="stButtonGroup"] button[data-testid="stBaseButton-segmented_controlActive"] *,
        div[data-testid="stVerticalBlock"]:has(> div[data-testid="stElementContainer"] .cg-sp-trend-card-marker) div[data-testid="stButtonGroup"] button[aria-checked="true"] * {{
            color: {seg_active_ink} !important;
            font-weight: 700 !important;
        }}

        /* 3. Bottom Row: 3 Harmonized Cards (Blush Col 1 + Compact Col 2 & Col 3) */
        div[data-testid="stVerticalBlock"]:has(> div[data-testid="stElementContainer"] .cg-sp-anom-outer-marker),
        div[data-testid="stVerticalBlockBorderWrapper"]:has(.cg-sp-anom-outer-marker) {{
            background: {anom_outer_bg} !important;
            border: 1px solid {anom_outer_border} !important;
            border-radius: 16px !important;
            padding: 13px 14px !important;
        }}
        div[data-testid="stVerticalBlock"]:has(> div[data-testid="stElementContainer"] .cg-sp-anom-row-marker),
        div[data-testid="stVerticalBlockBorderWrapper"]:has(.cg-sp-anom-row-marker) {{
            background: {anom_inner_bg} !important;
            border: 1px solid {anom_inner_border} !important;
            border-radius: 12px !important;
            padding: 8px 10px !important;
            box-shadow: 0 1px 2px rgba(15, 23, 42, 0.03) !important;
        }}
        div[data-testid="stVerticalBlock"]:has(> div[data-testid="stElementContainer"] .cg-sp-anom-row-marker) div[data-testid="stHorizontalBlock"] {{
            gap: 8px !important;
            flex-wrap: wrap !important;
            align-items: center !important;
        }}
        div[data-testid="stVerticalBlock"]:has(> div[data-testid="stElementContainer"] .cg-sp-anom-row-marker) button,
        div[data-testid="stVerticalBlock"]:has(> div[data-testid="stElementContainer"] .cg-sp-anom-row-marker) div[data-testid="stPopover"] button {{
            min-height: 32px !important;
            padding: 0.16rem 0.36rem !important;
            font-size: 0.73rem !important;
            border-radius: 8px !important;
            white-space: nowrap !important;
            gap: 3px !important;
        }}
        div[data-testid="stVerticalBlock"]:has(> div[data-testid="stElementContainer"] .cg-sp-anom-row-marker) button p {{
            font-size: 0.73rem !important;
            white-space: nowrap !important;
        }}
        .cg-sp-anom-inline {{
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 8px;
            width: 100%;
        }}
        .cg-sp-anom-icon-box {{
            width: 28px;
            height: 28px;
            border-radius: 8px;
            background: {pink_soft_bg};
            display: inline-flex;
            align-items: center;
            justify-content: center;
            flex-shrink: 0;
        }}

        /* Compact Summary Cards (Col 2 Micro & Col 3 Fixed) */
        div[data-testid="stVerticalBlock"]:has(> div[data-testid="stElementContainer"] .cg-sp-compact-card-marker),
        div[data-testid="stVerticalBlockBorderWrapper"]:has(.cg-sp-compact-card-marker) {{
            border-radius: 16px !important;
            min-height: 146px !important;
            padding: 13px 13px !important;
        }}
        div[data-testid="stVerticalBlock"]:has(> div[data-testid="stElementContainer"] .cg-sp-compact-card-marker) div[data-testid="stHorizontalBlock"] {{
            gap: 6px !important;
        }}
        .cg-sp-big-num {{
            font-size: clamp(1.10rem, 1.22vw, 1.34rem);
            font-weight: 700;
            color: {p['ink']};
            line-height: 1.2;
            letter-spacing: -0.02em;
            font-variant-numeric: tabular-nums;
            white-space: nowrap;
            margin-top: 6px;
        }}
        .cg-sp-sub-meta {{
            font-size: 0.72rem;
            color: {p['muted']};
            margin-top: 4px;
            line-height: 1.35;
            white-space: nowrap;
            overflow: hidden;
            text-overflow: ellipsis;
        }}

        /* Circular Blush-Pink Chevron Toggle Button (Col 2 — scoped strictly to immediate next sibling widget!) */
        div[data-testid="stElementContainer"]:has(.cg-sp-chevron-marker) + div[data-testid="stElementContainer"] button {{
            width: 34px !important;
            height: 34px !important;
            min-width: 34px !important;
            min-height: 34px !important;
            max-width: 34px !important;
            padding: 0 !important;
            border-radius: 50% !important;
            background: {pink_soft_bg} !important;
            border: 1px solid {pink_soft_border} !important;
            color: {pink_soft_ink} !important;
            box-shadow: none !important;
            display: inline-flex !important;
            align-items: center !important;
            justify-content: center !important;
        }}
        div[data-testid="stElementContainer"]:has(.cg-sp-chevron-marker) + div[data-testid="stElementContainer"] button:hover {{
            background: {pink_soft_hover} !important;
        }}
        div[data-testid="stElementContainer"]:has(.cg-sp-chevron-marker) + div[data-testid="stElementContainer"] button * {{
            color: {pink_soft_ink} !important;
            fill: {pink_soft_ink} !important;
        }}
        div[data-testid="stElementContainer"]:has(.cg-sp-chevron-marker) + div[data-testid="stElementContainer"] div[data-testid="stButton"] {{
            display: flex !important;
            justify-content: flex-end !important;
        }}

        /* Soft Blush-Pink Pill CTA Button `+ Thêm khoản chi cố định` (Col 3 — strictly next sibling, zero bleed!) */
        main div[data-testid="stElementContainer"]:has(.cg-sp-pink-pill-marker) + div[data-testid="stElementContainer"] button,
        main div[data-testid="stElementContainer"]:has(.cg-sp-pink-pill-marker) + div[data-testid="stElementContainer"] div[data-testid="stPopover"] button {{
            border-radius: 999px !important;
            background: {pink_soft_bg} !important;
            background-color: {pink_soft_bg} !important;
            border: 1px solid {pink_soft_border} !important;
            color: {pink_soft_ink} !important;
            font-size: 0.74rem !important;
            font-weight: 700 !important;
            padding: 0.28rem 0.85rem !important;
            min-height: 34px !important;
            width: auto !important;
            max-width: 100% !important;
            box-shadow: none !important;
            white-space: nowrap !important;
            overflow: hidden !important;
            text-overflow: ellipsis !important;
            gap: 4px !important;
        }}
        main div[data-testid="stElementContainer"]:has(.cg-sp-pink-pill-marker) + div[data-testid="stElementContainer"] button:hover,
        main div[data-testid="stElementContainer"]:has(.cg-sp-pink-pill-marker) + div[data-testid="stElementContainer"] div[data-testid="stPopover"] button:hover {{
            background: {pink_soft_hover} !important;
            background-color: {pink_soft_hover} !important;
            border-color: {pink_soft_border} !important;
        }}
        main div[data-testid="stElementContainer"]:has(.cg-sp-pink-pill-marker) + div[data-testid="stElementContainer"] button *,
        main div[data-testid="stElementContainer"]:has(.cg-sp-pink-pill-marker) + div[data-testid="stElementContainer"] div[data-testid="stPopover"] button * {{
            color: {pink_soft_ink} !important;
            fill: {pink_soft_ink} !important;
            font-size: 0.74rem !important;
            font-weight: 700 !important;
            white-space: nowrap !important;
            overflow: hidden !important;
            text-overflow: ellipsis !important;
        }}
        main div[data-testid="stElementContainer"]:has(.cg-sp-pink-pill-marker) + div[data-testid="stElementContainer"] div[data-testid="stPopover"] button svg {{
            display: none !important;
        }}
        /* Compact 29px Edit/Delete icon buttons on Col 3 Fixed Expense items (strictly next sibling!) */
        main div[data-testid="stElementContainer"]:has(.cg-sp-mini-act-marker) + div[data-testid="stElementContainer"] button {{
            width: 29px !important;
            height: 29px !important;
            min-width: 29px !important;
            min-height: 29px !important;
            max-width: 29px !important;
            padding: 0 !important;
            border-radius: 8px !important;
            display: inline-flex !important;
            align-items: center !important;
            justify-content: center !important;
        }}
        main div[data-testid="stElementContainer"]:has(.cg-sp-mini-act-marker) + div[data-testid="stElementContainer"] div[data-testid="stPopover"] button svg {{
            display: none !important;
        }}

        .cg-sp-empty-box {{
            display: flex;
            flex-direction: column;
            align-items: center;
            justify-content: center;
            text-align: center;
            min-height: 245px;
            padding: 22px 18px;
            border-radius: 12px;
            border: 1px dashed {p['border_strong']};
            background: {p['surface_alt']};
            margin-top: 8px;
        }}
        .cg-sp-empty-compact {{
            min-height: 76px;
            padding: 12px 14px;
            margin-top: 4px;
        }}
        .cg-sp-empty-icon {{
            width: 38px;
            height: 38px;
            border-radius: 11px;
            background: {p['primary_soft']};
            border: 1px solid {p['primary_border']};
            display: inline-flex;
            align-items: center;
            justify-content: center;
            margin-bottom: 8px;
        }}
        .cg-sp-empty-title {{
            font-size: 0.88rem;
            font-weight: 700;
            color: {p['ink']};
            margin-bottom: 3px;
        }}
        .cg-sp-empty-sub {{
            font-size: 0.79rem;
            color: {p['muted']};
            max-width: 380px;
            line-height: 1.45;
        }}
        .cg-sp-habit-strip {{
            display: flex;
            flex-wrap: wrap;
            gap: 5px;
            margin: 8px 0;
        }}
        .cg-sp-habit-pill {{
            display: inline-flex;
            align-items: center;
            gap: 5px;
            padding: 3px 9px;
            border-radius: 999px;
            font-size: 0.73rem;
            font-weight: 500;
            background: {p['surface_alt']};
            border: 1px solid {p['border']};
            color: {p['ink_secondary']};
        }}
        .cg-sp-fixed-item {{
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 8px;
            padding: 8px 10px;
            border-radius: 10px;
            border: 1px solid {p['border']};
            background: {p['surface_alt']};
        }}
        /* Soft Emerald Pill CTA Button `+ Thêm khoản thu cố định` (strictly next sibling!) */
        main div[data-testid="stElementContainer"]:has(.cg-sp-green-pill-marker) + div[data-testid="stElementContainer"] button {{
            border-radius: 999px !important;
            background: {'rgba(16, 185, 129, 0.16)' if is_dark else '#ECFDF5'} !important;
            background-color: {'rgba(16, 185, 129, 0.16)' if is_dark else '#ECFDF5'} !important;
            border: 1px solid {'#10B981' if is_dark else '#6EE7B7'} !important;
            color: {'#34D399' if is_dark else '#047857'} !important;
            font-size: 0.74rem !important;
            font-weight: 700 !important;
            padding: 0.28rem 0.85rem !important;
            min-height: 34px !important;
            width: auto !important;
            max-width: 100% !important;
            box-shadow: none !important;
            white-space: nowrap !important;
            overflow: hidden !important;
            text-overflow: ellipsis !important;
            gap: 4px !important;
        }}
        main div[data-testid="stElementContainer"]:has(.cg-sp-green-pill-marker) + div[data-testid="stElementContainer"] button:hover {{
            background: {'rgba(16, 185, 129, 0.26)' if is_dark else '#D1FAE5'} !important;
            background-color: {'rgba(16, 185, 129, 0.26)' if is_dark else '#D1FAE5'} !important;
        }}
        main div[data-testid="stElementContainer"]:has(.cg-sp-green-pill-marker) + div[data-testid="stElementContainer"] button * {{
            color: {'#34D399' if is_dark else '#047857'} !important;
            fill: {'#34D399' if is_dark else '#047857'} !important;
            font-size: 0.74rem !important;
            font-weight: 700 !important;
            white-space: nowrap !important;
            overflow: hidden !important;
            text-overflow: ellipsis !important;
        }}

        /* Full-Width Monthly Fixed Cashflow Summary Strip */
        .cg-sp-cf-grid {{
            display: grid;
            grid-template-columns: repeat(3, minmax(0, 1fr));
            gap: 12px;
            margin: 10px 0 12px 0;
        }}
        .cg-sp-cf-metric {{
            padding: 10px 14px;
            border-radius: 12px;
            border: 1px solid {p['border']};
            background: {p['surface_alt']};
        }}
        .cg-sp-cf-lbl {{
            font-size: 0.74rem;
            font-weight: 600;
            color: {p['muted']};
            text-transform: uppercase;
            letter-spacing: 0.03em;
        }}
        .cg-sp-cf-val {{
            font-size: 1.15rem;
            font-weight: 700;
            margin-top: 3px;
            font-variant-numeric: tabular-nums;
            line-height: 1.25;
        }}
        .cg-sp-cf-track {{
            width: 100%;
            height: 10px;
            border-radius: 999px;
            background: {p['surface_alt']};
            border: 1px solid {p['border']};
            overflow: hidden;
            margin-top: 6px;
        }}
        .cg-sp-cf-fill {{
            height: 100%;
            border-radius: 999px;
            transition: width 240ms ease;
        }}
        button:focus-visible, [role="button"]:focus-visible, summary:focus-visible {{
            outline: 2px solid {p['primary']} !important;
            outline-offset: 2px !important;
        }}
        @media (max-width: 1220px) {{
            div[data-testid="stVerticalBlock"]:has(> div[data-testid="stElementContainer"] .cg-sp-kpi-row-marker) div[data-testid="stHorizontalBlock"] {{
                flex-wrap: wrap !important;
            }}
            div[data-testid="stVerticalBlock"]:has(> div[data-testid="stElementContainer"] .cg-sp-kpi-row-marker) div[data-testid="stHorizontalBlock"] > div[data-testid="stColumn"] {{
                min-width: calc(33.33% - 12px) !important;
                flex: 1 1 calc(33.33% - 12px) !important;
            }}
        }}
        @media (max-width: 960px) {{
            div[data-testid="stHorizontalBlock"] > div[data-testid="stColumn"] {{
                min-width: 100% !important;
            }}
            .cg-sp-anom-inline {{
                flex-wrap: wrap;
            }}
            .cg-sp-cf-grid {{
                grid-template-columns: 1fr;
            }}
        }}
        @media (max-width: 640px) {{
            .cg-sp-status-banner {{
                flex-wrap: wrap;
            }}
            button[kind="secondary"], button[kind="primary"] {{
                min-height: 38px !important;
            }}
        }}
        </style>
        """,
        unsafe_allow_html=True,
    )


# ---------------------------------------------------------------------------
# Pure Data Helpers (Zero mutation of `src/analysis.py` formulas)
# ---------------------------------------------------------------------------
def compute_active_category_breakdown(breakdown: pd.DataFrame) -> pd.DataFrame:
    """Return only categories that actually incurred positive expense (> 0 VND) in the active period."""
    if breakdown is None or breakdown.empty:
        return pd.DataFrame(columns=["category", "amount", "tx_count", "share_pct", "prev_amount", "change_pct"])
    active = breakdown.loc[pd.to_numeric(breakdown["amount"], errors="coerce").fillna(0.0) > 0].copy()
    return active.sort_values("amount", ascending=False).reset_index(drop=True)


def attach_anomaly_identities(anomalies_df: pd.DataFrame, cur_exp_df: pd.DataFrame) -> list[dict[str, Any]]:
    """Pair each detected anomaly row with its exact SQLite `tx_id` (when available) and stable ignore key."""
    if anomalies_df is None or anomalies_df.empty:
        return []

    used_ids: set[int] = set()
    has_id = cur_exp_df is not None and not cur_exp_df.empty and "id" in cur_exp_df.columns
    exp_pool = cur_exp_df.copy() if (cur_exp_df is not None and not cur_exp_df.empty) else pd.DataFrame()
    if not exp_pool.empty:
        exp_pool["_date_iso"] = pd.to_datetime(exp_pool["date"], errors="coerce").dt.strftime("%Y-%m-%d")
        exp_pool["_amt_int"] = pd.to_numeric(exp_pool["amount"], errors="coerce").fillna(0.0).round().astype(int)

    enriched: list[dict[str, Any]] = []
    for idx, row in anomalies_df.iterrows():
        dt_iso = pd.Timestamp(row["date"]).strftime("%Y-%m-%d") if pd.notna(row["date"]) else ""
        desc = str(row["description"])
        cat = str(row["category"])
        amt_int = int(round(float(row["amount"])))
        matched_id: int | None = None

        if has_id and not exp_pool.empty:
            cands = exp_pool.loc[
                (exp_pool["_date_iso"] == dt_iso)
                & (exp_pool["description"].astype(str) == desc)
                & (exp_pool["_amt_int"] == amt_int)
                & (~exp_pool["id"].isin(used_ids))
            ]
            if cands.empty:
                cands = exp_pool.loc[
                    (exp_pool["description"].astype(str) == desc)
                    & (exp_pool["_amt_int"] == amt_int)
                    & (~exp_pool["id"].isin(used_ids))
                ]
            if not cands.empty:
                matched_id = int(cands.iloc[0]["id"])
                used_ids.add(matched_id)

        anom_key = f"tx:{matched_id}" if matched_id is not None else f"sig:{dt_iso}|{desc}|{amt_int}|{idx}"
        enriched.append(
            {
                "tx_id": matched_id,
                "anom_key": anom_key,
                "date": row["date"],
                "description": desc,
                "category": cat,
                "amount": float(row["amount"]),
                "cat_avg": float(row.get("cat_avg", 0.0)),
                "ratio": float(row.get("ratio", 1.0)),
                "reason": str(row.get("reason", "")),
            }
        )
    return enriched


def extract_micro_transactions(
    df: pd.DataFrame,
    selected_month: str,
    threshold: float = 100_000.0,
) -> pd.DataFrame:
    """Extract the exact real expense transactions (<= 100,000 VND) that compose `micro_spending`, sorted newest first."""
    if df is None or df.empty:
        return pd.DataFrame(columns=["id", "date", "description", "category", "amount"])
    period_df = filter_by_month(df, selected_month)
    if period_df.empty:
        return pd.DataFrame(columns=["id", "date", "description", "category", "amount"])
    exp = period_df.loc[
        (period_df["type"] == "expense")
        & (pd.to_numeric(period_df["amount"], errors="coerce").fillna(0.0) <= threshold)
    ].copy()
    if exp.empty:
        return exp
    sort_cols = ["date", "id"] if "id" in exp.columns else ["date"]
    return exp.sort_values(sort_cols, ascending=[False] * len(sort_cols)).reset_index(drop=True)


def build_continuous_monthly_trend(tr_df: pd.DataFrame) -> tuple[list[str], dict[str, list[float]]]:
    """Build multi-month continuous series per active category (zero single-point orphan dots)."""
    if tr_df is None or tr_df.empty:
        return [], {}
    pos_df = tr_df.loc[pd.to_numeric(tr_df["amount"], errors="coerce").fillna(0.0) > 0].copy()
    if pos_df.empty:
        return [], {}
    months = sorted(pos_df["year_month"].dropna().astype(str).unique().tolist())
    if len(months) < 2:
        return months, {}

    cat_totals = pos_df.groupby("category")["amount"].sum().sort_values(ascending=False)
    active_cats = [str(c) for c in cat_totals.index.tolist()]
    piv = (
        pos_df.pivot_table(index="year_month", columns="category", values="amount", aggfunc="sum", fill_value=0.0)
        .reindex(months, fill_value=0.0)
    )
    series_map: dict[str, list[float]] = {}
    for cat in active_cats:
        if cat in piv.columns:
            series_map[cat] = [float(v) for v in piv[cat].tolist()]
    return months, series_map


# ---------------------------------------------------------------------------
# Sub-Section Renderers
# ---------------------------------------------------------------------------
def _render_spending_status_banner(spikes: list[dict[str, Any]], theme_mode: str, lang: str) -> None:
    p = get_palette(theme_mode)
    is_dark = str(theme_mode).lower() == "dark"

    if spikes:
        max_chg = max(float(s.get("change_pct", 0.0)) for s in spikes)
        is_severe = max_chg >= 50.0
        cls_mod = "cg-sp-status-danger" if is_severe else "cg-sp-status-warn"
        circle_bg = "#EF4444" if is_severe else "#F59E0B"
        title_col = p["danger"] if is_severe else p["warning"]
        pill_cls = "cg-sp-pill-danger" if is_severe else "cg-sp-pill-warn"
        pill_lbl = html.escape(t("sp_banner_danger_pill" if is_severe else "sp_banner_warn_pill", lang))
        pill_ic = icon_svg("alert_triangle", color="currentColor", size=13)
        left_ic = icon_svg("alert_triangle", color="#FFFFFF", size=15)
        items_str = " · ".join(
            f"<strong>{html.escape(cat_label(s['category'], lang))}</strong> "
            f"(+{s['change_pct']:.0f}%, +{html.escape(format_vnd(s['diff'], compact=True, lang=lang))})"
            for s in spikes[:3]
        )
        title_txt = html.escape(t("sp_banner_spike_title", lang))
        body_html = items_str
    else:
        cls_mod = "cg-sp-status-stable"
        circle_bg = "#10B981"
        title_col = "#34D399" if is_dark else "#059669"
        pill_cls = "cg-sp-pill-pos"
        pill_lbl = html.escape(t("sp_banner_pos_pill", lang))
        pill_ic = icon_svg("check_circle", color="currentColor", size=13)
        left_ic = (
            '<svg aria-hidden="true" width="15" height="15" viewBox="0 0 24 24" fill="none" '
            'stroke="#FFFFFF" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round">'
            '<polyline points="20 6 9 17 4 12"/></svg>'
        )
        title_txt = html.escape(t("sp_banner_stable_title", lang))
        body_html = html.escape(t("sp_banner_stable_body", lang))

    st.markdown(
        f'<div class="cg-sp-status-banner {cls_mod}" role="status">'
        f'<div class="cg-sp-status-left">'
        f'<span class="cg-sp-status-circle" style="background:{circle_bg};">{left_ic}</span>'
        f'<div class="cg-sp-status-lines">'
        f'<div class="cg-sp-status-title" style="color:{title_col};">{title_txt}</div>'
        f'<div class="cg-sp-status-body">{body_html}</div>'
        f'</div>'
        f'</div>'
        f'<span class="cg-sp-status-pill {pill_cls}">{pill_ic}<span>{pill_lbl}</span></span>'
        f'</div>',
        unsafe_allow_html=True,
    )


def _render_empty_box(title: str, subtitle: str, icon_name: str = "chart_empty", theme_mode: str = "light", compact: bool = False) -> None:
    p = get_palette(theme_mode)
    svg = icon_svg(icon_name, color=p["primary"], size=18)
    cls_extra = " cg-sp-empty-compact" if compact else ""
    sub_html = f'<div class="cg-sp-empty-sub">{html.escape(subtitle)}</div>' if subtitle else ""
    ic_html = "" if compact else f'<span class="cg-sp-empty-icon">{svg}</span>'
    st.markdown(
        f'<div class="cg-sp-empty-box{cls_extra}">'
        f'{ic_html}'
        f'<div class="cg-sp-empty-title">{html.escape(title)}</div>'
        f'{sub_html}'
        f'</div>',
        unsafe_allow_html=True,
    )


def _clear_sp_cat_filter() -> None:
    st.session_state["sp_selected_cat"] = None


def _render_category_donut_card(
    active_bd: pd.DataFrame,
    total_expense: float,
    selected_month: str,
    theme_mode: str,
    lang: str,
) -> None:
    p = get_palette(theme_mode)
    n_cats = int(len(active_bd))
    title_str = t("sp_donut_title_tpl", lang).format(n=n_cats)

    with st.container(border=True):
        render_section_header(
            title_str,
            t("sp_donut_sub", lang),
            icon_name="pie_chart",
            theme_mode=theme_mode,
        )
        if active_bd.empty:
            _render_empty_box(
                t("sp_anom_empty", lang),
                t("sp_empty_all", lang),
                icon_name="pie_chart",
                theme_mode=theme_mode,
            )
            return

        raw_cats = [str(c) for c in active_bd["category"].tolist()]
        sel_cat = st.session_state.get("sp_selected_cat")
        if sel_cat not in raw_cats:
            sel_cat = None
            st.session_state["sp_selected_cat"] = None

        donut_key = f"sp_donut_chart_{selected_month}_{lang}_{theme_mode}"
        fig_donut = build_clean_donut_figure(
            active_bd,
            total_expense,
            height=248,
            theme_mode=theme_mode,
            lang=lang,
            selected_category=sel_cat,
        )
        donut_event = st.plotly_chart(
            fig_donut,
            theme=None,
            config={"displayModeBar": False},
            key=donut_key,
            on_select="rerun",
            selection_mode="points",
        )

        # Sync Plotly Donut slice click cleanly (no cluttered extra pills row by default)
        pts = []
        if donut_event and isinstance(donut_event, dict):
            pts = donut_event.get("selection", {}).get("points", []) or []
        elif donut_event and hasattr(donut_event, "selection"):
            pts = getattr(donut_event.selection, "points", []) or []

        sig_key = f"_prev_donut_pts_{donut_key}"
        cur_pts_sig = repr(pts)
        if st.session_state.get(sig_key) != cur_pts_sig:
            st.session_state[sig_key] = cur_pts_sig
            if pts:
                pt0 = pts[0]
                clicked_cat = None
                cd = pt0.get("customdata") if isinstance(pt0, dict) else getattr(pt0, "customdata", None)
                if isinstance(cd, (list, tuple)) and cd:
                    clicked_cat = str(cd[0])
                else:
                    p_idx = pt0.get("point_index", pt0.get("point_number")) if isinstance(pt0, dict) else getattr(pt0, "point_index", None)
                    if p_idx is not None and 0 <= int(p_idx) < len(raw_cats):
                        clicked_cat = raw_cats[int(p_idx)]
                if clicked_cat in raw_cats:
                    st.session_state["sp_selected_cat"] = None if clicked_cat == sel_cat else clicked_cat
                    st.rerun()

        # Only show slim active filter bar when a slice is actively selected
        if sel_cat:
            f_c1, f_c2 = st.columns([3.8, 1.3], vertical_alignment="center")
            with f_c1:
                c_hex = category_color(sel_cat)
                st.markdown(
                    f"<div style='font-size:0.8rem;color:{p['ink_secondary']};'>"
                    f"{html.escape(t('sp_filter_hint', lang))} "
                    f"<span class='cg-sp-cat-dot' style='background:{c_hex};margin-left:4px;'></span>"
                    f"<strong>{html.escape(cat_label(sel_cat, lang))}</strong></div>",
                    unsafe_allow_html=True,
                )
            with f_c2:
                st.button(
                    t("sp_clear_cat_filter", lang),
                    icon=":material/close:",
                    key="sp_btn_clear_cat",
                    on_click=_clear_sp_cat_filter,
                    width="stretch",
                )

        display_bd = active_bd.loc[active_bd["category"] == sel_cat] if sel_cat else active_bd
        h_cat = html.escape(t("sp_tbl_cat", lang))
        h_cnt = html.escape(t("sp_tbl_cnt", lang))
        h_tot = html.escape(t("sp_tbl_tot", lang))
        h_shr = html.escape(t("sp_tbl_shr", lang))
        h_mom = html.escape(t("mom_col", lang))

        cat_rows_html: list[str] = []
        for _, br in display_bd.iterrows():
            c_raw = str(br["category"])
            c_dot = category_color(c_raw)
            c_lbl = html.escape(cat_label(c_raw, lang))
            cnt_i = int(br["tx_count"])
            tot_s = html.escape(format_vnd(br["amount"]))
            shr_s = f"{float(br['share_pct']):.1f}%"
            chg_v = br["change_pct"]
            if pd.notna(chg_v):
                chg_s = f"{float(chg_v):+.0f}%"
                chg_col = p["danger"] if float(chg_v) >= 20 else (p["success"] if float(chg_v) < 0 else p["muted"])
            else:
                chg_s = "—"
                chg_col = p["muted"]
            row_cls = " class='cg-sp-row-active'" if (sel_cat and c_raw == sel_cat) else ""
            cat_rows_html.append(
                f"<tr{row_cls}>"
                f"<td style='white-space:nowrap;font-weight:500;'><span class='cg-sp-cat-dot' style='background:{c_dot};'></span>{c_lbl}</td>"
                f"<td class='ml-num' style='text-align:right;color:{p['muted']};'>{cnt_i}</td>"
                f"<td class='ml-num' style='text-align:right;font-weight:600;'>{tot_s}</td>"
                f"<td class='ml-num' style='text-align:right;color:{p['ink_secondary']};'>{shr_s}</td>"
                f"<td class='ml-num' style='text-align:right;font-weight:600;color:{chg_col};'>{chg_s}</td>"
                f"</tr>"
            )

        st.markdown(
            f"<div class='cg-sp-table-wrap'><table class='cg-sp-table'>"
            f"<thead><tr><th>{h_cat}</th><th style='text-align:right;'>{h_cnt}</th>"
            f"<th style='text-align:right;'>{h_tot}</th><th style='text-align:right;'>{h_shr}</th>"
            f"<th style='text-align:right;'>{h_mom}</th></tr></thead>"
            f"<tbody>{''.join(cat_rows_html)}</tbody></table></div>",
            unsafe_allow_html=True,
        )


def _render_category_trend_card(
    active_bd: pd.DataFrame,
    tr_df: pd.DataFrame,
    theme_mode: str,
    lang: str,
) -> None:
    p = get_palette(theme_mode)
    is_dark = str(theme_mode).lower() == "dark"
    months, series_map = build_continuous_monthly_trend(tr_df)
    has_multi_months = len(months) >= 2 and bool(series_map)

    with st.container(border=True):
        st.markdown('<span class="cg-sp-marker cg-sp-trend-card-marker"></span>', unsafe_allow_html=True)
        render_section_header(
            t("sp_trend_title", lang),
            t("sp_trend_sub", lang),
            icon_name="trending_up",
            theme_mode=theme_mode,
        )

        # Case 1: < 2 months of expense data -> clean Empty State (no broken floating dots)
        if not has_multi_months:
            _render_empty_box(
                t("sp_trend_empty_1m_title", lang),
                t("sp_trend_empty_1m_sub", lang),
                icon_name="chart_empty",
                theme_mode=theme_mode,
            )
            return

        # Case 2: >= 2 months -> Two-tone Brand Pink Grouped Bars (`So với tháng trước`) | Spline Lines (`Xu hướng nhiều tháng`)
        m_opt1_lbl = t("mom_col", lang)
        m_opt2_lbl = t("sp_trend_multi", lang)
        has_prev_period = not active_bd.empty and float(active_bd["prev_amount"].sum()) > 0
        tr_codes = ["mom", "multi"]
        if st.session_state.get("sp_trend_mode_code") not in tr_codes:
            st.session_state["sp_trend_mode_code"] = "mom" if has_prev_period else "multi"
        tr_key = f"sp_trend_mode_{lang}"
        if st.session_state.get(tr_key) not in tr_codes:
            st.session_state[tr_key] = st.session_state["sp_trend_mode_code"]

        def _sync_sp_trend() -> None:
            v = st.session_state.get(tr_key)
            if v in tr_codes:
                st.session_state["sp_trend_mode_code"] = v

        t_view = (
            st.segmented_control(
                "sp_trend_mode",
                options=tr_codes,
                format_func=lambda k: m_opt1_lbl if k == "mom" else m_opt2_lbl,
                label_visibility="collapsed",
                key=tr_key,
                on_change=_sync_sp_trend,
            )
            or st.session_state["sp_trend_mode_code"]
        )
        st.session_state["sp_trend_mode_code"] = t_view

        if t_view == "mom":
            if not has_prev_period:
                _render_empty_box(
                    t("sp_trend_empty_prev_title", lang),
                    t("sp_trend_empty_prev_sub", lang),
                    icon_name="calendar",
                    theme_mode=theme_mode,
                )
                return

            xl = [cat_label(str(c), lang) for c in active_bd["category"]]
            prev_lbl = t("sp_trend_prev_bar", lang)
            cur_lbl = t("sp_trend_cur_bar", lang)
            prev_cd = [format_vnd(v) for v in active_bd["prev_amount"]]
            cur_cd = [
                [
                    format_vnd(v),
                    f"{float(chg):+.0f}%" if pd.notna(chg) else "—",
                ]
                for v, chg in zip(active_bd["amount"], active_bd["change_pct"])
            ]

            prev_pink = "#F48FB1" if not is_dark else "#F9A8D4"
            cur_magenta = "#C2185B" if not is_dark else "#EC4899"
            spike_red = "#DC2626" if not is_dark else "#EF4444"
            cur_bar_colors = [
                spike_red if (pd.notna(chg) and float(chg) >= 20.0) else cur_magenta
                for chg in active_bd["change_pct"]
            ]

            fig_m = go.Figure()
            fig_m.add_trace(
                go.Bar(
                    name=prev_lbl,
                    x=xl,
                    y=active_bd["prev_amount"],
                    customdata=prev_cd,
                    marker=dict(color=prev_pink, cornerradius=5),
                    hovertemplate=f"<b>%{{x}}</b><br>{html.escape(prev_lbl)}: %{{customdata}}<extra></extra>",
                )
            )
            fig_m.add_trace(
                go.Bar(
                    name=cur_lbl,
                    x=xl,
                    y=active_bd["amount"],
                    customdata=cur_cd,
                    marker=dict(color=cur_bar_colors, cornerradius=5),
                    hovertemplate=(
                        f"<b>%{{x}}</b><br>{html.escape(cur_lbl)}: %{{customdata[0]}}"
                        f"<br>{html.escape(m_opt1_lbl)}: %{{customdata[1]}}<extra></extra>"
                    ),
                )
            )
            fig_m.update_layout(barmode="group", bargap=0.34, bargroupgap=0.10)
            apply_plotly_theme(fig_m, height=388, show_legend=True, theme_mode=theme_mode)
            fig_m.update_layout(
                margin=dict(l=60, r=14, t=32, b=32),
                legend=dict(
                    orientation="h",
                    yanchor="bottom",
                    y=1.03,
                    xanchor="right",
                    x=1.0,
                    font=dict(size=11.5, color=p["ink_secondary"]),
                ),
            )
            apply_vnd_axis(fig_m, list(active_bd["prev_amount"]) + list(active_bd["amount"]), axis="y", lang=lang)
            st.plotly_chart(fig_m, theme=None, config={"displayModeBar": False})
        else:
            x_labels = [format_year_month_short(ym, lang=lang) for ym in months]
            fig_l = go.Figure()
            all_y_vals: list[float] = []
            for cat, y_vals in series_map.items():
                all_y_vals.extend(y_vals)
                c_name = cat_label(cat, lang)
                c_col = category_color(cat)
                cd_vals = [format_vnd(v) for v in y_vals]
                fig_l.add_trace(
                    go.Scatter(
                        x=x_labels,
                        y=y_vals,
                        customdata=cd_vals,
                        mode="lines+markers",
                        name=c_name,
                        line=dict(color=c_col, width=2.5, shape="spline", smoothing=0.75),
                        marker=dict(color=c_col, size=6.5, line=dict(color=p["surface"], width=1.5)),
                        hovertemplate=f"<b>{html.escape(c_name)}</b> · %{{x}}<br>%{{customdata}}<extra></extra>",
                    )
                )
            apply_plotly_theme(fig_l, height=388, show_legend=True, theme_mode=theme_mode)
            fig_l.update_layout(
                margin=dict(l=60, r=14, t=36, b=32),
                hovermode="x unified",
            )
            apply_vnd_axis(fig_l, all_y_vals, axis="y", lang=lang)
            st.plotly_chart(fig_l, theme=None, config={"displayModeBar": False})


def _render_anomalies_blush_card(
    anomalies_df: pd.DataFrame,
    cur_exp_df: pd.DataFrame,
    user: dict | None,
    theme_mode: str,
    lang: str,
) -> None:
    """Bottom-Left (~50% width): Soft blush card containing white inline anomaly action rows."""
    p = get_palette(theme_mode)
    items = attach_anomaly_identities(anomalies_df, cur_exp_df)

    if user:
        ignored_set = get_ignored_anomalies(int(user["id"]))
    else:
        ignored_set = set(st.session_state.get("guest_ignored_anomalies", []))

    def _save_ignored(updated: set[str]) -> None:
        if user:
            set_ignored_anomalies(int(user["id"]), updated)
        else:
            st.session_state["guest_ignored_anomalies"] = sorted(updated)

    total_cnt = len(items)
    ignored_in_period = [it for it in items if it["anom_key"] in ignored_set]
    active_in_period = [it for it in items if it["anom_key"] not in ignored_set]

    with st.container(border=True):
        st.markdown('<span class="cg-sp-marker cg-sp-anom-outer-marker"></span>', unsafe_allow_html=True)

        f_all_key, f_act_key, f_ign_key = "all", "active", "ignored"
        filter_labels = {
            f_act_key: f"{t('sp_anom_filter_active', lang)} ({len(active_in_period)})",
            f_all_key: f"{t('sp_anom_filter_all', lang)} ({total_cnt})",
            f_ign_key: f"{t('sp_anom_filter_ignored', lang)} ({len(ignored_in_period)})",
        }

        if total_cnt > 0 and len(ignored_in_period) > 0:
            h_left, h_right = st.columns([2.1, 1.4], vertical_alignment="center")
            with h_left:
                ic_warn = icon_svg("alert_triangle", color=p["warning"], size=16)
                st.markdown(
                    f'<div style="margin-bottom:6px;"><div class="ml-card-title">{ic_warn}<span>{html.escape(t("sp_anom_title", lang))}</span></div></div>',
                    unsafe_allow_html=True,
                )
            with h_right:
                if st.session_state.get("sp_anom_filter_mode") not in filter_labels:
                    st.session_state["sp_anom_filter_mode"] = f_act_key
                anom_mode = (
                    st.segmented_control(
                        "sp_anom_filter_mode",
                        options=[f_act_key, f_all_key, f_ign_key],
                        format_func=lambda k: filter_labels[k],
                        label_visibility="collapsed",
                        key="sp_anom_filter_mode",
                    )
                    or f_act_key
                )
        else:
            ic_warn = icon_svg("alert_triangle", color=p["warning"], size=16)
            st.markdown(
                f'<div style="margin-bottom:6px;"><div class="ml-card-title">{ic_warn}<span>{html.escape(t("sp_anom_title", lang))}</span></div></div>',
                unsafe_allow_html=True,
            )
            anom_mode = f_act_key
            st.session_state["sp_anom_filter_mode"] = f_act_key

        # Inline quick Undo bar immediately after ignoring an anomaly
        last_ign = st.session_state.get("sp_last_ignored_anom")
        if isinstance(last_ign, dict) and last_ign.get("key") in ignored_set:
            u_c1, u_c2 = st.columns([3.4, 1.15], vertical_alignment="center")
            with u_c1:
                st.caption(f"{t('sp_anom_undo_banner', lang)} **{last_ign.get('desc', '')}**")
            with u_c2:
                if st.button(
                    t("sp_anom_undo", lang),
                    icon=":material/undo:",
                    key="sp_anom_quick_undo_btn",
                    width="stretch",
                ):
                    ignored_set.discard(str(last_ign["key"]))
                    _save_ignored(ignored_set)
                    st.session_state.pop("sp_last_ignored_anom", None)
                    st.toast(t("sp_anom_undone_toast", lang), icon=":material/undo:")
                    st.rerun()

        if total_cnt == 0:
            _render_empty_box(
                t("sp_anom_empty", lang),
                "",
                icon_name="check_circle",
                theme_mode=theme_mode,
                compact=True,
            )
            return

        visible_items = (
            active_in_period if anom_mode == f_act_key else (ignored_in_period if anom_mode == f_ign_key else items)
        )
        if not visible_items:
            empty_msg = t("sp_anom_empty_active", lang) if anom_mode == f_act_key else t("sp_anom_empty_ignored", lang)
            _render_empty_box(empty_msg, "", icon_name="check_circle", theme_mode=theme_mode, compact=True)
            return

        anom_pop_ver = int(st.session_state.get("_sp_anom_pop_ver", 0))
        for idx, it in enumerate(visible_items):
            a_key = str(it["anom_key"])
            tx_id = it["tx_id"]
            is_ignored = a_key in ignored_set
            cat_raw = str(it["category"])
            cat_lbl = html.escape(cat_label(cat_raw, lang))
            raw_dt = format_date(it["date"])
            short_dt = raw_dt[:5] if len(raw_dt) >= 10 and raw_dt[2] == "/" and raw_dt[5] == "/" else raw_dt
            dt_str = html.escape(short_dt)
            full_dt_str = html.escape(raw_dt)
            amt_str = html.escape(format_vnd(it["amount"]))
            ratio_str = html.escape(t("sp_anom_ratio_tpl", lang).format(r=f"{it['ratio']:.1f}"))
            if str(lang or "vi").strip().lower() == "en":
                raw_reason = f"{it['ratio']:.1f}x higher than {cat_label(cat_raw, 'en')} average"
            else:
                raw_reason = f"Cao gấp {it['ratio']:.1f} lần mức trung bình nhóm {cat_label(cat_raw, 'vi')}"
            reason_str = html.escape(raw_reason)
            sub_parts = [p_s for p_s in (dt_str, cat_lbl, reason_str) if p_s]
            sub_line = " · ".join(sub_parts)
            full_sub_line = " · ".join([p_s for p_s in (full_dt_str, cat_lbl, reason_str) if p_s])
            row_ic = icon_svg("sliders", color=p["primary"], size=14)
            ign_tag = (
                f' <span class="ml-pill ml-pill-neutral">{html.escape(t("sp_anom_ignored_tag", lang))}</span>'
                if is_ignored
                else ""
            )

            with st.container(border=True):
                st.markdown('<span class="cg-sp-marker cg-sp-anom-row-marker"></span>', unsafe_allow_html=True)
                c_main, c_cat_act, c_ign_act = st.columns([3.30, 1.95, 1.15], gap="small", vertical_alignment="center")
                with c_main:
                    st.markdown(
                        f'<div class="cg-sp-anom-inline">'
                        f'<div style="display:flex;align-items:center;gap:8px;min-width:0;flex:1;">'
                        f'<span class="cg-sp-anom-icon-box">{row_ic}</span>'
                        f'<div style="min-width:0;flex:1;" title="{html.escape(it["description"])}">'
                        f'<div style="font-weight:700;font-size:0.85rem;color:{p["ink"]};overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">'
                        f'{html.escape(it["description"])}{ign_tag}</div>'
                        f'<div style="font-size:0.73rem;color:{p["muted"]};margin-top:2px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;" title="{full_sub_line}">'
                        f'{sub_line}</div>'
                        f'</div>'
                        f'</div>'
                        f'<div style="text-align:right;flex-shrink:0;">'
                        f'<div class="ml-num" style="font-weight:700;font-size:0.86rem;color:{p["ink"]};">{amt_str}</div>'
                        f'<span class="ml-pill ml-pill-danger" style="margin-top:2px;font-size:0.67rem;">{ratio_str}</span>'
                        f'</div>'
                        f'</div>',
                        unsafe_allow_html=True,
                    )

                with c_cat_act:
                    with st.popover(
                        t("sp_anom_change_cat", lang),
                        width="stretch",
                        key=f"sp_anom_pop_{a_key}_{idx}_{anom_pop_ver}",
                    ):
                        cat_options = list(EXPENSE_CATEGORIES)
                        if cat_raw not in cat_options:
                            cat_options.append(cat_raw)
                        with st.form(f"sp_anom_cat_form_{a_key}_{idx}_{anom_pop_ver}"):
                            chosen_cat = st.selectbox(
                                t("sp_fixed_cat_lbl", lang),
                                options=cat_options,
                                index=cat_options.index(cat_raw),
                                format_func=lambda c: cat_label(c, lang),
                                key=f"sp_anom_sel_{a_key}_{idx}_{anom_pop_ver}",
                            )
                            sub_cat = st.form_submit_button(
                                t("sp_anom_save_cat", lang),
                                icon=":material/check:",
                                type="primary",
                                width="stretch",
                            )
                        if sub_cat:
                            if user and tx_id is not None:
                                with st.spinner("..."):
                                    ok = update_transaction_category(
                                        tx_id=int(tx_id),
                                        user_id=int(user["id"]),
                                        new_category=chosen_cat,
                                    )
                                if ok:
                                    st.session_state["_sp_anom_pop_ver"] = anom_pop_ver + 1
                                    st.session_state["force_reload_db"] = True
                                    st.toast(t("sp_anom_cat_saved_toast", lang), icon=":material/check_circle:")
                                    st.rerun()
                                else:
                                    st.error(t("sp_anom_cat_err_toast", lang))
                            else:
                                st.error(t("sp_anom_cat_err_toast", lang))

                with c_ign_act:
                    if is_ignored:
                        if st.button(
                            t("sp_anom_undo", lang),
                            icon=":material/undo:",
                            key=f"sp_anom_undo_{a_key}_{idx}",
                            width="stretch",
                        ):
                            ignored_set.discard(a_key)
                            _save_ignored(ignored_set)
                            if isinstance(last_ign, dict) and last_ign.get("key") == a_key:
                                st.session_state.pop("sp_last_ignored_anom", None)
                            st.toast(t("sp_anom_undone_toast", lang), icon=":material/undo:")
                            st.rerun()
                    else:
                        if st.button(
                            t("sp_anom_ignore", lang),
                            icon=":material/visibility_off:",
                            key=f"sp_anom_ign_{a_key}_{idx}",
                            width="stretch",
                        ):
                            ignored_set.add(a_key)
                            _save_ignored(ignored_set)
                            st.session_state["sp_last_ignored_anom"] = {
                                "key": a_key,
                                "desc": it["description"],
                            }
                            st.toast(t("sp_anom_ignored_toast", lang), icon=":material/visibility_off:")
                            st.rerun()


def _toggle_micro_open() -> None:
    st.session_state["sp_micro_open"] = not bool(st.session_state.get("sp_micro_open", True))


def _toggle_add_fixed_form() -> None:
    st.session_state["sp_show_add_fixed_form"] = not bool(st.session_state.get("sp_show_add_fixed_form", False))


def _toggle_add_finc_form() -> None:
    st.session_state["sp_show_add_finc_form"] = not bool(st.session_state.get("sp_show_add_finc_form", False))


def _render_micro_spending_compact_card(
    micro: dict[str, Any],
    micro_tx_df: pd.DataFrame,
    selected_month: str,
    theme_mode: str,
    lang: str,
) -> None:
    """Bottom-Left (50% width): Frequent micro-spending summary + habit chips + default 5-row table."""
    p = get_palette(theme_mode)
    cnt = int(micro.get("count", 0))
    tot = float(micro.get("total", 0.0))
    shr = float(micro.get("share_pct", 0.0))
    avg_val = (tot / cnt) if cnt > 0 else 0.0
    is_open = bool(st.session_state.get("sp_micro_open", True))

    with st.container(border=True):
        st.markdown('<span class="cg-sp-marker cg-sp-compact-card-marker"></span>', unsafe_allow_html=True)
        render_section_header(
            t("sp_micro_title", lang),
            "",
            icon_name="repeat",
            theme_mode=theme_mode,
        )

        if cnt > 0:
            tx_cnt_lbl = fmt_count_unit(cnt, "giao dịch", "transaction", "transactions", lang=lang)
            sub_txt = (
                f"{tx_cnt_lbl} • ~{shr:.1f}% of spend"
                if str(lang or "vi").lower() == "en"
                else f"{tx_cnt_lbl} • ~{shr:.1f}% tổng chi"
            )
        else:
            sub_txt = t("sp_micro_empty", lang)
        avg_tip = f"{t('sp_micro_kpi_avg', lang)}: {format_vnd(avg_val)}" if cnt > 0 else ""
        avg_pill = (
            f' <span class="ml-pill ml-pill-neutral" style="margin-left:6px;">{html.escape(avg_tip)}</span>'
            if avg_tip
            else ""
        )

        c_sum, c_chev = st.columns([3.85, 1.05], gap="small", vertical_alignment="center")
        with c_sum:
            st.markdown(
                f'<div style="min-width:0;" title="{html.escape(avg_tip)}">'
                f'<div class="cg-sp-big-num">{html.escape(format_vnd(tot))}</div>'
                f'<div class="cg-sp-sub-meta" style="display:flex;align-items:center;flex-wrap:wrap;gap:4px;">'
                f'<span>{html.escape(sub_txt)}</span>{avg_pill}</div>'
                f'</div>',
                unsafe_allow_html=True,
            )
        with c_chev:
            st.markdown('<span class="cg-sp-marker cg-sp-chevron-marker"></span>', unsafe_allow_html=True)
            chev_icon = ":material/keyboard_arrow_up:" if is_open else ":material/keyboard_arrow_down:"
            st.button(
                "",
                icon=chev_icon,
                help=t("sp_micro_toggle_help", lang),
                key=f"sp_micro_toggle_btn_{selected_month}",
                disabled=(cnt == 0),
                on_click=_toggle_micro_open,
            )

        if cnt > 0:
            hdf = micro.get("top_habits", pd.DataFrame())
            if hdf is not None and not hdf.empty:
                chips_html = "".join(
                    f'<span class="cg-sp-habit-pill">'
                    f'<strong>{html.escape(habit_label(str(hr["habit_group"]), lang))}</strong>'
                    f'<span>· {int(hr["tx_count"])}x</span>'
                    f'</span>'
                    for _, hr in hdf.head(4).iterrows()
                )
                st.markdown(f'<div class="cg-sp-habit-strip">{chips_html}</div>', unsafe_allow_html=True)

        if is_open and cnt > 0 and not micro_tx_df.empty:
            limit_key = f"sp_micro_limit_{selected_month}"
            cur_limit = int(st.session_state.get(limit_key, 5))
            shown_df = micro_tx_df.iloc[:cur_limit]
            h_dt = "Ngày" if lang == "vi" else "Date"
            h_ds = "Giao dịch" if lang == "vi" else "Transaction"
            h_am = "Số tiền" if lang == "vi" else "Amount"

            tx_rows_html: list[str] = []
            for _, mr in shown_df.iterrows():
                c_raw = str(mr["category"])
                c_col = category_color(c_raw)
                desc_txt = str(mr["description"])
                cat_txt = cat_label(c_raw, lang)
                tx_rows_html.append(
                    f"<tr>"
                    f"<td style='width:92px;white-space:nowrap;color:{p['muted']};'>{html.escape(format_date(mr['date']))}</td>"
                    f"<td style='font-weight:500;' title='{html.escape(desc_txt)} ({html.escape(cat_txt)})'>"
                    f"<span class='cg-sp-cat-dot' style='background:{c_col};'></span>{html.escape(desc_txt)}</td>"
                    f"<td class='ml-num' style='width:108px;text-align:right;font-weight:600;white-space:nowrap;'>{html.escape(format_vnd(mr['amount']))}</td>"
                    f"</tr>"
                )

            st.markdown(
                f"<div class='cg-sp-table-wrap'><table class='cg-sp-table'>"
                f"<thead><tr><th style='width:92px;'>{h_dt}</th><th>{h_ds}</th><th style='width:108px;text-align:right;'>{h_am}</th></tr></thead>"
                f"<tbody>{''.join(tx_rows_html)}</tbody></table></div>",
                unsafe_allow_html=True,
            )

            remaining = len(micro_tx_df) - len(shown_df)
            if remaining > 0 or cur_limit > 5:
                st.markdown("<div style='height:8px;'></div>", unsafe_allow_html=True)
                b_more, b_less = st.columns(2, gap="small")
                with b_more:
                    if remaining > 0 and st.button(
                        t("sp_micro_show_more", lang).format(rem=remaining),
                        key=f"sp_micro_more_{selected_month}",
                        width="stretch",
                    ):
                        st.session_state[limit_key] = cur_limit + 10
                        st.rerun()
                with b_less:
                    if cur_limit > 5 and st.button(
                        t("sp_micro_collapse_list", lang),
                        key=f"sp_micro_less_{selected_month}",
                        width="stretch",
                    ):
                        st.session_state[limit_key] = 5
                        st.rerun()


def _render_fixed_expense_inline_form(user: dict, lang: str, key_suffix: str = "hdr") -> None:
    ver = int(st.session_state.get("sp_add_fix_ver", 0))
    with st.form(f"add_fixed_expense_form_{key_suffix}_{ver}", clear_on_submit=False):
        f_name = st.text_input(
            t("sp_fixed_name_lbl", lang),
            placeholder=t("sp_fixed_name_ph", lang),
            key=f"sp_add_fix_name_{key_suffix}_{ver}",
        )
        fc1, fc2 = st.columns(2)
        with fc1:
            f_amt_raw = st.text_input(
                t("sp_fixed_amt_lbl", lang),
                value="500.000" if lang == "vi" else "500,000",
                key=f"sp_add_fix_amt_{key_suffix}_{ver}",
            )
        with fc2:
            f_day = st.number_input(
                t("sp_fixed_day_lbl", lang),
                min_value=1,
                max_value=31,
                value=5,
                step=1,
                key=f"sp_add_fix_day_{key_suffix}_{ver}",
            )
        f_cat = st.selectbox(
            t("sp_fixed_cat_lbl", lang),
            options=EXPENSE_CATEGORIES,
            index=EXPENSE_CATEGORIES.index("Bills"),
            format_func=lambda c: cat_label(c, lang),
            key=f"sp_add_fix_cat_{key_suffix}_{ver}",
        )
        b_save, b_cancel = st.columns([1.4, 0.9], gap="small")
        with b_save:
            add_btn = st.form_submit_button(
                t("sp_fixed_save_add", lang),
                icon=":material/add:",
                type="primary",
                width="stretch",
            )
        with b_cancel:
            cancel_btn = st.form_submit_button(
                t("del_cancel_btn", lang),
                width="stretch",
            )
    if cancel_btn:
        st.session_state["sp_show_add_fixed_form"] = False
        st.rerun()
    if add_btn:
        if st.session_state.get("_consumed_add_fix_ver") == ver:
            st.session_state["sp_show_add_fixed_form"] = False
            st.rerun()
        name_clean = str(f_name or "").strip()
        amt_val, amt_err = parse_strict_vnd_input(
            f_amt_raw,
            min_val=1_000.0,
            max_val=200_000_000.0,
            lang=lang,
            label_vi="Số tiền khoản chi cố định",
            label_en="Fixed expense amount",
        )
        day_val = int(f_day)
        if not name_clean:
            st.error(t("sp_fixed_name_err", lang))
        elif amt_err or amt_val is None:
            st.error(amt_err or t("sp_fixed_amt_err", lang))
        elif day_val < 1 or day_val > 31:
            st.error("Ngày thanh toán phải từ 1 đến 31." if lang == "vi" else "Due day must be between 1 and 31.")
        else:
            sig = (int(user["id"]), name_clean, round(amt_val, 2), str(f_cat), day_val)
            prev_sub = st.session_state.get("_last_add_fix_sig")
            now_ts = time.monotonic()
            if prev_sub and prev_sub[0] == sig and (now_ts - float(prev_sub[1])) < 2.5:
                st.session_state["sp_show_add_fixed_form"] = False
                st.rerun()
            st.session_state["_consumed_add_fix_ver"] = ver
            st.session_state["_last_add_fix_sig"] = (sig, now_ts)
            st.session_state["sp_add_fix_ver"] = ver + 1
            insert_fixed_expense(
                user_id=user["id"],
                name=name_clean,
                amount=amt_val,
                category=f_cat,
                due_day=day_val,
            )
            st.session_state["sp_show_add_fixed_form"] = False
            st.toast(f"{t('sp_fixed_added_toast', lang)} ({name_clean})", icon=":material/check_circle:")
            st.rerun()


def _render_fixed_expenses_section(
    user: dict | None,
    recurring_df: pd.DataFrame,
    recurring_monthly_total: float,
    theme_mode: str,
    lang: str,
) -> None:
    """Compact summary card + soft pink pill CTA + inline Edit/Delete confirmation."""
    p = get_palette(theme_mode)
    annual_est = float(recurring_monthly_total) * 12.0
    n_items = int(len(recurring_df)) if recurring_df is not None else 0
    annual_str = format_vnd(annual_est, compact=(annual_est > 0), lang=lang)
    items_lbl = fmt_count_unit(n_items, "khoản", "item", "items", lang=lang)
    sub_meta = (
        f"{items_lbl} • ~{annual_str}/{t('sp_per_yr', lang)}"
        if n_items > 0
        else f"~{annual_str} / {t('sp_per_yr', lang)}"
    )

    with st.container(border=True):
        st.markdown('<span class="cg-sp-marker cg-sp-compact-card-marker"></span>', unsafe_allow_html=True)
        render_section_header(
            t("sp_fixed_title", lang),
            "",
            icon_name="calendar",
            theme_mode=theme_mode,
        )

        disp_monthly = format_vnd(recurring_monthly_total, compact=(recurring_monthly_total >= 10_000_000), lang=lang)
        st.markdown(
            f'<div title="{html.escape(format_vnd(recurring_monthly_total))}">'
            f'<div class="cg-sp-big-num">{html.escape(disp_monthly)}</div>'
            f'<div class="cg-sp-sub-meta" title="{html.escape(sub_meta)}">{html.escape(sub_meta)}</div>'
            f'</div>',
            unsafe_allow_html=True,
        )
        if user:
            st.markdown("<div style='height:6px;'></div>", unsafe_allow_html=True)
            st.markdown('<span class="cg-sp-marker cg-sp-pink-pill-marker"></span>', unsafe_allow_html=True)
            st.button(
                t("sp_fixed_add_cta", lang),
                key="sp_fixed_add_toggle_btn",
                width="content",
                on_click=_toggle_add_fixed_form,
            )
            if st.session_state.get("sp_show_add_fixed_form", False):
                st.markdown("<div style='height:6px;'></div>", unsafe_allow_html=True)
                _render_fixed_expense_inline_form(user, lang, key_suffix="hdr")

        if recurring_df is None or recurring_df.empty:
            if not st.session_state.get("sp_show_add_fixed_form", False):
                _render_empty_box(
                    t("sp_fixed_empty", lang),
                    "",
                    icon_name="calendar",
                    theme_mode=theme_mode,
                    compact=True,
                )
            return

        st.markdown("<div style='height:6px;'></div>", unsafe_allow_html=True)
        per_mo_unit = f"/{t('sp_per_mo', lang)}"
        next_lbl = "Kỳ tới" if lang == "vi" else "Next"
        confirm_del_fix = st.session_state.get("sp_confirm_del_fix_id")
        fix_edit_ver = int(st.session_state.get("_sp_fix_edit_ver", 0))

        for idx, r in recurring_df.iterrows():
            due = format_date(r["next_due_date"])
            is_manual = bool(r.get("is_manual", False))
            fixed_id = r.get("fixed_id")
            cat_raw = str(r["category"])
            cat_col = category_color(cat_raw)
            cat_lbl = html.escape(cat_label(cat_raw, lang))
            day_i = int(r["typical_day"])
            day_lbl = f"Ngày {day_i}" if lang == "vi" else f"Day {day_i}"
            sub_txt = f"{day_lbl} ({next_lbl}: {due})"

            item_card_html = (
                f'<div class="cg-sp-fixed-item">'
                f'<div style="min-width:0;flex:1;">'
                f'<div style="font-weight:600;font-size:0.82rem;color:{p["ink"]};overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">'
                f'{html.escape(str(r["merchant"]))}</div>'
                f'<div style="font-size:0.72rem;color:{p["muted"]};margin-top:2px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">'
                f'<span class="cg-sp-cat-dot" style="background:{cat_col};margin-right:4px;"></span>{cat_lbl} · {html.escape(sub_txt)}</div>'
                f'</div>'
                f'<div class="ml-num" style="font-weight:700;font-size:0.82rem;color:{p["ink"]};flex-shrink:0;">'
                f'{html.escape(format_vnd(r["avg_amount"], compact=True, lang=lang))}{html.escape(per_mo_unit)}</div>'
                f'</div>'
            )

            if is_manual and user and pd.notna(fixed_id):
                fid = int(fixed_id)
                c_item, c_edit, c_del = st.columns([6.0, 0.52, 0.52], gap="small", vertical_alignment="center")
                with c_item:
                    st.markdown(item_card_html, unsafe_allow_html=True)
                with c_edit:
                    st.markdown('<span class="cg-sp-marker cg-sp-mini-act-marker"></span>', unsafe_allow_html=True)
                    with st.popover(
                        "",
                        icon=":material/edit:",
                        help=t("sp_fixed_edit_help", lang),
                        key=f"edit_fix_pop_{fid}_{idx}_{fix_edit_ver}",
                    ):
                        cat_opts = list(EXPENSE_CATEGORIES)
                        if cat_raw not in cat_opts:
                            cat_opts.append(cat_raw)
                        def_e_amt = f"{max(int(round(float(r['avg_amount']))), 1_000):,}".replace(",", "." if lang == "vi" else ",")
                        with st.form(f"edit_fixed_form_{fid}_{idx}_{fix_edit_ver}", clear_on_submit=False):
                            e_name = st.text_input(t("sp_fixed_name_lbl", lang), value=str(r["merchant"]))
                            ec1, ec2 = st.columns(2)
                            with ec1:
                                e_amt_raw = st.text_input(
                                    t("sp_fixed_amt_lbl", lang),
                                    value=def_e_amt,
                                )
                            with ec2:
                                e_day = st.number_input(
                                    t("sp_fixed_day_lbl", lang),
                                    min_value=1,
                                    max_value=31,
                                    value=min(max(day_i, 1), 31),
                                    step=1,
                                )
                            e_cat = st.selectbox(
                                t("sp_fixed_cat_lbl", lang),
                                options=cat_opts,
                                index=cat_opts.index(cat_raw),
                                format_func=lambda c: cat_label(c, lang),
                            )
                            save_edit = st.form_submit_button(
                                t("sp_fixed_save_edit", lang),
                                icon=":material/check:",
                                type="primary",
                                width="stretch",
                            )
                        if save_edit:
                            e_amt, e_amt_err = parse_strict_vnd_input(
                                e_amt_raw,
                                min_val=1_000.0,
                                max_val=200_000_000.0,
                                lang=lang,
                                label_vi="Số tiền khoản chi cố định",
                                label_en="Fixed expense amount",
                            )
                            if not str(e_name or "").strip():
                                st.error(t("sp_fixed_name_err", lang))
                            elif e_amt_err or e_amt is None:
                                st.error(e_amt_err or t("sp_fixed_amt_err", lang))
                            else:
                                update_fixed_expense(
                                    fixed_id=fid,
                                    user_id=user["id"],
                                    name=str(e_name).strip(),
                                    amount=float(e_amt),
                                    category=e_cat,
                                    due_day=int(e_day),
                                )
                                st.session_state["_sp_fix_edit_ver"] = fix_edit_ver + 1
                                st.toast(t("sp_fixed_updated_toast", lang), icon=":material/check_circle:")
                                st.rerun()
                with c_del:
                    st.markdown('<span class="cg-sp-marker cg-sp-mini-act-marker"></span>', unsafe_allow_html=True)
                    if st.button(
                        "",
                        icon=":material/delete:",
                        help=t("sp_fixed_del_help", lang),
                        key=f"del_fix_{fid}_{idx}",
                    ):
                        st.session_state["sp_confirm_del_fix_id"] = None if confirm_del_fix == fid else fid
                        st.session_state.pop("sp_confirm_del_finc_id", None)
                        st.rerun()

                if confirm_del_fix == fid:
                    st.caption(f"{t('sp_fixed_del_confirm_q', lang)} **{r['merchant']}**")
                    df_c1, df_c2, _ = st.columns([1.2, 1.0, 2.8], gap="small")
                    with df_c1:
                        if st.button(
                            t("del_confirm_btn", lang),
                            key=f"del_fix_yes_{fid}_{idx}",
                            type="primary",
                            width="stretch",
                        ):
                            delete_fixed_expense(fid, user_id=user["id"])
                            st.session_state.pop("sp_confirm_del_fix_id", None)
                            st.toast(t("sp_fixed_deleted_toast", lang), icon=":material/delete:")
                            st.rerun()
                    with df_c2:
                        if st.button(
                            t("del_cancel_btn", lang),
                            key=f"del_fix_no_{fid}_{idx}",
                            type="secondary",
                            width="stretch",
                        ):
                            st.session_state.pop("sp_confirm_del_fix_id", None)
                            st.rerun()
            else:
                st.markdown(item_card_html, unsafe_allow_html=True)


def _render_fixed_income_inline_form(user: dict, lang: str, key_suffix: str = "hdr") -> None:
    ver = int(st.session_state.get("sp_add_finc_ver", 0))
    with st.form(f"add_fixed_income_form_{key_suffix}_{ver}", clear_on_submit=False):
        fi_name = st.text_input(
            t("sp_finc_name_lbl", lang),
            placeholder=t("sp_finc_name_ph", lang),
            key=f"sp_add_finc_name_{key_suffix}_{ver}",
        )
        ic1, ic2 = st.columns(2)
        with ic1:
            fi_amt_raw = st.text_input(
                t("sp_finc_amt_lbl", lang),
                value="10.000.000" if lang == "vi" else "10,000,000",
                key=f"sp_add_finc_amt_{key_suffix}_{ver}",
            )
        with ic2:
            fi_day = st.number_input(
                t("sp_finc_day_lbl", lang),
                min_value=1,
                max_value=31,
                value=5,
                step=1,
                key=f"sp_add_finc_day_{key_suffix}_{ver}",
            )
        fi_note = st.text_input(
            t("sp_finc_note_lbl", lang),
            placeholder="Chuyển khoản lương cứng..." if lang == "vi" else "Direct payroll deposit...",
            key=f"sp_add_finc_note_{key_suffix}_{ver}",
        )
        b_save, b_cancel = st.columns([1.4, 0.9], gap="small")
        with b_save:
            add_btn = st.form_submit_button(
                t("sp_finc_save_add", lang),
                icon=":material/add:",
                type="primary",
                width="stretch",
            )
        with b_cancel:
            cancel_btn = st.form_submit_button(
                t("del_cancel_btn", lang),
                width="stretch",
            )
    if cancel_btn:
        st.session_state["sp_show_add_finc_form"] = False
        st.rerun()
    if add_btn:
        if st.session_state.get("_consumed_add_finc_ver") == ver:
            st.session_state["sp_show_add_finc_form"] = False
            st.rerun()
        name_clean = str(fi_name or "").strip()
        amt_val, amt_err = parse_strict_vnd_input(
            fi_amt_raw,
            min_val=10_000.0,
            max_val=10_000_000_000.0,
            lang=lang,
            label_vi="Số tiền khoản thu cố định",
            label_en="Fixed income amount",
        )
        day_val = int(fi_day)
        note_clean = str(fi_note or "").strip()
        if not name_clean:
            st.error(t("sp_finc_name_err", lang))
        elif amt_err or amt_val is None:
            st.error(amt_err or t("sp_finc_amt_err", lang))
        elif day_val < 1 or day_val > 31:
            st.error("Ngày nhận dự kiến phải từ 1 đến 31." if lang == "vi" else "Expected pay day must be between 1 and 31.")
        else:
            sig = (int(user["id"]), name_clean, round(amt_val, 2), day_val, note_clean)
            prev_sub = st.session_state.get("_last_add_finc_sig")
            now_ts = time.monotonic()
            if prev_sub and prev_sub[0] == sig and (now_ts - float(prev_sub[1])) < 2.5:
                st.session_state["sp_show_add_finc_form"] = False
                st.rerun()
            try:
                insert_fixed_income(
                    user_id=int(user["id"]),
                    name=name_clean,
                    amount=amt_val,
                    pay_day=day_val,
                    note=note_clean,
                )
                st.session_state["_consumed_add_finc_ver"] = ver
                st.session_state["_last_add_finc_sig"] = (sig, now_ts)
                st.session_state["sp_add_finc_ver"] = ver + 1
                st.session_state["sp_show_add_finc_form"] = False
                st.toast(f"{t('sp_finc_added_toast', lang)} ({name_clean})", icon=":material/check_circle:")
                st.rerun()
            except ValueError as ve:
                st.error(str(ve))


def _render_fixed_incomes_section(
    user: dict | None,
    cf_summary: dict[str, Any],
    theme_mode: str,
    lang: str,
) -> None:
    """50%-width Fixed Monthly Income card: summary + `+ Thêm khoản thu cố định` + P2 received badges + Edit/Delete confirmation."""
    p = get_palette(theme_mode)
    inc_items: list[dict[str, Any]] = list(cf_summary.get("items") or [])
    inc_total = float(cf_summary.get("fixed_income_total") or 0.0)
    annual_est = float(cf_summary.get("fixed_income_annual") or 0.0)
    n_items = len(inc_items)
    annual_str = format_vnd(annual_est, compact=(annual_est > 0), lang=lang)
    items_lbl = fmt_count_unit(n_items, "khoản", "item", "items", lang=lang)
    sub_meta = (
        f"{items_lbl} • ~{annual_str}/{t('sp_per_yr', lang)}"
        if n_items > 0
        else f"~{annual_str} / {t('sp_per_yr', lang)}"
    )

    with st.container(border=True):
        st.markdown('<span class="cg-sp-marker cg-sp-compact-card-marker"></span>', unsafe_allow_html=True)
        render_section_header(
            t("sp_finc_title", lang),
            t("sp_finc_sub", lang),
            icon_name="wallet",
            theme_mode=theme_mode,
        )

        disp_monthly = format_vnd(inc_total, compact=(inc_total >= 10_000_000), lang=lang)
        st.markdown(
            f'<div title="{html.escape(format_vnd(inc_total))}">'
            f'<div class="cg-sp-big-num" style="color:{p["success"] if inc_total > 0 else p["ink"]};">'
            f'{html.escape(disp_monthly)}</div>'
            f'<div class="cg-sp-sub-meta" title="{html.escape(sub_meta)}">{html.escape(sub_meta)}</div>'
            f'</div>',
            unsafe_allow_html=True,
        )
        if user:
            st.markdown("<div style='height:6px;'></div>", unsafe_allow_html=True)
            st.markdown('<span class="cg-sp-marker cg-sp-green-pill-marker"></span>', unsafe_allow_html=True)
            st.button(
                t("sp_finc_add_cta", lang),
                key="sp_finc_add_toggle_btn",
                width="content",
                on_click=_toggle_add_finc_form,
            )
            if st.session_state.get("sp_show_add_finc_form", False):
                st.markdown("<div style='height:6px;'></div>", unsafe_allow_html=True)
                _render_fixed_income_inline_form(user, lang, key_suffix="hdr")

        if not inc_items:
            if not st.session_state.get("sp_show_add_finc_form", False):
                _render_empty_box(
                    t("sp_finc_empty", lang),
                    "",
                    icon_name="wallet",
                    theme_mode=theme_mode,
                    compact=True,
                )
            return

        st.markdown("<div style='height:6px;'></div>", unsafe_allow_html=True)
        per_mo_unit = f"/{t('sp_per_mo', lang)}"
        next_lbl = "Kỳ tới" if lang == "vi" else "Next"
        confirm_del_finc = st.session_state.get("sp_confirm_del_finc_id")
        finc_edit_ver = int(st.session_state.get("_sp_finc_edit_ver", 0))

        for idx, item in enumerate(inc_items):
            iid = int(item["id"])
            day_i = int(item["pay_day"])
            next_due = format_date(item["next_pay_date"])
            day_lbl = t("sp_finc_day_Badge_tpl", lang).format(d=day_i)
            note_part = f" · {item['note']}" if item.get("note") else ""
            sub_txt = f"{day_lbl} ({next_lbl}: {next_due}){note_part}"

            rec_ok = bool(item.get("received_this_period", False))
            rec_cls = "ml-pill-success" if rec_ok else "ml-pill-neutral"
            rec_txt = t("sp_finc_recv_yes", lang) if rec_ok else t("sp_finc_recv_no", lang)

            item_card_html = (
                f'<div class="cg-sp-fixed-item">'
                f'<div style="min-width:0;flex:1;">'
                f'<div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;">'
                f'<span style="font-weight:600;font-size:0.83rem;color:{p["ink"]};">{html.escape(str(item["name"]))}</span>'
                f'<span class="ml-pill {rec_cls}" style="font-size:0.66rem;padding:1px 7px;">{html.escape(rec_txt)}</span>'
                f'</div>'
                f'<div style="font-size:0.72rem;color:{p["muted"]};margin-top:2px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">'
                f'<span class="cg-sp-cat-dot" style="background:{p["success"]};margin-right:4px;"></span>{html.escape(sub_txt)}</div>'
                f'</div>'
                f'<div class="ml-num" style="font-weight:700;font-size:0.84rem;color:{p["success"]};flex-shrink:0;">'
                f'+{html.escape(format_vnd(item["amount"], compact=True, lang=lang))}{html.escape(per_mo_unit)}</div>'
                f'</div>'
            )

            if user:
                c_item, c_edit, c_del = st.columns([6.0, 0.52, 0.52], gap="small", vertical_alignment="center")
                with c_item:
                    st.markdown(item_card_html, unsafe_allow_html=True)
                with c_edit:
                    st.markdown('<span class="cg-sp-marker cg-sp-mini-act-marker"></span>', unsafe_allow_html=True)
                    with st.popover(
                        "",
                        icon=":material/edit:",
                        help=t("sp_finc_edit_help", lang),
                        key=f"edit_finc_pop_{iid}_{idx}_{finc_edit_ver}",
                    ):
                        def_ei_amt = f"{max(int(round(float(item['amount']))), 10_000):,}".replace(",", "." if lang == "vi" else ",")
                        with st.form(f"edit_finc_form_{iid}_{idx}_{finc_edit_ver}", clear_on_submit=False):
                            e_name = st.text_input(t("sp_finc_name_lbl", lang), value=str(item["name"]))
                            ec1, ec2 = st.columns(2)
                            with ec1:
                                e_amt_raw = st.text_input(
                                    t("sp_finc_amt_lbl", lang),
                                    value=def_ei_amt,
                                )
                            with ec2:
                                e_day = st.number_input(
                                    t("sp_finc_day_lbl", lang),
                                    min_value=1,
                                    max_value=31,
                                    value=min(max(day_i, 1), 31),
                                    step=1,
                                )
                            e_note = st.text_input(t("sp_finc_note_lbl", lang), value=str(item.get("note") or ""))
                            save_edit = st.form_submit_button(
                                t("sp_finc_save_edit", lang),
                                icon=":material/check:",
                                type="primary",
                                width="stretch",
                            )
                        if save_edit:
                            e_amt, e_amt_err = parse_strict_vnd_input(
                                e_amt_raw,
                                min_val=10_000.0,
                                max_val=10_000_000_000.0,
                                lang=lang,
                                label_vi="Số tiền khoản thu cố định",
                                label_en="Fixed income amount",
                            )
                            if not str(e_name or "").strip():
                                st.error(t("sp_finc_name_err", lang))
                            elif e_amt_err or e_amt is None:
                                st.error(e_amt_err or t("sp_finc_amt_err", lang))
                            else:
                                try:
                                    update_fixed_income(
                                        income_id=iid,
                                        user_id=int(user["id"]),
                                        name=str(e_name).strip(),
                                        amount=float(e_amt),
                                        pay_day=int(e_day),
                                        note=str(e_note or "").strip(),
                                    )
                                    st.session_state["_sp_finc_edit_ver"] = finc_edit_ver + 1
                                    st.toast(t("sp_finc_updated_toast", lang), icon=":material/check_circle:")
                                    st.rerun()
                                except ValueError as ve:
                                    st.error(str(ve))
                with c_del:
                    st.markdown('<span class="cg-sp-marker cg-sp-mini-act-marker"></span>', unsafe_allow_html=True)
                    if st.button(
                        "",
                        icon=":material/delete:",
                        help=t("sp_finc_del_help", lang),
                        key=f"del_finc_{iid}_{idx}",
                    ):
                        st.session_state["sp_confirm_del_finc_id"] = None if confirm_del_finc == iid else iid
                        st.session_state.pop("sp_confirm_del_fix_id", None)
                        st.rerun()

                if confirm_del_finc == iid:
                    st.caption(f"{t('sp_finc_del_confirm_q', lang)} **{item['name']}**")
                    di_c1, di_c2, _ = st.columns([1.2, 1.0, 2.8], gap="small")
                    with di_c1:
                        if st.button(
                            t("del_confirm_btn", lang),
                            key=f"del_finc_yes_{iid}_{idx}",
                            type="primary",
                            width="stretch",
                        ):
                            delete_fixed_income(iid, user_id=int(user["id"]))
                            st.session_state.pop("sp_confirm_del_finc_id", None)
                            st.toast(t("sp_finc_deleted_toast", lang), icon=":material/delete:")
                            st.rerun()
                    with di_c2:
                        if st.button(
                            t("del_cancel_btn", lang),
                            key=f"del_finc_no_{iid}_{idx}",
                            type="secondary",
                            width="stretch",
                        ):
                            st.session_state.pop("sp_confirm_del_finc_id", None)
                            st.rerun()
            else:
                st.markdown(item_card_html, unsafe_allow_html=True)


def _render_fixed_cashflow_strip(
    cf_summary: dict[str, Any],
    theme_mode: str,
    lang: str,
) -> None:
    """Full-width Monthly Fixed Cashflow comparison (`Thu cố định − Chi cố định = Còn lại chi tự do`)."""
    p = get_palette(theme_mode)
    inc_tot = float(cf_summary.get("fixed_income_total") or 0.0)
    exp_tot = float(cf_summary.get("fixed_expense_total") or 0.0)
    net_cf = float(cf_summary.get("net_fixed_cashflow") or 0.0)
    ratio_pct = cf_summary.get("expense_to_income_pct")
    band = str(cf_summary.get("ratio_band") or "none")

    net_col = p["success"] if net_cf >= 0 else p["danger"]
    if band == "healthy":
        bar_col = "#10B981"
        pill_cls = "cg-sp-pill-pos"
    elif band == "caution":
        bar_col = "#F59E0B"
        pill_cls = "cg-sp-pill-warn"
    elif band == "high":
        bar_col = "#EF4444"
        pill_cls = "cg-sp-pill-danger"
    else:
        bar_col = p["primary"]
        pill_cls = "ml-pill-neutral"

    with st.container(border=True):
        render_section_header(
            t("sp_cf_strip_title", lang),
            t("sp_cf_strip_sub", lang),
            icon_name="trending_up",
            theme_mode=theme_mode,
        )

        if ratio_pct is not None:
            clamped_w = max(2.0, min(float(ratio_pct), 100.0))
            ratio_html = (
                f'<div style="display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap;">'
                f'<span style="font-size:0.80rem;color:{p["ink_secondary"]};font-weight:600;">{html.escape(t("sp_cf_ratio_lbl", lang))}</span>'
                f'<span class="cg-sp-status-pill {pill_cls}" style="padding:2px 10px;font-size:0.74rem;">{ratio_pct:.1f}%</span>'
                f'</div>'
                f'<div class="cg-sp-cf-track"><div class="cg-sp-cf-fill" style="width:{clamped_w:.1f}%;background:{bar_col};"></div></div>'
            )
        else:
            ratio_html = (
                f'<div style="font-size:0.79rem;color:{p["muted"]};padding-top:2px;">'
                f'{html.escape(t("sp_cf_no_inc_hint", lang))}</div>'
            )

        st.markdown(
            f"""
            <div class="cg-sp-cf-grid">
                <div class="cg-sp-cf-metric">
                    <div class="cg-sp-cf-lbl">{html.escape(t('sp_cf_in_lbl', lang))}</div>
                    <div class="cg-sp-cf-val" style="color:{p['success']};">+{html.escape(format_vnd(inc_tot))}</div>
                </div>
                <div class="cg-sp-cf-metric">
                    <div class="cg-sp-cf-lbl">{html.escape(t('sp_cf_out_lbl', lang))}</div>
                    <div class="cg-sp-cf-val" style="color:{p['warning']};">−{html.escape(format_vnd(exp_tot))}</div>
                </div>
                <div class="cg-sp-cf-metric">
                    <div class="cg-sp-cf-lbl">{html.escape(t('sp_cf_net_lbl', lang))}</div>
                    <div class="cg-sp-cf-val" style="color:{net_col};">{html.escape(format_vnd(net_cf, show_sign=True))}</div>
                </div>
            </div>
            {ratio_html}
            """,
            unsafe_allow_html=True,
        )


# ---------------------------------------------------------------------------
# Main Page Entrypoint (`pages/spending.py:render`)
# ---------------------------------------------------------------------------
def render(
    df: pd.DataFrame,
    selected_month: str,
    monthly_budget: float,
    theme_mode: str = "light",
    lang: str = "vi",
    user: dict | None = None,
) -> None:
    _ = monthly_budget
    p = get_palette(theme_mode)
    _inject_spending_scoped_css(theme_mode)
    period_label = fmt_month_label(selected_month, lang=lang)

    # 1. Clean Synchronized Page Header
    st.markdown(
        f"""
        <div class="cg-sp-head">
            <div>
                <h1 class="ml-page-title" style="margin-bottom:2px;">{html.escape(t('sp_title', lang))} • {html.escape(period_label)}</h1>
                <div class="ml-page-subtitle">{html.escape(t('sp_sub', lang))}</div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    fixed_expenses = load_fixed_expenses(user["id"]) if user else []
    fixed_incomes = load_fixed_incomes(user["id"]) if user else []
    spending = analyze_spending(df, selected_month, fixed_expenses=fixed_expenses)
    cur_period_df = filter_by_month(df, selected_month) if (df is not None and not df.empty) else pd.DataFrame()
    cf_summary = compute_fixed_cashflow_summary(
        fixed_incomes=fixed_incomes,
        recurring_monthly_expense=float(spending["recurring_monthly_total"]),
        period_df=cur_period_df,
        selected_month=selected_month,
    )

    # Empty state when user has zero transactions overall (still allows managing Fixed Income & Fixed Expenses!)
    if df is None or df.empty:
        with st.container(border=True):
            _render_empty_box(
                t("sp_title", lang),
                t("sp_empty_all", lang),
                icon_name="wallet",
                theme_mode=theme_mode,
                compact=True,
            )
            _, cta_col, _ = st.columns([0.3, 0.4, 0.3])
            with cta_col:
                if st.button(
                    t("quick_capture_cta", lang),
                    icon=":material/bolt:",
                    type="primary",
                    key="sp_empty_quick_capture_btn",
                    width="stretch",
                ):
                    open_quick_capture_modal("quick")
                    st.rerun()
        st.markdown("<div style='height:14px;'></div>", unsafe_allow_html=True)
        _render_fixed_cashflow_strip(cf_summary=cf_summary, theme_mode=theme_mode, lang=lang)
        st.markdown("<div style='height:14px;'></div>", unsafe_allow_html=True)
        e_inc_col, e_exp_col = st.columns([1.0, 1.0], gap="medium")
        with e_inc_col:
            _render_fixed_incomes_section(user=user, cf_summary=cf_summary, theme_mode=theme_mode, lang=lang)
        with e_exp_col:
            _render_fixed_expenses_section(
                user=user,
                recurring_df=spending["recurring"],
                recurring_monthly_total=float(spending["recurring_monthly_total"]),
                theme_mode=theme_mode,
                lang=lang,
            )
        return

    breakdown: pd.DataFrame = spending["category_breakdown"]
    active_bd: pd.DataFrame = compute_active_category_breakdown(breakdown)
    anomalies_df: pd.DataFrame = spending["anomalies"]
    recurring_df: pd.DataFrame = spending["recurring"]
    micro = spending.get("micro_spending", {"count": 0, "total": 0.0, "share_pct": 0.0, "top_habits": pd.DataFrame()})
    spikes = spending["spikes"]

    # 2. Five Overview KPI Cards (4 original formulas 100% preserved + 5th Fixed Monthly Income KPI)
    with st.container():
        st.markdown('<span class="cg-sp-marker cg-sp-kpi-row-marker"></span>', unsafe_allow_html=True)
        k1, k2, k3, k4, k5 = st.columns(5, gap="small")
        with k1:
            render_kpi_card(
                label=t("kpi_expense", lang),
                value=format_vnd(spending["total_expense"]),
                icon_name="credit_card",
                icon_color=p["danger"],
                icon_bg=p["danger_soft"],
                pill_text=fmt_count_unit(len(active_bd), "danh mục", "category", "categories", lang=lang),
                pill_variant="neutral",
                sparkline="down",
            )
        with k2:
            top_cat_val = cat_label(spending["top_category"], lang) if not active_bd.empty else "—"
            render_kpi_card(
                label=t("kpi_top_cat", lang),
                value=top_cat_val,
                icon_name="bookmark",
                icon_color=p["primary"],
                icon_bg=p["primary_soft"],
                pill_text=f"{spending['top_category_share']:.1f}%",
                pill_variant="primary",
                footer_note=format_vnd(spending["top_category_amount"], compact=True, lang=lang) if not active_bd.empty else "—",
            )
        with k3:
            anom_cnt = len(anomalies_df)
            render_kpi_card(
                label=t("kpi_anomalies", lang),
                value=fmt_count_unit(anom_cnt, "giao dịch", "transaction", "transactions", lang=lang),
                icon_name="alert_triangle",
                icon_color=p["danger"] if anom_cnt > 0 else p["success"],
                icon_bg=p["danger_soft"] if anom_cnt > 0 else p["success_soft"],
                pill_text=t("sp_review_pill", lang) if anom_cnt > 0 else t("sp_stable_pill", lang),
                pill_variant="danger" if anom_cnt > 0 else "success",
                footer_note=format_vnd(anomalies_df["amount"].sum(), compact=True, lang=lang) if anom_cnt > 0 else "—",
            )
        with k4:
            yr_est = float(spending["recurring_monthly_total"]) * 12.0
            render_kpi_card(
                label=t("kpi_recurring", lang),
                value=format_vnd(spending["recurring_monthly_total"]),
                icon_name="repeat",
                icon_color=p["warning"],
                icon_bg=p["warning_soft"],
                pill_text=fmt_count_unit(len(recurring_df), "khoản", "item", "items", lang=lang),
                pill_variant="warning",
                footer_note=f"~{format_vnd(yr_est, compact=(yr_est > 0), lang=lang)} / {t('sp_per_yr', lang)}",
            )
        with k5:
            yr_inc = float(cf_summary["fixed_income_annual"])
            render_kpi_card(
                label=t("kpi_fixed_income", lang),
                value=format_vnd(cf_summary["fixed_income_total"]),
                icon_name="wallet",
                icon_color=p["success"],
                icon_bg=p["success_soft"],
                pill_text=fmt_count_unit(cf_summary["count"], "khoản", "item", "items", lang=lang),
                pill_variant="success",
                footer_note=f"~{format_vnd(yr_inc, compact=(yr_inc > 0), lang=lang)} / {t('sp_per_yr', lang)}",
            )

    # 3. Spending Status Banner (Left solid circle + 2 lines | Right `✓ Tích cực` / `⚠ Cần chú ý` pill)
    _render_spending_status_banner(spikes, theme_mode=theme_mode, lang=lang)

    # 4. Balanced 2-Column Chart Section (`1 : 1` — Donut+Table Left | Two-Tone Pink Trend Right)
    c_left, c_right = st.columns([1.0, 1.0], gap="medium")
    with c_left:
        _render_category_donut_card(
            active_bd=active_bd,
            total_expense=float(spending["total_expense"]),
            selected_month=selected_month,
            theme_mode=theme_mode,
            lang=lang,
        )
    with c_right:
        _render_category_trend_card(
            active_bd=active_bd,
            tr_df=spending["monthly_category_trend"],
            theme_mode=theme_mode,
            lang=lang,
        )

    st.markdown("<div style='height:16px;'></div>", unsafe_allow_html=True)

    # 5. Row 4 (Full-Width): Detected Anomalies
    cur_exp_df = cur_period_df.loc[cur_period_df["type"] == "expense"].copy() if not cur_period_df.empty else pd.DataFrame()
    micro_tx_df = extract_micro_transactions(df, selected_month)

    _render_anomalies_blush_card(
        anomalies_df=anomalies_df,
        cur_exp_df=cur_exp_df,
        user=user,
        theme_mode=theme_mode,
        lang=lang,
    )

    st.markdown("<div style='height:14px;'></div>", unsafe_allow_html=True)

    # 6. Row 5 (Balanced 50% / 50%): Frequent Small Expenses | Fixed Monthly Income
    b_micro, b_finc = st.columns([1.0, 1.0], gap="medium")
    with b_micro:
        _render_micro_spending_compact_card(
            micro=micro,
            micro_tx_df=micro_tx_df,
            selected_month=selected_month,
            theme_mode=theme_mode,
            lang=lang,
        )
    with b_finc:
        _render_fixed_incomes_section(
            user=user,
            cf_summary=cf_summary,
            theme_mode=theme_mode,
            lang=lang,
        )

    st.markdown("<div style='height:14px;'></div>", unsafe_allow_html=True)

    # 7. Row 6 (Full-Width): Monthly Fixed Cashflow Summary + Fixed Monthly Expenses & Subscriptions
    _render_fixed_cashflow_strip(
        cf_summary=cf_summary,
        theme_mode=theme_mode,
        lang=lang,
    )
    st.markdown("<div style='height:12px;'></div>", unsafe_allow_html=True)
    _render_fixed_expenses_section(
        user=user,
        recurring_df=recurring_df,
        recurring_monthly_total=float(spending["recurring_monthly_total"]),
        theme_mode=theme_mode,
        lang=lang,
    )

    if is_dev_mode():
        st.markdown("<div style='height:12px;'></div>", unsafe_allow_html=True)
        with st.expander(
            "Đánh giá độ chính xác mô hình ML (Scikit-learn 5-Fold CV)"
            if lang == "vi"
            else "ML Categorization Model Accuracy (5-Fold CV)",
            icon=":material/neurology:",
        ):
            ev = get_ml_evaluation()
            m1, m2, m3, m4 = st.columns(4)
            m1.metric("Logistic Regression CV", f"{ev['accuracy_pct']}%")
            m2.metric("Macro F1-Score", f"{ev['macro_f1_pct']}%")
            m3.metric("Random Forest CV", f"{ev['rf_comparison_accuracy_pct']}%")
            m4.metric("Training Corpus", f"{ev['corpus_size']} samples")
            per_df = pd.DataFrame(ev["per_class"])
            per_df["category"] = per_df["category"].map(lambda c: cat_label(c, lang))
            st.dataframe(per_df, hide_index=True)
