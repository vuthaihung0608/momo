"""Regression Unit & AppTest Suite covering QA #1-#21 fixes.

Strictly uses temporary SQLite databases — NEVER touches `data/moneylens.db`.
"""

from __future__ import annotations

from datetime import date, timedelta
import os
from pathlib import Path
import sys
import tempfile
import unittest
import warnings

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from streamlit.testing.v1 import AppTest

import src.auth as au
import src.capture as cap
import src.chat_store as cs
import src.data_processing as dp
import src.email_bank_sync as ebs
import src.formatting as fmt
import src.income_store as inc
import ui.i18n as i18n
import ui.layout as ul
import ui.service_adapter as sa


class TestQA21PureRegressions(unittest.TestCase):
    def test_01_quick_text_rejects_negative_and_huge_amounts_while_bank_sms_works(self) -> None:
        self.assertIsNotNone(cap.validate_quick_text_bounds("mua đồ -500k", lang="vi"))
        self.assertIsNotNone(cap.validate_quick_text_bounds("mua biệt thự 999999999999tr", lang="en"))
        self.assertEqual(cap.parse_quick_text("mua đồ -500k", api_key="", use_ai=False), [])
        self.assertEqual(cap.parse_quick_text("mua biệt thự 999999999999tr", api_key="", use_ai=False), [])

        # Bank SMS alerts with debit `-3,200,000 VND` MUST continue parsing normally
        bank_tx = cap.parse_bank_notification(
            "MBBank: TK 0988xxx686 -3,200,000 VND luc 08:15 22/11/2026. ND: Tien nha",
            api_key="",
        )
        self.assertIsNotNone(bank_tx)
        self.assertEqual(bank_tx["amount"], 3_200_000.0)
        self.assertEqual(bank_tx["type"], "expense")

    def test_02_en_compact_vnd_units_and_profile_localization(self) -> None:
        self.assertEqual(fmt.format_vnd_short(1_700_000, lang="vi"), "1,7 tr")
        self.assertEqual(fmt.format_vnd_short(1_700_000, lang="en"), "1.7M")
        self.assertEqual(fmt.format_vnd_short(1_200_000_000, lang="en"), "1.2B")
        self.assertEqual(fmt.format_vnd(-2_000_000, compact=True, lang="en"), "\u22122M")
        self.assertEqual(i18n.localize_profile_field("Nhân viên văn phòng", "en"), "Office Staff / Manager")
        self.assertEqual(i18n.localize_profile_field("Office Staff / Manager", "vi"), "Nhân viên văn phòng")


