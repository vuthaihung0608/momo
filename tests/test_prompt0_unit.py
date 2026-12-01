"""Unit tests for Prompt 0: Shared Formatting, Encrypted Per-User AI Keys, Connection Test, LAST3 Period & Regressions.

Uses Python's built-in `unittest` and isolated temporary SQLite databases (`tempfile.TemporaryDirectory`)
— never writes to `data/moneylens.db`.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
import io
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import pandas as pd
from PIL import Image
import requests

from src.capture import parse_budget_input, parse_quick_text
from src.data_processing import (
    can_view_bill_for_row,
    compute_current_balance,
    delete_transaction,
    get_app_setting,
    get_user_ai_config,
    init_db,
    insert_transaction,
    insert_transaction_dedup,
    load_transactions_from_db,
    save_user_ai_config,
    save_user_bill_image,
    set_app_setting,
)
from src.formatting import (
    UNICODE_MINUS,
    compute_date_ticks,
    compute_vnd_ticks,
    format_budget_approx,
    format_daily_rate,
    format_date,
    format_relative_time_vi,
    format_vnd,
    format_vnd_short,
)
from src.llm_client import (
    generate_universal_reply,
    test_ai_connection,
    validate_key_provider_match,
)
from ui.i18n import fmt_month_label
from ui.service_adapter import (
    compute_overview_metrics,
    effective_period_budget,
    filter_by_month,
    resolve_period,
)


class TestSharedFormatting(unittest.TestCase):
    def test_format_vnd_full_and_compact(self) -> None:
        self.assertEqual(format_vnd(1_708_659), "1.708.659 đ")
        self.assertEqual(format_vnd(0), "0 đ")
        self.assertEqual(format_vnd(None), "0 đ")
        self.assertEqual(format_vnd(-2_000_000), f"{UNICODE_MINUS}2.000.000 đ")
        self.assertEqual(format_vnd(300_000, show_sign=True), "+300.000 đ")
        self.assertEqual(format_vnd(-300_000, show_sign=True), f"{UNICODE_MINUS}300.000 đ")
        self.assertEqual(format_vnd(1_708_659, compact=True), "1,7 tr")
        self.assertNotIn("₫", format_vnd(1_708_659))

    def test_format_vnd_short_boundaries_and_unicode_minus(self) -> None:
        self.assertEqual(format_vnd_short(0), "0 đ")
        self.assertEqual(format_vnd_short(999), "999 đ")
        self.assertEqual(format_vnd_short(-999), f"{UNICODE_MINUS}999 đ")
        self.assertEqual(format_vnd_short(1_000), "1k")
        self.assertEqual(format_vnd_short(350_000), "350k")
        self.assertEqual(format_vnd_short(999_900), "1 tr")
        self.assertEqual(format_vnd_short(1_708_659), "1,7 tr")
        self.assertEqual(format_vnd_short(2_000_000), "2 tr")
        self.assertEqual(format_vnd_short(-2_000_000), "−2 tr")
        self.assertTrue(format_vnd_short(-2_000_000).startswith("\u2212"))
        self.assertEqual(format_vnd_short(1_000_000_000), "1 tỷ")
        self.assertEqual(format_vnd_short(1_200_000_000), "1,2 tỷ")
        self.assertEqual(format_daily_rate(350_000, "vi"), "350k đ/ngày")
        self.assertEqual(format_daily_rate(0, "vi"), "0 đ/ngày")
        self.assertEqual(format_budget_approx(100_000_000, "vi"), "≈ 100 triệu đ / tháng")

    def test_format_date_same_year_vs_different_year(self) -> None:
        self.assertEqual(format_date(date(2026, 11, 29), ref_year=2026), "29/11")
        self.assertEqual(format_date("2026-05-03", ref_year=2026), "03/05")
        self.assertEqual(format_date(date(2025, 11, 29), ref_year=2026), "29/11/2025")
        self.assertEqual(format_date("15/08/2024", ref_year=2026), "15/08/2024")

    def test_relative_time_vi(self) -> None:
        ref = datetime(2026, 11, 28, 15, 0, 0)
        self.assertEqual(format_relative_time_vi(ref - timedelta(seconds=20), now=ref), "vừa xong")
        self.assertEqual(format_relative_time_vi(ref - timedelta(minutes=2), now=ref), "2 phút trước")
        self.assertEqual(format_relative_time_vi(ref - timedelta(hours=3), now=ref), "3 giờ trước")
        self.assertEqual(format_relative_time_vi(ref - timedelta(days=1, hours=2), now=ref), "hôm qua")

    def test_plotly_axis_tick_helpers(self) -> None:
        tv, tt = compute_vnd_ticks([-2_000_000, 0, 3_500_000])
        self.assertIn(0.0, tv)
        self.assertTrue(any("−" in lbl for lbl in tt))
        self.assertFalse(any("," in lbl and "tr" not in lbl and "tỷ" not in lbl for lbl in tt))

        dv, dt_txt = compute_date_ticks(["2026-11-23", "2026-11-28", "2025-12-01"], ref_year=2026)
        self.assertEqual(len(dv), 3)
        self.assertEqual(dt_txt, ["01/12/2025", "23/11", "28/11"])


class TestEncryptedPerUserAIKeyAndConnection(unittest.TestCase):
    def test_per_user_fernet_encryption_and_legacy_migration(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmpdir:
            tmp_db = Path(tmpdir) / "ai_key_test.db"
            init_db(tmp_db)

            # Seed legacy plaintext global key -> User 10 first open migrates & wipes plaintext!
            set_app_setting("ai_api_key", "AIzaLegacySecret9876", db_path=tmp_db)
            cfg_u10 = get_user_ai_config(10, db_path=tmp_db)
            self.assertEqual(cfg_u10["api_key"], "AIzaLegacySecret9876")
            self.assertEqual(cfg_u10["masked"], "••••9876")
            self.assertEqual(get_app_setting("ai_api_key", "", db_path=tmp_db), "")

            # User 20 must NOT inherit User 10's migrated key
            cfg_u20 = get_user_ai_config(20, db_path=tmp_db)
            self.assertEqual(cfg_u20["api_key"], "")

            # Save User 20's own key -> verify encrypted in SQLite (zero plaintext in app_settings)
            saved_u20 = save_user_ai_config(20, "sk-proj-TestSecret1234", provider="openai", db_path=tmp_db)
            self.assertEqual(saved_u20["masked"], "••••1234")
            with sqlite3.connect(tmp_db) as conn:
                rows = conn.execute("SELECT key, value FROM app_settings").fetchall()
            for _, val in rows:
                self.assertNotIn("sk-proj-TestSecret1234", val)
                self.assertNotIn("AIzaLegacySecret9876", val)

            reloaded_u20 = get_user_ai_config(20, db_path=tmp_db)
            self.assertEqual(reloaded_u20["api_key"], "sk-proj-TestSecret1234")
            self.assertEqual(reloaded_u20["provider"], "openai")

    def test_provider_prefix_validation_and_no_public_gateway_fallback(self) -> None:
        self.assertIsNotNone(validate_key_provider_match("AIzaSy123456", provider="openai", lang="vi"))
        self.assertIsNone(validate_key_provider_match("AIzaSy123456", provider="gemini", lang="vi"))
        self.assertIsNone(validate_key_provider_match("sk-or-v1-abc", provider="openrouter", lang="vi"))
        self.assertIsNotNone(validate_key_provider_match("sk-or-v1-abc", provider="openai", lang="vi"))

        # Mock HTTP 401 -> MUST return 'Khóa không đúng hoặc đã bị thu hồi' and NEVER call pollinations.ai!
        resp_401 = MagicMock(status_code=401, text="Unauthorized: invalid_api_key")
        with patch("src.llm_client.requests.post", return_value=resp_401) as mock_post:
            ok, msg = test_ai_connection("sk-invalidkey1234", provider="openai", lang="vi")
            self.assertFalse(ok)
            self.assertEqual(msg, "Khóa không đúng hoặc đã bị thu hồi")
            called_urls = [c.args[0] for c in mock_post.call_args_list]
            self.assertTrue(all("pollinations" not in u for u in called_urls))

            txt, src = generate_universal_reply(
                "Xin chào",
                "Trợ lý",
                api_key="sk-invalidkey1234",
                provider="openai",
                allow_public_gateway=False,
            )
            self.assertIsNone(txt)
            self.assertTrue(src.startswith("ERROR:"))

        # Mock HTTP 429 -> 'Đã hết hạn mức, thử lại sau'
        resp_429 = MagicMock(status_code=429, text="Rate limit / insufficient_quota")
        with patch("src.llm_client.requests.post", return_value=resp_429):
            ok_q, msg_q = test_ai_connection("gsk_testquota1234", provider="groq", lang="vi")
            self.assertFalse(ok_q)
            self.assertEqual(msg_q, "Đã hết hạn mức, thử lại sau")

        # Mock Network offline -> 'Không có mạng'
        with patch("src.llm_client.requests.post", side_effect=requests.ConnectionError("Failed to establish a new connection")):
            ok_net, msg_net = test_ai_connection("sk-netoffline1234", provider="openai", lang="vi")
            self.assertFalse(ok_net)
            self.assertEqual(msg_net, "Không có mạng")

        # Mock HTTP 200 -> 'Kết nối thành công'
        resp_200 = MagicMock(status_code=200)
        resp_200.json.return_value = {"choices": [{"message": {"content": "OK"}}]}
        with patch("src.llm_client.requests.post", return_value=resp_200):
            ok_200, msg_200 = test_ai_connection("sk-validkey1234", provider="openai", lang="vi")
            self.assertTrue(ok_200)
            self.assertEqual(msg_200, "Kết nối thành công")


class TestLast3PeriodAndRegressions(unittest.TestCase):
    def test_resolve_period_and_month_labels(self) -> None:
        self.assertEqual(fmt_month_label("2026-11", lang="vi", is_latest=True), "Tháng 11/2026")
        self.assertEqual(fmt_month_label("LAST3", lang="vi"), "3 tháng gần nhất")
        self.assertEqual(fmt_month_label("ALL", lang="vi"), "Tất cả các tháng")

        rows = [
            # Previous 3-month window: 2026-06, 2026-07, 2026-08
            {"id": 1, "date": "2026-06-10", "description": "Lương T6", "amount": 10_000_000.0, "type": "income", "category": "Income", "is_auto_categorized": True},
            {"id": 2, "date": "2026-07-15", "description": "Chi T7", "amount": 2_000_000.0, "type": "expense", "category": "Food", "is_auto_categorized": True},
            {"id": 3, "date": "2026-08-20", "description": "Chi T8", "amount": 3_000_000.0, "type": "expense", "category": "Shopping", "is_auto_categorized": True},
            # Active LAST3 window: 2026-09, 2026-10, 2026-11
            {"id": 4, "date": "2026-09-05", "description": "Lương T9", "amount": 15_000_000.0, "type": "income", "category": "Income", "is_auto_categorized": True},
            {"id": 5, "date": "2026-10-12", "description": "Chi T10", "amount": 4_000_000.0, "type": "expense", "category": "Food", "is_auto_categorized": True},
            {"id": 6, "date": "2026-11-18", "description": "Chi T11", "amount": 6_000_000.0, "type": "expense", "category": "Bills", "is_auto_categorized": True},
        ]
        df = pd.DataFrame(rows)
        df["date"] = pd.to_datetime(df["date"])
        df["signed_amount"] = df.apply(lambda r: r["amount"] if r["type"] == "income" else -r["amount"], axis=1)
        df["year_month"] = df["date"].dt.strftime("%Y-%m")

        p_last3 = resolve_period(df, "LAST3")
        self.assertEqual(p_last3["active_months"], ["2026-11", "2026-10", "2026-09"])
        self.assertEqual(p_last3["prev_months"], ["2026-08", "2026-07", "2026-06"])
        self.assertEqual(p_last3["budget_months"], 3)
        self.assertEqual(effective_period_budget(df, "LAST3", 5_000_000.0), 15_000_000.0)

        f_df = filter_by_month(df, "LAST3")
        self.assertEqual(len(f_df), 3)
        m_last3 = compute_overview_metrics(df, "LAST3")
        self.assertEqual(m_last3["income"], 15_000_000.0)
        self.assertEqual(m_last3["expense"], 10_000_000.0)
        # Prev 3 months expense = 2M + 3M = 5M -> 10M vs 5M = +100%
        self.assertAlmostEqual(m_last3["expense_delta_pct"], 100.0)
        # Cumulative balance MUST equal ALL DB rows: (10M + 15M) - (2M + 3M + 4M + 6M) = +10M
        self.assertEqual(m_last3["cumulative_balance"], 10_000_000.0)

    def test_core_nlu_dedup_bill_and_balance_regressions(self) -> None:
        parsed = parse_quick_text("ăn phở 50k\nbạn ck trả nợ 2 củ", api_key="")
        self.assertEqual(len(parsed), 2)
        self.assertEqual(parsed[0]["amount"], 50_000.0)
        self.assertEqual(parsed[0]["type"], "expense")
        self.assertEqual(parsed[1]["amount"], 2_000_000.0)
        self.assertEqual(parsed[1]["type"], "income")

        b_val, b_err = parse_budget_input("3 củ", lang="vi")
        self.assertIsNone(b_err)
        self.assertEqual(b_val, 3_000_000.0)

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmpdir:
            tmp_db = Path(tmpdir) / "reg.db"
            init_db(tmp_db)

            # 2-tier dedup check
            id1, dup1 = insert_transaction_dedup(
                user_id=5,
                date_str="2026-11-28",
                description="BIDV · Phở",
                amount=50_000.0,
                tx_type="expense",
                category="Food",
                reference_code="FT999888",
                provider="bidv",
                db_path=tmp_db,
            )
            id2, dup2 = insert_transaction_dedup(
                user_id=5,
                date_str="2026-11-28",
                description="BIDV · Phở",
                amount=50_000.0,
                tx_type="expense",
                category="Food",
                reference_code="FT999888",
                provider="bidv",
                db_path=tmp_db,
            )
            self.assertFalse(dup1)
            self.assertTrue(dup2)
            self.assertEqual(id1, id2)

            # Bill OCR save & strict gate
            img = Image.new("RGB", (320, 480), color=(250, 235, 245))
            buf = io.BytesIO()
            img.save(buf, format="JPEG")
            rel_bill, err_bill = save_user_bill_image(5, buf.getvalue(), db_path=tmp_db)
            self.assertIsNone(err_bill)
            bill_id = insert_transaction(
                user_id=5,
                date_str="2026-11-28",
                description="Highlands Bill",
                amount=65_000.0,
                tx_type="expense",
                category="Food",
                source_type="bill_ocr",
                bill_image_path=rel_bill,
                db_path=tmp_db,
            )
            df_u5 = load_transactions_from_db(5, db_path=tmp_db)
            self.assertEqual(compute_current_balance(df_u5), -115_000.0)
            bill_row = df_u5.loc[df_u5["id"] == bill_id].iloc[0]
            self.assertTrue(can_view_bill_for_row(bill_row, user_id=5, db_path=tmp_db))

            delete_transaction(bill_id, user_id=5, db_path=tmp_db)
            df_after = load_transactions_from_db(5, db_path=tmp_db)
            self.assertEqual(compute_current_balance(df_after), -50_000.0)


if __name__ == "__main__":
    unittest.main()
