"""Screen 4 – CapyGo AI Advisor (2-Pane Persistent Conversation History + Data-Grounded Chat)."""

from __future__ import annotations

import html
import pandas as pd
import streamlit as st

from ui.i18n import fmt_count_unit, fmt_month_label, t
from ui.icons import capygo_logo_html, icon_svg
from ui.layout import open_quick_capture_modal
from ui.service_adapter import (
    append_chat_message,
    ask_advisor,
    clear_all_user_chats,
    compute_overview_metrics,
    create_chat_session,
    delete_chat_session,
    effective_period_budget,
    get_chat_session,
    list_chat_sessions,
    load_chat_messages,
    load_fixed_expenses,
    rename_chat_session,
    resolve_user_avatar_src,
    set_pin_chat_session,
)
from ui.theme import apply_plotly_theme, format_vnd, get_palette


def _inject_advisor_scoped_css(theme_mode: str) -> None:
    """Inject `.cg-adv-*` & `.cg-chat-*` scoped CSS solely for the AI Advisor workspace (Light & Dark)."""
    p = get_palette(theme_mode)
    is_dark = str(theme_mode).lower() == "dark"

    ctx_bg = "#161224" if is_dark else "#FFFFFF"
    hero_bg = (
        "radial-gradient(circle at top center, rgba(236, 72, 153, 0.14) 0%, rgba(22, 18, 36, 0.96) 72%)"
        if is_dark
        else "radial-gradient(circle at top center, #FDF2F8 0%, #FFFFFF 75%)"
    )
    qp_bg = "#1A152B" if is_dark else "#FFFFFF"
    qp_hover_bg = "#251B3A" if is_dark else "#FDF2F8"
    qp_border = "#35284D" if is_dark else "#E8DFEE"
    qp_hover_border = "#F472B6" if is_dark else "#DB2777"

    user_bubble_bg = (
        "linear-gradient(135deg, rgba(219, 39, 119, 0.24) 0%, rgba(157, 23, 77, 0.16) 100%)"
        if is_dark
        else "linear-gradient(135deg, #FDF2F8 0%, #FCE7F3 100%)"
    )
    user_bubble_border = "rgba(244, 114, 182, 0.44)" if is_dark else "#F5B6D2"
    ai_card_shadow = (
        "0 6px 22px -8px rgba(0, 0, 0, 0.52)"
        if is_dark
        else "0 2px 10px -4px rgba(24, 16, 36, 0.06)"
    )
    hist_item_hover = "rgba(244, 114, 182, 0.12)" if is_dark else "#FDF2F8"

    st.markdown(
        f"""
        <style>
        /* Hide structural CSS target markers cleanly */
        div[data-testid="stElementContainer"]:has(.cg-adv-marker) {{
            display: none !important;
            margin: 0 !important;
            height: 0 !important;
        }}

        /* Header Title Row + Live Pill */
        .cg-adv-title-row {{
            display: flex;
            align-items: center;
            flex-wrap: wrap;
            gap: 10px;
        }}
        .cg-adv-live-badge {{
            display: inline-flex;
            align-items: center;
            gap: 6px;
            padding: 3px 10px;
            border-radius: 999px;
            font-size: 0.72rem;
            font-weight: 700;
            background: {p['primary_soft']};
            border: 1px solid {p['primary_border']};
            color: {p['primary']};
        }}

        /* Conversation History Panel Typography & Item Buttons */
        .cg-chat-grp-hdr {{
            font-size: 0.70rem;
            font-weight: 700;
            text-transform: uppercase;
            letter-spacing: 0.06em;
            color: {p['muted']};
            margin: 10px 2px 4px 4px;
        }}
        div[data-testid="stVerticalBlock"]:has(> div[data-testid="stElementContainer"] .cg-chat-hist-marker) button[kind="tertiary"] {{
            justify-content: flex-start !important;
            text-align: left !important;
            border-radius: 10px !important;
            padding: 6px 10px !important;
            min-height: 36px !important;
            color: {p['ink']} !important;
        }}
        div[data-testid="stVerticalBlock"]:has(> div[data-testid="stElementContainer"] .cg-chat-hist-marker) button[kind="tertiary"]:hover {{
            background-color: {hist_item_hover} !important;
        }}
        div[data-testid="stVerticalBlock"]:has(> div[data-testid="stElementContainer"] .cg-chat-hist-marker) button[kind="primary"] {{
            justify-content: flex-start !important;
            text-align: left !important;
            border-radius: 10px !important;
            padding: 6px 10px !important;
            min-height: 36px !important;
        }}
        div[data-testid="stVerticalBlock"]:has(> div[data-testid="stElementContainer"] .cg-chat-hist-marker) button p {{
            overflow: hidden !important;
            text-overflow: ellipsis !important;
            white-space: nowrap !important;
            font-size: 0.81rem !important;
        }}
        /* Compact '...' menu trigger button in history rows */
        div[data-testid="stVerticalBlock"]:has(> div[data-testid="stElementContainer"] .cg-chat-hist-marker) [data-testid="stPopover"] > button {{
            min-height: 34px !important;
            padding: 2px 6px !important;
            border-radius: 8px !important;
        }}

        /* Slim Compact Live Financial Context Strip */
        .cg-adv-ctx-bar {{
            display: flex;
            align-items: center;
            justify-content: space-between;
            flex-wrap: wrap;
            gap: 10px 14px;
            padding: 10px 14px;
            border-radius: 13px;
            background: {ctx_bg};
            border: 1px solid {p['border']};
            border-left: 3.5px solid {p['primary']};
            margin: 10px 0 12px 0;
            box-shadow: {ai_card_shadow};
        }}
        .cg-adv-ctx-period {{
            display: inline-flex;
            align-items: center;
            gap: 7px;
            font-size: 0.80rem;
            font-weight: 700;
            color: {p['primary']};
            white-space: nowrap;
        }}
        .cg-adv-ctx-metrics {{
            display: flex;
            align-items: center;
            flex-wrap: wrap;
            gap: 6px 10px;
        }}
        .cg-adv-stat {{
            display: inline-flex;
            align-items: center;
            gap: 5px;
            padding: 3px 9px;
            border-radius: 999px;
            background: {p['surface_alt']};
            border: 1px solid {p['border']};
            font-size: 0.76rem;
            color: {p['muted']};
            white-space: nowrap;
        }}
        .cg-adv-stat strong {{
            color: {p['ink']};
            font-weight: 700;
        }}

        /* Welcome Hero Card (Empty / New Chat State) */
        .cg-adv-hero {{
            display: flex;
            flex-direction: column;
            align-items: center;
            justify-content: center;
            text-align: center;
            padding: 24px 20px 20px 20px;
            margin: 4px 0 14px 0;
            border-radius: 18px;
            background: {hero_bg};
            border: 1px solid {p['border']};
            box-shadow: {ai_card_shadow};
            animation: mlFadeUp 280ms ease both;
        }}
        .cg-adv-hero-title {{
            font-size: 1.20rem;
            font-weight: 700;
            color: {p['ink']};
            letter-spacing: -0.02em;
            margin: 10px 0 5px 0;
            line-height: 1.3;
        }}
        .cg-adv-hero-sub {{
            font-size: 0.84rem;
            color: {p['muted']};
            max-width: 560px;
            line-height: 1.5;
            margin: 0;
        }}
        .cg-adv-qp-heading {{
            font-size: 0.77rem;
            font-weight: 700;
            text-transform: uppercase;
            letter-spacing: 0.05em;
            color: {p['muted']};
            margin: 2px 0 8px 2px;
        }}

        /* 2x3 Suggestion Prompt Cards */
        div[data-testid="stVerticalBlock"]:has(> div[data-testid="stElementContainer"] .cg-adv-qp-grid-marker) button {{
            background: {qp_bg} !important;
            border: 1px solid {qp_border} !important;
            border-radius: 13px !important;
            min-height: 56px !important;
            height: auto !important;
            padding: 10px 12px !important;
            justify-content: flex-start !important;
            text-align: left !important;
            box-shadow: 0 2px 6px rgba(0, 0, 0, {0.22 if is_dark else 0.03}) !important;
            transition: transform 160ms ease, border-color 160ms ease, background-color 160ms ease, box-shadow 160ms ease !important;
        }}
        div[data-testid="stVerticalBlock"]:has(> div[data-testid="stElementContainer"] .cg-adv-qp-grid-marker) button:hover {{
            background: {qp_hover_bg} !important;
            border-color: {qp_hover_border} !important;
            transform: translateY(-2px) !important;
            box-shadow: 0 8px 18px -6px rgba(219, 39, 119, 0.22) !important;
        }}
        div[data-testid="stVerticalBlock"]:has(> div[data-testid="stElementContainer"] .cg-adv-qp-grid-marker) button p {{
            white-space: normal !important;
            text-align: left !important;
            line-height: 1.35 !important;
            font-size: 0.81rem !important;
            font-weight: 500 !important;
            color: {p['ink']} !important;
        }}
        div[data-testid="stVerticalBlock"]:has(> div[data-testid="stElementContainer"] .cg-adv-qp-grid-marker) button span[data-testid="stIconMaterial"] {{
            color: {p['primary']} !important;
            font-size: 1.05rem !important;
            flex-shrink: 0 !important;
        }}

        /* Role-Separated Chat Stream (User Right Bubble vs Assistant Card) */
        div[data-testid="stChatMessage"]:has(.cg-adv-role-user) {{
            flex-direction: row-reverse !important;
            background: {user_bubble_bg} !important;
            border: 1px solid {user_bubble_border} !important;
            border-radius: 18px 18px 4px 18px !important;
            max-width: 82% !important;
            width: fit-content !important;
            margin-left: auto !important;
            margin-bottom: 12px !important;
            padding: 11px 16px !important;
            gap: 10px !important;
            box-shadow: none !important;
        }}
        div[data-testid="stChatMessage"]:has(.cg-adv-role-user) [data-testid="stChatMessageAvatarCustom"],
        div[data-testid="stChatMessage"]:has(.cg-adv-role-user) img {{
            border-radius: 50% !important;
            object-fit: cover !important;
        }}
        div[data-testid="stChatMessage"]:has(.cg-adv-role-user) [data-testid="stChatMessageAvatarCustom"] {{
            background: #C2185B !important;
            color: #FFFFFF !important;
        }}
        div[data-testid="stChatMessage"]:has(.cg-adv-role-user) [data-testid="stChatMessageAvatarCustom"] * {{
            color: #FFFFFF !important;
            fill: #FFFFFF !important;
        }}
        div[data-testid="stChatMessage"]:has(.cg-adv-role-user) [data-testid="stMarkdownContainer"] p:last-child {{
            margin-bottom: 0 !important;
        }}
        div[data-testid="stChatMessage"]:has(.cg-adv-role-ai) {{
            background-color: {p['surface']} !important;
            border: 1px solid {p['border']} !important;
            border-radius: 16px !important;
            padding: 15px 18px !important;
            margin-bottom: 14px !important;
            gap: 12px !important;
            box-shadow: {ai_card_shadow} !important;
        }}
        div[data-testid="stChatMessage"]:has(.cg-adv-role-ai) [data-testid="stChatMessageAvatarCustom"] {{
            background: linear-gradient(135deg, #EC4899 0%, #AD1457 100%) !important;
            color: #FFFFFF !important;
            border-radius: 10px !important;
            box-shadow: 0 3px 10px rgba(194, 24, 91, 0.28) !important;
        }}
        div[data-testid="stChatMessage"]:has(.cg-adv-role-ai) [data-testid="stChatMessageAvatarCustom"] * {{
            color: #FFFFFF !important;
            fill: #FFFFFF !important;
        }}
        @media (max-width: 720px) {{
            div[data-testid="stChatMessage"]:has(.cg-adv-role-user) {{
                max-width: 94% !important;
            }}
        }}
        div[data-testid="stChatMessage"] [data-testid="stMarkdownContainer"] p {{
            line-height: 1.62 !important;
        }}
        .cg-adv-source-row {{
            display: flex;
            align-items: center;
            margin-top: 10px;
            padding-top: 8px;
            border-top: 1px solid {p['border']};
        }}
        .cg-adv-source-pill {{
            display: inline-flex;
            align-items: center;
            gap: 5px;
            padding: 2px 9px;
            border-radius: 999px;
            background: {p['surface_alt']};
            border: 1px solid {p['border']};
            font-size: 0.72rem;
            font-weight: 500;
            color: {p['muted']};
        }}
        </style>
        """,
        unsafe_allow_html=True,
    )


