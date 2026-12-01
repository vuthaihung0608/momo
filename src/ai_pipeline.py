"""Unified AI Pipeline Facade for CapyGo (Categorization, Analysis, Forecasting & Evaluation).

Integrates the standalone ML classifier, monthly financial analysis, WMA cashflow & category
forecasting, and labeled-dataset evaluation workflows into CapyGo's `src/` backend package.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd
from sklearn.pipeline import Pipeline

from src.analysis import (
    financial_overview,
    monthly_cashflow,
    prepare_analysis_data,
    spending_by_category,
)
from src.categorization import (
    DEFAULT_SAMPLE_CSV,
    evaluate_multifeature_classifier,
    predict_category,
    predict_transaction_detail,
    train_classifier,
)
from src.forecasting import (
    forecast_category_expenses,
    forecast_monthly_cashflow_wma,
)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_TRANSACTIONS_CSV = PROJECT_ROOT / "data" / "transactions.csv"


def ensure_transaction_file(file_path: str | Path = DEFAULT_TRANSACTIONS_CSV) -> Path:
    """Create a 5-column transaction CSV file with headers if it does not yet exist."""
    path = Path(file_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        pd.DataFrame(
            columns=["date", "description", "amount", "type", "category"]
        ).to_csv(path, index=False, encoding="utf-8-sig")
    return path


def initialize_system(train_source: str | Path | pd.DataFrame | None = None) -> Pipeline:
    """Train and return the multi-feature (description + amount + type) AI classifier."""
    return train_classifier(train_source if train_source is not None else DEFAULT_SAMPLE_CSV)


def classify_transaction(
    model: Pipeline | None,
    description: str,
    amount: float,
    transaction_type: str = "expense",
    use_hybrid: bool = False,
) -> dict[str, Any]:
    """Classify a transaction and return category, confidence, confidence_level, and needs_confirmation.

    When `model` is provided and `use_hybrid=False`, runs the pure multi-feature model.
    When `model is None` or `use_hybrid=True`, runs CapyGo's hybrid multi-feature + semantic NLU engine.
    """
    if model is not None and not use_hybrid:
        return predict_category(model, description, amount, transaction_type)
    return predict_transaction_detail(description, amount=amount, tx_type=transaction_type, model=None)


def save_transaction(
    description: str,
    amount: float,
    transaction_type: str,
    category: str,
    file_path: str | Path = DEFAULT_TRANSACTIONS_CSV,
    date: str | None = None,
) -> bool:
    """Append a single transaction row to a 5-column UTF-8 CSV file (creating headers if needed)."""
    path = ensure_transaction_file(file_path)
    tx_date = date or pd.Timestamp.today().strftime("%Y-%m-%d")
    tx_type = str(transaction_type or "expense").strip().lower()
    transaction = pd.DataFrame(
        [
            {
                "date": tx_date,
                "description": str(description).strip(),
                "amount": float(amount),
                "type": tx_type,
                "category": str(category).strip(),
            }
        ]
    )
    has_content = path.exists() and path.stat().st_size > 0
    transaction.to_csv(
        path,
        mode="a",
        header=not has_content,
        index=False,
        encoding="utf-8-sig",
    )
    return True


def get_financial_analysis(source: str | Path | pd.DataFrame | None = None) -> dict[str, Any]:
    """Run overview, category spending breakdown, and monthly cashflow analysis."""
    df = prepare_analysis_data(source if source is not None else DEFAULT_SAMPLE_CSV)
    return {
        "overview": financial_overview(df),
        "category_analysis": spending_by_category(df),
        "monthly_analysis": monthly_cashflow(df),
    }


def get_cashflow_forecast(source: str | Path | pd.DataFrame | None = None) -> dict[str, Any]:
    """Run 3-month Weighted Moving Average monthly cashflow and per-category expense forecasts."""
    df = prepare_analysis_data(source if source is not None else DEFAULT_SAMPLE_CSV)
    return {
        "forecast": forecast_monthly_cashflow_wma(df),
        "category_forecast": forecast_category_expenses(df),
    }


def run_evaluation_and_export(
    train_source: str | Path | pd.DataFrame | None = None,
    check_source: str | Path | pd.DataFrame | None = None,
    export_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Run multi-feature ML evaluation (+ optional external check dataset) and optionally export CSV reports."""
    ev = evaluate_multifeature_classifier(
        train_data=train_source if train_source is not None else DEFAULT_SAMPLE_CSV,
        check_data=check_source,
    )
    exported_files: list[str] = []
    if export_dir is not None and "check_evaluation" in ev:
        out_dir = Path(export_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        chk = ev["check_evaluation"]
        for fname, key in (
            ("prediction_analysis.csv", "prediction_analysis"),
            ("predicted_results.csv", "predicted_results"),
            ("wrong_predictions.csv", "wrong_predictions"),
        ):
            target = out_dir / fname
            chk[key].to_csv(target, index=False, encoding="utf-8-sig")
            exported_files.append(str(target))
    ev["exported_files"] = exported_files
    return ev
