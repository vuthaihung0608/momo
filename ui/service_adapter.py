"""Unified Service Adapter connecting Frontend to Multi-User Persistence, Auth, Sync, ML, Forecasting & Advisor."""

from __future__ import annotations

import importlib
from typing import Any

import pandas as pd

from src.ai_advisor import ask_advisor as _backend_ask_advisor
from src.analysis import (
    analyze_spending as _backend_analyze_spending,
    financial_overview,
    get_previous_month,
    monthly_cashflow,
    spending_by_category,
)
from src.auth import (
    authenticate_user,
    complete_user_onboarding,
    create_user_session,
    delete_user_session,
    exchange_google_oauth_code,
    get_google_oauth_url,
    get_user_by_id,
    get_user_by_session_token,
    is_google_oauth_configured,
    list_google_accounts,
    list_user_sessions,
    regenerate_webhook_token,
    register_user,
    resolve_recent_device_accounts,
    revoke_all_user_sessions,
    revoke_session_by_id,
    sign_in_with_google_profile,
    update_user_budget,
    update_user_profile,
    validate_session_token,
)
from src.avatar_store import (
    CAPYGO_AVATAR_PRESETS,
    build_crop_preview_data_uri,
    get_preset_avatar_data_uri,
    remove_user_avatar_step,
    render_user_avatar_html,
    resolve_user_avatar_src,
    save_uploaded_user_avatar,
    select_preset_user_avatar,
)
from src.chat_store import (
    append_chat_message,
    clear_all_user_chats,
    create_chat_session,
    delete_chat_session,
    get_chat_session,
    list_chat_sessions,
    load_chat_messages,
    rename_chat_session,
    set_pin_chat_session,
)
from src.income_store import (
    clamp_pay_day,
    compute_fixed_cashflow_summary,
    delete_fixed_income,
    insert_fixed_income,
    load_fixed_incomes,
    next_expected_pay_date,
    update_fixed_income,
)
from src.categorization import (
    categorize_transactions as _backend_categorize,
    classify_confidence_level,
    evaluate_categorization_model as _backend_eval_ml,
    evaluate_multifeature_classifier,
    predict_transaction_detail as classify_transaction_detail,
)
from src.data_processing import (
    can_view_bill_for_row,
    clean_transactions as _backend_clean,
    compute_current_balance,
    delete_fixed_expense,
    delete_transaction as _backend_delete_tx,
    delete_transactions_bulk,
    filter_transactions_by_period,
    get_app_setting,
    get_db_summary,
    get_email_sync_config,
    get_ignored_anomalies,
    get_recent_webhook_events,
    get_transactions_since_id,
    get_user_ai_config,
    get_user_sync_signature,
    insert_fixed_expense,
    insert_transaction,
    is_dev_mode,
    load_fixed_expenses,
    load_transactions_from_db,
    parse_csv_source,
    resolve_user_bill_image_path,
    save_transactions_to_db,
    save_user_ai_config,
    save_user_bill_image,
    seed_user_demo_transactions,
    set_app_setting,
    set_ignored_anomalies,
    summarize_transaction_totals,
    update_fixed_expense,
    update_transaction_category,
)
from src.email_bank_sync import (
    ensure_email_watcher_running,
    import_selected_bank_transactions,
    preview_user_bank_emails,
    save_and_test_email_config,
    scan_user_bank_emails_now,
    simulate_bank_email_preview,
    simulate_bank_email_scan,
)
from src.forecasting import (
    forecast_cashflow as _backend_forecast,
    forecast_category_expenses,
    forecast_monthly_cashflow_wma,
)
from src.webhook_server import (
    ensure_webhook_server_running,
    get_webhook_base_url,
    get_webhook_port,
    is_webhook_server_healthy,
    send_live_test_webhook,
)


def _has_callable(module_name: str, func_name: str) -> bool:
    try:
        mod = importlib.import_module(module_name)
        return callable(getattr(mod, func_name, None))
    except Exception:
        return False


def get_backend_status() -> dict[str, bool]:
    """Inspect connected backend modules in `src/`."""
    return {
        "data_processing": _has_callable("src.data_processing", "clean_transactions"),
        "categorization": _has_callable("src.categorization", "categorize_transactions"),
        "analysis": _has_callable("src.analysis", "analyze_spending"),
        "forecasting": _has_callable("src.forecasting", "forecast_cashflow"),
        "ai_advisor": _has_callable("src.ai_advisor", "ask_advisor"),
        "webhook_server": _has_callable("src.webhook_server", "ensure_webhook_server_running"),
    }


def _shift_ym(ym: str, delta_months: int) -> str:
    y, m = int(ym[:4]), int(ym[5:7])
    tot = (y * 12 + (m - 1)) + delta_months
    ny, nm = divmod(tot, 12)
    return f"{ny:04d}-{nm + 1:02d}"