def _quick_prompts_for_lang(lang: str) -> list[tuple[str, str]]:
    """Return 6 structured `(material_icon, prompt_text)` suggestion cards."""
    if lang == "vi":
        return [
            (":material/donut_large:", "Tôi tiêu nhiều nhất vào đâu?"),
            (":material/laptop_mac:", "Nếu tháng sau tôi mua laptop 15 triệu thì sao?"),
            (":material/event_repeat:", "Tháng này tôi có khoản chi định kỳ nào dễ quên không?"),
            (":material/trending_up:", "Danh mục nào của tôi đang tăng bất thường?"),
            (":material/savings:", "Làm sao để tôi tiết kiệm thêm 2 triệu mỗi tháng?"),
            (":material/analytics:", "Tóm tắt tình hình tài chính của tôi hiện tại"),
        ]
    return [
        (":material/donut_large:", "Where do I spend the most money?"),
        (":material/laptop_mac:", "What if I buy a 15M laptop next month?"),
        (":material/event_repeat:", "Which recurring bills might I forget?"),
        (":material/trending_up:", "Which spending category is spiking?"),
        (":material/savings:", "How can I save an extra 2M per month?"),
        (":material/analytics:", "Summarize my current financial health"),
    ]


def _render_quick_prompt_grid(
    quick_prompts: list[tuple[str, str]],
    key_prefix: str = "adv_qp",
) -> str | None:
    """Render 2x3 interactive suggestion cards and return the clicked prompt text if any."""
    chosen: str | None = None
    with st.container():
        st.markdown('<span class="cg-adv-marker cg-adv-qp-grid-marker"></span>', unsafe_allow_html=True)
        for row_start in (0, 3):
            cols = st.columns(3, gap="small")
            for offset, col in enumerate(cols):
                idx = row_start + offset
                ic, label = quick_prompts[idx]
                with col:
                    if st.button(label, icon=ic, key=f"{key_prefix}_{idx}", width="stretch"):
                        chosen = label
    return chosen


