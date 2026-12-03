"""Regression Unit & AppTest Suite covering QA Pass 3 (#1-#26) fixes.

Strictly uses temporary SQLite databases — NEVER touches `data/moneylens.db`.
"""

from __future__ import annotations

from datetime import date
import os
from pathlib import Path
import sys
import tempfile
import unittest

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from streamlit.testing.v1 import AppTest

import src.ai_advisor as adv
import src.auth as au
import src.capture as cap
import src.data_processing as dp
import src.email_bank_sync as ebs
import src.formatting as fmt
import src.income_store as inc
import ui.i18n as i18n
import ui.layout as ul
import ui.service_adapter as sa


class TestQA26PureRegressions(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.tmp_db = Path(self._tmpdir.name) / "qa26_unit.db"
        dp.init_db(self.tmp_db)
        au._LOGIN_ATTEMPTS.clear()

    def tearDown(self) -> None:
        self._tmpdir.cleanup()

    def test_01_auth_register_requires_full_name_and_localizes_errors(self) -> None:
        # #1 & #18: Blank or 1-char full_name must be rejected in both VI and EN
        u_vi, err_vi = au.register_user("", "newuser1@capygo.vn", "Pass123!", db_path=self.tmp_db, lang="vi")
        self.assertIsNone(u_vi)
        self.assertIsNotNone(err_vi)
        self.assertIn("Họ và tên", err_vi)

        u_en, err_en = au.register_user("A", "newuser2@capygo.vn", "Pass123!", db_path=self.tmp_db, lang="en")
        self.assertIsNone(u_en)
        self.assertIsNotNone(err_en)
        self.assertIn("Full name", err_en)

        # Sign-In empty & invalid email format in EN + zero raw `@gmail.com` autolink
        u_empty, err_empty = au.authenticate_user("", "", db_path=self.tmp_db, lang="en")
        self.assertIsNone(u_empty)
        self.assertEqual(err_empty, "Please enter both email and password.")

        u_bad, err_bad = au.authenticate_user("not-an-email", "Pass123!", db_path=self.tmp_db, lang="en")
        self.assertIsNone(u_bad)
        self.assertIsNotNone(err_bad)
        self.assertIn("Invalid email", err_bad)
        self.assertNotIn("you@gmail.com", err_bad)
        self.assertIn("you@\u200bgmail.com", err_bad)

    def test_02_strict_vnd_input_rejects_alpha_and_negative_while_accepting_shorthand(self) -> None:
        # #5 & #9: Reject "abc", "", "-500" with localized error messages
        v_abc, err_abc = cap.parse_strict_vnd_input("abc", lang="en", label_en="Fixed income amount")
        self.assertIsNone(v_abc)
        self.assertIsNotNone(err_abc)
        self.assertIn("fixed income amount", err_abc.lower())

        v_neg, err_neg = cap.parse_strict_vnd_input("-500000", lang="vi", label_vi="Thu nhập")
        self.assertIsNone(v_neg)
        self.assertIsNotNone(err_neg)

        v_ok1, err_ok1 = cap.parse_strict_vnd_input("10tr", min_val=10_000.0, lang="vi")
        self.assertIsNone(err_ok1)
        self.assertEqual(v_ok1, 10_000_000.0)

        v_ok2, err_ok2 = cap.parse_strict_vnd_input("500.000", min_val=10_000.0, lang="vi")
        self.assertIsNone(err_ok2)
        self.assertEqual(v_ok2, 500_000.0)

    def test_03_bank_sms_localization_and_email_sync_en_errors(self) -> None:
        # #21: VI bank SMS must show "(Ăn uống)" instead of raw English "(Food)"
        tx_vi = cap.parse_bank_notification(
            "VCB: TK 001100xxx -85,000 VND luc 09:00 02/12/2026. ND: Highlands Coffee",
            api_key="",
            lang="vi",
        )
        self.assertIsNotNone(tx_vi)
        self.assertIn("Ăn uống", tx_vi["intent_tag"])
        self.assertNotIn("(Food)", tx_vi["intent_tag"])

        tx_en = cap.parse_bank_notification(
            "VCB: TK 001100xxx -85,000 VND luc 09:00 02/12/2026. ND: Highlands Coffee",
            api_key="",
            lang="en",
        )
        self.assertIsNotNone(tx_en)
        self.assertIn("Food & Dining", tx_en["intent_tag"])

        # #20: Empty App Password error in EN
        ok, msg_en = ebs.save_and_test_email_config(1, "qa@gmail.com", "", db_path=self.tmp_db, lang="en")
        self.assertFalse(ok)
        self.assertIn("App Password", msg_en)

    def test_04_en_plurals_and_budget_approx_decimal_dot(self) -> None:
        # #22, #23, #26
        self.assertEqual(i18n.fmt_count_unit(1, "danh mục", "category", "categories", lang="en"), "1 category")
        self.assertEqual(i18n.fmt_count_unit(4, "danh mục", "category", "categories", lang="en"), "4 categories")
        self.assertEqual(i18n.fmt_count_unit(1, "khoản chi", "expense", "expenses", lang="en"), "1 expense")
        self.assertEqual(i18n.fmt_count_unit(2, "khoản chi", "expense", "expenses", lang="en"), "2 expenses")
        self.assertEqual(i18n.fmt_count_unit(1, "khoản", "item", "items", lang="en"), "1 item")
        self.assertEqual(fmt.format_budget_approx(7_500_000, lang="en"), "\u2248 7.5M VND / month")
        self.assertEqual(fmt.format_budget_approx(7_500_000, lang="vi"), "\u2248 7,5 triệu đ / tháng")

    def test_05_ai_advisor_offline_grounded_answer_and_chart_english(self) -> None:
        # #25: EN question must return English grounded answer, English source chip, and English chart labels
        dp.insert_transaction(1, "2026-12-01", "Highlands Coffee", 95_000.0, "expense", "Food", db_path=self.tmp_db)
        dp.insert_transaction(1, "2026-12-02", "GrabBike", 45_000.0, "expense", "Transport", db_path=self.tmp_db)
        df = dp.load_transactions_from_db(user_id=1, db_path=self.tmp_db)
        res = adv.ask_advisor(
            "Where do I spend the most money?",
            df,
            {"lang": "en", "monthly_budget": 10_000_000, "api_key": ""},
        )
        self.assertIn("Food & Dining", res["answer"])
        self.assertNotIn("Tổng chi tiêu", res["answer"])
        self.assertIn("All months", res["source"])
        self.assertIn("2 transactions", res["source"])
        self.assertIsNotNone(res["chart"])
        fig_json = res["chart"].to_json()
        self.assertIn("Food & Dining", fig_json)


class TestQA26AppTestRegressions(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.tmp_db = Path(self._tmpdir.name) / "qa26_apptest.db"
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
        import pages.forecast as pf
        import pages.spending as psp

        pf.load_fixed_expenses = sa.load_fixed_expenses
        psp.load_fixed_expenses = sa.load_fixed_expenses
        psp.insert_fixed_expense = sa.insert_fixed_expense
        psp.update_fixed_expense = sa.update_fixed_expense
        psp.delete_fixed_expense = sa.delete_fixed_expense
        psp.load_fixed_incomes = sa.load_fixed_incomes
        psp.insert_fixed_income = sa.insert_fixed_income
        psp.delete_fixed_income = sa.delete_fixed_income

        u, err = au.sign_in_with_google_profile("qa26@capygo.vn", full_name="Trần QA", db_path=self.tmp_db)
        assert err is None and u is not None
        u, err = au.complete_user_onboarding(
            user_id=u["id"],
            full_name="Trần QA",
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
        dp.insert_transaction(uid, today_s, "Cà phê Highlands", 65_000, "expense", "Food", db_path=self.tmp_db)
        self.finc_id = inc.insert_fixed_income(uid, "Lương cơ bản", 15_000_000, pay_day=5, db_path=self.tmp_db)
        self.fix_id = dp.insert_fixed_expense(uid, "Internet FPT", 250_000, category="Bills", due_day=10, db_path=self.tmp_db)

    def tearDown(self) -> None:
        dp.DEFAULT_DB_PATH = self._orig_dp_db
        au.DEFAULT_DB_PATH = self._orig_au_db
        ebs.DEFAULT_DB_PATH = self._orig_ebs_db
        self._tmpdir.cleanup()

    def test_01_spending_finc_toggle_opens_first_click_and_rejects_abc_amount(self) -> None:
        uid = int(self.user["id"])
        at = AppTest.from_file(str(PROJECT_ROOT / "app.py"), default_timeout=30)
        at.session_state["current_user"] = self.user
        at.session_state["auto_sync_enabled"] = False
        at.session_state["active_page"] = "spending"
        at.run()
        self.assertEqual(len(at.exception), 0)

        # #6: First click on `+ Thêm khoản thu cố định` opens inline form immediately via on_click
        at.button(key="sp_finc_add_toggle_btn").click().run()
        self.assertEqual(len(at.exception), 0)
        self.assertTrue(bool(at.session_state["sp_show_add_finc_form"]))

        # #5: Typing "abc" into amount must show st.error and NOT insert a 10M default row
        at.text_input(key="sp_add_finc_name_hdr_0").set_value("Thưởng dự án")
        at.text_input(key="sp_add_finc_amt_hdr_0").set_value("abc")
        submit_btns = [b for b in at.button if b.label == i18n.t("sp_finc_save_add", "vi")]
        self.assertGreaterEqual(len(submit_btns), 1)
        submit_btns[0].click().run()
        self.assertEqual(len(at.exception), 0)
        self.assertGreaterEqual(len(at.error), 1)
        self.assertEqual(len(inc.load_fixed_incomes(uid, db_path=self.tmp_db)), 1)

    def test_02_forecast_english_insights_and_singular_item_unit(self) -> None:
        at = AppTest.from_file(str(PROJECT_ROOT / "app.py"), default_timeout=30)
        at.session_state["current_user"] = self.user
        at.session_state["auto_sync_enabled"] = False
        at.session_state["lang"] = "en"
        at.session_state["active_page"] = "forecast"
        at.run()
        self.assertEqual(len(at.exception), 0)

        md_all = "\n".join(str(m.value or "") for m in at.markdown)
        # #24: No Vietnamese forecast insights when lang="en"
        self.assertNotIn("Mức chi linh hoạt trung bình", md_all)
        self.assertNotIn("So với hạn mức", md_all)
        self.assertIn("Average variable daily spending", md_all)
        # #23: Singular `1 item / 30 days` instead of `1 items / 30 days`
        self.assertIn("1 item / 30 days", md_all)
        self.assertNotIn("1 items", md_all)

    def test_03_floating_help_custom_input_submit_and_clear(self) -> None:
        at = AppTest.from_file(str(PROJECT_ROOT / "app.py"), default_timeout=30)
        at.session_state["current_user"] = self.user
        at.session_state["auto_sync_enabled"] = False
        at.session_state["active_page"] = "overview"
        at.run()
        self.assertEqual(len(at.exception), 0)

        # #3: Custom question typed in `fab_help_input_0` + Send appends user & assistant messages
        at.text_input(key="fab_help_input_0").set_value("Quy tắc 50/30/20 là gì?")
        send_btns = [b for b in at.button if b.label == i18n.t("help_send", "vi")]
        self.assertEqual(len(send_btns), 1)
        send_btns[0].click().run()
        self.assertEqual(len(at.exception), 0)
        msgs = list(at.session_state["help_messages"])
        self.assertEqual(len(msgs), 3)
        self.assertEqual(msgs[1]["content"], "Quy tắc 50/30/20 là gì?")
        self.assertEqual(int(at.session_state["fab_help_in_ver"]), 1)

        # Clear button resets history back to 1 welcome message
        at.button(key="fab_clear_btn").click().run()
        self.assertEqual(len(at.exception), 0)
        self.assertEqual(len(at.session_state["help_messages"]), 1)

    def test_04_overview_english_month_selector_and_search_placeholder(self) -> None:
        at = AppTest.from_file(str(PROJECT_ROOT / "app.py"), default_timeout=30)
        at.session_state["current_user"] = self.user
        at.session_state["auto_sync_enabled"] = False
        at.session_state["lang"] = "en"
        at.session_state["active_page"] = "overview"
        at.run()
        self.assertEqual(len(at.exception), 0)
        self.assertIn("Fuel", str(at.text_input(key="ov_search").placeholder))
        # #22: 1 expense singular in Overview KPI
        md_all = "\n".join(str(m.value or "") for m in at.markdown)
        self.assertIn("1 expense", md_all)
        self.assertNotIn("1 expenses", md_all)


if __name__ == "__main__":
    res = unittest.main(exit=False)
    os._exit(0 if res.result.wasSuccessful() else 1)
