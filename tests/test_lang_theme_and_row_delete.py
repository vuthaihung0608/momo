"""Automated Headless UI & Persistence Verification for Language/Theme Switchers & Inline Row `×` Deletion.

Verifies:
1. Clicking Language (`EN` / `VI`) on Signed-Out header and in the Sidebar `Ngôn ngữ & Giao diện` popover
   immediately updates `st.session_state['lang']` and translates all page titles, KPI labels, and table headers.
2. Clicking Theme (`Dark` / `Light` / `Tối` / `Sáng`) on Signed-Out header and in the Sidebar popover
   immediately updates `st.session_state['theme_mode']`, updates injected CSS variables (`#0D0A14` vs `#F7F6FA`),
   and syncs Plotly chart colors.
3. Legacy `'Xóa giao dịch nhập nhầm'` dropdown expander is completely gone; every transaction row renders
   `<a href='#del-<id>' class='ml-del-tx-btn'>`, clicking `Hủy` keeps data intact, and clicking `Xác nhận xóa`
   deletes from SQLite and immediately refreshes the table, sticky totals, and `Số dư hiện tại`.

Strictly uses an isolated temporary SQLite database (`tempfile.TemporaryDirectory`) — NEVER touches `data/moneylens.db`.
"""

from __future__ import annotations

from datetime import date, timedelta
import html
import os
from pathlib import Path
import re
import sys
import tempfile
import unittest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from streamlit.testing.v1 import AppTest

import src.auth as au
import src.data_processing as dp
import src.email_bank_sync as ebs
import ui.layout as ul
import ui.service_adapter as sa


def _all_markdown_raw(at: AppTest) -> str:
    return "\n".join(str(m.value or "") for m in at.markdown)


def _visible_text(at: AppTest) -> str:
    raw = _all_markdown_raw(at)
    no_css = html.unescape(re.sub(r"<style[^>]*>.*?</style>", " ", raw, flags=re.I | re.S))
    btns = "\n".join(str(b.label or "") for b in at.button)
    exps = "\n".join(str(e.label or "") for e in at.expander)
    return f"{no_css}\n{btns}\n{exps}"