def _render_assistant_payload(
    content: str,
    chart: object,
    source: str | None,
    chart_key: str,
    theme_mode: str,
    lang: str,
) -> None:
    """Shared renderer for assistant message prose, inline Plotly chart, and grounded-source chip."""
    p = get_palette(theme_mode)
    st.markdown('<span class="cg-adv-marker cg-adv-role-ai"></span>', unsafe_allow_html=True)
    st.markdown(content)
    if chart is not None:
        is_horiz_bar = any(getattr(tr, "orientation", None) == "h" for tr in getattr(chart, "data", ()))
        apply_plotly_theme(
            chart,
            height=int(getattr(chart.layout, "height", None) or 270),
            show_legend=bool(getattr(chart.layout, "showlegend", False)),
            theme_mode=theme_mode,
        )
        chart.update_xaxes(automargin=True)
        chart.update_yaxes(automargin=True)
        if is_horiz_bar:
            chart.update_traces(cliponaxis=False, selector=dict(type="bar"))
            chart.update_layout(margin=dict(l=112, r=68, t=18, b=24))
        else:
            chart.update_traces(cliponaxis=False, selector=dict(type="bar"))
            chart.update_layout(margin=dict(l=58, r=20, t=30, b=24))
        st.plotly_chart(chart, key=chart_key, theme=None, config={"displayModeBar": False})
    if source:
        src_ic = icon_svg("shield_check", color=p["primary"], size=13)
        prefix = t("adv_grounded_prefix", lang)
        st.markdown(
            f'<div class="cg-adv-source-row">'
            f'<span class="cg-adv-source-pill">{src_ic}<span>{html.escape(prefix)}: {html.escape(str(source))}</span></span>'
            f'</div>',
            unsafe_allow_html=True,
        )


