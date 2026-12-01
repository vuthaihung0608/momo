"""Headless Streamlit `AppTest` UI Verification for Prompt 0.

Verifies:
1. When `MONEYLENS_DEV` is unset, ZERO forbidden technical strings (`SQLite`, `:8502`, `Gemini +`,
   `Gemini 2.5`, `Statsmodels`, `Scikit`, `5-Fold`, `MAE`, `Moving Average`, `SES`, `ML phân loại`,
   `localhost`, `90% CI`) and ZERO forbidden English strings (`On Track`, `Deficit`, `bills / 30d`,
   `Auto-deducted`, `What-If Simulator`, `/day`, `Subscription`, `Anomaly`, `MoM`, `History`, `Forecast`, `Today`, `₫`)
   appear anywhere on Sign-In or across all 5 pages in BOTH Light & Dark modes!
2. Right panel is completely removed; budget & AI key inputs exist ONLY on Settings.
3. `+ Ghi nhanh` works from any page, saves transactions & updates Overview KPIs/table immediately,
   and opens Bank Sync Preview without nested-dialog errors.
4. Floating Help button (`ml-fab-marker`) is hidden on `advisor` and visible on other pages.
5. `MONEYLENS_DEV=1` unlocks the `Thông tin kỹ thuật` expander at the bottom of Settings.

Strictly uses an isolated temporary SQLite database (`tempfile.TemporaryDirectory`) — NEVER touches `data/moneylens.db`.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
import io
import os
from pathlib import Path
import re
import sys
import tempfile
import unittest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from PIL import Image
from streamlit.testing.v1 import AppTest

import src.auth as au
import src.data_processing as dp
import src.email_bank_sync as ebs
import ui.layout as ul
import ui.service_adapter as sa

FORBIDDEN_TECH_SUBSTRINGS = (
    "SQLite",
    ":8502",
    "Gemini +",
    "Gemini 2.5",
    "Statsmodels",
    "Scikit",
    "5-Fold",
    "MAE",
    "Moving Average",
    "ML phân loại",
    "localhost",
    "90% CI",
    "ChatGPT",
)

FORBIDDEN_EN_PATTERNS_VI = (
    r"\bOn Track\b",
    r"\bDeficit\b",
    r"bills\s*/\s*30d",
    r"\bAuto-deducted\b",
    r"What-If Simulator",
    r"/day\b",
    r"\bSubscription\b",
    r"\bAnomaly\b",
    r"\bNormal\b",
    r"\bMoM\b",
    r"\bToday\b",
    r"\bHistory\b",
    r"\bForecast\b",
    r"\bSES\b",
    r"₫",
)


def _strip_style_blocks(raw_html: str) -> str:
    """Remove `<style>...</style>` CSS blocks so scanning checks visible UI text & HTML attributes."""
    return re.sub(r"<style[^>]*>.*?</style>", " ", raw_html, flags=re.I | re.S)


def _collect_rendered_ui_text(at: AppTest) -> str:
    parts: list[str] = []
    for m in at.markdown:
        parts.append(_strip_style_blocks(str(m.value or "")))
    for c in at.caption:
        parts.append(str(c.value or ""))
    for info in at.info:
        parts.append(str(info.value or ""))
    for warn in at.warning:
        parts.append(str(warn.value or ""))
    for err in at.error:
        parts.append(str(err.value or ""))
    for suc in at.success:
        parts.append(str(suc.value or ""))
    for exp in at.expander:
        parts.append(str(exp.label or ""))
    for btn in at.button:
        parts.append(str(btn.label or ""))
    return "\n".join(parts)


class TestPrompt0ShellAndCleanUI(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.tmp_db = Path(self._tmpdir.name) / "ui_apptest.db"
        dp.init_db(self.tmp_db)

        self._orig_env_dev = os.environ.get("MONEYLENS_DEV")
        os.environ.pop("MONEYLENS_DEV", None)

        # Patch DB paths & background daemons so AppTest runs hermetically on temp SQLite DB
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
        sa.update_transaction_category = lambda **kw: dp.update_transaction_category(db_path=dp.DEFAULT_DB_PATH, **kw)
        sa.get_ignored_anomalies = lambda uid: dp.get_ignored_anomalies(uid, db_path=dp.DEFAULT_DB_PATH)
        sa.set_ignored_anomalies = lambda uid, keys: dp.set_ignored_anomalies(uid, keys, db_path=dp.DEFAULT_DB_PATH)
        sa.get_user_by_id = lambda uid: au.get_user_by_id(uid, db_path=au.DEFAULT_DB_PATH)
        sa.list_google_accounts = lambda: au.list_google_accounts(db_path=au.DEFAULT_DB_PATH)
        ul.list_google_accounts = lambda: au.list_google_accounts(db_path=au.DEFAULT_DB_PATH)
        ul.insert_transaction = lambda **kw: dp.insert_transaction(db_path=dp.DEFAULT_DB_PATH, **kw)
        ul.get_email_sync_config = lambda user_id: dp.get_email_sync_config(user_id=user_id, db_path=dp.DEFAULT_DB_PATH)
        ul.get_recent_webhook_events = lambda user_id, limit=5: dp.get_recent_webhook_events(user_id=user_id, limit=limit, db_path=dp.DEFAULT_DB_PATH)
        import pages.settings as ps

        ps.update_user_budget = lambda uid, b: au.update_user_budget(uid, b, db_path=au.DEFAULT_DB_PATH)

        # Create clean test user & realistic fixture transactions in temp DB
        user, err = au.sign_in_with_google_profile("tester@moneylens.vn", full_name="Trần Minh Quân", db_path=self.tmp_db)
        assert err is None and user is not None
        user, err = au.complete_user_onboarding(
            user_id=user["id"],
            full_name="Trần Minh Quân",
            occupation="Nhân viên văn phòng",
            monthly_income=18_000_000.0,
            monthly_budget=10_000_000.0,
            financial_goal="Kiểm soát chi tiêu cuối tháng và tránh thiếu hụt",
            preferred_banks=["MBBank", "BIDV"],
            seed_sample_data=False,
            db_path=self.tmp_db,
        )
        assert err is None and user is not None
        self.user = user
        uid = int(user["id"])

        today = date.today()
        d_prev = (today.replace(day=1) - timedelta(days=5)).strftime("%Y-%m-%d")
        d1 = today.strftime("%Y-%m-%d")
        dp.insert_transaction(uid, d_prev, "Lương tháng trước", 15_000_000, "income", "Income", source_type="bank_sync", db_path=self.tmp_db)
        dp.insert_transaction(uid, d_prev, "Siêu thị tháng trước", 800_000, "expense", "Shopping", source_type="quick_text", db_path=self.tmp_db)
        dp.insert_transaction(uid, d1, "Nhận lương tháng này", 18_000_000, "income", "Income", source_type="bank_sync", db_path=self.tmp_db)
        dp.insert_transaction(uid, d1, "Ăn trưa văn phòng", 65_000, "expense", "Food", source_type="quick_text", db_path=self.tmp_db)
        dp.insert_transaction(uid, d1, "Cà phê Highlands", 49_000, "expense", "Food", source_type="quick_text", db_path=self.tmp_db)
        dp.insert_transaction(uid, d1, "Mua bàn phím cơ", 2_400_000, "expense", "Shopping", source_type="email_bank_sync", db_path=self.tmp_db)
        dp.insert_fixed_expense(uid, "Gói giải trí Spotify", 59_000, category="Entertainment", due_day=min(today.day + 2, 28), db_path=self.tmp_db)

    def tearDown(self) -> None:
        dp.DEFAULT_DB_PATH = self._orig_dp_db
        au.DEFAULT_DB_PATH = self._orig_au_db
        ebs.DEFAULT_DB_PATH = self._orig_ebs_db
        if self._orig_env_dev is None:
            os.environ.pop("MONEYLENS_DEV", None)
        else:
            os.environ["MONEYLENS_DEV"] = self._orig_env_dev
        self._tmpdir.cleanup()

    def _assert_zero_forbidden_strings(self, rendered: str, context_label: str) -> None:
        for bad in FORBIDDEN_TECH_SUBSTRINGS:
            self.assertNotIn(bad, rendered, f"Forbidden technical string {bad!r} leaked on {context_label}!")
        for pat in FORBIDDEN_EN_PATTERNS_VI:
            m = re.search(pat, rendered)
            self.assertIsNone(m, f"Forbidden English/legacy token {pat!r} ({m.group(0) if m else ''}) leaked on {context_label}!")

    def test_01_all_5_pages_and_signin_light_dark_zero_leaks_and_no_right_panel(self) -> None:
        at = AppTest.from_file(str(PROJECT_ROOT / "app.py"), default_timeout=30)

        # 1. Signed-out Sign-In screen (Light & Dark)
        for mode in ("light", "dark"):
            at.session_state["theme_mode"] = mode
            at.session_state["lang"] = "vi"
            at.run()
            self.assertEqual(len(at.exception), 0, f"Sign-in exception ({mode}): {at.exception}")
            txt_signin = _collect_rendered_ui_text(at)
            self._assert_zero_forbidden_strings(txt_signin, f"signin/{mode}")

        # 2. Signed-in across all 5 pages in BOTH Light & Dark
        for mode in ("light", "dark"):
            for page in ("overview", "spending", "forecast", "advisor", "settings"):
                at.session_state["current_user"] = self.user
                at.session_state["theme_mode"] = mode
                at.session_state["lang"] = "vi"
                at.session_state["active_page"] = page
                at.session_state["auto_sync_enabled"] = False
                at.run()
                self.assertEqual(len(at.exception), 0, f"Exception on {page}/{mode}: {at.exception}")

                rendered = _collect_rendered_ui_text(at)
                self._assert_zero_forbidden_strings(rendered, f"{page}/{mode}")

                # Right panel MUST be gone on every page
                self.assertNotIn("Ghi chép & Đồng bộ AI", rendered)
                # `Ghi nhanh` pill CTA button MUST be in the header on every page
                quick_btns = [b for b in at.button if b.key == "topbar_quick_capture_btn"]
                self.assertEqual(len(quick_btns), 1, f"Missing Ghi nhanh header button on {page}/{mode}")
                self.assertEqual(quick_btns[0].label, "Ghi nhanh")

                # Sync chip when bank not configured MUST say 'Chưa kết nối ngân hàng' (never 'Đã đồng bộ')
                sync_btns = [b for b in at.button if b.key == "topbar_sync_connect_btn"]
                self.assertEqual(len(sync_btns), 1)
                self.assertEqual(sync_btns[0].label, "Chưa kết nối ngân hàng")
                self.assertNotIn("Đã đồng bộ", rendered)

                # Budget & AI Key inputs ONLY on `settings`
                has_budget_box = any(ti.key == "settings_budget_text" for ti in at.text_input)
                if page == "settings":
                    self.assertTrue(has_budget_box)
                    self.assertNotIn("Thông tin kỹ thuật", rendered)
                else:
                    self.assertFalse(has_budget_box, f"Budget input leaked onto {page}!")

                # Floating help button (`<div class="ml-fab-marker"></div>`) hidden on `advisor`, present on other 4 pages
                dom_md = "\n".join(_strip_style_blocks(str(m.value or "")) for m in at.markdown)
                if page == "advisor":
                    self.assertNotIn('class="ml-fab-marker"', dom_md, "Floating Help FAB must be hidden on Advisor!")
                else:
                    self.assertIn('class="ml-fab-marker"', dom_md, f"Floating Help FAB missing on {page}!")

    def test_02_quick_capture_dialog_saves_and_bank_preview_does_not_nest(self) -> None:
        at = AppTest.from_file(str(PROJECT_ROOT / "app.py"), default_timeout=30)
        at.session_state["current_user"] = self.user
        at.session_state["auto_sync_enabled"] = False
        at.session_state["active_page"] = "overview"
        at.run()
        self.assertEqual(len(at.exception), 0)

        # Click `+ Ghi nhanh` -> opens dialog -> enter "Đổ xăng 85k" -> submit -> closes dialog & updates table immediately!
        at.button(key="topbar_quick_capture_btn").click().run()
        self.assertEqual(len(at.exception), 0)
        self.assertTrue(at.session_state["show_quick_capture_modal"])

        quick_areas = [ta for ta in at.text_area if "Xăng" in str(ta.placeholder) or "phở" in str(ta.placeholder)]
        self.assertEqual(len(quick_areas), 1)
        quick_areas[0].set_value("Đổ xăng Petrolimex 85k")
        save_q_btns = [b for b in at.button if "Nhận diện & Lưu giao dịch" in str(b.label)]
        self.assertEqual(len(save_q_btns), 1)
        save_q_btns[0].click().run()
        self.assertEqual(len(at.exception), 0, f"Quick save raised: {at.exception}")
        self.assertFalse(at.session_state["show_quick_capture_modal"])
        html_after = _collect_rendered_ui_text(at)
        self.assertIn("Petrolimex", html_after)
        self.assertIn("85.000 đ", html_after)

        # Click 'Chưa kết nối ngân hàng' chip -> opens `+ Ghi nhanh` directly on `Bank Sync` (`qc_tab_seg == 'bank'`)
        at.button(key="topbar_sync_connect_btn").click().run()
        self.assertEqual(len(at.exception), 0)
        self.assertTrue(at.session_state["show_quick_capture_modal"])
        self.assertEqual(at.session_state["qc_tab_seg"], "bank")

        # Trigger sample email preview from inside `+ Ghi nhanh` -> must transition cleanly to Bank Preview dialog WITHOUT nesting error!
        at.button(key="btn_run_sim_email").click().run()
        self.assertEqual(len(at.exception), 0, f"Nested dialog error on Bank Sync preview: {at.exception}")
        self.assertFalse(at.session_state["show_quick_capture_modal"])
        self.assertTrue(at.session_state["show_bank_preview_modal"])

        # Confirm importing the previewed transaction -> closes preview modal & updates Overview immediately!
        imp_btns = [b for b in at.button if str(b.key).startswith("bs_import_confirm_")]
        self.assertEqual(len(imp_btns), 1)
        imp_btns[0].click().run()
        self.assertEqual(len(at.exception), 0)
        self.assertFalse(at.session_state["show_bank_preview_modal"])

    def test_03_bill_ocr_in_dialog_and_dev_mode_gate(self) -> None:
        img = Image.new("RGB", (400, 600), color=(252, 240, 246))
        buf = io.BytesIO()
        img.save(buf, format="JPEG")

        # Configure synced bank status to verify Green 'Đã đồng bộ · vừa xong' chip!
        dp.save_email_sync_config(
            user_id=self.user["id"],
            email_address="tester@moneylens.vn",
            app_password_enc=dp.encrypt_secret("abcd efgh ijkl mnop"),
            enabled=True,
            db_path=self.tmp_db,
        )
        dp.update_email_sync_status(
            user_id=self.user["id"],
            last_uid=10,
            last_status="Đã quét",
            last_error="",
            db_path=self.tmp_db,
        )

        at = AppTest.from_file(str(PROJECT_ROOT / "app.py"), default_timeout=30)
        at.session_state["current_user"] = self.user
        at.session_state["auto_sync_enabled"] = False
        at.session_state["active_page"] = "overview"
        at.session_state["show_quick_capture_modal"] = True
        at.session_state["pending_qc_tab"] = "bill"
        at.session_state["bill_scan_id"] = 1
        at.session_state["pending_bill_bytes"] = buf.getvalue()
        at.session_state["pending_bill"] = {
            "used_vision_ai": True,
            "doc_type": "printed_receipt",
            "date": date.today().strftime("%Y-%m-%d"),
            "description": "Hóa đơn Highlands Hồ Gươm",
            "amount": 79_000.0,
            "type": "expense",
            "category": "Food",
            "confidence": 0.98,
            "source_type": "bill_ocr",
            "transfer_memo": "Trà sen vàng",
            "handwritten_text": "",
            "ai_note": "Đã trích xuất tự động.",
        }
        at.run()
        self.assertEqual(len(at.exception), 0, f"Bill dialog render raised: {at.exception}")
        rendered_hdr = _collect_rendered_ui_text(at)
        self.assertIn("Đã đồng bộ · vừa xong", rendered_hdr)

        save_bill_btns = [b for b in at.button if "Xác nhận & Lưu giao dịch" in str(b.label)]
        self.assertEqual(len(save_bill_btns), 1)
        save_bill_btns[0].click().run()
        self.assertEqual(len(at.exception), 0)

        ov_html = "\n".join(str(m.value or "") for m in at.markdown)
        self.assertIn("Hóa đơn Highlands Hồ Gươm", ov_html)
        self.assertIn("<span>Xem bill</span>", ov_html)

        # Verify MONEYLENS_DEV=1 unlocks 'Thông tin kỹ thuật' on Settings
        os.environ["MONEYLENS_DEV"] = "1"
        at.session_state["active_page"] = "settings"
        at.run()
        self.assertEqual(len(at.exception), 0)
        dev_txt = _collect_rendered_ui_text(at)
        self.assertIn("Thông tin kỹ thuật", dev_txt)


if __name__ == "__main__":
    prog = unittest.main(exit=False)
    os._exit(0 if prog.result.wasSuccessful() else 1)