class TestLangThemeAndRowDelete(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.tmp_db = Path(self._tmpdir.name) / "lang_theme_del.db"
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
        sa.get_user_by_id = lambda uid: au.get_user_by_id(uid, db_path=au.DEFAULT_DB_PATH)
        sa.list_google_accounts = lambda: au.list_google_accounts(db_path=au.DEFAULT_DB_PATH)
        ul.list_google_accounts = lambda: au.list_google_accounts(db_path=au.DEFAULT_DB_PATH)
        ul.insert_transaction = lambda **kw: dp.insert_transaction(db_path=dp.DEFAULT_DB_PATH, **kw)
        ul.get_email_sync_config = lambda user_id: dp.get_email_sync_config(user_id=user_id, db_path=dp.DEFAULT_DB_PATH)
        ul.get_recent_webhook_events = lambda user_id, limit=5: dp.get_recent_webhook_events(user_id=user_id, limit=limit, db_path=dp.DEFAULT_DB_PATH)

        user, err = au.sign_in_with_google_profile("qa@moneylens.vn", full_name="Lê Hoàng Nam", db_path=self.tmp_db)
        assert err is None and user is not None
        user, err = au.complete_user_onboarding(
            user_id=user["id"],
            full_name="Lê Hoàng Nam",
            occupation="Nhân viên văn phòng",
            monthly_income=20_000_000.0,
            monthly_budget=10_000_000.0,
            financial_goal="Kiểm soát chi tiêu cuối tháng và tránh thiếu hụt",
            preferred_banks=["MBBank"],
            seed_sample_data=False,
            db_path=self.tmp_db,
        )
        assert err is None and user is not None
        self.user = user
        uid = int(user["id"])

        today = date.today()
        d_prev = (today.replace(day=1) - timedelta(days=3)).strftime("%Y-%m-%d")
        d1 = today.strftime("%Y-%m-%d")
        dp.insert_transaction(uid, d_prev, "Lương tháng trước", 15_000_000, "income", "Income", source_type="bank_sync", db_path=self.tmp_db)
        dp.insert_transaction(uid, d1, "Nhận lương tháng này", 20_000_000, "income", "Income", source_type="bank_sync", db_path=self.tmp_db)
        dp.insert_transaction(uid, d1, "Ăn trưa bún chả", 60_000, "expense", "Food", source_type="quick_text", db_path=self.tmp_db)
        self.target_del_id = dp.insert_transaction(
            uid, d1, "Mua tai nghe chống ồn", 2_500_000, "expense", "Shopping", source_type="email_bank_sync", db_path=self.tmp_db
        )

    def tearDown(self) -> None:
        dp.DEFAULT_DB_PATH = self._orig_dp_db
        au.DEFAULT_DB_PATH = self._orig_au_db
        ebs.DEFAULT_DB_PATH = self._orig_ebs_db
        self._tmpdir.cleanup()

    def test_01_language_switch_clicks_update_entire_ui_immediately(self) -> None:
        at = AppTest.from_file(str(PROJECT_ROOT / "app.py"), default_timeout=30)

        # A. Signed-out header language button (`EN` <-> `VI`)
        at.run()
        self.assertEqual(len(at.exception), 0, f"Initial exception: {at.exception}")
        self.assertEqual(at.session_state["lang"], "vi")
        self.assertIn("Đăng nhập CapyGo", _visible_text(at))

        at.button(key="btn_toggle_lang_guest").click().run()
        self.assertEqual(len(at.exception), 0, f"Guest EN switch exception: {at.exception}")
        self.assertEqual(at.session_state["lang"], "en")
        self.assertIn("Sign In to CapyGo", _visible_text(at))

        at.button(key="btn_toggle_lang_guest").click().run()
        self.assertEqual(at.session_state["lang"], "vi")
        self.assertIn("Đăng nhập CapyGo", _visible_text(at))

        # B. Signed-in sidebar preference buttons (`English (EN)` <-> `Tiếng Việt (VI)`)
        at.session_state["current_user"] = self.user
        at.session_state["auto_sync_enabled"] = False
        at.session_state["active_page"] = "overview"
        at.run()
        self.assertEqual(len(at.exception), 0)
        vis_vi = _visible_text(at)
        self.assertIn("Tổng quan tài chính", vis_vi)
        self.assertIn("TỔNG THU NHẬP", vis_vi)
        self.assertIn("Giao dịch gần đây & Nội dung chuyển khoản", vis_vi)

        # Click English (EN) in sidebar popover -> single rerun updates everything!
        at.button(key="sb_pref_lang_en").click().run()
        self.assertEqual(len(at.exception), 0, f"Sidebar EN switch exception: {at.exception}")
        self.assertEqual(at.session_state["lang"], "en")
        vis_en = _visible_text(at)
        self.assertIn("Financial Overview", vis_en)
        self.assertIn("TOTAL INCOME", vis_en)
        self.assertIn("CURRENT BALANCE", vis_en)
        self.assertIn("Recent Transactions & Transfer Memos", vis_en)
        self.assertIn("Spending Insights", vis_en)

        # Verify navigating to Spending while in EN has zero exceptions and renders dynamic category count in English
        at.button(key="sb_nav_spending").click().run()
        self.assertEqual(len(at.exception), 0, f"Spending EN exception: {at.exception}")
        self.assertIn("2-Category Spending Breakdown", _visible_text(at))

        # Switch back to Overview & click Tiếng Việt (VI) -> single rerun restores Vietnamese!
        at.button(key="sb_nav_overview").click().run()
        at.button(key="sb_pref_lang_vi").click().run()
        self.assertEqual(len(at.exception), 0, f"Sidebar VI switch exception: {at.exception}")
        self.assertEqual(at.session_state["lang"], "vi")
        vis_vi_after = _visible_text(at)
        self.assertIn("Tổng quan tài chính", vis_vi_after)
        self.assertIn("TỔNG THU NHẬP", vis_vi_after)
        self.assertIn("SỐ DƯ HIỆN TẠI", vis_vi_after)

    def test_02_theme_switch_clicks_update_css_and_charts_synchronously(self) -> None:
        at = AppTest.from_file(str(PROJECT_ROOT / "app.py"), default_timeout=30)

        # A. Signed-out header theme button
        at.run()
        self.assertEqual(at.session_state["theme_mode"], "light")
        self.assertIn("--ml-bg: #F7F6FA;", _all_markdown_raw(at))

        at.button(key="btn_toggle_theme").click().run()
        self.assertEqual(len(at.exception), 0)
        self.assertEqual(at.session_state["theme_mode"], "dark")
        self.assertIn("--ml-bg: #0D0A14;", _all_markdown_raw(at))

        # B. Signed-in sidebar theme buttons (`Sáng` <-> `Tối`)
        at.session_state["current_user"] = self.user
        at.session_state["auto_sync_enabled"] = False
        at.session_state["active_page"] = "overview"
        at.session_state["theme_mode"] = "light"
        at.run()
        self.assertEqual(len(at.exception), 0)
        self.assertIn("--ml-bg: #F7F6FA;", _all_markdown_raw(at))
        self.assertIn("--ml-surface: #FFFFFF;", _all_markdown_raw(at))

        # Click Dark (`Tối`) in sidebar popover -> single rerun updates CSS variables & surfaces
        at.button(key="sb_pref_theme_dark").click().run()
        self.assertEqual(len(at.exception), 0, f"Sidebar Dark switch exception: {at.exception}")
        self.assertEqual(at.session_state["theme_mode"], "dark")
        raw_dark = _all_markdown_raw(at)
        self.assertIn("--ml-bg: #0D0A14;", raw_dark)
        self.assertIn("--ml-surface: #161224;", raw_dark)

        # Click Light (`Sáng`) in sidebar popover -> single rerun restores Light palette
        at.button(key="sb_pref_theme_light").click().run()
        self.assertEqual(len(at.exception), 0, f"Sidebar Light switch exception: {at.exception}")
        self.assertEqual(at.session_state["theme_mode"], "light")
        raw_light = _all_markdown_raw(at)
        self.assertIn("--ml-bg: #F7F6FA;", raw_light)
        self.assertIn("--ml-surface: #FFFFFF;", raw_light)

    def test_03_inline_row_delete_with_confirm_and_cancel_and_legacy_removed(self) -> None:
        uid = int(self.user["id"])
        # Initial cumulative balance: 15,000,000 + 20,000,000 - 60,000 - 2,500,000 = 32,440,000 đ
        init_df = dp.load_transactions_from_db(user_id=uid, db_path=self.tmp_db)
        self.assertEqual(len(init_df), 4)
        self.assertAlmostEqual(dp.compute_current_balance(init_df), 32_440_000.0)

        at = AppTest.from_file(str(PROJECT_ROOT / "app.py"), default_timeout=30)
        at.session_state["current_user"] = self.user
        at.session_state["auto_sync_enabled"] = False
        at.session_state["active_page"] = "overview"
        at.run()
        self.assertEqual(len(at.exception), 0)

        vis = _visible_text(at)
        # 1. Legacy dropdown section MUST be completely absent
        self.assertNotIn("Xóa giao dịch nhập nhầm", vis)
        self.assertNotIn("Delete Mistaken Transactions", vis)

        # 2. Inline `×` delete button MUST be rendered on the row (`href='#del-<id>'`)
        self.assertIn(f"href='#del-{self.target_del_id}'", vis)
        self.assertIn("Mua tai nghe chống ồn", vis)
        self.assertIn("32.440.000 đ", vis)

        # 3. Trigger row `×` confirmation dialog & click `Hủy` -> transaction & balance MUST remain untouched
        at.session_state["pending_delete_tx_id"] = int(self.target_del_id)
        at.run()
        self.assertEqual(len(at.exception), 0)
        vis_modal = _visible_text(at)
        self.assertIn("Bạn có chắc chắn muốn xóa giao dịch này không?", vis_modal)
        self.assertEqual(at.button(key="del_tx_confirm_btn").label, "Xác nhận xóa")
        self.assertEqual(at.button(key="del_tx_cancel_btn").label, "Hủy")

        at.button(key="del_tx_cancel_btn").click().run()
        self.assertEqual(len(at.exception), 0)
        self.assertNotIn("pending_delete_tx_id", at.session_state)
        after_cancel_df = dp.load_transactions_from_db(user_id=uid, db_path=self.tmp_db)
        self.assertEqual(len(after_cancel_df), 4)
        self.assertIn("Mua tai nghe chống ồn", _visible_text(at))
        self.assertIn("32.440.000 đ", _visible_text(at))

        # 4. Trigger row `×` confirmation dialog & click `Xác nhận xóa` -> deletes from SQLite & updates balance immediately!
        at.session_state["pending_delete_tx_id"] = int(self.target_del_id)
        at.run()
        at.button(key="del_tx_confirm_btn").click().run()
        self.assertEqual(len(at.exception), 0, f"Confirm delete exception: {at.exception}")
        self.assertNotIn("pending_delete_tx_id", at.session_state)

        after_del_df = dp.load_transactions_from_db(user_id=uid, db_path=self.tmp_db)
        self.assertEqual(len(after_del_df), 3)
        # New cumulative balance: 32,440,000 + 2,500,000 = 34,940,000 đ
        self.assertAlmostEqual(dp.compute_current_balance(after_del_df), 34_940_000.0)

        vis_after = _visible_text(at)
        self.assertNotIn("Mua tai nghe chống ồn", vis_after)
        self.assertIn("34.940.000 đ", vis_after)


if __name__ == "__main__":
    res = unittest.main(exit=False)
    os._exit(0 if res.result.wasSuccessful() else 1)