def _start_new_chat_draft() -> None:
    """Switch to an unsaved draft state (lazy creation: DB row is only created when first message is sent)."""
    st.session_state["active_chat_session_id"] = None
    st.session_state["chat_draft_mode"] = True
    st.session_state["chat_msg_limit"] = 50
    st.session_state.pop("chat_pending_error", None)
    st.query_params.pop("chat", None)


def _resolve_active_session_id(uid: int, all_sessions: list[dict]) -> int | None:
    """Resolve active `session_id` strictly owned by `uid`, auto-opening newest session on reload unless in draft mode."""
    if st.session_state.get("chat_draft_mode", False):
        return None

    cand = st.session_state.get("active_chat_session_id")
    if cand is None and "chat" in st.query_params:
        raw_qp = st.query_params.get("chat")
        qp_str = raw_qp[0] if isinstance(raw_qp, list) else str(raw_qp or "")
        try:
            cand = int(qp_str)
        except (TypeError, ValueError):
            cand = None

    if cand is not None:
        owned = get_chat_session(uid, int(cand))
        if owned is not None:
            st.session_state["active_chat_session_id"] = int(owned["id"])
            return int(owned["id"])
        st.session_state.pop("active_chat_session_id", None)
        st.query_params.pop("chat", None)

    if all_sessions:
        newest_id = int(all_sessions[0]["id"])
        st.session_state["active_chat_session_id"] = newest_id
        return newest_id
    return None


