"""Unit tests verifying integration of multi-feature ML classifier, monthly analysis,
WMA cashflow/category forecasting, evaluation pipeline, and AI Advisor hooks.
"""

from __future__ import annotations

from pathlib import Path
import sys
import tempfile
import unittest

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.ai_pipeline import (
    classify_transaction,
    ensure_transaction_file,
    get_cashflow_forecast,
    get_financial_analysis,
    initialize_system,
    run_evaluation_and_export,
    save_transaction,
)
from src.analysis import (
    financial_overview,
    monthly_cashflow,
    prepare_analysis_data,
    spending_by_category,
)
from src.categorization import (
    DEFAULT_SAMPLE_CSV,
    categorize_transactions,
    classify_confidence_level,
    clean_labeled_data,
    evaluate_categorization_model,
    evaluate_multifeature_classifier,
    predict_category,
    predict_single_transaction,
    predict_transaction_detail,
    train_classifier,
)
from src.forecasting import (
    create_monthly_history,
    forecast_cashflow,
    forecast_category_expenses,
    forecast_monthly_cashflow_wma,
    weighted_moving_average,
)


class TestMultifeatureCategorization(unittest.TestCase):
    def test_train_and_predict_category_with_confidence_tiers(self) -> None:
        model = train_classifier(DEFAULT_SAMPLE_CSV)
        res = predict_category(model, "Highlands Coffee sáng", 45000, "expense")
        self.assertEqual(res["category"], "Food")
        self.assertIn(res["confidence_level"], {"High", "Medium", "Low"})
        self.assertIsInstance(res["needs_confirmation"], bool)
        self.assertGreater(res["confidence"], 0.0)
        self.assertLessEqual(res["confidence"], 1.0)

        self.assertEqual(classify_confidence_level(0.85), "High")
        self.assertEqual(classify_confidence_level(0.65), "Medium")
        self.assertEqual(classify_confidence_level(0.35), "Low")

    def test_hybrid_predict_single_transaction_with_and_without_amount(self) -> None:
        cat1, conf1, _ = predict_single_transaction("GrabFood bún chả tối", "expense")
        cat2, conf2, method2 = predict_single_transaction("GrabFood bún chả tối", "expense", amount=85000)
        self.assertEqual(cat1, "Food")
        self.assertEqual(cat2, "Food")
        self.assertGreaterEqual(conf1, 0.9)
        self.assertGreaterEqual(conf2, 0.9)
        self.assertIn("Multi-Feature", method2)

        inc_cat, inc_conf, _ = predict_single_transaction("Lương thực tập", "income", amount=7500000)
        self.assertEqual(inc_cat, "Income")
        self.assertEqual(inc_conf, 1.0)

    def test_categorize_transactions_populates_confidence_columns(self) -> None:
        df = pd.DataFrame(
            [
                {"date": "2026-11-01", "description": "Highlands Coffee", "amount": 55000, "type": "expense", "category": ""},
                {"date": "2026-11-02", "description": "GrabBike đi làm", "amount": 35000, "type": "expense", "category": ""},
                {"date": "2026-11-03", "description": "Lương tháng 11", "amount": 8000000, "type": "income", "category": ""},
            ]
        )
        out = categorize_transactions(df)
        self.assertEqual(out.loc[0, "category"], "Food")
        self.assertEqual(out.loc[1, "category"], "Transport")
        self.assertEqual(out.loc[2, "category"], "Income")
        self.assertIn("confidence_level", out.columns)
        self.assertIn("needs_confirmation", out.columns)
        self.assertTrue(bool(out.loc[0, "is_auto_categorized"]))

    def test_evaluate_multifeature_and_cv_benchmark(self) -> None:
        df_clean = clean_labeled_data(pd.read_csv(DEFAULT_SAMPLE_CSV))
        ev = evaluate_multifeature_classifier(df_clean, check_data=df_clean.head(20))
        self.assertGreater(ev["test_accuracy"], 0.5)
        self.assertIn("check_evaluation", ev)
        chk = ev["check_evaluation"]
        self.assertEqual(chk["total_count"], 20)
        self.assertIn("confidence_distribution", chk)
        self.assertIn("accuracy_by_confidence", chk)
        # Verify signed amounts in predicted_results
        pred_res = chk["predicted_results"]
        self.assertEqual(list(pred_res.columns), ["description", "amount", "predicted_category"])

        cv_ev = evaluate_categorization_model()
        self.assertIn("accuracy_pct", cv_ev)
        self.assertIn("multifeature_eval", cv_ev)
        self.assertIsNotNone(cv_ev["multifeature_eval"])