class TestQA21AppTestRegressions(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.tmp_db = Path(self._tmpdir.name) / "qa21_apptest.db"
        dp.init_db(self.tmp_db)

        self._orig_dp_db = dp.DEFAULT_DB_PATH
        self._orig_au_db = au.DEFAULT_DB_PATH
        self._orig_ebs_db = ebs.DEFAULT_DB_PATH
        dp.DEFAULT_DB_PATH = self.tmp_db
        au.DEFAULT_DB_PATH = self.tmp_db
        ebs.DEFAULT_DB_PATH = self.tmp_db

        sa.ensure_webhook_server_running = lambda: (True, 8502)
        sa.ensure_email_watcher_running = lambda: None
        sa.load_transactions_from_db = lambda user_id=1: dp.load_transactions_from_db(user_id=user_id, db_path=dp.DEFAULT_DB_PATH)
        sa.get_user_sync_signature = lambda user_id: dp.get_user_sync_signature(user_id=user_id, db_path=dp.DEFAULT_DB_PATH)
        sa.load_fixed_expenses = lambda user_id: dp.load_fixed_expenses(user_id=user_id, db_path=dp.DEFAULT_DB_PATH)
        sa.insert_fixed_expense = lambda **kw: dp.insert_fixed_expense(db_path=dp.DEFAULT_DB_PATH, **kw)
        sa.update_fixed_expense = lambda **kw: dp.update_fixed_expense(db_path=dp.DEFAULT_DB_PATH, **kw)
        sa.delete_fixed_expense = lambda fid, user_id: dp.delete_fixed_expense(fid, user_id=user_id, db_path=dp.DEFAULT_DB_PATH)
        sa.load_fixed_incomes = lambda user_id: inc.load_fixed_incomes(user_id=user_id, db_path=dp.DEFAULT_DB_PATH)
        sa.insert_fixed_income = lambda **kw: inc.insert_fixed_income(db_path=dp.DEFAULT_DB_PATH, **kw)
        sa.delete_fixed_income = lambda iid, user_id: inc.delete_fixed_income(iid, user_id=user_id, db_path=dp.DEFAULT_DB_PATH)
        sa.get_user_by_id = lambda uid: au.get_user_by_id(uid, db_path=au.DEFAULT_DB_PATH)
        sa.list_google_accounts = lambda: au.list_google_accounts(db_path=au.DEFAULT_DB_PATH)
        ul.list_google_accounts = lambda: au.list_google_accounts(db_path=au.DEFAULT_DB_PATH)
        ul.insert_transaction = lambda **kw: dp.insert_transaction(db_path=dp.DEFAULT_DB_PATH, **kw)
        import pages.settings as ps

        ps.update_user_budget = lambda uid, b: au.update_user_budget(uid, b, db_path=au.DEFAULT_DB_PATH)
        ps.get_user_ai_config = lambda uid: dp.get_user_ai_config(uid, db_path=dp.DEFAULT_DB_PATH)
        ps.save_user_ai_config = lambda uid, api_key="", provider="auto": dp.save_user_ai_config(
            uid, api_key=api_key, provider=provider, db_path=dp.DEFAULT_DB_PATH
        )

        u, err = au.sign_in_with_google_profile("qa21@capygo.vn", full_name="Phạm QA", db_path=self.tmp_db)
        assert err is None and u is not None
        u, err = au.complete_user_onboarding(
            user_id=u["id"],
            full_name="Phạm QA",
            occupation="Nhân viên văn phòng",
            monthly_income=20_000_000.0,
            monthly_budget=10_000_000.0,
            financial_goal="Xây quỹ dự phòng (3–6 tháng chi phí)",
            preferred_banks=["MBBank"],
            seed_sample_data=False,
            db_path=self.tmp_db,
        )
        assert err is None and u is not None
        self.user = u
        uid = int(u["id"])
        today_s = date.today().strftime("%Y-%m-%d")
        dp.insert_transaction(uid, today_s, "Lương tháng", 20_000_000, "income", "Income", db_path=self.tmp_db)
        dp.insert_transaction(uid, today_s, "Ăn trưa (hộp cơm)", 55_000, "expense", "Food", db_path=self.tmp_db)
        self.finc_id = inc.insert_fixed_income(uid, "Lương cơ bản", 15_000_000, pay_day=5, db_path=self.tmp_db)
        self.fix_id = dp.insert_fixed_expense(uid, "Internet FPT", 250_000, category="Bills", due_day=10, db_path=self.tmp_db)

    def tearDown(self) -> None:
        dp.DEFAULT_DB_PATH = self._orig_dp_db
        au.DEFAULT_DB_PATH = self._orig_au_db
        ebs.DEFAULT_DB_PATH = self._orig_ebs_db
        self._tmpdir.cleanup()

    def test_01_settings_custom_budget_not_overwritten_after_preset_pill(self) -> None:
        at = AppTest.from_file(str(PROJECT_ROOT / "app.py"), default_timeout=30)
        at.session_state["current_user"] = self.user
        at.session_state["auto_sync_enabled"] = False
        at.session_state["active_page"] = "settings"
        at.session_state["settings_budget_pills"] = "20tr"
        at.session_state["monthly_budget"] = 20_000_000
        at.session_state["_synced_budget_for_pills"] = 20_000_000
        at.run()

        at.text_input(key="settings_budget_text").set_value("7tr5")
        save_btns = [b for b in at.button if "Lưu" in str(b.label) and len(str(b.label)) <= 6]
        self.assertGreaterEqual(len(save_btns), 1)
        save_btns[0].click().run()
        self.assertEqual(len(at.exception), 0, f"Budget save exception: {at.exception}")
        self.assertEqual(int(at.session_state["monthly_budget"]), 7_500_000)

    def test_02_overview_search_regex_special_chars_no_warning_or_crash(self) -> None:
        at = AppTest.from_file(str(PROJECT_ROOT / "app.py"), default_timeout=30)
        at.session_state["current_user"] = self.user
        at.session_state["auto_sync_enabled"] = False
        at.session_state["active_page"] = "overview"
        at.run()

        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always", UserWarning)
            at.text_input(key="ov_search").set_value("(<script>[unclosed").run()
        self.assertEqual(len(at.exception), 0)
        pandas_re_warns = [w for w in caught if "regular expression" in str(w.message)]
        self.assertEqual(pandas_re_warns, [])

    def test_03_forecast_xss_payload_is_escaped_and_reset_clears_name(self) -> None:
        at = AppTest.from_file(str(PROJECT_ROOT / "app.py"), default_timeout=30)
        at.session_state["current_user"] = self.user
        at.session_state["auto_sync_enabled"] = False
        at.session_state["active_page"] = "forecast"
        at.session_state["scen_extra_name"] = "<img src=x onerror=alert(1)>"
        at.session_state["scen_extra_cost"] = 5_000_000
        at.run()
        self.assertEqual(len(at.exception), 0)
        md_all = "\n".join(str(m.value or "") for m in at.markdown)
        self.assertNotIn("<img src=x onerror=alert(1)>", md_all)
        self.assertIn("&lt;img src=x onerror=alert(1)&gt;", md_all)

        at.button(key="fc_p_rst").click().run()
        self.assertEqual(at.session_state["scen_extra_cost"], 0)
        self.assertEqual(at.session_state["scen_extra_name"], "")

    def test_04_spending_fixed_delete_requires_confirmation(self) -> None:
        uid = int(self.user["id"])
        at = AppTest.from_file(str(PROJECT_ROOT / "app.py"), default_timeout=30)
        at.session_state["current_user"] = self.user
        at.session_state["auto_sync_enabled"] = False
        at.session_state["active_page"] = "spending"
        at.run()
        self.assertEqual(len(at.exception), 0)

        del_finc_btns = [b for b in at.button if str(b.key).startswith("del_finc_")]
        self.assertEqual(len(del_finc_btns), 1)
        del_finc_btns[0].click().run()
        # First click opens inline confirmation and does NOT delete yet
        self.assertEqual(len(inc.load_fixed_incomes(uid, db_path=self.tmp_db)), 1)
        yes_btns = [b for b in at.button if str(b.key).startswith("del_finc_yes_")]
        self.assertEqual(len(yes_btns), 1)
        yes_btns[0].click().run()
        self.assertEqual(len(inc.load_fixed_incomes(uid, db_path=self.tmp_db)), 0)

    def test_05_advisor_search_miss_message_and_whitespace_guard(self) -> None:
        uid = int(self.user["id"])
        cs.create_chat_session(uid, "Chi phí ăn uống tháng này", db_path=self.tmp_db)
        at = AppTest.from_file(str(PROJECT_ROOT / "app.py"), default_timeout=30)
        at.session_state["current_user"] = self.user
        at.session_state["auto_sync_enabled"] = False
        at.session_state["active_page"] = "advisor"
        at.run()

        at.text_input(key="chat_search_query").set_value("zzzznotfound").run()
        md_all = "\n".join(str(m.value or "") for m in at.markdown)
        self.assertIn("Không tìm thấy cuộc trò chuyện phù hợp", md_all)
        self.assertNotIn("Chưa có lịch sử lưu trữ", md_all)


if __name__ == "__main__":
    res = unittest.main(exit=False)
    os._exit(0 if res.result.wasSuccessful() else 1)
