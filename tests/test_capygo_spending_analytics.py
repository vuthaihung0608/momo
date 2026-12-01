"""Unit tests for CapyGo Brand Upgrade & Expense Analytics Redesign.

Covers:
1. Dynamic active category breakdown count (only categories with > 0 VND spend in period).
2. Deterministic, distinct `category_color` (Shopping vs Entertainment distinct; fallback for new categories).
3. Continuous multi-month trend vs 1-month empty state (`build_continuous_monthly_trend`).
4. Ignoring & undoing anomalies persists per-user via `app_settings` WITHOUT deleting or mutating transaction rows or totals.
5. Updating transaction category (`update_transaction_category`) & editing fixed expenses (`update_fixed_expense`).
6. Micro-spending transaction extractor matches `detect_micro_spending` count & total and sorts newest first.
7. Zero user-facing 'MoneyLens' strings in `ui/i18n.py` (both VI & EN) and CapyGo logo assets exist.
"""

from __future__ import annotations

from pathlib import Path
import sys
import tempfile
import unittest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import pandas as pd
import plotly.graph_objects as go

from pages.spending import (
    attach_anomaly_identities,
    build_continuous_monthly_trend,
    compute_active_category_breakdown,
    extract_micro_transactions,
)
from src.analysis import analyze_spending
from src.data_processing import (
    compute_current_balance,
    get_ignored_anomalies,
    init_db,
    insert_fixed_expense,
    insert_transaction,
    load_fixed_expenses,
    load_transactions_from_db,
    set_ignored_anomalies,
    update_fixed_expense,
    update_transaction_category,
)
from ui.i18n import TRANSLATIONS, habit_label
from ui.icons import capygo_logo_html, get_favicon_path
from ui.theme import apply_vnd_axis, build_clean_donut_figure, category_color