def _render_history_panel(
    uid: int,
    active_sid: int | None,
    all_sessions: list[dict],
    theme_mode: str,
    lang: str,
) -> None:
    """Render ~280px left Conversation History column (New Chat, Search, Time Buckets, Pin/Rename/Delete, Clear All)."""
    p = get_palette(theme_mode)
    with st.container(border=True):
        st.markdown('<span class="cg-adv-marker cg-chat-hist-marker"></span>', unsafe_allow_html=True)

        if st.button(
            t("chat_new_btn", lang),
            icon=":material/add_comment:",
            type="primary",
            key="adv_new_chat_btn",
            width="stretch",
        ):
            _start_new_chat_draft()
            st.toast(t("adv_reset_toast", lang), icon=":material/add_comment:")
            st.rerun()

        search_q = st.text_input(
            t("chat_hist_title", lang),
            placeholder=t("chat_search_ph", lang),
            key="chat_search_query",
            label_visibility="collapsed",
        )
        has_search_q = bool(str(search_q or "").strip())
        filtered = list_chat_sessions(uid, search_query=search_q) if has_search_q else all_sessions

        if not filtered:
            empty_hist_msg = (
                t("chat_no_search_match", lang) if (has_search_q and all_sessions) else t("chat_empty_hist", lang)
            )
            st.markdown(
                f"<div style='font-size:0.80rem;color:{p['muted']};padding:14px 6px;text-align:center;line-height:1.45;'>"
                f"{html.escape(empty_hist_msg)}</div>",
                unsafe_allow_html=True,
            )
        else:
            bucket_defs = [
                ("pinned", t("chat_grp_pinned", lang)),
                ("today", t("chat_grp_today", lang)),
                ("yesterday", t("chat_grp_yesterday", lang)),
                ("7d", t("chat_grp_7d", lang)),
                ("older", t("chat_grp_older", lang)),
            ]
            chat_pop_ver = int(st.session_state.get("_adv_chat_pop_ver", 0))
            scroll_box = st.container(height=440, border=False) if len(filtered) > 6 else st.container()
            with scroll_box:
                for b_key, b_label in bucket_defs:
                    grp_items = [s for s in filtered if s["bucket"] == b_key]
                    if not grp_items:
                        continue
                    st.markdown(
                        f'<div class="cg-chat-grp-hdr">{html.escape(b_label)}</div>',
                        unsafe_allow_html=True,
                    )
                    for sess in grp_items:
                        sid = int(sess["id"])
                        is_active = active_sid == sid
                        is_pinned = bool(sess["pinned"])
                        row_c1, row_c2 = st.columns([4.3, 1.0], gap="small", vertical_alignment="center")
                        with row_c1:
                            ic_item = ":material/keep:" if is_pinned else ":material/chat_bubble_outline:"
                            if st.button(
                                sess["title"],
                                icon=ic_item,
                                key=f"chat_sel_{sid}",
                                type="primary" if is_active else "tertiary",
                                help=sess["title"],
                                width="stretch",
                            ):
                                st.session_state["active_chat_session_id"] = sid
                                st.session_state["chat_draft_mode"] = False
                                st.session_state["chat_msg_limit"] = 50
                                st.session_state.pop("chat_pending_error", None)
                                st.query_params["chat"] = str(sid)
                                st.rerun()
                        with row_c2:
                            with st.popover(
                                "",
                                icon=":material/more_horiz:",
                                key=f"chat_more_pop_{sid}_{chat_pop_ver}",
                            ):
                                with st.form(f"chat_rename_form_{sid}_{chat_pop_ver}"):
                                    new_t = st.text_input(
                                        t("chat_rename_lbl", lang),
                                        value=sess["title"],
                                        max_chars=80,
                                    )
                                    sub_ren = st.form_submit_button(
                                        t("chat_rename_save", lang),
                                        icon=":material/edit:",
                                        type="primary",
                                        width="stretch",
                                    )
                                if sub_ren:
                                    ok_r, err_r = rename_chat_session(uid, sid, new_t)
                                    if err_r or not ok_r:
                                        st.error(err_r or ("Failed to rename." if lang == "en" else "Lỗi đổi tên."))
                                    else:
                                        st.session_state["_adv_chat_pop_ver"] = chat_pop_ver + 1
                                        st.rerun()

                                pin_lbl = t("chat_act_unpin", lang) if is_pinned else t("chat_act_pin", lang)
                                pin_ic = ":material/keep_off:" if is_pinned else ":material/keep:"
                                if st.button(
                                    pin_lbl,
                                    icon=pin_ic,
                                    key=f"chat_pin_btn_{sid}",
                                    width="stretch",
                                ):
                                    set_pin_chat_session(uid, sid, not is_pinned)
                                    st.session_state["_adv_chat_pop_ver"] = chat_pop_ver + 1
                                    st.rerun()

                                confirm_del_sid = st.session_state.get("chat_confirm_del_sid")
                                if confirm_del_sid != sid:
                                    if st.button(
                                        t("chat_act_delete", lang),
                                        icon=":material/delete_outline:",
                                        key=f"chat_del_ask_{sid}",
                                        width="stretch",
                                    ):
                                        st.session_state["chat_confirm_del_sid"] = sid
                                        st.rerun()
                                else:
                                    st.caption(t("chat_del_confirm_q", lang))
                                    dc1, dc2 = st.columns(2, gap="small")
                                    with dc1:
                                        if st.button(
                                            t("chat_del_confirm_btn", lang),
                                            key=f"chat_del_yes_{sid}",
                                            type="primary",
                                            width="stretch",
                                        ):
                                            delete_chat_session(uid, sid)
                                            st.session_state.pop("chat_confirm_del_sid", None)
                                            st.session_state["_adv_chat_pop_ver"] = chat_pop_ver + 1
                                            if active_sid == sid:
                                                st.session_state.pop("active_chat_session_id", None)
                                                st.query_params.pop("chat", None)
                                            st.rerun()
                                    with dc2:
                                        if st.button(
                                            t("del_cancel_btn", lang),
                                            key=f"chat_del_no_{sid}",
                                            width="stretch",
                                        ):
                                            st.session_state.pop("chat_confirm_del_sid", None)
                                            st.rerun()

        if all_sessions:
            st.markdown(
                f"<hr style='margin:10px 0 8px 0;border:none;border-top:1px solid {p['border']};'/>",
                unsafe_allow_html=True,
            )
            if not st.session_state.get("chat_confirm_clear_all", False):
                if st.button(
                    t("chat_clear_all_btn", lang),
                    icon=":material/delete_sweep:",
                    key="chat_clear_all_btn",
                    type="secondary",
                    width="stretch",
                ):
                    st.session_state["chat_confirm_clear_all"] = True
                    st.rerun()
            else:
                st.warning(t("chat_clear_all_q", lang), icon=":material/warning:")
                ca1, ca2 = st.columns(2, gap="small")
                with ca1:
                    if st.button(
                        t("chat_clear_all_confirm", lang),
                        key="chat_clear_all_yes_btn",
                        type="primary",
                        width="stretch",
                    ):
                        clear_all_user_chats(uid)
                        st.session_state["chat_confirm_clear_all"] = False
                        _start_new_chat_draft()
                        st.toast(t("chat_Cleared_toast", lang), icon=":material/check_circle:")
                        st.rerun()
                with ca2:
                    if st.button(
                        t("del_cancel_btn", lang),
                        key="chat_clear_all_no_btn",
                        width="stretch",
                    ):
                        st.session_state["chat_confirm_clear_all"] = False
                        st.rerun()