class TestAnalysisAndWMAForecasting(unittest.TestCase):
    def setUp(self) -> None:
        self.raw_df = prepare_analysis_data(DEFAULT_SAMPLE_CSV)

    def test_financial_overview_category_and_monthly_cashflow(self) -> None:
        ov = financial_overview(self.raw_df)
        self.assertGreater(ov["total_income"], 0)
        self.assertGreater(ov["total_expense"], 0)
        self.assertAlmostEqual(ov["net_cashflow"], ov["total_income"] - ov["total_expense"])
        self.assertEqual(ov["total_transactions"], len(self.raw_df))

        cat_df = spending_by_category(self.raw_df)
        self.assertFalse(cat_df.empty)
        self.assertAlmostEqual(float(cat_df["percentage"].sum()), 100.0, places=4)

        mo_df = monthly_cashflow(self.raw_df)
        self.assertEqual(list(mo_df.columns), ["month", "total_income", "total_expense", "net_cashflow"])
        self.assertGreaterEqual(len(mo_df), 3)

    def test_wma_monthly_and_category_forecasting(self) -> None:
        self.assertAlmostEqual(weighted_moving_average([100, 200, 300]), (100 * 1 + 200 * 2 + 300 * 3) / 6)
        self.assertEqual(weighted_moving_average([]), 0.0)

        hist = create_monthly_history(self.raw_df)
        self.assertIn("net_cashflow", hist.columns)

        wma = forecast_monthly_cashflow_wma(self.raw_df)
        self.assertTrue(bool(wma["forecast_month"]))
        self.assertGreater(wma["predicted_income"], 0)
        self.assertGreater(wma["predicted_expense"], 0)
        self.assertGreaterEqual(wma["history_months_used"], 1)

        cat_fc = forecast_category_expenses(self.raw_df)
        self.assertFalse(cat_fc.empty)
        self.assertEqual(list(cat_fc.columns), ["category", "predicted_expense"])
        self.assertTrue((cat_fc["predicted_expense"] >= 0).all())

    def test_forecast_cashflow_includes_wma_and_category_forecast(self) -> None:
        df = self.raw_df.copy()
        df = categorize_transactions(df)
        df["year_month"] = df["date"].dt.strftime("%Y-%m")
        df["signed_amount"] = df.apply(lambda r: r["amount"] if r["type"] == "income" else -r["amount"], axis=1)

        fc = forecast_cashflow(df, monthly_budget=9_500_000)
        self.assertIn("monthly_wma_forecast", fc)
        self.assertIn("category_forecast", fc)
        self.assertFalse(fc["category_forecast"].empty)
        self.assertGreater(fc["monthly_wma_forecast"]["predicted_expense"], 0)


class TestUnifiedAIPipeline(unittest.TestCase):
    def test_pipeline_end_to_end_and_csv_exports(self) -> None:
        model = initialize_system(DEFAULT_SAMPLE_CSV)
        pred = classify_transaction(model, "Tiền điện nước tháng 11", 450000, "expense")
        self.assertEqual(pred["category"], "Bills")
        self.assertIn("confidence_level", pred)

        hybrid_pred = classify_transaction(None, "ShopeeFood trà sữa Mixue", 55000, "expense", use_hybrid=True)
        self.assertEqual(hybrid_pred["category"], "Food")

        detail = predict_transaction_detail("Spotify Premium", 59000, "expense")
        self.assertEqual(detail["category"], "Entertainment")

        analysis = get_financial_analysis(DEFAULT_SAMPLE_CSV)
        self.assertIn("overview", analysis)
        self.assertFalse(analysis["category_analysis"].empty)
        self.assertFalse(analysis["monthly_analysis"].empty)

        fc = get_cashflow_forecast(DEFAULT_SAMPLE_CSV)
        self.assertIn("forecast", fc)
        self.assertFalse(fc["category_forecast"].empty)

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmpdir:
            tx_csv = Path(tmpdir) / "transactions.csv"
            ensure_transaction_file(tx_csv)
            self.assertTrue(tx_csv.exists())
            ok = save_transaction("Highlands Coffee", 50000, "expense", "Food", file_path=tx_csv, date="2026-11-30")
            self.assertTrue(ok)
            saved_df = pd.read_csv(tx_csv)
            self.assertEqual(len(saved_df), 1)
            self.assertEqual(saved_df.loc[0, "category"], "Food")

            df_clean = clean_labeled_data(pd.read_csv(DEFAULT_SAMPLE_CSV))
            ev = run_evaluation_and_export(df_clean, check_source=df_clean.head(15), export_dir=Path(tmpdir) / "reports")
            self.assertEqual(len(ev["exported_files"]), 3)
            for p in ev["exported_files"]:
                self.assertTrue(Path(p).exists())


if __name__ == "__main__":
    unittest.main()
