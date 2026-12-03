"""Dual-Theme (Light/Dark) Raspberry-Magenta FinTech Design System (Image 4 Layout & Image 5 Palette)."""

from __future__ import annotations

import hashlib
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from src.formatting import (
    compute_date_ticks,
    compute_vnd_ticks,
    format_budget_approx,
    format_daily_rate,
    format_date,
    format_date_full,
    format_relative_time_vi,
    format_vnd,
    format_vnd_short,
    format_year_month_short,
)
from ui.i18n import cat_label, t

# ---------------------------------------------------------------------------
# Dual-Theme Semantic Palettes (Matched to Image 5 Left = Light | Right = Dark)
# Brand Magenta is strictly separated from Financial Income (Emerald) & Expense (Red)
# ---------------------------------------------------------------------------
LIGHT_PALETTE = {
    "primary": "#C2185B",        # Raspberry Magenta (5.86:1 contrast on white — WCAG AA)
    "primary_dark": "#AD1457",   # Deep Raspberry CTA (6.95:1 contrast on white)
    "primary_light": "#DB2777",
    "primary_soft": "#FDF2F8",   # Soft blush surface for AI banner & active pills
    "primary_border": "#F5B6D2",
    "accent": "#9333EA",
    "success": "#059669",        # Income Emerald (strictly distinct from brand magenta)
    "success_dark": "#047857",
    "success_soft": "#ECFDF5",
    "success_border": "#A7F3D0",
    "danger": "#DC2626",         # Expense Crimson-Red (strictly distinct from brand magenta)
    "danger_dark": "#B91C1C",
    "danger_soft": "#FEF2F2",
    "danger_border": "#FECACA",
    "warning": "#D97706",
    "warning_dark": "#B45309",
    "warning_soft": "#FFFBEB",
    "warning_border": "#FDE68A",
    "ink": "#18181B",
    "ink_secondary": "#3F3F46",
    "muted": "#52525B",
    "border": "#EAE4EE",
    "border_strong": "#D6CCE0",
    "bg": "#F7F6FA",
    "surface": "#FFFFFF",
    "surface_alt": "#FBF9FD",
    "subnav_bg": "#FFFFFF",
    "topbar_bg": "#FFFFFF",
    "sidebar_bg": "linear-gradient(180deg, #C81E68 0%, #AD1457 54%, #880E4F 100%)",
    "grid": "#EFEAF4",
    "donut_ring_border": "#FFFFFF",
}

DARK_PALETTE = {
    "primary": "#F472B6",        # Luminous Rose-Magenta on dark (7.9:1 contrast)
    "primary_dark": "#C2185B",   # Rich Raspberry button fill for #FFFFFF text
    "primary_light": "#F9A8D4",
    "primary_soft": "#2B152A",   # Deep plum-magenta AI banner & active pill fill
    "primary_border": "#9D174D",
    "accent": "#C084FC",
    "success": "#34D399",        # Income Emerald
    "success_dark": "#10B981",
    "success_soft": "#063F30",
    "success_border": "#059669",
    "danger": "#F87171",         # Expense Coral-Red (distinct from pink)
    "danger_dark": "#EF4444",
    "danger_soft": "#3B1014",
    "danger_border": "#991B1B",
    "warning": "#FBBF24",
    "warning_dark": "#F59E0B",
    "warning_soft": "#3D2206",
    "warning_border": "#92400E",
    "ink": "#F8FAFC",
    "ink_secondary": "#E2DFEC",
    "muted": "#A19BB5",
    "border": "#332240",
    "border_strong": "#4E3260",
    "bg": "#0D0A14",
    "surface": "#161224",
    "surface_alt": "#1F1932",
    "subnav_bg": "#120E1E",
    "topbar_bg": "#120E1E",
    "sidebar_bg": "linear-gradient(180deg, #151022 0%, #0E0B17 100%)",
    "grid": "#251D38",
    "donut_ring_border": "#161224",
}

# Keep COLORS exported for backward compatibility
COLORS = LIGHT_PALETTE

CATEGORY_COLORS = {
    "Other": "#3B82F6",         # Vivid Blue (Khác — dominant blue slice in target design)
    "Food": "#F59E0B",          # Warm Amber-Orange (Ăn uống)
    "Entertainment": "#8B5CF6", # Vivid Violet (Giải trí — strictly distinct from Shopping pink)
    "Shopping": "#EC4899",      # Vibrant Rose-Pink (Mua sắm)
    "Transport": "#06B6D4",     # Crisp Cyan (Di chuyển)
    "Bills": "#4F46E5",         # Deep Indigo (Hóa đơn)
    "Income": "#059669",        # Profit Emerald (Thu nhập)
}

_CATEGORY_NAME_NORMALIZER = {
    "food": "Food",
    "ăn uống": "Food",
    "food & dining": "Food",
    "shopping": "Shopping",
    "mua sắm": "Shopping",
    "entertainment": "Entertainment",
    "giải trí": "Entertainment",
    "transport": "Transport",
    "di chuyển": "Transport",
    "bills": "Bills",
    "hóa đơn": "Bills",
    "bills & rent": "Bills",
    "other": "Other",
    "khác": "Other",
    "income": "Income",
    "thu nhập": "Income",
}

FALLBACK_CATEGORY_PALETTE = [
    "#4F46E5",  # Indigo
    "#CA8A04",  # Warm Gold
    "#0891B2",  # Cyan
    "#65A30D",  # Lime-Green
    "#9333EA",  # Amethyst
    "#EA580C",  # Deep Amber-Orange
    "#2563EB",  # Royal Blue
    "#475569",  # Deep Slate
]

EXPENSE_CATEGORIES = ["Food", "Shopping", "Transport", "Bills", "Entertainment", "Other"]


def get_palette(theme_mode: str = "light") -> dict[str, str]:
    """Return active theme palette dict ('light' or 'dark')."""
    return DARK_PALETTE if theme_mode == "dark" else LIGHT_PALETTE


def get_category_label(category: str, with_icon: bool = False, lang: str = "vi") -> str:
    return cat_label(category, lang=lang)


def category_color(category: str) -> str:
    """Return a high-contrast, deterministic color for any canonical or custom category."""
    raw = str(category or "Other").strip()
    if not raw:
        return CATEGORY_COLORS["Other"]
    if raw in CATEGORY_COLORS:
        return CATEGORY_COLORS[raw]
    canon = _CATEGORY_NAME_NORMALIZER.get(raw.lower())
    if canon and canon in CATEGORY_COLORS:
        return CATEGORY_COLORS[canon]
    digest = int(hashlib.md5(raw.lower().encode("utf-8")).hexdigest()[:8], 16)
    return FALLBACK_CATEGORY_PALETTE[digest % len(FALLBACK_CATEGORY_PALETTE)]


def get_category_color(category: str) -> str:
    return category_color(category)


def _hex_to_rgba(hex_col: str, alpha: float) -> str:
    h = str(hex_col or "#64748B").lstrip("#")
    if len(h) == 6:
        r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
        return f"rgba({r},{g},{b},{alpha:.2f})"
    return hex_col


def apply_vnd_axis(
    fig: go.Figure,
    values: list[float] | pd.Series,
    axis: str = "y",
    include_zero: bool = True,
    lang: str = "vi",
) -> go.Figure:
    """Apply localized `format_vnd_short` tickvals + ticktext with full `automargin` so units (`đ/k/tr/M`) never clip."""
    tick_vals, tick_text = compute_vnd_ticks(list(values), include_zero=include_zero, lang=lang)
    if axis == "x":
        fig.update_xaxes(tickmode="array", tickvals=tick_vals, ticktext=tick_text, automargin=True)
    else:
        fig.update_yaxes(tickmode="array", tickvals=tick_vals, ticktext=tick_text, automargin=True)
        cur_m = fig.layout.margin
        cur_l = int(cur_m.l) if (cur_m and cur_m.l is not None) else 12
        if cur_l < 56:
            fig.update_layout(margin=dict(l=56))
    return fig


def apply_date_axis(fig: go.Figure, dates: list | pd.Series, max_ticks: int = 7) -> go.Figure:
    """Apply Vietnamese `format_date` (`29/11` / `29/11/2025`) tickvals + ticktext to x-axis."""
    tick_vals, tick_text = compute_date_ticks(list(dates), max_ticks=max_ticks)
    if tick_vals:
        fig.update_xaxes(tickmode="array", tickvals=tick_vals, ticktext=tick_text)
    return fig


def apply_plotly_theme(
    fig: go.Figure,
    height: int = 330,
    show_legend: bool = True,
    theme_mode: str = "light",
) -> go.Figure:
    """Apply Light/Dark Magenta FinTech styling & gentle entry transition to Plotly charts."""
    p = get_palette(theme_mode)
    fig.update_layout(
        template="none",
        font=dict(family="IBM Plex Sans, -apple-system, sans-serif", color=p["ink"], size=12),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        height=height,
        margin=dict(l=12, r=12, t=26, b=16),
        showlegend=show_legend,
        transition=dict(duration=280, easing="cubic-in-out"),
        legend=dict(
            orientation="h",
            yanchor="bottom",
            y=1.02,
            xanchor="right",
            x=1.0,
            font=dict(size=11.5, color=p["muted"]),
            bgcolor="rgba(0,0,0,0)",
        ),
        hoverlabel=dict(
            bgcolor="#1F1630" if theme_mode == "dark" else "#18181B",
            bordercolor=p["primary"],
            font_size=12,
            font_family="IBM Plex Sans, sans-serif",
            font_color="#F8FAFC",
        ),
    )
    fig.update_xaxes(showgrid=False, linecolor=p["border"], tickfont=dict(color=p["muted"], size=11), zeroline=False)
    fig.update_yaxes(showgrid=True, gridcolor=p["grid"], gridwidth=1, griddash="dot", tickfont=dict(color=p["muted"], size=11), zeroline=False)
    return fig


def build_clean_donut_figure(
    breakdown: pd.DataFrame,
    total_expense: float,
    height: int = 290,
    theme_mode: str = "light",
    lang: str = "vi",
    selected_category: str | None = None,
) -> go.Figure:
    """Build Donut-Left + Right-Side Vertical Legend with unified category colors & slice selection state."""
    p = get_palette(theme_mode)
    sorted_bd = breakdown.sort_values("amount", ascending=False).reset_index(drop=True)
    raw_cats = [str(c) for c in sorted_bd["category"]]
    clean_names = [cat_label(c, lang) for c in raw_cats]
    legend_labels = [
        f"{name}   <b>{pct:.1f}%</b>"
        for name, pct in zip(clean_names, sorted_bd["share_pct"])
    ]
    base_colors = [category_color(c) for c in raw_cats]
    if selected_category and selected_category in raw_cats:
        colors = [
            col if c == selected_category else _hex_to_rgba(col, 0.34)
            for c, col in zip(raw_cats, base_colors)
        ]
        pulls = [0.055 if c == selected_category else 0.0 for c in raw_cats]
    else:
        colors = base_colors
        pulls = [0.0 for _ in raw_cats]

    shares = sorted_bd["share_pct"].tolist()
    clean_text = [f"{pct:.1f}%" if pct >= 9.0 else "" for pct in shares]

    custom_rows = [
        [c_raw, format_vnd(v), f"{pct:.1f}%", c_name]
        for c_raw, v, pct, c_name in zip(raw_cats, sorted_bd["amount"], shares, clean_names)
    ]
    center_val = format_vnd(total_expense, compact=True, lang=lang)
    center_lbl = t("total_spend_lbl", lang)
    if selected_category and selected_category in raw_cats:
        sel_idx = raw_cats.index(selected_category)
        center_val = format_vnd(float(sorted_bd.iloc[sel_idx]["amount"]), compact=True, lang=lang)
        center_lbl = clean_names[sel_idx]

    fig = go.Figure(
        go.Pie(
            labels=legend_labels,
            values=sorted_bd["amount"],
            customdata=custom_rows,
            hole=0.68,
            pull=pulls,
            sort=True,
            direction="clockwise",
            domain=dict(x=[0.02, 0.49], y=[0.08, 0.92]),
            marker=dict(colors=colors, line=dict(color=p["donut_ring_border"], width=2.5)),
            text=clean_text,
            textinfo="text",
            textposition="inside",
            insidetextorientation="horizontal",
            insidetextfont=dict(color="#FFFFFF", size=10.5, family="IBM Plex Sans, sans-serif"),
            hovertemplate="<b>%{customdata[3]}</b><br>%{customdata[1]} · %{customdata[2]}<extra></extra>",
        )
    )
    fig.add_annotation(
        text=(
            f"<b style='font-size:13.5px;color:{p['ink']};'>{center_val}</b>"
            f"<br><span style='font-size:9.5px;color:{p['muted']};'>{center_lbl}</span>"
        ),
        x=0.255,
        y=0.50,
        xref="paper",
        yref="paper",
        showarrow=False,
        align="center",
    )
    apply_plotly_theme(fig, height=height, show_legend=True, theme_mode=theme_mode)
    fig.update_layout(
        margin=dict(l=8, r=8, t=18, b=16),
        legend=dict(
            orientation="v",
            yanchor="middle",
            y=0.50,
            xanchor="left",
            x=0.54,
            font=dict(size=11.5, color=p["ink_secondary"]),
            itemsizing="constant",
            tracegroupgap=6,
            bgcolor="rgba(0,0,0,0)",
        ),
    )
    return fig