def get_available_months(df: pd.DataFrame) -> list[str]:
    if df is None or df.empty:
        return []
    return sorted(df["year_month"].dropna().unique().tolist(), reverse=True)


def resolve_period(df: pd.DataFrame | None, period_token: str) -> dict[str, Any]:
    """Central period resolver supporting single month `'YYYY-MM'`, `'LAST3'` (3 tháng gần nhất), and `'ALL'`.

    Returns:
      - `token`: normalized period token
      - `active_months`: `list[str]` of `YYYY-MM` included, or `None` when `'ALL'`
      - `prev_months`: `list[str]` of comparison `YYYY-MM` (for `'LAST3'`, the 3 immediately preceding calendar months)
      - `budget_months`: integer multiplier for `monthly_budget`
      - `start_ym`: earliest `YYYY-MM` in the active window (or `None` for `'ALL'`)
    """
    tok = str(period_token or "ALL").strip()
    has_rows = df is not None and not df.empty and "year_month" in df.columns

    if tok.upper() == "ALL":
        n_mo = max(int(df["year_month"].dropna().nunique()), 1) if has_rows else 1
        return {
            "token": "ALL",
            "active_months": None,
            "prev_months": [],
            "budget_months": n_mo,
            "start_ym": None,
        }

    if tok.upper() == "LAST3":
        if not has_rows:
            return {
                "token": "LAST3",
                "active_months": [],
                "prev_months": [],
                "budget_months": 3,
                "start_ym": None,
            }
        anchor = str(df["year_month"].dropna().max())
        active = [_shift_ym(anchor, -i) for i in range(3)]
        prev = [_shift_ym(anchor, -i) for i in range(3, 6)]
        return {
            "token": "LAST3",
            "active_months": active,
            "prev_months": prev,
            "budget_months": 3,
            "start_ym": min(active),
        }

    prev_m = get_previous_month(df, tok) if has_rows else None
    return {
        "token": tok,
        "active_months": [tok],
        "prev_months": [prev_m] if prev_m else [],
        "budget_months": 1,
        "start_ym": tok,
    }


def effective_period_budget(df: pd.DataFrame | None, period_token: str, monthly_budget: float) -> float:
    """Multiply `monthly_budget` by the number of months covered by `period_token` (`1`, `3` for `LAST3`, or `nunique` for `ALL`)."""
    p_info = resolve_period(df, period_token)
    return float(monthly_budget) * int(p_info["budget_months"])


def filter_by_month(df: pd.DataFrame, month: str) -> pd.DataFrame:
    if df is None or df.empty:
        return df.copy() if df is not None else pd.DataFrame()
    p_info = resolve_period(df, month)
    active_months = p_info["active_months"]
    if active_months is None:
        return df.copy()
    return df.loc[df["year_month"].isin(active_months)].copy()


def compute_overview_metrics(df: pd.DataFrame, selected_month: str) -> dict[str, Any]:
    if df is None or df.empty:
        return {
            "income": 0.0,
            "expense": 0.0,
            "net_balance": 0.0,
            "cumulative_balance": 0.0,
            "savings_rate": 0.0,
            "prev_month": None,
            "income_delta_pct": None,
            "expense_delta_pct": None,
            "tx_count": 0,
            "auto_cat_count": 0,
        }
    p_info = resolve_period(df, selected_month)
    cur_df = filter_by_month(df, selected_month)
    cur_type = cur_df["type"].astype(str).str.strip().str.lower()
    cur_amt = pd.to_numeric(cur_df["amount"], errors="coerce").fillna(0.0).abs()
    income = round(float(cur_amt.loc[cur_type == "income"].sum()), 2)
    expense = round(float(cur_amt.loc[cur_type != "income"].sum()), 2)
    net_balance = round(income - expense, 2)
    savings_rate = (net_balance / income * 100.0) if income > 0 else 0.0

    # Current Balance strictly equals exact net sum of ALL active transactions in the database
    cumulative_balance = compute_current_balance(df)

    prev_months: list[str] = p_info["prev_months"]
    prev_month_lbl = prev_months[0] if len(prev_months) == 1 else (",".join(prev_months) if prev_months else None)
    income_delta_pct = None
    expense_delta_pct = None
    if prev_months:
        prev_df = df.loc[df["year_month"].isin(prev_months)]
        if not prev_df.empty:
            prev_inc = float(prev_df.loc[prev_df["type"] == "income", "amount"].sum())
            prev_exp = float(prev_df.loc[prev_df["type"] == "expense", "amount"].sum())
            if prev_inc > 0:
                income_delta_pct = (income - prev_inc) / prev_inc * 100.0
            if prev_exp > 0:
                expense_delta_pct = (expense - prev_exp) / prev_exp * 100.0

    return {
        "income": income,
        "expense": expense,
        "net_balance": net_balance,
        "cumulative_balance": cumulative_balance,
        "savings_rate": savings_rate,
        "prev_month": prev_month_lbl,
        "income_delta_pct": income_delta_pct,
        "expense_delta_pct": expense_delta_pct,
        "tx_count": int(len(cur_df)),
        "auto_cat_count": int(cur_df["is_auto_categorized"].sum()),
    }