def render(
    df: pd.DataFrame,
    selected_month: str,
    monthly_budget: float,
    theme_mode: str = "light",
    lang: str = "vi",
    user: dict | None = None,
) -> None:
    p = get_palette(theme_mode)
    _inject_advisor_scoped_css(theme_mode)
    gemini_key = str(st.session_state.get("gemini_api_key", "")).strip()
    ai_provider = str(st.session_state.get("ai_provider", "auto"))
    period_label = fmt_month_label(selected_month, lang=lang)
    disp_name = (user.get("full_name") or user.get("email") or "bạn") if user else "bạn"
    uid = int(user["id"]) if user and user.get("id") else 0
    user_avatar = (resolve_user_avatar_src(user) if user else "") or ":material/person:"

    all_sessions = list_chat_sessions(uid) if uid > 0 else []
    active_sid = _resolve_active_session_id(uid, all_sessions) if uid > 0 else None

    msg_limit = int(st.session_state.get("chat_msg_limit", 50) or 50)
    if active_sid is not None and uid > 0:
        messages, total_msg_count = load_chat_messages(uid, active_sid, limit=msg_limit)
        active_meta = get_chat_session(uid, active_sid)
        st.session_state["chat_messages"] = messages
    else:
        messages = []
        total_msg_count = 0
        active_meta = None

    col_hist, col_main = st.columns([0.30, 0.70], gap="medium", vertical_alignment="top")

    with col_hist:
        if uid > 0:
            _render_history_panel(
                uid=uid,
                active_sid=active_sid,
                all_sessions=all_sessions,
                theme_mode=theme_mode,
                lang=lang,
            )

    with col_main:
        # 1. Slim Top Header + New Chat Pill
        h1, h2 = st.columns([3.05, 1.55], vertical_alignment="center")
        with h1:
            dot_svg = '<span class="ml-live-dot"></span>'
            sub_txt = active_meta["title"] if active_meta else t("adv_sub", lang)
            st.markdown(
                f"""
                <div class="cg-adv-title-row">
                    <h1 class="ml-page-title">{html.escape(t('adv_title', lang))}</h1>
                    <span class="cg-adv-live-badge">{dot_svg}<span>{html.escape(t('adv_badge_live', lang))}</span></span>
                </div>
                <div class="ml-page-subtitle">{html.escape(sub_txt)}</div>
                """,
                unsafe_allow_html=True,
            )
        with h2:
            if st.button(t("new_chat", lang), icon=":material/add_comment:", key="adv_reset_chat", width="stretch"):
                _start_new_chat_draft()
                st.toast(t("adv_reset_toast", lang), icon=":material/refresh:")
                st.rerun()

        if df.empty:
            with st.container(border=True):
                st.info(
                    "Tài khoản của bạn chưa có giao dịch nào. Hãy bấm **Ghi nhanh** để ghi nhận thu chi trước khi phân tích cùng Trợ lý AI!"
                    if lang == "vi"
                    else "No transactions yet. Click **Quick Log** to add transactions for AI analysis!"
                )
                if st.button(
                    t("quick_capture_cta", lang),
                    icon=":material/bolt:",
                    type="primary",
                    key="adv_empty_quick_capture_btn",
                ):
                    open_quick_capture_modal("quick")
                    st.rerun()

        # 2. Compact Single-Bar Live Financial Context Strip
        fixed_expenses = load_fixed_expenses(uid) if uid > 0 else []
        metrics = compute_overview_metrics(df, selected_month)
        eff_budget = effective_period_budget(df, selected_month, monthly_budget)
        db_ic = icon_svg("database", color=p["primary"], size=15)
        bal_val = float(metrics["cumulative_balance"])
        bal_col = p["success"] if bal_val >= 0 else p["danger"]

        st.markdown(
            f"""
            <div class="cg-adv-ctx-bar">
                <div class="cg-adv-ctx-period">
                    {db_ic}
                    <span>{html.escape(t('adv_ctx_period', lang))} · {html.escape(period_label)}</span>
                </div>
                <div class="cg-adv-ctx-metrics">
                    <span class="cg-adv-stat"><strong>{metrics['tx_count']}</strong> {html.escape('transaction' if (lang == 'en' and metrics['tx_count'] == 1) else t('tx_short', lang))}</span>
                    <span class="cg-adv-stat">{html.escape(t('income_opt', lang))}: <strong class="ml-num" style="color:{p['success']};">{html.escape(format_vnd(metrics['income']))}</strong></span>
                    <span class="cg-adv-stat">{html.escape(t('expense_opt', lang))}: <strong class="ml-num" style="color:{p['danger']};">{html.escape(format_vnd(metrics['expense']))}</strong></span>
                    <span class="cg-adv-stat">{html.escape(t('kpi_balance', lang))}: <strong class="ml-num" style="color:{bal_col};">{html.escape(format_vnd(bal_val))}</strong></span>
                    <span class="cg-adv-stat">{html.escape(t('budget_lbl', lang))}: <strong class="ml-num">{html.escape(format_vnd(eff_budget))}</strong></span>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        # 3. Welcome Hero + 2x3 Suggestion Cards (Empty / Draft State) OR Collapsed Quick Drawer (Active Chat)
        has_user_turns = len(messages) > 0
        quick_prompts = _quick_prompts_for_lang(lang)
        pending_prompt: str | None = None

        if not has_user_turns:
            hero_title = t("adv_hero_title", lang).format(name=disp_name)
            hero_sub = t("adv_hero_sub", lang).format(n=metrics["tx_count"])
            st.markdown(
                f"""
                <div class="cg-adv-hero">
                    {capygo_logo_html(64, variant="hero", theme_mode=theme_mode)}
                    <div class="cg-adv-hero-title">{html.escape(hero_title)}</div>
                    <p class="cg-adv-hero-sub">{html.escape(hero_sub)}</p>
                </div>
                <div class="cg-adv-qp-heading">{html.escape(t('quick_prompts_lbl', lang))}</div>
                """,
                unsafe_allow_html=True,
            )
            pending_prompt = _render_quick_prompt_grid(quick_prompts, key_prefix="adv_qp")
        else:
            with st.expander(t("adv_quick_drawer_lbl", lang), expanded=False, icon=":material/tips_and_updates:"):
                pending_prompt = _render_quick_prompt_grid(quick_prompts, key_prefix="adv_qp")

        st.markdown("<div style='height:6px;'></div>", unsafe_allow_html=True)

        # 4. Pagination ("Load older messages") + Role-Separated Chat Stream
        if has_user_turns:
            older_remaining = max(0, total_msg_count - len(messages))
            if older_remaining > 0:
                if st.button(
                    t("chat_load_older_btn", lang).format(n=older_remaining),
                    icon=":material/expand_less:",
                    key="chat_load_older_btn",
                    width="stretch",
                ):
                    st.session_state["chat_msg_limit"] = msg_limit + 50
                    st.rerun()

            for i, msg in enumerate(messages):
                m_key = msg.get("id", i)
                if msg["role"] == "user":
                    with st.chat_message("user", avatar=user_avatar):
                        st.markdown('<span class="cg-adv-marker cg-adv-role-user"></span>', unsafe_allow_html=True)
                        st.markdown(msg["content"])
                else:
                    with st.chat_message("assistant", avatar=":material/auto_awesome:"):
                        _render_assistant_payload(
                            content=msg["content"],
                            chart=msg.get("chart"),
                            source=msg.get("source"),
                            chart_key=f"advisor_chart_{active_sid}_{m_key}",
                            theme_mode=theme_mode,
                            lang=lang,
                        )

        # 5. Unanswered Last Message / Error Retry Resilience
        retry_question: str | None = None
        err_state = st.session_state.get("chat_pending_error")
        last_is_unanswered_user = bool(messages and messages[-1].get("role") == "user")
        if last_is_unanswered_user or (isinstance(err_state, tuple) and err_state[0] == active_sid):
            err_msg_disp = (
                err_state[1]
                if (isinstance(err_state, tuple) and err_state[0] == active_sid)
                else (
                    "Phản hồi trước chưa hoàn tất. Nhấn nút bên dưới để thử phân tích lại mà không mất câu hỏi."
                    if lang == "vi"
                    else "Previous response did not complete. Click below to retry without losing your message."
                )
            )
            st.warning(err_msg_disp, icon=":material/error_outline:")
            if last_is_unanswered_user and st.button(
                t("chat_retry_btn", lang),
                icon=":material/refresh:",
                type="primary",
                key="chat_retry_last_btn",
            ):
                retry_question = str(messages[-1]["content"])

        user_typed = st.chat_input(t("chat_placeholder", lang), key="adv_chat_input")
        clean_typed = str(user_typed or "").strip()
        final_prompt = str(retry_question or pending_prompt or clean_typed or "").strip()
        is_retry = retry_question is not None

        if final_prompt and uid > 0:
            # Lazy session creation ONLY on first user message
            if active_sid is None:
                created = create_chat_session(uid, final_prompt)
                active_sid = int(created["id"])
                st.session_state["active_chat_session_id"] = active_sid
                st.session_state["chat_draft_mode"] = False
                st.query_params["chat"] = str(active_sid)

            if not is_retry:
                append_chat_message(uid, active_sid, "user", final_prompt)
                with st.chat_message("user", avatar=user_avatar):
                    st.markdown('<span class="cg-adv-marker cg-adv-role-user"></span>', unsafe_allow_html=True)
                    st.markdown(final_prompt)

            # Pass at most the last 10 turns (20 messages) to protect LLM context window
            hist_window = messages[-20:] if not is_retry else messages[:-1][-20:]

            with st.chat_message("assistant", avatar=":material/auto_awesome:"):
                try:
                    with st.spinner("Đang phân tích dữ liệu của bạn..." if lang == "vi" else "Analyzing your financial data..."):
                        result = ask_advisor(
                            question=final_prompt,
                            df=df,
                            selected_month=selected_month,
                            monthly_budget=monthly_budget,
                            api_key=gemini_key,
                            history=hist_window,
                            lang=lang,
                            fixed_expenses=fixed_expenses,
                            provider=ai_provider,
                        )
                    saved_msg_id = append_chat_message(
                        uid,
                        active_sid,
                        "assistant",
                        result["answer"],
                        source=result.get("source"),
                        chart=result.get("chart"),
                    )
                    st.session_state.pop("chat_pending_error", None)
                    _render_assistant_payload(
                        content=result["answer"],
                        chart=result.get("chart"),
                        source=result.get("source"),
                        chart_key=f"advisor_chart_live_{active_sid}_{saved_msg_id}",
                        theme_mode=theme_mode,
                        lang=lang,
                    )
                except Exception as exc:
                    friendly_err = (
                        f"Tạm thời không thể hoàn tất phân tích ({type(exc).__name__}). Tin nhắn của bạn đã được lưu an toàn."
                        if lang == "vi"
                        else f"Could not complete analysis ({type(exc).__name__}). Your message has been safely saved."
                    )
                    st.session_state["chat_pending_error"] = (active_sid, friendly_err)
            st.rerun()

        st.markdown("<div style='height:24px;'></div>", unsafe_allow_html=True)