class TestCapyGoExpenseAnalyticsUnit(unittest.TestCase):
    def test_01_dynamic_category_count_and_donut_selection(self) -> None:
        rows = [
            {"id": 1, "date": "2026-11-05", "description": "Cơm trưa", "amount": 55_000.0, "type": "expense", "category": "Food"},
            {"id": 2, "date": "2026-11-06", "description": "Áo khoác", "amount": 450_000.0, "type": "expense", "category": "Shopping"},
            {"id": 3, "date": "2026-11-08", "description": "GrabBike", "amount": 42_000.0, "type": "expense", "category": "Transport"},
            {"id": 4, "date": "2026-11-10", "description": "Xem phim CGV", "amount": 180_000.0, "type": "expense", "category": "Entertainment"},
        ]
        df = pd.DataFrame(rows)
        df["date"] = pd.to_datetime(df["date"])
        df["year_month"] = df["date"].dt.strftime("%Y-%m")

        sp = analyze_spending(df, "2026-11")
        active_bd = compute_active_category_breakdown(sp["category_breakdown"])
        self.assertEqual(len(active_bd), 4)

        # Subset with 2 categories -> count is 2
        df_2 = df.iloc[:2].copy()
        sp_2 = analyze_spending(df_2, "2026-11")
        active_2 = compute_active_category_breakdown(sp_2["category_breakdown"])
        self.assertEqual(len(active_2), 2)

        fig = build_clean_donut_figure(
            active_bd,
            total_expense=float(sp["total_expense"]),
            selected_category="Shopping",
        )
        pie = fig.data[0]
        # Selected slice has positive pull, non-selected slices are dimmed rgba
        self.assertTrue(any(p > 0 for p in pie.pull))
        self.assertIn("%{customdata[1]}", pie.hovertemplate)
        self.assertIn("%{customdata[2]}", pie.hovertemplate)

    def test_02_category_color_distinct_and_deterministic_fallback(self) -> None:
        c_shop = category_color("Shopping")
        c_ent = category_color("Entertainment")
        c_food = category_color("Food")
        c_other = category_color("Other")
        # Shopping (pink/magenta), Entertainment (violet), Food (orange), Other (blue) MUST match target palette!
        self.assertNotEqual(c_shop.lower(), c_ent.lower())
        self.assertEqual(c_shop.lower(), "#ec4899")
        self.assertEqual(c_ent.lower(), "#8b5cf6")
        self.assertEqual(c_food.lower(), "#f59e0b")
        self.assertEqual(c_other.lower(), "#3b82f6")

        # Localized label maps to exact same color as canonical key
        self.assertEqual(category_color("Ăn uống"), c_food)
        self.assertEqual(category_color("Giải trí"), c_ent)

        # Custom / future categories return stable hex color across calls
        custom_a1 = category_color("Thú cưng")
        custom_a2 = category_color("Thú cưng")
        self.assertEqual(custom_a1, custom_a2)
        self.assertTrue(custom_a1.startswith("#") and len(custom_a1) == 7)

    def test_03_trend_1_month_vs_multi_month_no_orphan_dots_and_y_axis_margin(self) -> None:
        # 1 month only -> months has length 1, series_map is empty (triggers clean Empty State)
        tr_1m = pd.DataFrame([
            {"year_month": "2026-11", "category": "Food", "amount": 500_000.0},
            {"year_month": "2026-11", "category": "Shopping", "amount": 900_000.0},
        ])
        m1, s1 = build_continuous_monthly_trend(tr_1m)
        self.assertEqual(len(m1), 1)
        self.assertEqual(s1, {})

        # 3 months where Shopping only appeared in month 3 -> filled with 0.0 across all 3 months (no 1-point orphan dot!)
        tr_3m = pd.DataFrame([
            {"year_month": "2026-09", "category": "Food", "amount": 400_000.0},
            {"year_month": "2026-10", "category": "Food", "amount": 450_000.0},
            {"year_month": "2026-11", "category": "Food", "amount": 520_000.0},
            {"year_month": "2026-11", "category": "Shopping", "amount": 2_200_000.0},
        ])
        m3, s3 = build_continuous_monthly_trend(tr_3m)
        self.assertEqual(m3, ["2026-09", "2026-10", "2026-11"])
        self.assertEqual(s3["Shopping"], [0.0, 0.0, 2_200_000.0])
        self.assertEqual(len(s3["Food"]), 3)

        # Y-axis automargin & left margin >= 56 + valid Plotly spline line config
        fig = go.Figure(
            go.Scatter(
                x=m3,
                y=s3["Shopping"],
                mode="lines+markers",
                line=dict(color=category_color("Shopping"), width=2.5, shape="spline", smoothing=0.75),
            )
        )
        apply_vnd_axis(fig, s3["Shopping"], axis="y")
        self.assertTrue(fig.layout.yaxis.automargin)
        self.assertGreaterEqual(int(fig.layout.margin.l), 56)
        self.assertEqual(fig.data[0].line.shape, "spline")
        self.assertEqual(habit_label("Cà phê & Trà sữa", "en"), "Coffee & Milk Tea")
        self.assertEqual(habit_label("Cà phê & Trà sữa", "vi"), "Cà phê & Trà sữa")

    def test_04_ignore_undo_recategorize_and_fixed_expense_edit_in_sqlite(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmpdir:
            tmp_db = Path(tmpdir) / "capygo_sp.db"
            init_db(tmp_db)
            uid = 7

            # Insert normal food peers + 1 large spike anomaly + 2 micro transactions
            insert_transaction(uid, "2026-11-01", "Lương tháng 11", 20_000_000, "income", "Income", db_path=tmp_db)
            insert_transaction(uid, "2026-11-02", "Cà phê Highlands", 49_000, "expense", "Food", db_path=tmp_db)
            insert_transaction(uid, "2026-11-03", "Bánh mì sáng", 35_000, "expense", "Food", db_path=tmp_db)
            insert_transaction(uid, "2026-11-04", "Phở bò trưa", 55_000, "expense", "Food", db_path=tmp_db)
            insert_transaction(uid, "2026-11-05", "Trà sữa Phúc Long", 65_000, "expense", "Food", db_path=tmp_db)
            anom_tx_id = insert_transaction(
                uid, "2026-11-12", "Tiệc hải sản liên hoan", 3_200_000, "expense", "Food", db_path=tmp_db
            )

            df_before = load_transactions_from_db(user_id=uid, db_path=tmp_db)
            bal_before = compute_current_balance(df_before)
            sp_before = analyze_spending(df_before, "2026-11")
            self.assertEqual(len(sp_before["anomalies"]), 1)

            cur_exp = df_before.loc[df_before["type"] == "expense"].copy()
            items = attach_anomaly_identities(sp_before["anomalies"], cur_exp)
            self.assertEqual(len(items), 1)
            self.assertEqual(items[0]["tx_id"], anom_tx_id)
            anom_key = items[0]["anom_key"]

            # Ignore anomaly -> persisted per-user, ZERO change to transaction count, amounts, or balance!
            set_ignored_anomalies(uid, {anom_key}, db_path=tmp_db)
            self.assertEqual(get_ignored_anomalies(uid, db_path=tmp_db), {anom_key})
            self.assertEqual(get_ignored_anomalies(999, db_path=tmp_db), set())

            df_after_ign = load_transactions_from_db(user_id=uid, db_path=tmp_db)
            self.assertEqual(len(df_after_ign), len(df_before))
            self.assertEqual(compute_current_balance(df_after_ign), bal_before)
            self.assertEqual(len(analyze_spending(df_after_ign, "2026-11")["anomalies"]), 1)

            # Undo ignore -> cleared cleanly
            set_ignored_anomalies(uid, set(), db_path=tmp_db)
            self.assertEqual(get_ignored_anomalies(uid, db_path=tmp_db), set())

            # Recategorize anomaly transaction (`Food` -> `Entertainment`)
            ok_cat = update_transaction_category(anom_tx_id, user_id=uid, new_category="Entertainment", db_path=tmp_db)
            self.assertTrue(ok_cat)
            df_recat = load_transactions_from_db(user_id=uid, db_path=tmp_db)
            updated_row = df_recat.loc[df_recat["id"] == anom_tx_id].iloc[0]
            self.assertEqual(updated_row["category"], "Entertainment")
            self.assertFalse(bool(updated_row["is_auto_categorized"]))
            self.assertEqual(compute_current_balance(df_recat), bal_before)

            # Micro-spending extractor matches `micro_spending` count & total and sorts newest first
            sp_after = analyze_spending(df_recat, "2026-11")
            micro_rows = extract_micro_transactions(df_recat, "2026-11")
            self.assertEqual(len(micro_rows), sp_after["micro_spending"]["count"])
            self.assertAlmostEqual(float(micro_rows["amount"].sum()), sp_after["micro_spending"]["total"])
            self.assertTrue(micro_rows["date"].is_monotonic_decreasing)

            # Fixed expense insert + update
            fid = insert_fixed_expense(uid, "Internet FPT", 250_000, category="Bills", due_day=10, db_path=tmp_db)
            ok_fix = update_fixed_expense(
                fixed_id=fid,
                user_id=uid,
                name="Internet FPT Quang",
                amount=300_000,
                category="Bills",
                due_day=15,
                db_path=tmp_db,
            )
            self.assertTrue(ok_fix)
            loaded_fix = load_fixed_expenses(uid, db_path=tmp_db)
            self.assertEqual(len(loaded_fix), 1)
            self.assertEqual(loaded_fix[0]["name"], "Internet FPT Quang")
            self.assertEqual(loaded_fix[0]["amount"], 300_000.0)
            self.assertEqual(loaded_fix[0]["due_day"], 15)

    def test_05_capygo_brand_assets_and_zero_moneylens_in_translations(self) -> None:
        brand_dir = PROJECT_ROOT / "assets" / "brand"
        for fname in ("capygo_logo_source.jpg", "capygo_logo.png", "capygo_icon_64.png", "capygo_favicon_32.png"):
            self.assertTrue((brand_dir / fname).exists(), f"Missing brand asset: {fname}")

        self.assertTrue(Path(get_favicon_path()).exists())
        logo_markup = capygo_logo_html(100, variant="sidebar_hero", theme_mode="light")
        self.assertIn("cg-sb-mascot-hero", logo_markup)
        self.assertIn("data:image/png;base64,", logo_markup)

        for lang_code, table in TRANSLATIONS.items():
            for key, val in table.items():
                self.assertNotIn(
                    "moneylens",
                    str(val).lower(),
                    f"Legacy brand string leaked in TRANSLATIONS[{lang_code!r}][{key!r}]: {val!r}",
                )


if __name__ == "__main__":
    unittest.main()