def analyze_spending(
    df: pd.DataFrame,
    selected_month: str,
    fixed_expenses: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    return _backend_analyze_spending(df, selected_month, fixed_expenses=fixed_expenses)


def get_ml_evaluation() -> dict[str, Any]:
    return _backend_eval_ml()


def forecast_cashflow(
    df: pd.DataFrame,
    monthly_budget: float = 8_000_000,
    cut_food_pct: int = 0,
    cut_shopping_pct: int = 0,
    cut_entertainment_pct: int = 0,
    extra_one_time_expense: float = 0.0,
    extra_expense_label: str = "Khoản mua sắm dự kiến",
    cancel_subscriptions: bool = False,
    fixed_expenses: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    return _backend_forecast(
        df=df,
        monthly_budget=monthly_budget,
        scenario={
            "cut_food_pct": cut_food_pct,
            "cut_shopping_pct": cut_shopping_pct,
            "cut_entertainment_pct": cut_entertainment_pct,
            "extra_one_time_expense": extra_one_time_expense,
            "extra_expense_label": extra_expense_label,
            "cancel_subscriptions": cancel_subscriptions,
        },
        fixed_expenses=fixed_expenses,
    )


def ask_advisor(
    question: str,
    df: pd.DataFrame,
    selected_month: str,
    monthly_budget: float,
    api_key: str = "",
    history: list[dict[str, Any]] | None = None,
    lang: str = "vi",
    fixed_expenses: list[dict[str, Any]] | None = None,
    provider: str = "auto",
) -> dict[str, Any]:
    return _backend_ask_advisor(
        question=question,
        df=df,
        context={
            "selected_month": selected_month,
            "monthly_budget": monthly_budget,
            "api_key": api_key,
            "history": history,
            "lang": lang,
            "fixed_expenses": fixed_expenses,
            "provider": provider,
        },
    )


def delete_transaction(tx_id: int, user_id: int) -> bool:
    """Delete a single transaction from the active SQLite database and clean up linked bill/webhook records."""
    import src.data_processing as _dp

    return _backend_delete_tx(tx_id=int(tx_id), user_id=int(user_id), db_path=_dp.DEFAULT_DB_PATH)


__all__ = [
    "analyze_spending",
    "ask_advisor",
    "authenticate_user",
    "can_view_bill_for_row",
    "classify_confidence_level",
    "classify_transaction_detail",
    "complete_user_onboarding",
    "compute_overview_metrics",
    "create_user_session",
    "delete_fixed_expense",
    "delete_transaction",
    "delete_transactions_bulk",
    "delete_user_session",
    "effective_period_budget",
    "ensure_email_watcher_running",
    "ensure_webhook_server_running",
    "evaluate_multifeature_classifier",
    "exchange_google_oauth_code",
    "filter_by_month",
    "filter_transactions_by_period",
    "financial_overview",
    "forecast_cashflow",
    "forecast_category_expenses",
    "forecast_monthly_cashflow_wma",
    "get_app_setting",
    "get_available_months",
    "get_backend_status",
    "get_db_summary",
    "get_email_sync_config",
    "get_google_oauth_url",
    "get_ignored_anomalies",
    "get_ml_evaluation",
    "get_recent_webhook_events",
    "get_transactions_since_id",
    "get_user_ai_config",
    "get_user_by_id",
    "get_user_by_session_token",
    "get_user_sync_signature",
    "get_webhook_base_url",
    "get_webhook_port",
    "import_selected_bank_transactions",
    "insert_fixed_expense",
    "insert_transaction",
    "is_dev_mode",
    "is_google_oauth_configured",
    "is_webhook_server_healthy",
    "list_google_accounts",
    "load_fixed_expenses",
    "load_transactions_from_db",
    "monthly_cashflow",
    "preview_user_bank_emails",
    "regenerate_webhook_token",
    "register_user",
    "resolve_period",
    "resolve_user_bill_image_path",
    "save_and_test_email_config",
    "save_user_ai_config",
    "save_user_bill_image",
    "scan_user_bank_emails_now",
    "seed_user_demo_transactions",
    "send_live_test_webhook",
    "set_app_setting",
    "set_ignored_anomalies",
    "sign_in_with_google_profile",
    "simulate_bank_email_preview",
    "simulate_bank_email_scan",
    "spending_by_category",
    "summarize_transaction_totals",
    "update_fixed_expense",
    "update_transaction_category",
    "update_user_budget",
    "update_user_profile",
]