def inject_global_css(theme_mode: str = "light", show_sidebar: bool = True) -> None:
    """Inject 3-Region Layout + Raspberry-Magenta Light/Dark Theme + Purposeful FinTech Animations."""
    p = get_palette(theme_mode)
    is_dark = theme_mode == "dark"
    input_bg = "#110D1C" if is_dark else "#FFFFFF"
    placeholder_color = "#A19BB5" if is_dark else "#71717A"
    btn_bg = "#1F1932" if is_dark else "#FFFFFF"
    btn_hover_bg = "#2B152A" if is_dark else "#FDF2F8"
    card_shadow = (
        "inset 0 1px 0 rgba(244, 114, 182, 0.07), 0 8px 26px -6px rgba(0, 0, 0, 0.55), 0 0 18px rgba(219, 39, 119, 0.06)"
        if is_dark
        else "0 1px 3px rgba(24, 16, 36, 0.04), 0 6px 18px -4px rgba(194, 24, 91, 0.04)"
    )
    card_hover_shadow = (
        "inset 0 1px 0 rgba(244, 114, 182, 0.14), 0 12px 30px -6px rgba(0, 0, 0, 0.65), 0 0 22px rgba(236, 72, 153, 0.14)"
        if is_dark
        else "0 8px 22px -4px rgba(194, 24, 91, 0.10), 0 2px 6px rgba(24, 16, 36, 0.05)"
    )
    code_bg = "#110D1C" if is_dark else "#F8F5FA"
    code_ink = "#F8FAFC" if is_dark else "#18181B"

    # Sidebar dynamic styling (Light = Raspberry Magenta w/ white active pill; Dark = Obsidian Plum w/ glowing rose pill)
    sidebar_display_rule = "" if show_sidebar else "section[data-testid='stSidebar'] { display: none !important; }"
    sb_border = "1px solid rgba(236, 72, 153, 0.22)" if is_dark else "1px solid rgba(136, 14, 79, 0.25)"
    sb_inactive_txt = "#E2DFEC" if is_dark else "#FFFFFF"
    sb_inactive_hover = "rgba(236, 72, 153, 0.14)" if is_dark else "rgba(255, 255, 255, 0.16)"
    sb_active_bg = (
        "linear-gradient(90deg, rgba(219, 39, 119, 0.46) 0%, rgba(157, 23, 77, 0.26) 100%)"
        if is_dark
        else "#FFFFFF"
    )
    sb_active_txt = "#FFFFFF" if is_dark else "#B81D65"
    sb_active_border = "1px solid rgba(244, 114, 182, 0.62)" if is_dark else "1px solid #FFFFFF"
    sb_active_shadow = (
        "0 0 18px rgba(236, 72, 153, 0.22)"
        if is_dark
        else "0 6px 16px rgba(80, 7, 36, 0.22)"
    )
    sb_card_bg = "rgba(255, 255, 255, 0.05)" if is_dark else "rgba(255, 255, 255, 0.13)"
    sb_card_border = "1px solid rgba(244, 114, 182, 0.22)" if is_dark else "1px solid rgba(255, 255, 255, 0.24)"

    st.markdown(
        f"""
        <style>
        @import url('https://fonts.googleapis.com/css2?family=IBM+Plex+Sans:wght@400;500;600;700&family=JetBrains+Mono:wght@500;600;700&display=swap');

        :root {{
            --ml-primary: {p['primary']};
            --ml-primary-dark: {p['primary_dark']};
            --ml-primary-soft: {p['primary_soft']};
            --ml-primary-border: {p['primary_border']};
            --ml-success: {p['success']};
            --ml-danger: {p['danger']};
            --ml-warning: {p['warning']};
            --ml-ink: {p['ink']};
            --ml-ink-sec: {p['ink_secondary']};
            --ml-muted: {p['muted']};
            --ml-bg: {p['bg']};
            --ml-surface: {p['surface']};
            --ml-surface-alt: {p['surface_alt']};
            --ml-border: {p['border']};
            --ml-border-strong: {p['border_strong']};
            --ml-input-bg: {input_bg};
            --ml-placeholder: {placeholder_color};
            --ml-btn-bg: {btn_bg};
            --ml-btn-hover: {btn_hover_bg};
            --ml-selection-bg: {'rgba(244, 114, 182, 0.36)' if is_dark else 'rgba(194, 24, 91, 0.20)'};
            --ml-selection-ink: {'#FFFFFF' if is_dark else '#18181B'};
            --ml-sb-select-bg: {'#1B142C' if is_dark else 'rgba(56, 6, 30, 0.36)'};
            --ml-sb-select-border: {'rgba(244, 114, 182, 0.42)' if is_dark else 'rgba(255, 255, 255, 0.42)'};
        }}

        /* ==============================================================
           PURPOSEFUL FINTECH KEYFRAME ANIMATIONS
           ============================================================== */
        @keyframes mlFadeUp {{
            from {{ opacity: 0; transform: translateY(8px); }}
            to   {{ opacity: 1; transform: translateY(0); }}
        }}
        @keyframes mlProgressGrow {{
            from {{ transform: scaleX(0); }}
            to   {{ transform: scaleX(1); }}
        }}
        @keyframes mlSparkDraw {{
            from {{ stroke-dasharray: 120; stroke-dashoffset: 120; }}
            to   {{ stroke-dasharray: 120; stroke-dashoffset: 0; }}
        }}
        @keyframes mlLivePulse {{
            0%, 100% {{ box-shadow: 0 0 0 0 rgba(16, 185, 129, 0.45); }}
            50%      {{ box-shadow: 0 0 0 5px rgba(16, 185, 129, 0.0); }}
        }}

        html, body, [class*="css"] {{
            font-family: 'IBM Plex Sans', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
            color: var(--ml-ink);
            -webkit-font-smoothing: antialiased;
        }}

        .stApp {{
            background-color: var(--ml-bg) !important;
            color: var(--ml-ink) !important;
            overflow-x: hidden !important;
            transition: background-color 220ms ease, color 220ms ease;
        }}

        /* Hide default Streamlit top header & built-in multipage nav while keeping custom left sidebar! */
        header[data-testid="stHeader"] {{ display: none !important; }}
        #MainMenu, footer {{ visibility: hidden; }}
        div[data-testid="stSidebarCollapseButton"] {{ display: none !important; }}
        div[data-testid="stSidebarNav"], [data-testid="stSidebarNav"] {{ display: none !important; }}
        {sidebar_display_rule}

        div[data-testid="stMainBlockContainer"],
        .block-container {{
            padding-top: 0 !important;
            padding-left: 1.35rem !important;
            padding-right: 4.15rem !important;
            padding-bottom: 5.5rem !important;
            max-width: 100% !important;
            width: 100% !important;
            box-sizing: border-box !important;
        }}

        /* ==============================================================
           REGION 1: LEFT SIDEBAR (IMAGE 4 & IMAGE 5 RASPBERRY / OBSIDIAN)
           ============================================================== */
        section[data-testid="stSidebar"] {{
            background: {p['sidebar_bg']} !important;
            border-right: {sb_border} !important;
            min-width: 248px !important;
            max-width: 262px !important;
            width: 254px !important;
        }}
        section[data-testid="stSidebar"] > div:first-child {{
            background: transparent !important;
            padding-top: 0.45rem !important;
            padding-left: 0.78rem !important;
            padding-right: 0.78rem !important;
            padding-bottom: 0.6rem !important;
        }}
        section[data-testid="stSidebar"] div[data-testid="stSidebarUserContent"] {{
            padding-top: 0 !important;
        }}
        section[data-testid="stSidebar"] div[data-testid="stSidebarUserContent"] div[data-testid="stVerticalBlock"] {{
            gap: 0.30rem !important;
        }}
        section[data-testid="stSidebar"] hr {{
            border-color: rgba(255, 255, 255, 0.16) !important;
            margin: 4px 0 !important;
        }}
        /* Sidebar Brand Header (Vertical Centered Mascot Hero + Bold Wordmark) */
        .ml-sb-brand {{
            display: flex;
            flex-direction: column;
            align-items: center;
            justify-content: center;
            text-align: center;
            gap: 2px;
            padding: 0 4px 6px 4px;
            border-bottom: 1px solid rgba(255, 255, 255, 0.16);
            margin-bottom: 4px;
        }}
        .ml-sb-brand-title {{
            font-size: 1.24rem;
            font-weight: 800;
            color: #FFFFFF !important;
            letter-spacing: -0.025em;
            line-height: 1.12;
            display: flex;
            align-items: center;
            justify-content: center;
            gap: 6px;
        }}
        .ml-sb-ai-tag {{
            font-size: 0.68rem;
            font-weight: 700;
            padding: 1px 6px;
            border-radius: 5px;
            background: rgba(255, 255, 255, 0.22);
            color: #FFFFFF !important;
            letter-spacing: 0.03em;
        }}
        .ml-sb-section-lbl {{
            font-size: 0.68rem;
            font-weight: 700;
            text-transform: uppercase;
            letter-spacing: 0.06em;
            color: rgba(255, 255, 255, 0.68) !important;
            padding: 4px 8px 4px 8px;
            margin-top: 4px;
        }}

        /* Sidebar Navigation Buttons (Inactive vs White/Glow Pill Active) */
        section[data-testid="stSidebar"] button[data-testid="stBaseButton-tertiary"] {{
            background: transparent !important;
            color: {sb_inactive_txt} !important;
            border: 1px solid transparent !important;
            border-radius: 10px !important;
            justify-content: flex-start !important;
            text-align: left !important;
            padding: 0.36rem 0.72rem !important;
            min-height: 34px !important;
            font-weight: 500 !important;
            font-size: 0.85rem !important;
            transition: background-color 180ms ease, transform 180ms ease !important;
        }}
        section[data-testid="stSidebar"] button[data-testid="stBaseButton-tertiary"] *,
        section[data-testid="stSidebar"] button[data-testid="stBaseButton-tertiary"] p,
        section[data-testid="stSidebar"] button[data-testid="stBaseButton-tertiary"] span {{
            color: {sb_inactive_txt} !important;
            fill: {sb_inactive_txt} !important;
        }}
        section[data-testid="stSidebar"] button[data-testid="stBaseButton-tertiary"]:hover {{
            background: {sb_inactive_hover} !important;
            transform: translateX(3px) !important;
        }}
        section[data-testid="stSidebar"] button[data-testid="stBaseButton-primary"] {{
            background: {sb_active_bg} !important;
            color: {sb_active_txt} !important;
            border: {sb_active_border} !important;
            border-radius: 10px !important;
            box-shadow: {sb_active_shadow} !important;
            justify-content: flex-start !important;
            text-align: left !important;
            padding: 0.38rem 0.76rem !important;
            min-height: 35px !important;
            font-weight: 700 !important;
            font-size: 0.85rem !important;
            transition: all 200ms cubic-bezier(0.16, 1, 0.3, 1) !important;
        }}
        section[data-testid="stSidebar"] button[data-testid="stBaseButton-primary"] *,
        section[data-testid="stSidebar"] button[data-testid="stBaseButton-primary"] p,
        section[data-testid="stSidebar"] button[data-testid="stBaseButton-primary"] span {{
            color: {sb_active_txt} !important;
            fill: {sb_active_txt} !important;
            font-weight: 700 !important;
        }}
        /* Secondary compact action buttons inside sidebar user footer (Profile / Logout) */
        section[data-testid="stSidebar"] button[data-testid="stBaseButton-secondary"] {{
            background: rgba(255, 255, 255, 0.12) !important;
            color: #FFFFFF !important;
            border: 1px solid rgba(255, 255, 255, 0.24) !important;
            border-radius: 9px !important;
            font-size: 0.74rem !important;
            padding: 0.20rem 0.30rem !important;
            min-height: 31px !important;
            white-space: nowrap !important;
        }}
        section[data-testid="stSidebar"] button[data-testid="stBaseButton-secondary"] *,
        section[data-testid="stSidebar"] button[data-testid="stBaseButton-secondary"] p,
        section[data-testid="stSidebar"] button[data-testid="stBaseButton-secondary"] span {{
            color: #FFFFFF !important;
            fill: #FFFFFF !important;
        }}
        section[data-testid="stSidebar"] button[data-testid="stBaseButton-secondary"]:hover,
        section[data-testid="stSidebar"] div[data-testid="stPopover"] button:hover {{
            background: rgba(255, 255, 255, 0.24) !important;
            border-color: #FFFFFF !important;
        }}
        section[data-testid="stSidebar"] div[data-testid="stPopover"] button {{
            background: rgba(255, 255, 255, 0.12) !important;
            color: #FFFFFF !important;
            border: 1px solid rgba(255, 255, 255, 0.24) !important;
            border-radius: 9px !important;
            font-size: 0.75rem !important;
            padding: 0.22rem 0.50rem !important;
            min-height: 31px !important;
            width: 100% !important;
        }}
        section[data-testid="stSidebar"] div[data-testid="stPopover"] button *,
        section[data-testid="stSidebar"] div[data-testid="stPopover"] button p,
        section[data-testid="stSidebar"] div[data-testid="stPopover"] button span,
        section[data-testid="stSidebar"] div[data-testid="stPopover"] button svg {{
            color: #FFFFFF !important;
            fill: #FFFFFF !important;
        }}
        section[data-testid="stSidebar"] div[data-testid="stWidgetLabel"] p {{
            color: rgba(255, 255, 255, 0.88) !important;
            font-size: 0.73rem !important;
        }}

        /* Sidebar Bottom User Card */
        section[data-testid="stSidebar"] div[data-testid="stElementContainer"]:has(.ml-sb-user-card),
        section[data-testid="stSidebar"] div[data-testid="stMarkdownContainer"]:has(.ml-sb-user-card) {{
            margin-bottom: 0 !important;
        }}
        .ml-sb-user-card {{
            background: {sb_card_bg};
            border: {sb_card_border};
            border-radius: 11px;
            padding: 6px 9px;
            margin-top: 2px;
            margin-bottom: 12px !important;
            display: flex;
            align-items: center;
            gap: 8px;
        }}
        .ml-sb-user-name {{
            font-size: 0.85rem;
            font-weight: 700;
            color: #FFFFFF !important;
            line-height: 1.25;
            white-space: nowrap;
            overflow: hidden;
            text-overflow: ellipsis;
        }}
        .ml-sb-user-role {{
            font-size: 0.72rem;
            color: rgba(255, 255, 255, 0.78) !important;
            line-height: 1.25;
            white-space: nowrap;
            overflow: hidden;
            text-overflow: ellipsis;
        }}

        /* ==============================================================
           REGION 2 TOP UTILITY HEADER BAR (Clean Light/Dark Surface — Image 4 & 5)
           ============================================================== */
        div[data-testid="stVerticalBlock"]:has(> div[data-testid="stElementContainer"] .ml-topbar-marker),
        div[data-testid="stVerticalBlock"]:has(> div.element-container .ml-topbar-marker) {{
            background: {p['topbar_bg']};
            margin-left: -1.35rem !important;
            margin-right: -4.15rem !important;
            width: calc(100% + 5.5rem) !important;
            max-width: none !important;
            box-sizing: border-box !important;
            padding: 10px 24px 10px 22px;
            border-bottom: 1px solid var(--ml-border);
            margin-bottom: 16px;
            height: auto !important;
        }}
        div[data-testid="stLayoutWrapper"]:has(.ml-topbar-marker) {{
            max-width: none !important;
            overflow: visible !important;
        }}
        .ml-topbar-page-title {{
            font-size: 1.12rem;
            font-weight: 700;
            color: var(--ml-ink) !important;
            letter-spacing: -0.02em;
            white-space: nowrap;
            overflow: hidden;
            text-overflow: ellipsis;
        }}
        /* Compact 36px Header Refresh Icon Button & Sync Status Chips */
        div[data-testid="stColumn"]:has(.ml-refresh-btn-marker) button {{
            width: 36px !important;
            height: 36px !important;
            min-width: 36px !important;
            min-height: 36px !important;
            max-width: 36px !important;
            padding: 0 !important;
            border-radius: 10px !important;
            display: inline-flex !important;
            align-items: center !important;
            justify-content: center !important;
        }}
        div[data-testid="stColumn"]:has(.ml-refresh-btn-marker) div[data-testid="stButton"] {{
            display: flex !important;
            justify-content: center !important;
        }}
        div[data-testid="stColumn"]:has(.ml-sync-warn-marker) button {{
            border-radius: 999px !important;
            min-height: 34px !important;
            padding: 0.22rem 0.68rem !important;
            font-size: 0.76rem !important;
            font-weight: 600 !important;
            white-space: nowrap !important;
            background: {p['warning_soft']} !important;
            color: {p['warning_dark'] if not is_dark else p['warning']} !important;
            border: 1px solid {p['warning_border']} !important;
            box-shadow: none !important;
        }}
        div[data-testid="stColumn"]:has(.ml-sync-warn-marker) button * {{
            color: {p['warning_dark'] if not is_dark else p['warning']} !important;
            font-size: 0.76rem !important;
            font-weight: 600 !important;
            white-space: nowrap !important;
        }}
        div[data-testid="stColumn"]:has(.ml-sync-warn-marker) button p::before {{
            content: "";
            display: inline-block;
            width: 7px;
            height: 7px;
            border-radius: 50%;
            background: #F59E0B;
            margin-right: 6px;
            vertical-align: middle;
        }}
        div[data-testid="stColumn"]:has(.ml-sync-neutral-marker) button {{
            border-radius: 999px !important;
            min-height: 34px !important;
            padding: 0.22rem 0.68rem !important;
            font-size: 0.76rem !important;
            font-weight: 600 !important;
            white-space: nowrap !important;
            background: var(--ml-surface-alt) !important;
            color: var(--ml-ink-sec) !important;
            border: 1px solid var(--ml-border-strong) !important;
            box-shadow: none !important;
        }}
        div[data-testid="stColumn"]:has(.ml-sync-neutral-marker) button * {{
            color: var(--ml-ink-sec) !important;
            font-size: 0.76rem !important;
            font-weight: 600 !important;
            white-space: nowrap !important;
        }}
        div[data-testid="stElementContainer"]:has(.ml-refresh-btn-marker),
        div[data-testid="stElementContainer"]:has(.ml-sync-warn-marker),
        div[data-testid="stElementContainer"]:has(.ml-sync-neutral-marker),
        div[data-testid="stElementContainer"]:has(.ml-quick-cta-marker) {{
            display: none !important;
            margin: 0 !important;
            height: 0 !important;
        }}
        div[data-testid="stColumn"]:has(.ml-quick-cta-marker) button {{
            border-radius: 999px !important;
            min-height: 38px !important;
            min-width: max-content !important;
            padding: 0.30rem 0.90rem !important;
            font-size: 0.84rem !important;
            font-weight: 700 !important;
            white-space: nowrap !important;
            overflow: visible !important;
            box-shadow: 0 4px 12px rgba(194, 24, 91, 0.24) !important;
        }}
        div[data-testid="stColumn"]:has(.ml-quick-cta-marker) button * {{
            white-space: nowrap !important;
            overflow: visible !important;
            text-overflow: clip !important;
        }}

        /* ==============================================================
           UNIFIED STREAMLIT 1.67 REACT ARIA WIDGET & OVERLAY TOKEN LAYER
           ============================================================== */
        ::selection,
        ::-moz-selection {{
            background-color: var(--ml-selection-bg) !important;
            color: var(--ml-selection-ink) !important;
            -webkit-text-fill-color: var(--ml-selection-ink) !important;
        }}

        div[data-testid="stMarkdownContainer"] p,
        div[data-testid="stMarkdownContainer"] li,
        div[data-testid="stMarkdownContainer"] h1,
        div[data-testid="stMarkdownContainer"] h2,
        div[data-testid="stMarkdownContainer"] h3,
        div[data-testid="stMarkdownContainer"] h4,
        div[data-testid="stWidgetLabel"] p,
        div[data-testid="stCheckbox"] label p,
        div[data-testid="stCheckbox"] label span,
        div[data-testid="stRadio"] [data-testid="stRadioOption"] p,
        div[data-testid="stSlider"] p,
        div[data-testid="stMetricLabel"] p,
        div[data-testid="stMetricValue"],
        label {{
            color: var(--ml-ink);
        }}
        div[data-testid="stCaptionContainer"] p,
        div[data-testid="stRadioCaption"] p {{
            color: var(--ml-muted) !important;
        }}
        div[data-testid="stSliderThumbValue"] {{
            color: var(--ml-primary) !important;
            font-weight: 700 !important;
        }}

        /* Hide overlapping "Press Enter to apply / submit form" overlay & zero-height JS bridge iframes */
        div[data-testid="InputInstructions"],
        #stChatInputInstructions,
        div[data-testid="stTextInput"] > div:has(> div[data-testid="InputInstructions"]),
        div[data-testid="stNumberInput"] > div:has(> div[data-testid="InputInstructions"]) {{
            display: none !important;
        }}
        div[data-testid="stElementContainer"]:has(iframe[height="0"]),
        div[data-testid="stElementContainer"]:has([data-testid="stCustomComponentV1"] iframe[height="0"]) {{
            display: none !important;
            margin: 0 !important;
            padding: 0 !important;
            height: 0 !important;
            min-height: 0 !important;
            overflow: hidden !important;
        }}

        /* 1. TextInput, TextArea, NumberInput, Selectbox, MultiSelect, TimeInput, DateTimeInput Root Containers */
        div[data-testid="stTextInputRootElement"],
        div[data-testid="stTextAreaRootElement"],
        div[data-testid="stTextArea"] div:has(> textarea),
        div[data-testid="stNumberInputContainer"],
        div[data-testid="stSelectbox"] div[data-rac] > div,
        div[data-testid="stSelectbox"] div:has(> button[aria-label="Open"]),
        div[data-testid="stMultiSelect"] div[data-rac] > div,
        div[data-testid="stMultiSelect"] div:has(> [data-testid="stMultiSelectTagsContainer"]),
        div[data-testid="stTimeInput"] div:has(> [data-testid="stTimeInputTimeDisplay"]),
        div[data-testid="stDateTimeInputField"] {{
            background-color: var(--ml-input-bg) !important;
            color: var(--ml-ink) !important;
            border: 1px solid var(--ml-border-strong) !important;
            border-radius: 10px !important;
            box-shadow: none !important;
            transition: border-color 160ms ease, box-shadow 160ms ease, background-color 160ms ease !important;
        }}
        div[data-testid="stNumberInputContainer"] > div,
        div[data-testid="stMultiSelectTagsContainer"] {{
            background-color: transparent !important;
            border-color: transparent !important;
        }}

        /* Focus-within glow across all React Aria input surfaces */
        div[data-testid="stTextInputRootElement"]:focus-within,
        div[data-testid="stTextAreaRootElement"]:focus-within,
        div[data-testid="stNumberInputContainer"]:focus-within,
        div[data-testid="stSelectbox"] div[data-rac] > div:focus-within,
        div[data-testid="stSelectbox"] div:has(> button[aria-label="Open"]):focus-within,
        div[data-testid="stMultiSelect"] div[data-rac] > div:focus-within,
        div[data-testid="stMultiSelect"] div:has(> [data-testid="stMultiSelectTagsContainer"]):focus-within,
        div[data-testid="stTimeInput"] div:has(> [data-testid="stTimeInputTimeDisplay"]):focus-within,
        div[data-testid="stDateTimeInputField"]:focus-within {{
            border-color: var(--ml-primary) !important;
            box-shadow: 0 0 0 2.5px rgba(219, 39, 119, 0.22) !important;
        }}

        /* Validation error highlight */
        div[data-testid="stTextInputRootElement"]:has([data-testid="stTextInputErrorIcon"]),
        div[data-testid="stSelectbox"] div[data-rac] > div:has([data-testid="stSelectboxErrorIcon"]),
        div[data-testid="stTextAreaRootElement"]:has([data-testid="stTextAreaErrorIcon"]) {{
            border-color: var(--ml-danger) !important;
        }}

        /* Inner HTML `<input>`, `<textarea>`, `<select>` fields + Autofill + Placeholders */
        input[data-testid="stTextInputField"],
        input[data-testid="stNumberInputField"],
        div[data-testid="stTextArea"] textarea,
        div[data-testid="stSelectbox"] input,
        div[data-testid="stMultiSelect"] input,
        div[data-testid="stTimeInputTimeDisplay"],
        input,
        textarea,
        select {{
            background-color: transparent !important;
            color: var(--ml-ink) !important;
            caret-color: var(--ml-primary) !important;
            -webkit-text-fill-color: var(--ml-ink) !important;
        }}
        input:-webkit-autofill,
        input:-webkit-autofill:hover,
        input:-webkit-autofill:focus,
        textarea:-webkit-autofill {{
            -webkit-box-shadow: 0 0 0 1000px var(--ml-input-bg) inset !important;
            -webkit-text-fill-color: var(--ml-ink) !important;
            caret-color: var(--ml-primary) !important;
            transition: background-color 9999s ease-in-out 0s;
        }}
        input::placeholder,
        textarea::placeholder,
        input::-webkit-input-placeholder,
        textarea::-webkit-input-placeholder,
        input[data-testid="stTextInputField"]::placeholder,
        div[data-testid="stTextArea"] textarea::placeholder,
        div[data-testid="stSelectbox"] input::placeholder,
        div[data-testid="stMultiSelect"] input::placeholder,
        div[data-testid="stChatInput"] textarea::placeholder {{
            color: var(--ml-placeholder) !important;
            opacity: 1 !important;
            -webkit-text-fill-color: var(--ml-placeholder) !important;
        }}
        input:disabled,
        textarea:disabled,
        select:disabled,
        [data-disabled="true"] {{
            opacity: 0.58 !important;
            cursor: not-allowed !important;
        }}

        /* Icons, Password Visibility Eye, Clear & Dropdown Trigger Buttons inside Inputs */
        div[data-testid="stTextInputIcon"],
        div[data-testid="stSelectboxIcon"],
        div[data-testid="stNumberInputIcon"],
        div[data-testid="stTextInputRootElement"] button,
        button[data-testid="stTextInputClearButton"],
        button[data-testid="stNumberInputClearButton"],
        button[data-testid="stTimeInputClearButton"],
        div[data-testid="stSelectbox"] button[aria-label="Open"],
        div[data-testid="stSelectbox"] button[aria-label="Clear value"],
        div[data-testid="stMultiSelect"] button[aria-label="Open"],
        div[data-testid="stMultiSelect"] button[aria-label="Clear all"] {{
            background: transparent !important;
            background-color: transparent !important;
            border: none !important;
            box-shadow: none !important;
            color: var(--ml-muted) !important;
        }}
        div[data-testid="stTextInputRootElement"] button svg,
        button[data-testid="stTextInputClearButton"] svg,
        div[data-testid="stSelectbox"] button[aria-label="Open"] svg,
        div[data-testid="stSelectbox"] button[aria-label="Clear value"] svg,
        div[data-testid="stMultiSelect"] button[aria-label="Open"] svg,
        div[data-testid="stMultiSelect"] button[aria-label="Clear all"] svg {{
            color: var(--ml-muted) !important;
            fill: var(--ml-muted) !important;
        }}
        div[data-testid="stTextInputRootElement"] button:hover svg,
        div[data-testid="stSelectbox"] button[aria-label="Open"]:hover svg,
        div[data-testid="stMultiSelect"] button[aria-label="Open"]:hover svg {{
            color: var(--ml-primary) !important;
            fill: var(--ml-primary) !important;
        }}

        /* MultiSelect Selected Value Pills (`[data-tag]`) */
        div[data-testid="stMultiSelect"] [data-tag] {{
            background-color: #C2185B !important;
            color: #FFFFFF !important;
            border: 1px solid #AD1457 !important;
            border-radius: 7px !important;
        }}
        div[data-testid="stMultiSelect"] [data-tag] *,
        div[data-testid="stMultiSelect"] [data-tag] span,
        div[data-testid="stMultiSelect"] [data-tag] button,
        div[data-testid="stMultiSelect"] [data-tag] svg {{
            color: #FFFFFF !important;
            fill: #FFFFFF !important;
            -webkit-text-fill-color: #FFFFFF !important;
            background: transparent !important;
        }}

        /* Dropdown Listbox Portals (`stSelectboxVirtualDropdown`, `stMultiSelectDropdown`, React Aria `listbox`) */
        div[data-testid="stSelectboxVirtualDropdown"],
        div[data-testid="stMultiSelectDropdown"],
        ul[data-testid="stSelectboxVirtualDropdown"],
        div[role="listbox"][data-rac],
        ul[role="listbox"] {{
            background-color: var(--ml-surface) !important;
            border: 1px solid var(--ml-border-strong) !important;
            border-radius: 11px !important;
            color: var(--ml-ink) !important;
            box-shadow: 0 16px 38px -8px rgba(0, 0, 0, {0.68 if is_dark else 0.18}) !important;
        }}
        div[data-testid="stSelectboxVirtualDropdown"] [role="option"],
        div[data-testid="stMultiSelectDropdown"] [role="option"],
        div[role="listbox"][data-rac] [role="option"],
        ul[role="listbox"] li[role="option"] {{
            background-color: transparent !important;
            color: var(--ml-ink) !important;
        }}
        div[data-testid="stSelectboxVirtualDropdown"] [role="option"] *,
        div[data-testid="stMultiSelectDropdown"] [role="option"] *,
        div[role="listbox"][data-rac] [role="option"] * {{
            color: inherit !important;
        }}
        div[data-testid="stSelectboxVirtualDropdown"] [role="option"]:hover,
        div[data-testid="stSelectboxVirtualDropdown"] [role="option"][data-hovered="true"],
        div[data-testid="stSelectboxVirtualDropdown"] [role="option"][data-focused="true"],
        div[data-testid="stSelectboxVirtualDropdown"] [role="option"][aria-selected="true"],
        div[data-testid="stMultiSelectDropdown"] [role="option"]:hover,
        div[data-testid="stMultiSelectDropdown"] [role="option"][data-hovered="true"],
        div[data-testid="stMultiSelectDropdown"] [role="option"][data-focused="true"],
        div[data-testid="stMultiSelectDropdown"] [role="option"][aria-selected="true"] {{
            background-color: var(--ml-primary-soft) !important;
            color: var(--ml-primary) !important;
            font-weight: 600 !important;
        }}

        /* Toast Notifications (`stToast` — Offset below Topbar & Fix White-on-White in Dark Mode!) */
        div[data-testid="stToastContainer"],
        .stToastContainer {{
            top: 5.6rem !important;
            right: 1.1rem !important;
            pointer-events: none !important;
        }}
        div[data-testid="stToast"] {{
            pointer-events: auto !important;
            background-color: var(--ml-surface) !important;
            color: var(--ml-ink) !important;
            border: 1px solid var(--ml-primary-border) !important;
            border-left: 4px solid var(--ml-primary) !important;
            border-radius: 13px !important;
            box-shadow: 0 14px 34px -6px rgba(0, 0, 0, {0.68 if is_dark else 0.18}) !important;
        }}
        div[data-testid="stToast"] [data-testid="stToastText"],
        div[data-testid="stToast"] [data-testid="stToastText"] *,
        div[data-testid="stToast"] p,
        div[data-testid="stToast"] span:not([data-testid="stIconMaterial"]) {{
            color: var(--ml-ink) !important;
        }}
        div[data-testid="stToast"] [data-testid="stToastDynamicIcon"],
        div[data-testid="stToast"] [data-testid="stToastDynamicIcon"] *,
        div[data-testid="stToast"] span[data-testid="stIconMaterial"] {{
            color: var(--ml-primary) !important;
            fill: var(--ml-primary) !important;
        }}
        div[data-testid="stToast"] [data-testid="stToastViewButton"] {{
            color: var(--ml-primary) !important;
            background: transparent !important;
            font-weight: 600 !important;
        }}
        div[data-testid="stToast"] button[aria-label="Close"] {{
            color: var(--ml-muted) !important;
            background: transparent !important;
        }}
        div[data-testid="stToast"] button[aria-label="Close"]:hover {{
            color: var(--ml-primary) !important;
        }}

        /* Tooltips (`div[role="tooltip"]` is only the FloatingUI anchor wrapper; `.stTooltipContent` is the card) */
        div[role="tooltip"] {{
            background: transparent !important;
            border: none !important;
            box-shadow: none !important;
            padding: 0 !important;
        }}
        [data-testid="stTooltipContent"],
        [data-testid="stTooltipErrorContent"],
        .stTooltipContent {{
            background-color: var(--ml-surface) !important;
            color: var(--ml-ink) !important;
            border: 1px solid var(--ml-border-strong) !important;
            border-radius: 9px !important;
            padding: 6px 11px !important;
            box-shadow: 0 10px 24px -6px rgba(0, 0, 0, {0.62 if is_dark else 0.18}) !important;
        }}
        [data-testid="stTooltipContent"] *,
        [data-testid="stTooltipContent"] div[data-testid="stMarkdownContainer"] p,
        [data-testid="stTooltipContent"] p,
        [data-testid="stTooltipContent"] span,
        [data-testid="stTooltipErrorContent"] *,
        .stTooltipContent * {{
            color: var(--ml-ink) !important;
            -webkit-text-fill-color: var(--ml-ink) !important;
            background: transparent !important;
        }}

        /* Streamlit 1.67 React Aria Checkbox & Switch/Toggle (`Checkbox.CaT4asBe.js`) */
        div[data-testid="stCheckbox"]:not(:has(input[role="switch"])) label > div:first-of-type {{
            background-color: var(--ml-input-bg) !important;
            border: 1.5px solid {'#7E6B9C' if is_dark else '#64748B'} !important;
            border-radius: 5px !important;
            transition: background-color 140ms ease, border-color 140ms ease !important;
        }}
        div[data-testid="stCheckbox"]:not(:has(input[role="switch"])) label[data-selected="true"] > div:first-of-type,
        div[data-testid="stCheckbox"]:not(:has(input[role="switch"])) label:has(input:checked) > div:first-of-type {{
            background-color: #C2185B !important;
            border-color: #C2185B !important;
        }}
        div[data-testid="stCheckbox"]:not(:has(input[role="switch"])) label > div:first-of-type svg,
        div[data-testid="stCheckbox"]:not(:has(input[role="switch"])) label > div:first-of-type polyline {{
            stroke: #FFFFFF !important;
            color: #FFFFFF !important;
            fill: none !important;
        }}
        div[data-testid="stCheckbox"]:has(input[role="switch"]) label > div:first-of-type {{
            background-color: {'#36294E' if is_dark else '#CBD5E1'} !important;
            border: 1px solid {'#6B5394' if is_dark else '#94A3B8'} !important;
            transition: background-color 150ms ease, border-color 150ms ease !important;
        }}
        div[data-testid="stCheckbox"]:has(input[role="switch"]) label[data-selected="true"] > div:first-of-type,
        div[data-testid="stCheckbox"]:has(input[role="switch"]) label:has(input:checked) > div:first-of-type {{
            background-color: #C2185B !important;
            border-color: #AD1457 !important;
        }}
        div[data-testid="stCheckbox"]:has(input[role="switch"]) label > div:first-of-type > div {{
            background-color: #FFFFFF !important;
            box-shadow: 0 1px 3px rgba(0, 0, 0, 0.32) !important;
        }}

        /* React Aria DateInput & Calendar Popup (Streamlit 1.67 — Dual Light/Dark Mode!) */
        div[data-testid="stDateInputField"] {{
            background-color: {input_bg} !important;
            border: 1px solid var(--ml-border-strong) !important;
            border-radius: 9px !important;
            color: var(--ml-ink) !important;
            transition: border-color 160ms ease, box-shadow 160ms ease;
        }}
        div[data-testid="stDateInputField"]:focus-within {{
            border-color: var(--ml-primary) !important;
            box-shadow: 0 0 0 2px rgba(219, 39, 119, 0.20) !important;
        }}
        div[data-testid="stDateInputField"] span[role="spinbutton"],
        div[data-testid="stDateInputField"] span[data-type="literal"] {{
            color: var(--ml-ink) !important;
            -webkit-text-fill-color: var(--ml-ink) !important;
            background-color: transparent !important;
        }}
        div[data-testid="stDateInputField"] span[role="spinbutton"]:focus,
        div[data-testid="stDateInputField"] span[role="spinbutton"][data-focused="true"] {{
            background-color: #C2185B !important;
            color: #FFFFFF !important;
            -webkit-text-fill-color: #FFFFFF !important;
            border-radius: 4px !important;
        }}
        button[data-testid="stDateInputCalendarButton"] {{
            background-color: transparent !important;
            color: var(--ml-muted) !important;
        }}
        button[data-testid="stDateInputCalendarButton"] svg {{
            color: var(--ml-muted) !important;
            fill: var(--ml-muted) !important;
        }}
        button[data-testid="stDateInputCalendarButton"]:hover svg {{
            color: var(--ml-primary) !important;
            fill: var(--ml-primary) !important;
        }}

        div[data-testid="stDateInputCalendar"] {{
            background-color: var(--ml-surface) !important;
            color: var(--ml-ink) !important;
            border: 1px solid var(--ml-border-strong) !important;
            border-radius: 14px !important;
            box-shadow: 0 18px 42px -10px rgba(0, 0, 0, {0.65 if is_dark else 0.18}) !important;
        }}
        div[data-testid="stDateInputCalendar"] header,
        div[data-testid="stDateInputCalendar"] div[role="application"],
        div[data-testid="stDateInputCalendar"] table[role="grid"] {{
            background-color: transparent !important;
            color: var(--ml-ink) !important;
        }}
        div[data-testid="stDateInputCalendar"] header button {{
            background-color: transparent !important;
            color: var(--ml-ink) !important;
        }}
        div[data-testid="stDateInputCalendar"] header button:hover,
        div[data-testid="stDateInputCalendar"] header button[data-hovered="true"] {{
            background-color: var(--ml-primary-soft) !important;
            color: var(--ml-primary) !important;
        }}
        div[data-testid="stDateInputCalendar"] header button svg {{
            color: var(--ml-ink-sec) !important;
            fill: var(--ml-ink-sec) !important;
        }}
        div[data-testid="stDateInputCalendar"] thead.react-aria-CalendarGridHeader th {{
            color: var(--ml-muted) !important;
            font-weight: 600 !important;
        }}
        div[data-testid="stDateInputCalendar"] tbody.react-aria-CalendarGridBody div[role="button"] {{
            color: var(--ml-ink) !important;
            background-color: transparent !important;
        }}
        div[data-testid="stDateInputCalendar"] tbody.react-aria-CalendarGridBody div[role="button"]:hover,
        div[data-testid="stDateInputCalendar"] tbody.react-aria-CalendarGridBody div[role="button"][data-hovered="true"] {{
            background-color: var(--ml-primary-soft) !important;
            color: var(--ml-primary) !important;
        }}
        div[data-testid="stDateInputCalendar"] tbody.react-aria-CalendarGridBody div[role="button"][data-today="true"] {{
            color: var(--ml-primary) !important;
            font-weight: 700 !important;
        }}
        div[data-testid="stDateInputCalendar"] tbody.react-aria-CalendarGridBody div[role="button"][data-outside-month="true"],
        div[data-testid="stDateInputCalendar"] tbody.react-aria-CalendarGridBody div[role="button"][data-disabled="true"] {{
            color: var(--ml-muted) !important;
            opacity: 0.42 !important;
        }}
        div[data-testid="stDateInputCalendar"] tbody.react-aria-CalendarGridBody div[role="button"][data-selected="true"] {{
            background-color: #C2185B !important;
            color: #FFFFFF !important;
            font-weight: 700 !important;
            opacity: 1 !important;
        }}
        div[role="listbox"][data-rac] {{
            background-color: var(--ml-surface) !important;
            border: 1px solid var(--ml-border-strong) !important;
            border-radius: 10px !important;
            box-shadow: 0 12px 30px -8px rgba(0, 0, 0, {0.65 if is_dark else 0.16}) !important;
        }}
        div[role="listbox"][data-rac] div[role="option"] {{
            background-color: transparent !important;
            color: var(--ml-ink) !important;
        }}
        div[role="listbox"][data-rac] div[role="option"]:hover,
        div[role="listbox"][data-rac] div[role="option"][data-hovered="true"],
        div[role="listbox"][data-rac] div[role="option"][data-focused="true"],
        div[role="listbox"][data-rac] div[role="option"][aria-selected="true"],
        div[role="listbox"][data-rac] div[role="option"][data-selected="true"] {{
            background-color: var(--ml-primary-soft) !important;
            color: var(--ml-primary) !important;
            font-weight: 600 !important;
        }}

        /* Segmented Controls (Period filter, Cash Flow toggle) — prevent left-edge clipping! */
        div[data-testid="stButtonGroup"],
        div[data-testid="stButtonGroup"] > div {{
            flex-wrap: wrap !important;
            justify-content: flex-start !important;
            overflow: visible !important;
        }}
        div[data-testid="stButtonGroup"] button,
        button[data-testid="stBaseButton-segmented_control"],
        button[data-testid="stBaseButton-pills"] {{
            background-color: var(--ml-surface-alt) !important;
            color: var(--ml-ink-sec) !important;
            border: 1px solid var(--ml-border-strong) !important;
            transition: all 160ms ease !important;
        }}
        div[data-testid="stButtonGroup"] button *,
        button[data-testid="stBaseButton-segmented_control"] * {{
            color: var(--ml-ink-sec) !important;
        }}
        div[data-testid="stButtonGroup"] button[aria-pressed="true"],
        div[data-testid="stButtonGroup"] button[aria-checked="true"],
        div[role="radiogroup"] button[role="radio"][aria-checked="true"],
        button[data-variant="segmented_control"][data-selected="true"],
        button[data-testid="stBaseButton-segmented_controlActive"],
        button[data-testid="stBaseButton-pillsActive"] {{
            background-color: var(--ml-primary-soft) !important;
            color: var(--ml-primary) !important;
            border: 1px solid var(--ml-primary-border) !important;
        }}
        div[data-testid="stButtonGroup"] button[aria-pressed="true"] *,
        div[data-testid="stButtonGroup"] button[aria-checked="true"] *,
        div[role="radiogroup"] button[role="radio"][aria-checked="true"] *,
        button[data-variant="segmented_control"][data-selected="true"] *,
        button[data-testid="stBaseButton-segmented_controlActive"] * {{
            color: var(--ml-primary) !important;
            font-weight: 700 !important;
        }}

        div[data-testid="stAlert"],
        div[data-testid="stAlertContainer"] {{
            background-color: {p['surface_alt'] if is_dark else p['primary_soft']} !important;
            border: 1px solid {p['border_strong'] if is_dark else p['primary_border']} !important;
            border-radius: 11px !important;
            color: var(--ml-ink) !important;
        }}
        div[data-testid="stAlert"] *,
        div[data-testid="stAlertContainer"] * {{
            color: var(--ml-ink) !important;
        }}

        /* ==============================================================
           FINTECH LEDGER TABLE WITH STICKY TOTALS FOOTER (PART 1)
           ============================================================== */
        .ml-tx-table-wrap {{
            width: 100%;
            max-height: 410px;
            overflow-x: auto;
            overflow-y: auto;
            border: 1px solid var(--ml-border);
            border-radius: 11px;
            background: var(--ml-surface);
        }}
        .ml-tx-table {{
            width: 100%;
            border-collapse: separate;
            border-spacing: 0;
            font-size: 0.80rem;
            color: var(--ml-ink);
        }}
        .ml-tx-table thead th {{
            position: sticky;
            top: 0;
            background: var(--ml-surface-alt);
            color: var(--ml-muted);
            font-size: 0.69rem;
            font-weight: 600;
            text-transform: uppercase;
            letter-spacing: 0.04em;
            text-align: left;
            padding: 9px 9px;
            white-space: nowrap;
            border-bottom: 1px solid var(--ml-border);
            z-index: 2;
        }}
        .ml-tx-table tbody td {{
            padding: 8px 9px;
            border-bottom: 1px solid var(--ml-border);
            color: var(--ml-ink);
            vertical-align: middle;
            transition: background-color 140ms ease;
        }}
        .ml-tx-table tbody tr:hover td {{
            background: var(--ml-surface-alt);
        }}
        .ml-tx-table tfoot td {{
            position: sticky;
            bottom: 0;
            z-index: 2;
            background: {p['primary_soft']};
            color: var(--ml-ink);
            border-top: 2px solid var(--ml-primary-border);
            padding: 10px 13px;
            font-weight: 700;
            font-size: 0.82rem;
        }}
        .ml-totals-bar {{
            display: flex;
            flex-wrap: wrap;
            justify-content: space-between;
            align-items: center;
            gap: 12px;
            padding: 11px 15px;
            margin-top: 8px;
            border-radius: 11px;
            background: var(--ml-primary-soft);
            border: 1px solid var(--ml-primary-border);
            animation: mlFadeUp 260ms ease both;
        }}
        .ml-cat-dot {{
            display: inline-block;
            width: 7px;
            height: 7px;
            border-radius: 50%;
            margin-right: 7px;
            vertical-align: middle;
        }}

        /* Tabs, Dialogs, Popovers, Expanders */
        button[data-baseweb="tab"] p {{
            color: var(--ml-muted) !important;
            font-weight: 600 !important;
        }}
        button[data-baseweb="tab"][aria-selected="true"] p {{
            color: var(--ml-primary) !important;
        }}
        div[data-baseweb="tab-highlight"] {{
            background-color: var(--ml-primary) !important;
        }}
        div[data-testid="stCodeBlock"] pre, pre, code {{
            background-color: {code_bg} !important;
            color: {code_ink} !important;
        }}
        /* FileUploader (`<section data-testid="stFileUploaderDropzone">` in Streamlit 1.67) */
        section[data-testid="stFileUploaderDropzone"],
        div[data-testid="stFileUploaderDropzone"],
        [data-testid="stFileUploaderDropzone"] {{
            background-color: var(--ml-surface-alt) !important;
            border: 1.5px dashed var(--ml-border-strong) !important;
            border-radius: 12px !important;
            padding: 12px 14px !important;
            min-height: 62px !important;
            color: var(--ml-ink) !important;
        }}
        [data-testid="stFileUploaderDropzoneInstructions"] *,
        [data-testid="stFileUploaderDropzone"] small,
        [data-testid="stFileUploaderDropzone"] span,
        [data-testid="stFileUploaderDropzone"] div {{
            color: var(--ml-ink-sec) !important;
        }}
        [data-testid="stFileUploaderDropzone"] button {{
            background-color: {btn_bg} !important;
            color: var(--ml-ink) !important;
            border: 1px solid var(--ml-border-strong) !important;
            border-radius: 9px !important;
            padding: 0.30rem 0.85rem !important;
        }}
        [data-testid="stFileUploaderDropzone"] button *,
        [data-testid="stFileUploaderDropzone"] button span,
        [data-testid="stFileUploaderDropzone"] button svg {{
            color: var(--ml-ink) !important;
            fill: var(--ml-ink) !important;
        }}
        [data-testid="stFileUploader"] [data-testid="stFileUploaderFile"] *,
        [data-testid="stFileUploaderFileName"] {{
            color: var(--ml-ink) !important;
        }}
        div[data-testid="stNumberInputContainer"],
        div[data-testid="stNumberInputContainer"] > div {{
            background-color: {input_bg} !important;
            border-color: var(--ml-border-strong) !important;
        }}
        div[data-testid="stPopoverBody"] [data-testid="stMarkdownContainer"] p,
        div[data-testid="stPopoverBody"] [data-testid="stWidgetLabel"] p,
        div[data-testid="stPopoverBody"] label {{
            color: var(--ml-ink) !important;
        }}
        div[data-testid="stPopoverBody"] [data-testid="stCaptionContainer"] p {{
            color: var(--ml-muted) !important;
        }}
        div[data-testid="stChatMessage"] {{
            background-color: var(--ml-surface) !important;
            border: 1px solid var(--ml-border) !important;
            border-radius: 13px !important;
            animation: mlFadeUp 240ms ease both;
        }}
        div[data-testid="stExpander"],
        div[data-testid="stExpander"] details {{
            background-color: var(--ml-surface) !important;
            border: 1px solid var(--ml-border) !important;
            border-radius: 11px !important;
            color: var(--ml-ink) !important;
        }}
        div[data-testid="stExpander"] details {{
            border: none !important;
        }}
        div[data-testid="stExpander"] summary,
        div[data-testid="stExpander"] details[open] > summary {{
            background-color: var(--ml-surface-alt) !important;
            color: var(--ml-ink) !important;
            border-radius: 10px !important;
        }}
        div[data-testid="stExpander"] summary:hover {{
            background-color: var(--ml-primary-soft) !important;
            color: var(--ml-primary) !important;
        }}
        div[data-testid="stExpander"] summary *,
        div[data-testid="stExpander"] summary span,
        div[data-testid="stExpander"] summary p,
        div[data-testid="stExpander"] summary svg {{
            color: var(--ml-ink) !important;
            fill: var(--ml-ink) !important;
        }}
        div[data-testid="stExpander"] summary:hover *,
        div[data-testid="stExpander"] summary:hover span,
        div[data-testid="stExpander"] summary:hover p,
        div[data-testid="stExpander"] summary:hover svg {{
            color: var(--ml-primary) !important;
            fill: var(--ml-primary) !important;
        }}
        div[data-testid="stExpanderDetails"] {{
            background-color: var(--ml-surface) !important;
            color: var(--ml-ink) !important;
            border-top: 1px solid var(--ml-border) !important;
        }}
        /* Streamlit 1.67 Modal/Dialog Portal (`div[data-testid="stDialog"] > div` holds bgColor; inner Dialog is `<section role="dialog">`) */
        div[data-testid="stDialog"] {{
            background-color: {'rgba(5, 3, 12, 0.72)' if is_dark else 'rgba(15, 23, 42, 0.42)'} !important;
        }}
        div[data-testid="stDialog"] > div,
        div[data-testid="stDialog"] [role="dialog"],
        div[data-testid="stDialog"] section[role="dialog"],
        div[data-testid="stDialog"] div[role="dialog"] {{
            background-color: var(--ml-surface) !important;
            color: var(--ml-ink) !important;
            border-color: var(--ml-border-strong) !important;
            border-radius: 16px !important;
        }}
        div[data-testid="stDialog"] > div {{
            border: 1px solid var(--ml-border-strong) !important;
            box-shadow: 0 24px 60px -12px rgba(0, 0, 0, {0.72 if is_dark else 0.24}) !important;
        }}
        div[data-testid="stDialog"] h1,
        div[data-testid="stDialog"] h2,
        div[data-testid="stDialog"] h3,
        div[data-testid="stDialog"] h4,
        div[data-testid="stDialog"] [data-testid="stHeadingWithActionElements"] *,
        div[data-testid="stDialog"] [data-testid="stWidgetLabel"] p,
        div[data-testid="stDialog"] [data-testid="stWidgetLabel"] label {{
            color: var(--ml-ink) !important;
        }}
        div[data-testid="stDialog"] [data-testid="stCaptionContainer"] p {{
            color: var(--ml-muted) !important;
        }}
        div[data-testid="stDialog"] a {{
            color: var(--ml-primary) !important;
        }}
        div[data-testid="stDialog"] button[aria-label="Close"] {{
            color: var(--ml-ink) !important;
            background: transparent !important;
            border-radius: 8px !important;
        }}
        div[data-testid="stDialog"] button[aria-label="Close"]:hover {{
            color: var(--ml-primary) !important;
            background: var(--ml-primary-soft) !important;
        }}
        div[data-testid="stForm"] {{
            background-color: var(--ml-surface-alt) !important;
            border-color: var(--ml-border) !important;
            border-radius: 14px !important;
        }}
        button[data-testid="stNumberInputStepUp"],
        button[data-testid="stNumberInputStepDown"] {{
            background-color: var(--ml-surface-alt) !important;
            color: var(--ml-ink) !important;
            border-color: var(--ml-border-strong) !important;
        }}
        button[data-testid="stNumberInputStepUp"] svg,
        button[data-testid="stNumberInputStepDown"] svg {{
            fill: var(--ml-ink) !important;
            color: var(--ml-ink) !important;
        }}
        /* Bottom Fixed Chat Dock (`stBottom` — fix stark white bar in Dark Mode!) */
        div[data-testid="stBottom"] {{
            background: transparent !important;
        }}
        div[data-testid="stBottom"] > div {{
            background: {'linear-gradient(180deg, rgba(13, 10, 20, 0.0) 0%, rgba(13, 10, 20, 0.90) 34%, #0D0A14 100%)' if is_dark else 'linear-gradient(180deg, rgba(247, 246, 250, 0.0) 0%, rgba(247, 246, 250, 0.90) 34%, #F7F6FA 100%)'} !important;
            background-color: transparent !important;
        }}
        div[data-testid="stBottomBlockContainer"] {{
            background: transparent !important;
            padding-top: 12px !important;
            padding-bottom: 18px !important;
            max-width: 920px !important;
        }}
        div[data-testid="stChatInput"],
        div[data-testid="stChatInput"] > div {{
            background-color: {'#1B152E' if is_dark else '#FFFFFF'} !important;
            color: var(--ml-ink) !important;
            border: 1.5px solid {'#5E417B' if is_dark else p['border_strong']} !important;
            border-radius: 16px !important;
            box-shadow: {'0 10px 30px -6px rgba(0, 0, 0, 0.65), 0 0 0 1px rgba(244, 114, 182, 0.14)' if is_dark else '0 8px 24px -6px rgba(24, 16, 36, 0.10)'} !important;
            transition: border-color 180ms ease, box-shadow 180ms ease !important;
        }}
        div[data-testid="stChatInput"] > div:focus-within {{
            border-color: var(--ml-primary) !important;
            box-shadow: {'0 10px 30px -6px rgba(0, 0, 0, 0.72), 0 0 0 3px rgba(244, 114, 182, 0.25)' if is_dark else '0 8px 26px -6px rgba(194, 24, 91, 0.16), 0 0 0 3px rgba(194, 24, 91, 0.14)'} !important;
        }}
        div[data-testid="stChatInput"] textarea,
        textarea[data-testid="stChatInputTextArea"] {{
            background-color: transparent !important;
            color: var(--ml-ink) !important;
            -webkit-text-fill-color: var(--ml-ink) !important;
            font-weight: 500 !important;
        }}
        div[data-testid="stChatInput"] textarea::placeholder,
        textarea[data-testid="stChatInputTextArea"]::placeholder {{
            color: {'#C8C1DC' if is_dark else '#64748B'} !important;
            -webkit-text-fill-color: {'#C8C1DC' if is_dark else '#64748B'} !important;
            opacity: 1 !important;
        }}
        button[data-testid="stChatInputSubmitButton"]:disabled {{
            background-color: var(--ml-surface-alt) !important;
            color: var(--ml-muted) !important;
            border: 1px solid var(--ml-border-strong) !important;
            border-radius: 11px !important;
        }}
        button[data-testid="stChatInputSubmitButton"]:disabled svg {{
            fill: var(--ml-muted) !important;
            color: var(--ml-muted) !important;
        }}
        button[data-testid="stChatInputSubmitButton"]:not(:disabled) {{
            background: linear-gradient(135deg, #D81B60 0%, #AD1457 100%) !important;
            color: #FFFFFF !important;
            border: 1px solid #AD1457 !important;
            border-radius: 11px !important;
        }}
        button[data-testid="stChatInputSubmitButton"]:not(:disabled) svg {{
            fill: #FFFFFF !important;
            color: #FFFFFF !important;
        }}

        /* ==============================================================
           SURFACES, KPI CARDS & ANIMATED STAGGER
           ============================================================== */
        div[data-testid="stVerticalBlockBorderWrapper"] {{
            background-color: var(--ml-surface) !important;
            border-color: var(--ml-border) !important;
            border-radius: 13px !important;
            box-shadow: {card_shadow};
            transition: border-color 200ms ease, box-shadow 200ms ease, transform 200ms ease;
        }}

        .ml-kpi-card {{
            background: var(--ml-surface);
            border: 1px solid var(--ml-border);
            border-radius: 13px;
            padding: 13px 13px;
            box-shadow: {card_shadow};
            transition: transform 200ms cubic-bezier(0.16, 1, 0.3, 1), border-color 200ms ease, box-shadow 200ms ease;
            height: 100%;
            overflow: hidden;
            animation: mlFadeUp 340ms cubic-bezier(0.16, 1, 0.3, 1) both;
        }}
        div[data-testid="stColumn"]:nth-child(1) .ml-kpi-card {{ animation-delay: 0ms; }}
        div[data-testid="stColumn"]:nth-child(2) .ml-kpi-card {{ animation-delay: 50ms; }}
        div[data-testid="stColumn"]:nth-child(3) .ml-kpi-card {{ animation-delay: 100ms; }}
        div[data-testid="stColumn"]:nth-child(4) .ml-kpi-card {{ animation-delay: 150ms; }}

        .ml-kpi-card:hover {{
            transform: translateY(-2px);
            border-color: var(--ml-primary-border);
            box-shadow: {card_hover_shadow};
        }}
        .ml-kpi-top {{
            display: flex;
            justify-content: space-between;
            align-items: center;
            gap: 6px;
            margin-bottom: 8px;
        }}
        .ml-kpi-label {{
            font-size: 0.67rem;
            font-weight: 600;
            color: var(--ml-muted) !important;
            text-transform: uppercase;
            letter-spacing: 0.05em;
            line-height: 1.25;
        }}
        .ml-kpi-icon {{
            width: 28px;
            height: 28px;
            border-radius: 8px;
            display: flex;
            align-items: center;
            justify-content: center;
            flex-shrink: 0;
            border: 1px solid rgba(194, 24, 91, 0.14);
        }}
        .ml-kpi-value {{
            font-family: 'IBM Plex Sans', -apple-system, sans-serif;
            font-variant-numeric: tabular-nums;
            font-feature-settings: "tnum" 1, "zero" 1;
            font-size: clamp(0.98rem, 1.18vw, 1.28rem);
            font-weight: 700;
            color: var(--ml-ink) !important;
            letter-spacing: -0.025em;
            line-height: 1.25;
            margin-bottom: 9px;
            white-space: nowrap;
            overflow: hidden;
            text-overflow: ellipsis;
        }}
        .ml-kpi-bottom {{
            display: flex;
            flex-wrap: wrap;
            justify-content: space-between;
            align-items: flex-end;
            gap: 6px;
        }}
        .ml-kpi-meta {{
            display: flex;
            flex-direction: column;
            gap: 4px;
            max-width: 100%;
        }}
        .ml-kpi-note {{
            font-size: 0.73rem;
            color: var(--ml-muted) !important;
            white-space: nowrap;
            overflow: hidden;
            text-overflow: ellipsis;
        }}
        .ml-spark-line {{
            animation: mlSparkDraw 800ms cubic-bezier(0.16, 1, 0.3, 1) both;
        }}

        /* Semantic Pills */
        .ml-pill {{
            display: inline-flex;
            align-items: center;
            gap: 5px;
            padding: 2px 8px;
            border-radius: 999px;
            font-size: 0.70rem;
            font-weight: 600;
            line-height: 1.3;
            white-space: nowrap;
            width: fit-content;
            max-width: 100%;
            overflow: hidden;
            text-overflow: ellipsis;
        }}
        .ml-pill-success {{ background: {p['success_soft']}; color: {p['success_dark'] if not is_dark else p['success']}; border: 1px solid {p['success_border']}; }}
        .ml-pill-danger  {{ background: {p['danger_soft']}; color: {p['danger_dark'] if not is_dark else p['danger']}; border: 1px solid {p['danger_border']}; }}
        .ml-pill-warning {{ background: {p['warning_soft']}; color: {p['warning_dark'] if not is_dark else p['warning']}; border: 1px solid {p['warning_border']}; }}
        .ml-pill-primary {{ background: {p['primary_soft']}; color: {p['primary']}; border: 1px solid {p['primary_border']}; }}
        .ml-pill-neutral {{ background: {p['surface_alt']}; color: {p['ink_secondary']}; border: 1px solid {p['border']}; }}

        /* Inline "Xem bill" action pill button directly inside Transaction Table row */
        a.ml-view-bill-link {{
            display: inline-flex;
            align-items: center;
            gap: 5px;
            padding: 3px 10px;
            border-radius: 999px;
            font-size: 0.72rem;
            font-weight: 700;
            line-height: 1.3;
            white-space: nowrap;
            text-decoration: none !important;
            color: {p['primary']} !important;
            background: {p['primary_soft']};
            border: 1px solid {p['primary_border']};
            cursor: pointer;
            transition: transform 150ms ease, background 150ms ease, box-shadow 150ms ease, color 150ms ease;
        }}
        a.ml-view-bill-link:hover {{
            background: linear-gradient(135deg, #D81B60 0%, #AD1457 100%);
            color: #FFFFFF !important;
            border-color: #AD1457;
            transform: translateY(-1px);
            box-shadow: 0 3px 10px rgba(194, 24, 91, 0.28);
        }}
        a.ml-view-bill-link svg {{
            flex-shrink: 0;
        }}
        /* Compact inline row delete button (×) inside Transaction Table */
        a.ml-del-tx-btn {{
            display: inline-flex;
            align-items: center;
            justify-content: center;
            width: 26px;
            height: 26px;
            border-radius: 7px;
            font-size: 1.05rem;
            font-weight: 600;
            line-height: 1;
            text-decoration: none !important;
            color: var(--ml-muted) !important;
            background: transparent;
            border: 1px solid transparent;
            cursor: pointer;
            transition: background-color 140ms ease, color 140ms ease, border-color 140ms ease, transform 140ms ease;
        }}
        a.ml-del-tx-btn:hover {{
            background: {p['danger_soft']};
            color: {p['danger']} !important;
            border-color: {p['danger_border']};
            transform: scale(1.06);
        }}
        div[data-testid="stElementContainer"]:has([data-testid="stBidiComponent"]) {{
            margin: 0 !important;
            padding: 0 !important;
            height: 0 !important;
            min-height: 0 !important;
            overflow: hidden !important;
        }}

        h1.ml-page-title, .ml-page-title {{
            font-size: 1.48rem !important;
            font-weight: 700 !important;
            color: var(--ml-ink) !important;
            letter-spacing: -0.025em !important;
            margin: 0 !important;
            padding: 0 !important;
            line-height: 1.25 !important;
        }}
        .ml-page-subtitle {{
            font-size: 0.85rem;
            color: var(--ml-muted) !important;
            margin-top: 3px;
        }}
        .ml-card-title {{
            font-size: 0.95rem;
            font-weight: 700;
            color: var(--ml-ink) !important;
            margin: 0 0 3px 0;
            display: flex;
            align-items: center;
            gap: 7px;
        }}
        .ml-card-caption {{
            font-size: 0.78rem;
            color: var(--ml-muted) !important;
            margin: 0 0 10px 0;
            line-height: 1.4;
        }}

        /* AI Insight Callout Banner (Image 5 Blush / Deep Plum with Magenta Border) */
        .ml-ai-banner {{
            background: linear-gradient(90deg, {p['primary_soft']} 0%, {p['surface']} 100%);
            border: 1px solid {p['primary_border']};
            border-left: 3.5px solid {p['primary']};
            border-radius: 12px;
            padding: 12px 16px;
            margin: 14px 0 16px 0;
            box-shadow: {card_shadow};
            animation: mlFadeUp 360ms cubic-bezier(0.16, 1, 0.3, 1) 120ms both;
        }}
        .ml-ai-banner-title {{
            font-size: 0.84rem;
            font-weight: 700;
            color: {p['primary']} !important;
            margin-bottom: 4px;
            display: flex;
            align-items: center;
            gap: 6px;
        }}
        .ml-ai-banner-body {{
            font-size: 0.84rem;
            color: var(--ml-ink-sec) !important;
            line-height: 1.52;
        }}

        .ml-list-item {{
            display: flex;
            justify-content: space-between;
            align-items: center;
            gap: 12px;
            padding: 11px 13px;
            border-radius: 11px;
            border: 1px solid var(--ml-border);
            background: var(--ml-surface-alt);
            margin-bottom: 9px;
            transition: transform 160ms ease, border-color 160ms ease;
        }}
        .ml-list-item:hover {{
            transform: translateY(-1px);
            border-color: var(--ml-border-strong);
        }}
        .ml-list-item-danger  {{ border-left: 3.5px solid {p['danger']}; }}
        .ml-list-item-primary {{ border-left: 3.5px solid {p['primary']}; }}
        .ml-list-item-warning {{ border-left: 3.5px solid {p['warning']}; }}
        .ml-list-item-success {{ border-left: 3.5px solid {p['success']}; }}

        .ml-progress-track {{
            width: 100%;
            height: 7px;
            background: var(--ml-border);
            border-radius: 999px;
            overflow: hidden;
            margin: 6px 0 8px 0;
        }}
        .ml-progress-fill {{
            height: 100%;
            border-radius: 999px;
            transform-origin: left center;
            animation: mlProgressGrow 680ms cubic-bezier(0.16, 1, 0.3, 1) both;
        }}

        .ml-num {{
            font-family: 'JetBrains Mono', 'IBM Plex Sans', monospace;
            font-variant-numeric: tabular-nums;
            font-feature-settings: "tnum" 1;
            letter-spacing: -0.015em;
        }}
        button:focus-visible, input:focus-visible, textarea:focus-visible, a:focus-visible {{
            outline: 2px solid var(--ml-primary) !important;
            outline-offset: 2px !important;
        }}

        .ml-avatar-circle {{
            width: 34px;
            height: 34px;
            border-radius: 50%;
            background: linear-gradient(135deg, #F472B6, #9D174D);
            color: #FFFFFF;
            font-weight: 700;
            font-size: 0.78rem;
            display: flex;
            align-items: center;
            justify-content: center;
            flex-shrink: 0;
            overflow: hidden;
            border: 1.5px solid rgba(255, 255, 255, 0.55);
        }}
        .ml-avatar-circle img {{
            width: 100%;
            height: 100%;
            object-fit: cover;
        }}

        .ml-google-oauth-link {{
            display: flex;
            align-items: center;
            justify-content: center;
            gap: 10px;
            width: 100%;
            padding: 11px 16px;
            border-radius: 10px;
            background: #FFFFFF;
            color: #18181B !important;
            border: 1px solid #D6CCE0;
            font-weight: 600;
            font-size: 0.92rem;
            text-decoration: none !important;
            box-shadow: 0 2px 6px rgba(24, 16, 36, 0.08);
            transition: transform 160ms ease, box-shadow 160ms ease, border-color 160ms ease;
        }}
        .ml-google-oauth-link:hover {{
            transform: translateY(-1px);
            box-shadow: 0 6px 18px rgba(194, 24, 91, 0.18);
            border-color: #C2185B;
        }}
        .ml-feature-row {{
            display: flex;
            align-items: flex-start;
            gap: 12px;
            padding: 12px 14px;
            border-radius: 12px;
            background: var(--ml-surface);
            border: 1px solid var(--ml-border);
            margin-bottom: 10px;
        }}
        .ml-live-dot {{
            width: 7px;
            height: 7px;
            border-radius: 50%;
            background: #10B981;
            display: inline-block;
            animation: mlLivePulse 2.2s infinite ease-in-out;
        }}

        /* ==============================================================
           MAIN WORKSPACE BUTTONS (Raspberry-Magenta CTA & Crisp Secondary)
           ============================================================== */
        button {{ cursor: pointer !important; }}

        main button[data-testid="stBaseButton-primary"],
        main button[data-testid="stBaseButton-primaryFormSubmit"],
        div[data-testid="stDialog"] button[data-testid="stBaseButton-primary"],
        div[data-testid="stDialog"] button[data-testid="stBaseButton-primaryFormSubmit"],
        [role="dialog"] button[data-testid="stBaseButton-primary"],
        [role="dialog"] button[data-testid="stBaseButton-primaryFormSubmit"],
        div[data-testid="stPopoverBody"] button[data-testid="stBaseButton-primary"],
        div[data-testid="stPopoverBody"] button[data-testid="stBaseButton-primaryFormSubmit"] {{
            background: linear-gradient(135deg, #C2185B 0%, #9D174D 100%) !important;
            background-color: #C2185B !important;
            color: #FFFFFF !important;
            border: 1px solid #9D174D !important;
            border-radius: 10px !important;
            font-weight: 600 !important;
            box-shadow: 0 3px 10px rgba(194, 24, 91, 0.25) !important;
            transition: box-shadow 160ms ease, filter 160ms ease !important;
        }}
        main button[data-testid="stBaseButton-primary"]:hover,
        main button[data-testid="stBaseButton-primaryFormSubmit"]:hover,
        div[data-testid="stDialog"] button[data-testid="stBaseButton-primary"]:hover,
        div[data-testid="stDialog"] button[data-testid="stBaseButton-primaryFormSubmit"]:hover,
        [role="dialog"] button[data-testid="stBaseButton-primary"]:hover,
        [role="dialog"] button[data-testid="stBaseButton-primaryFormSubmit"]:hover,
        div[data-testid="stPopoverBody"] button[data-testid="stBaseButton-primary"]:hover,
        div[data-testid="stPopoverBody"] button[data-testid="stBaseButton-primaryFormSubmit"]:hover {{
            box-shadow: 0 6px 16px rgba(216, 27, 96, 0.36) !important;
            filter: brightness(1.06) !important;
        }}
        main button[data-testid="stBaseButton-primary"] *,
        main button[data-testid="stBaseButton-primaryFormSubmit"] *,
        div[data-testid="stDialog"] button[data-testid="stBaseButton-primary"] *,
        div[data-testid="stDialog"] button[data-testid="stBaseButton-primaryFormSubmit"] *,
        [role="dialog"] button[data-testid="stBaseButton-primary"] *,
        [role="dialog"] button[data-testid="stBaseButton-primaryFormSubmit"] *,
        div[data-testid="stPopoverBody"] button[data-testid="stBaseButton-primary"] *,
        div[data-testid="stPopoverBody"] button[data-testid="stBaseButton-primaryFormSubmit"] * {{
            color: #FFFFFF !important;
            -webkit-text-fill-color: #FFFFFF !important;
            fill: #FFFFFF !important;
        }}
        button[data-testid="stPopoverButton"] * {{
            pointer-events: none !important;
        }}

        main button[data-testid="stBaseButton-secondary"],
        main button[data-testid="stBaseButton-secondaryFormSubmit"],
        main div[data-testid="stPopover"] > div > button,
        main div[data-testid="stPopover"] button[data-testid="stPopoverButton"],
        div[data-testid="stDialog"] button[data-testid="stBaseButton-secondary"],
        div[data-testid="stDialog"] button[data-testid="stBaseButton-secondaryFormSubmit"],
        div[data-testid="stPopoverBody"] button[data-testid="stBaseButton-secondary"],
        div[data-testid="stPopoverBody"] button[data-testid="stBaseButton-secondaryFormSubmit"] {{
            background-color: {btn_bg} !important;
            color: var(--ml-ink) !important;
            border: 1px solid var(--ml-border-strong) !important;
            border-radius: 10px !important;
            font-weight: 500 !important;
            transition: transform 160ms ease, border-color 160ms ease, background-color 160ms ease !important;
        }}
        main button[data-testid="stBaseButton-secondary"] *,
        main button[data-testid="stBaseButton-secondaryFormSubmit"] *,
        main div[data-testid="stPopover"] > div > button *,
        main div[data-testid="stPopover"] button[data-testid="stPopoverButton"] *,
        div[data-testid="stDialog"] button[data-testid="stBaseButton-secondary"] *,
        div[data-testid="stDialog"] button[data-testid="stBaseButton-secondaryFormSubmit"] *,
        div[data-testid="stPopoverBody"] button[data-testid="stBaseButton-secondary"] *,
        div[data-testid="stPopoverBody"] button[data-testid="stBaseButton-secondaryFormSubmit"] * {{
            color: var(--ml-ink) !important;
            fill: var(--ml-ink) !important;
        }}
        main button[data-testid="stBaseButton-secondary"]:hover,
        main button[data-testid="stBaseButton-secondaryFormSubmit"]:hover,
        div[data-testid="stDialog"] button[data-testid="stBaseButton-secondary"]:hover,
        div[data-testid="stDialog"] button[data-testid="stBaseButton-secondaryFormSubmit"]:hover,
        div[data-testid="stPopoverBody"] button[data-testid="stBaseButton-secondary"]:hover,
        div[data-testid="stPopoverBody"] button[data-testid="stBaseButton-secondaryFormSubmit"]:hover {{
            border-color: var(--ml-primary) !important;
            background-color: {btn_hover_bg} !important;
            transform: translateY(-1px) !important;
        }}
        main div[data-testid="stPopover"] > div > button:hover,
        main div[data-testid="stPopover"] button[data-testid="stPopoverButton"]:hover {{
            border-color: var(--ml-primary) !important;
            background-color: {btn_hover_bg} !important;
            transform: none !important;
        }}
        main button[data-testid="stBaseButton-secondary"]:hover *,
        main button[data-testid="stBaseButton-secondaryFormSubmit"]:hover *,
        main div[data-testid="stPopover"] > div > button:hover *,
        main div[data-testid="stPopover"] button[data-testid="stPopoverButton"]:hover *,
        div[data-testid="stDialog"] button[data-testid="stBaseButton-secondary"]:hover *,
        div[data-testid="stDialog"] button[data-testid="stBaseButton-secondaryFormSubmit"]:hover *,
        div[data-testid="stPopoverBody"] button[data-testid="stBaseButton-secondary"]:hover *,
        div[data-testid="stPopoverBody"] button[data-testid="stBaseButton-secondaryFormSubmit"]:hover * {{
            color: var(--ml-primary) !important;
            fill: var(--ml-primary) !important;
        }}
        main button[data-testid="stBaseButton-tertiary"],
        main button[data-testid="stBaseButton-tertiaryFormSubmit"],
        div[data-testid="stDialog"] button[data-testid="stBaseButton-tertiary"],
        div[data-testid="stDialog"] button[data-testid="stBaseButton-tertiaryFormSubmit"],
        div[data-testid="stPopoverBody"] button[data-testid="stBaseButton-tertiary"],
        div[data-testid="stPopoverBody"] button[data-testid="stBaseButton-tertiaryFormSubmit"] {{
            background-color: transparent !important;
            color: var(--ml-ink-sec) !important;
            border: 1px solid transparent !important;
            border-radius: 10px !important;
        }}
        main button[data-testid="stBaseButton-tertiary"] *,
        main button[data-testid="stBaseButton-tertiaryFormSubmit"] *,
        div[data-testid="stDialog"] button[data-testid="stBaseButton-tertiary"] *,
        div[data-testid="stDialog"] button[data-testid="stBaseButton-tertiaryFormSubmit"] *,
        div[data-testid="stPopoverBody"] button[data-testid="stBaseButton-tertiary"] *,
        div[data-testid="stPopoverBody"] button[data-testid="stBaseButton-tertiaryFormSubmit"] * {{
            color: var(--ml-ink-sec) !important;
            fill: var(--ml-ink-sec) !important;
        }}
        main button[data-testid="stBaseButton-tertiary"]:hover,
        main button[data-testid="stBaseButton-tertiaryFormSubmit"]:hover,
        div[data-testid="stDialog"] button[data-testid="stBaseButton-tertiary"]:hover,
        div[data-testid="stDialog"] button[data-testid="stBaseButton-tertiaryFormSubmit"]:hover,
        div[data-testid="stPopoverBody"] button[data-testid="stBaseButton-tertiary"]:hover,
        div[data-testid="stPopoverBody"] button[data-testid="stBaseButton-tertiaryFormSubmit"]:hover {{
            background-color: var(--ml-surface-alt) !important;
            color: var(--ml-primary) !important;
        }}
        main button[data-testid="stBaseButton-tertiary"]:hover *,
        main button[data-testid="stBaseButton-tertiaryFormSubmit"]:hover *,
        div[data-testid="stDialog"] button[data-testid="stBaseButton-tertiary"]:hover *,
        div[data-testid="stDialog"] button[data-testid="stBaseButton-tertiaryFormSubmit"]:hover *,
        div[data-testid="stPopoverBody"] button[data-testid="stBaseButton-tertiary"]:hover *,
        div[data-testid="stPopoverBody"] button[data-testid="stBaseButton-tertiaryFormSubmit"]:hover * {{
            color: var(--ml-primary) !important;
            fill: var(--ml-primary) !important;
        }}

        /* ==============================================================
           FLOATING CIRCULAR AI HELP WIDGET (Bottom-Right Corner — Magenta)
           ============================================================== */
        div[data-testid="stElementContainer"]:has(.ml-fab-marker) {{
            display: none !important;
            margin: 0 !important;
            padding: 0 !important;
            height: 0 !important;
        }}
        .st-key-cg_fab_dock {{
            position: fixed !important;
            bottom: 14px !important;
            right: 12px !important;
            z-index: 990 !important;
            width: 44px !important;
            height: 44px !important;
            margin: 0 !important;
            padding: 0 !important;
            gap: 0 !important;
            pointer-events: auto !important;
        }}
        .st-key-cg_fab_dock div[data-testid="stPopover"],
        .st-key-cg_fab_dock div[data-testid="stPopover"] > div {{
            width: 44px !important;
            height: 44px !important;
            margin: 0 !important;
            padding: 0 !important;
            pointer-events: auto !important;
        }}
        .stApp .st-key-cg_fab_dock div[data-testid="stPopover"] button[data-testid="stPopoverButton"],
        .stApp .st-key-cg_fab_dock div[data-testid="stPopover"] > div > button,
        main .st-key-cg_fab_dock div[data-testid="stPopover"] button[data-testid="stPopoverButton"],
        .st-key-cg_fab_dock div[data-testid="stPopover"] button {{
            width: 44px !important;
            height: 44px !important;
            min-height: 44px !important;
            min-width: 44px !important;
            padding: 0 !important;
            border-radius: 9999px !important;
            background: linear-gradient(145deg, #C2185B 0%, #AD1457 55%, #880E4F 100%) !important;
            background-color: #C2185B !important;
            color: #FFFFFF !important;
            border: 1.5px solid rgba(255,255,255,0.38) !important;
            box-shadow: 0 8px 20px -4px rgba(194, 24, 91, 0.52) !important;
            display: flex !important;
            align-items: center !important;
            justify-content: center !important;
            gap: 0 !important;
            transform: none !important;
            pointer-events: auto !important;
            transition: box-shadow 160ms ease, filter 160ms ease !important;
        }}
        .stApp .st-key-cg_fab_dock div[data-testid="stPopover"] button[data-testid="stPopoverButton"]:hover,
        main .st-key-cg_fab_dock div[data-testid="stPopover"] button[data-testid="stPopoverButton"]:hover,
        .st-key-cg_fab_dock div[data-testid="stPopover"] button:hover {{
            transform: none !important;
            filter: brightness(1.08) !important;
            box-shadow: 0 12px 26px -4px rgba(236, 72, 153, 0.68) !important;
        }}
        .stApp .st-key-cg_fab_dock div[data-testid="stPopover"] button[data-testid="stPopoverButton"] *,
        .st-key-cg_fab_dock div[data-testid="stPopover"] button *,
        .st-key-cg_fab_dock div[data-testid="stPopover"] button span,
        .st-key-cg_fab_dock div[data-testid="stPopover"] button p {{
            color: #FFFFFF !important;
            fill: #FFFFFF !important;
            font-size: 1.25rem !important;
            margin: 0 !important;
            pointer-events: none !important;
        }}
        .stApp .st-key-cg_fab_dock button[data-testid="stPopoverButton"] > div > :nth-child(n+2),
        .stApp .st-key-cg_fab_dock div[data-testid="stPopover"] button svg,
        .st-key-cg_fab_dock div[data-testid="stPopover"] button svg {{
            display: none !important;
            width: 0 !important;
            height: 0 !important;
        }}
        .st-key-cg_fab_msg_scroll {{
            padding: 6px 8px !important;
        }}
        .st-key-cg_fab_msg_scroll div[data-testid="stChatMessage"] {{
            padding: 8px 10px !important;
            margin: 2px 0 6px 0 !important;
        }}
        div[data-testid="stMetricValue"],
        div[data-testid="stMetricValue"] > div {{
            font-size: clamp(1.02rem, 1.35vw, 1.45rem) !important;
            white-space: nowrap !important;
            overflow: visible !important;
            text-overflow: clip !important;
        }}
        div[data-testid="stPopoverBody"] {{
            background-color: var(--ml-surface) !important;
            color: var(--ml-ink) !important;
            border: 1px solid var(--ml-border-strong) !important;
            border-radius: 16px !important;
            min-width: 332px !important;
            max-width: 396px !important;
            max-height: min(80vh, 560px) !important;
            overflow-y: auto !important;
            overflow-x: hidden !important;
            box-shadow: 0 20px 50px -12px rgba(24, 16, 36, 0.45) !important;
        }}

        /* ==============================================================
           SIDEBAR REACT ARIA SELECTBOX OVERRIDE & RESPONSIVE BREAKPOINTS
           ============================================================== */
        section[data-testid="stSidebar"] [data-testid="stWidgetLabel"] p,
        section[data-testid="stSidebar"] label p,
        section[data-testid="stSidebar"] label {{
            color: rgba(255, 255, 255, 0.92) !important;
        }}
        section[data-testid="stSidebar"] div[data-testid="stSelectbox"] div[data-rac] > div,
        section[data-testid="stSidebar"] div[data-testid="stSelectbox"] div:has(> button[aria-label="Open"]) {{
            background-color: var(--ml-sb-select-bg) !important;
            border: 1px solid var(--ml-sb-select-border) !important;
            color: #FFFFFF !important;
        }}
        section[data-testid="stSidebar"] div[data-testid="stSelectbox"] input,
        section[data-testid="stSidebar"] div[data-testid="stSelectbox"] button[aria-label="Open"] svg,
        section[data-testid="stSidebar"] div[data-testid="stSelectbox"] button[aria-label="Clear value"] svg {{
            background-color: transparent !important;
            color: #FFFFFF !important;
            -webkit-text-fill-color: #FFFFFF !important;
            fill: #FFFFFF !important;
        }}
        section[data-testid="stSidebar"] div[data-testid="stSelectbox"] input::placeholder {{
            color: rgba(255, 255, 255, 0.72) !important;
            -webkit-text-fill-color: rgba(255, 255, 255, 0.72) !important;
        }}

        @media (max-width: 1200px) {{
            div[data-testid="stToastContainer"],
            .stToastContainer {{
                top: 5.9rem !important;
            }}
            /* Wrap 4-card KPI row into a roomy 2x2 grid on split-screen / compact windows so full VND amounts show! */
            div[data-testid="stHorizontalBlock"]:has(.ml-kpi-card) {{
                flex-wrap: wrap !important;
            }}
            div[data-testid="stHorizontalBlock"]:has(.ml-kpi-card) > div[data-testid="stColumn"] {{
                flex: 1 1 calc(50% - 0.75rem) !important;
                min-width: calc(50% - 0.75rem) !important;
            }}
            /* Let Top Utility Header wrap cleanly without vertical overlap */
            div[data-testid="stVerticalBlock"]:has(> div[data-testid="stElementContainer"] .ml-topbar-marker) div[data-testid="stHorizontalBlock"] {{
                flex-wrap: wrap !important;
                row-gap: 8px !important;
                column-gap: 8px !important;
                align-items: center !important;
            }}
            div[data-testid="stVerticalBlock"]:has(> div[data-testid="stElementContainer"] .ml-topbar-marker) div[data-testid="stColumn"] {{
                min-width: fit-content !important;
                flex: 0 1 auto !important;
            }}
            div[data-testid="stVerticalBlock"]:has(> div[data-testid="stElementContainer"] .ml-topbar-marker) div[data-testid="stColumn"]:first-child {{
                flex: 1 1 200px !important;
            }}
            .ml-tx-table {{
                font-size: 0.76rem;
            }}
            .ml-tx-table thead th,
            .ml-tx-table tbody td {{
                padding: 7px 6px;
            }}
        }}

        @media (max-width: 960px) {{
            div[data-testid="stMainBlockContainer"] > div > div > div[data-testid="stHorizontalBlock"]:not(:has(.ml-topbar-page-title)) {{
                flex-wrap: wrap !important;
            }}
            div[data-testid="stMainBlockContainer"] > div > div > div[data-testid="stHorizontalBlock"]:not(:has(.ml-topbar-page-title)) > div[data-testid="stColumn"] {{
                min-width: 100% !important;
                flex: 1 1 100% !important;
            }}
            /* Keep core Ledger columns (Date, Desc, Category, Receipt, Amount, Delete) visible inside narrow split panes */
            .ml-tx-table thead th:nth-child(3),
            .ml-tx-table tbody td:nth-child(3),
            .ml-tx-table thead th:nth-child(5),
            .ml-tx-table tbody td:nth-child(5) {{
                display: none;
            }}
        }}

        @media (prefers-reduced-motion: reduce) {{
            *, *::before, *::after {{
                animation-duration: 0.01ms !important;
                animation-iteration-count: 1 !important;
                transition-duration: 0.01ms !important;
            }}
        }}
        </style>
        """,
        unsafe_allow_html=True,
    )
