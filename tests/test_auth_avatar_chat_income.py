"""Comprehensive Security, Functional & AppTest Suite for CapyGo Final Polish:
- Item 2: Social Auth, SHA-256 Session Hashing, Expiry/Revocation, Rate Limit & Device Isolation
- Item 3: Avatar Upload Validation, 256x256 WebP Crop, EXIF Stripping, Path Isolation & Fallback Chain
- Item 4: Persistent AI Advisor Chat History, Search, Pinning, Plotly JSON & User Isolation
- Item 5: Fixed Monthly Income CRUD, Short-Month Clamping, Net Fixed Cashflow & Algorithm Invariance

Strictly uses temporary SQLite databases (`tempfile.TemporaryDirectory`) — NEVER touches `data/moneylens.db`.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
import io
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import pandas as pd
from PIL import Image
import plotly.graph_objects as go
from streamlit.testing.v1 import AppTest

import src.analysis as an
import src.auth as au
import src.avatar_store as av
import src.chat_store as cs
import src.data_processing as dp
import src.email_bank_sync as ebs
import src.income_store as inc
import ui.service_adapter as sa


def _make_png_bytes(width: int = 320, height: int = 240, color: tuple[int, int, int] = (236, 72, 153)) -> bytes:
    img = Image.new("RGB", (width, height), color)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _make_jpeg_with_exif_bytes() -> bytes:
    img = Image.new("RGB", (400, 300), (16, 185, 129))
    exif = img.getexif()
    exif[0x010E] = "Secret GPS/Camera Metadata"
    exif[0x013B] = "Private Author Name"
    buf = io.BytesIO()
    img.save(buf, format="JPEG", exif=exif.tobytes())
    return buf.getvalue()


def _make_animated_gif_bytes() -> bytes:
    f1 = Image.new("RGB", (64, 64), (255, 0, 0))
    f2 = Image.new("RGB", (64, 64), (0, 0, 255))
    buf = io.BytesIO()
    f1.save(buf, format="GIF", save_all=True, append_images=[f2], duration=100, loop=0)
    return buf.getvalue()


class TestAuthAndSessionSecurity(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.db_path = Path(self._tmpdir.name) / "auth_sec.db"
        dp.init_db(self.db_path)
        au._LOGIN_ATTEMPTS.clear()

        u1, err1 = au.register_user("Nguyễn An", "an.nguyen@gmail.com", "MatKhauAnToan123", db_path=self.db_path)
        assert err1 is None and u1 is not None
        u1, _ = au.complete_user_onboarding(
            u1["id"], "Nguyễn An", "Nhân viên văn phòng", 15_000_000, 8_000_000, "Tiết kiệm", ["MBBank"], db_path=self.db_path
        )
        assert u1 is not None
        self.user_a = u1

        u2, err2 = au.sign_in_with_google_profile(
            "binh.tran@gmail.com", full_name="Trần Bình", avatar_url="https://lh3.googleusercontent.com/a/binh", google_sub="sub_binh_1", db_path=self.db_path
        )
        assert err2 is None and u2 is not None
        u2, _ = au.complete_user_onboarding(
            u2["id"], "Trần Bình", "Sinh viên đại học", 6_000_000, 4_000_000, "Kiểm soát chi tiêu", ["MoMo"], db_path=self.db_path
        )
        assert u2 is not None
        self.user_b = u2

    def tearDown(self) -> None:
        au._LOGIN_ATTEMPTS.clear()
        self._tmpdir.cleanup()

    def test_01_session_token_is_sha256_hashed_never_plaintext(self) -> None:
        raw_tok = au.create_user_session(
            self.user_a["id"],
            db_path=self.db_path,
            remember_me=True,
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/131.0.0.0 Safari/537.36",
        )
        self.assertGreaterEqual(len(raw_tok), 32)

        with sqlite3.connect(self.db_path) as conn:
            row = conn.execute(
                "SELECT token, token_hash, device_label, remember_me, revoked_at FROM user_sessions WHERE user_id = ?",
                (self.user_a["id"],),
            ).fetchone()
        self.assertIsNotNone(row)
        pk_col, hash_col, dev_lbl, rem_col, rev_col = row
        # Raw token MUST NOT appear in either `token` PK or `token_hash`
        self.assertNotEqual(pk_col, raw_tok)
        self.assertNotEqual(hash_col, raw_tok)
        self.assertNotIn(raw_tok, pk_col)
        self.assertEqual(len(hash_col), 64)
        self.assertEqual(dev_lbl, "Chrome · Windows")
        self.assertEqual(int(rem_col), 1)
        self.assertEqual(rev_col, "")

        # Validating raw token restores exact user
        restored, status = au.validate_session_token(raw_tok, db_path=self.db_path)
        self.assertEqual(status, "ok")
        self.assertEqual(restored["id"], self.user_a["id"])

    def test_02_session_expiry_revocation_and_multi_user_isolation(self) -> None:
        tok_a1 = au.create_user_session(self.user_a["id"], db_path=self.db_path, device_label="Chrome trên Windows")
        tok_a2 = au.create_user_session(self.user_a["id"], db_path=self.db_path, device_label="Safari trên iPhone")
        tok_expired = au.create_user_session(self.user_a["id"], db_path=self.db_path, ttl_seconds=-10)
        tok_b1 = au.create_user_session(self.user_b["id"], db_path=self.db_path, device_label="Edge trên Windows")

        # Expired token is rejected with status 'expired'
        u_exp, st_exp = au.validate_session_token(tok_expired, db_path=self.db_path)
        self.assertIsNone(u_exp)
        self.assertEqual(st_exp, "expired")

        # Active session list for User A excludes expired and excludes User B
        sessions_a = au.list_user_sessions(self.user_a["id"], current_token=tok_a1, db_path=self.db_path)
        self.assertEqual(len(sessions_a), 2)
        self.assertTrue(sessions_a[0]["is_current"])

        # User A CANNOT revoke User B's session by ID
        sessions_b = au.list_user_sessions(self.user_b["id"], db_path=self.db_path)
        self.assertEqual(len(sessions_b), 1)
        self.assertFalse(au.revoke_session_by_id(self.user_a["id"], sessions_b[0]["session_id"], db_path=self.db_path))

        # Revoke all sessions of User A -> User A tokens become 'revoked', User B stays 'ok'!
        revoked_cnt = au.revoke_all_user_sessions(self.user_a["id"], db_path=self.db_path)
        self.assertGreaterEqual(revoked_cnt, 2)
        self.assertEqual(au.validate_session_token(tok_a1, db_path=self.db_path)[1], "revoked")
        self.assertEqual(au.validate_session_token(tok_a2, db_path=self.db_path)[1], "revoked")
        self.assertEqual(au.validate_session_token(tok_b1, db_path=self.db_path)[1], "ok")

    def test_03_brute_force_rate_limit_and_google_password_bypass_guard(self) -> None:
        # Password account cannot be bypassed via unverified local Gmail input
        bypass_u, bypass_err = au.sign_in_with_google_profile("an.nguyen@gmail.com", db_path=self.db_path)
        self.assertIsNone(bypass_u)
        self.assertIsNotNone(bypass_err)

        # 5 wrong password attempts trigger lockout
        for _ in range(5):
            u_bad, err_bad = au.authenticate_user("an.nguyen@gmail.com", "WrongPass999", db_path=self.db_path)
            self.assertIsNone(u_bad)
            self.assertIsNotNone(err_bad)

        # 6th attempt even with CORRECT password is blocked during lockout window
        u_locked, err_locked = au.authenticate_user("an.nguyen@gmail.com", "MatKhauAnToan123", db_path=self.db_path)
        self.assertIsNone(u_locked)
        self.assertIn("nhập sai nhiều lần", err_locked.lower())

    def test_04_recent_device_accounts_require_valid_session_for_1click(self) -> None:
        # Empty browser cookie -> ZERO accounts shown (even though DB has users!)
        self.assertEqual(au.resolve_recent_device_accounts([], db_path=self.db_path), [])

        tok_a = au.create_user_session(self.user_a["id"], db_path=self.db_path)
        entries = [
            {"uid": self.user_a["id"], "tok": tok_a},
            {"uid": self.user_b["id"], "tok": ""},  # Signed out on this browser -> no active token
        ]
        resolved = au.resolve_recent_device_accounts(entries, db_path=self.db_path)
        self.assertEqual(len(resolved), 2)
        self.assertTrue(resolved[0]["has_valid_session"])
        self.assertIn("••••", resolved[0]["masked_email"])
        self.assertFalse(resolved[1]["has_valid_session"])

        # Token belonging to User A forged onto User B's entry MUST NOT grant 1-click access to User B!
        forged = [{"uid": self.user_b["id"], "tok": tok_a}]
        res_forged = au.resolve_recent_device_accounts(forged, db_path=self.db_path)
        self.assertFalse(res_forged[0]["has_valid_session"])


class TestAvatarSecurityAndFallback(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.db_path = Path(self._tmpdir.name) / "avatar_sec.db"
        dp.init_db(self.db_path)

        u1, _ = au.sign_in_with_google_profile(
            "av1@gmail.com", full_name="Phạm Minh", avatar_url="https://lh3.googleusercontent.com/a/av1", google_sub="g_av1", db_path=self.db_path
        )
        u2, _ = au.sign_in_with_google_profile(
            "av2@gmail.com", full_name="Lê Lan", google_sub="g_av2", db_path=self.db_path
        )
        assert u1 is not None and u2 is not None
        self.u1 = u1
        self.u2 = u2

    def tearDown(self) -> None:
        self._tmpdir.cleanup()

    def test_01_upload_valid_images_crops_256_webp_and_strips_exif(self) -> None:
        jpeg_exif = _make_jpeg_with_exif_bytes()
        rel_p1, err1 = av.save_uploaded_user_avatar(
            self.u1["id"], jpeg_exif, zoom=1.4, offset_x=0.2, offset_y=-0.2, db_path=self.db_path
        )
        self.assertIsNone(err1)
        self.assertTrue(rel_p1.startswith(f"avatars/{self.u1['id']}/"))
        abs_p1 = av.resolve_user_avatar_path(self.u1["id"], rel_p1, self.db_path)
        self.assertIsNotNone(abs_p1)
        assert abs_p1 is not None

        with Image.open(abs_p1) as saved_img:
            self.assertEqual(saved_img.format, "WEBP")
            self.assertEqual(saved_img.size, (256, 256))
            self.assertEqual(len(saved_img.getexif()), 0)

        # Replacing avatar deletes old file on disk
        png_bytes = _make_png_bytes(500, 300)
        rel_p2, err2 = av.save_uploaded_user_avatar(self.u1["id"], png_bytes, zoom=1.0, db_path=self.db_path)
        self.assertIsNone(err2)
        self.assertNotEqual(rel_p1, rel_p2)
        self.assertFalse(abs_p1.exists(), "Old avatar file must be deleted when replaced")

    def test_02_rejects_svg_oversized_spoofed_and_animated_gif(self) -> None:
        # 1. SVG with embedded script
        svg_payload = b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>'
        img, err = av.validate_and_open_avatar_image(svg_payload)
        self.assertIsNone(img)
        self.assertIsNotNone(err)

        # 2. > 2 MB file
        oversized = b"\x89PNG\r\n\x1a\n" + (b"\x00" * (av.MAX_AVATAR_BYTES + 1024))
        img2, err2 = av.validate_and_open_avatar_image(oversized)
        self.assertIsNone(img2)
        self.assertIn("2 MB", err2)

        # 3. Spoofed plain text renamed to .png
        img3, err3 = av.validate_and_open_avatar_image(b"not an image at all")
        self.assertIsNone(img3)
        self.assertIsNotNone(err3)

        # 4. Animated multi-frame GIF
        gif_bytes = _make_animated_gif_bytes()
        img4, err4 = av.validate_and_open_avatar_image(gif_bytes)
        self.assertIsNone(img4)
        self.assertIsNotNone(err4)

    def test_03_path_traversal_cross_user_isolation_and_fallback_chain(self) -> None:
        rel_u1, _ = av.save_uploaded_user_avatar(self.u1["id"], _make_png_bytes(), db_path=self.db_path)
        # User 2 CANNOT resolve User 1's avatar path or `../` traversal
        self.assertIsNone(av.resolve_user_avatar_path(self.u2["id"], rel_u1, self.db_path))
        self.assertIsNone(av.resolve_user_avatar_path(self.u2["id"], f"avatars/{self.u2['id']}/../../secret.webp", self.db_path))

        # Select preset + upload custom -> uploaded wins; step-down removal walks uploaded -> preset -> google -> initials
        av.select_preset_user_avatar(self.u1["id"], "capy_blush", db_path=self.db_path)
        av.save_uploaded_user_avatar(self.u1["id"], _make_png_bytes(), db_path=self.db_path)

        u_cur = au.get_user_by_id(self.u1["id"], db_path=self.db_path)
        self.assertTrue(av.resolve_user_avatar_src(u_cur, db_path=self.db_path).startswith("data:image/webp;base64,"))

        # Step 1 remove -> removes uploaded, falls back to preset `capy_blush`
        self.assertEqual(av.remove_user_avatar_step(self.u1["id"], db_path=self.db_path), "uploaded")
        u_cur = au.get_user_by_id(self.u1["id"], db_path=self.db_path)
        self.assertEqual(u_cur["avatar_preset"], "capy_blush")
        self.assertTrue(av.resolve_user_avatar_src(u_cur, db_path=self.db_path).startswith("data:image/"))

        # Step 2 remove -> removes preset, falls back to Google `avatar_url`
        self.assertEqual(av.remove_user_avatar_step(self.u1["id"], db_path=self.db_path), "preset")
        u_cur = au.get_user_by_id(self.u1["id"], db_path=self.db_path)
        self.assertEqual(av.resolve_user_avatar_src(u_cur, db_path=self.db_path), "https://lh3.googleusercontent.com/a/av1")

        # Step 3 remove -> removes Google URL, falls back to Initials (`""` src, `"PM"` in HTML)
        self.assertEqual(av.remove_user_avatar_step(self.u1["id"], db_path=self.db_path), "google")
        u_cur = au.get_user_by_id(self.u1["id"], db_path=self.db_path)
        self.assertEqual(av.resolve_user_avatar_src(u_cur, db_path=self.db_path), "")
        self.assertIn("PM", av.render_user_avatar_html(u_cur, db_path=self.db_path))


class TestChatStoreAndAdvisorReload(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.db_path = Path(self._tmpdir.name) / "chat_sec.db"
        dp.init_db(self.db_path)

        self._orig_dp_db = dp.DEFAULT_DB_PATH
        self._orig_au_db = au.DEFAULT_DB_PATH
        self._orig_ebs_db = ebs.DEFAULT_DB_PATH
        dp.DEFAULT_DB_PATH = self.db_path
        au.DEFAULT_DB_PATH = self.db_path
        ebs.DEFAULT_DB_PATH = self.db_path

        sa.ensure_webhook_server_running = lambda: (True, 8502)
        sa.ensure_email_watcher_running = lambda: None

        u1, _ = au.sign_in_with_google_profile("chat_a@gmail.com", full_name="Hoàng Anh", google_sub="g_ca", db_path=self.db_path)
        u1, _ = au.complete_user_onboarding(
            u1["id"], "Hoàng Anh", "Nhân viên văn phòng", 20_000_000, 10_000_000, "Tiết kiệm", ["MBBank"], db_path=self.db_path
        )
        u2, _ = au.sign_in_with_google_profile("chat_b@gmail.com", full_name="Thu Hà", google_sub="g_cb", db_path=self.db_path)
        u2, _ = au.complete_user_onboarding(
            u2["id"], "Thu Hà", "Làm việc tự do", 15_000_000, 8_000_000, "Tiết kiệm", ["VCB"], db_path=self.db_path
        )
        assert u1 is not None and u2 is not None
        self.u1 = u1
        self.u2 = u2

        today_iso = date.today().strftime("%Y-%m-%d")
        dp.insert_transaction(self.u1["id"], today_iso, "Lương tháng này", 20_000_000, "income", "Income", db_path=self.db_path)
        dp.insert_transaction(self.u1["id"], today_iso, "Ăn tối nhà hàng", 450_000, "expense", "Food", db_path=self.db_path)

    def tearDown(self) -> None:
        dp.DEFAULT_DB_PATH = self._orig_dp_db
        au.DEFAULT_DB_PATH = self._orig_au_db
        ebs.DEFAULT_DB_PATH = self._orig_ebs_db
        self._tmpdir.cleanup()

    def test_01_chat_crud_search_buckets_chart_json_and_user_isolation(self) -> None:
        uid_a = int(self.u1["id"])
        uid_b = int(self.u2["id"])

        long_q = "Nếu tháng sau tôi mua một chiếc máy tính xách tay trị giá 25 triệu đồng để làm việc thì sao?"
        s1 = cs.create_chat_session(uid_a, long_q, created_at="2026-11-20T10:00:00", db_path=self.db_path)
        self.assertLessEqual(len(s1["title"]), 48)
        self.assertNotIn("\n", s1["title"])

        fig = go.Figure(go.Bar(x=["Ăn uống", "Mua sắm"], y=[450_000, 1_200_000]))
        cs.append_chat_message(uid_a, s1["id"], "user", long_q, created_at="2026-11-20T10:00:01", db_path=self.db_path)
        cs.append_chat_message(
            uid_a, s1["id"], "assistant", "Số dư sau mua vẫn dương.", source="Tháng 11/2026", chart=fig,
            created_at="2026-11-20T10:00:02", db_path=self.db_path,
        )

        # Create today & yesterday sessions to verify time buckets
        ref_d = date(2026, 11, 30)
        s_yest = cs.create_chat_session(uid_a, "Chi phí cà phê hôm qua", created_at="2026-11-29T09:00:00", db_path=self.db_path)
        s_today = cs.create_chat_session(uid_a, "Tổng kết ngân sách hôm nay", created_at="2026-11-30T11:00:00", db_path=self.db_path)
        cs.set_pin_chat_session(uid_a, s1["id"], True, db_path=self.db_path)

        listed = cs.list_chat_sessions(uid_a, today_ref=ref_d, db_path=self.db_path)
        bucket_map = {x["id"]: x["bucket"] for x in listed}
        self.assertEqual(bucket_map[s1["id"]], "pinned")
        self.assertEqual(bucket_map[s_today["id"]], "today")
        self.assertEqual(bucket_map[s_yest["id"]], "yesterday")

        # Search matches message content ("Số dư sau mua") as well as session title
        found = cs.list_chat_sessions(uid_a, search_query="Số dư sau mua", db_path=self.db_path)
        self.assertEqual([x["id"] for x in found], [s1["id"]])

        # Plotly chart round-trips cleanly; corrupt JSON degrades gracefully to None
        msgs, tot = cs.load_chat_messages(uid_a, s1["id"], db_path=self.db_path)
        self.assertEqual(tot, 2)
        self.assertIsNotNone(msgs[1]["chart"])
        self.assertEqual(list(msgs[1]["chart"].data[0].x), ["Ăn uống", "Mua sắm"])
        self.assertIsNone(cs.deserialize_plotly_chart("{corrupted_json"))

        # Strict isolation: User B cannot read, append, rename, pin, or delete User A's session
        self.assertIsNone(cs.get_chat_session(uid_b, s1["id"], db_path=self.db_path))
        self.assertEqual(cs.load_chat_messages(uid_b, s1["id"], db_path=self.db_path), ([], 0))
        self.assertIsNone(cs.append_chat_message(uid_b, s1["id"], "user", "Hack", db_path=self.db_path))
        self.assertFalse(cs.rename_chat_session(uid_b, s1["id"], "Hacked", db_path=self.db_path)[0])
        self.assertFalse(cs.set_pin_chat_session(uid_b, s1["id"], False, db_path=self.db_path))
        self.assertFalse(cs.delete_chat_session(uid_b, s1["id"], db_path=self.db_path))

    def test_02_advisor_apptest_persists_across_reload_and_isolates_users(self) -> None:
        at1 = AppTest.from_file(str(PROJECT_ROOT / "app.py"), default_timeout=30)
        at1.session_state["current_user"] = self.u1
        at1.session_state["active_page"] = "advisor"
        at1.run()
        self.assertEqual(len(at1.exception), 0, f"Advisor init exception: {at1.exception}")

        # Clicking `+ Cuộc trò chuyện mới` creates ZERO empty DB sessions (lazy creation)
        at1.button(key="adv_new_chat_btn").click().run()
        self.assertEqual(len(cs.list_chat_sessions(self.u1["id"], db_path=self.db_path)), 0)

        # Clicking quick prompt 0 sends message and persists User + Assistant + Plotly chart in SQLite
        at1.button(key="adv_qp_0").click().run()
        self.assertEqual(len(at1.exception), 0, f"Advisor send exception: {at1.exception}")
        saved_u1 = cs.list_chat_sessions(self.u1["id"], db_path=self.db_path)
        self.assertEqual(len(saved_u1), 1)
        u1_sid = int(saved_u1[0]["id"])
        # Also test sending a custom distinctive prompt on User 1's session
        cs.append_chat_message(self.u1["id"], u1_sid, "user", "Ngân sách mua tai nghe bí mật của Hoàng Anh?", db_path=self.db_path)
        cs.append_chat_message(self.u1["id"], u1_sid, "assistant", "Dữ liệu riêng của Hoàng Anh ổn định.", source="Tháng 11/2026", db_path=self.db_path)

        # Fresh browser reload (`AppTest` with clean `session_state`) auto-restores the saved conversation!
        at_reload = AppTest.from_file(str(PROJECT_ROOT / "app.py"), default_timeout=30)
        at_reload.session_state["current_user"] = self.u1
        at_reload.session_state["active_page"] = "advisor"
        at_reload.run()
        self.assertEqual(len(at_reload.exception), 0)
        rendered_md = "\n".join(str(m.value or "") for m in at_reload.markdown)
        self.assertIn("Ngân sách mua tai nghe bí mật của Hoàng Anh?", rendered_md)
        self.assertIn("Ăn uống", rendered_md)

        # User 2 logs in -> sees ZERO of User 1's saved sessions or messages
        at_u2 = AppTest.from_file(str(PROJECT_ROOT / "app.py"), default_timeout=30)
        at_u2.session_state["current_user"] = self.u2
        at_u2.session_state["active_page"] = "advisor"
        at_u2.run()
        self.assertEqual(len(at_u2.exception), 0)
        u2_hist_keys = [getattr(b, "key", "") for b in at_u2.button if str(getattr(b, "key", "") or "").startswith("chat_sel_")]
        self.assertEqual(u2_hist_keys, [])
        u2_md = "\n".join(str(m.value or "") for m in at_u2.markdown)
        self.assertNotIn("Ngân sách mua tai nghe bí mật của Hoàng Anh?", u2_md)


class TestFixedIncomeAndAnalysisInvariance(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.db_path = Path(self._tmpdir.name) / "income_sec.db"
        dp.init_db(self.db_path)

    def tearDown(self) -> None:
        self._tmpdir.cleanup()

    def test_01_fixed_income_crud_validation_clamping_and_isolation(self) -> None:
        # Short-month & leap-year payday clamping
        self.assertEqual(inc.clamp_pay_day(2026, 2, 31), date(2026, 2, 28))
        self.assertEqual(inc.clamp_pay_day(2028, 2, 31), date(2028, 2, 29))
        self.assertEqual(inc.clamp_pay_day(2026, 4, 31), date(2026, 4, 30))

        # Validation rejects invalid inputs
        with self.assertRaises(ValueError):
            inc.insert_fixed_income(1, "   ", 10_000_000, pay_day=5, db_path=self.db_path)
        with self.assertRaises(ValueError):
            inc.insert_fixed_income(1, "Lương", 0, pay_day=5, db_path=self.db_path)
        with self.assertRaises(ValueError):
            inc.insert_fixed_income(1, "Lương", 10_000_000, pay_day=32, db_path=self.db_path)

        # CRUD + User isolation (uid 10 vs uid 20)
        iid = inc.insert_fixed_income(10, "Lương chính công ty", 18_000_000, pay_day=5, note="VCB", db_path=self.db_path)
        inc.insert_fixed_income(10, "Phụ cấp ăn trưa", 1_500_000, pay_day=10, db_path=self.db_path)
        self.assertEqual(len(inc.load_fixed_incomes(10, db_path=self.db_path)), 2)
        self.assertEqual(len(inc.load_fixed_incomes(20, db_path=self.db_path)), 0)

        # User 20 cannot update or delete User 10's fixed income
        self.assertFalse(inc.update_fixed_income(iid, 20, "Hack", 99_000_000, pay_day=1, db_path=self.db_path))
        self.assertFalse(inc.delete_fixed_income(iid, 20, db_path=self.db_path))

        self.assertTrue(inc.update_fixed_income(iid, 10, "Lương chính", 20_000_000, pay_day=5, note="MBBank", db_path=self.db_path))
        items_10 = inc.load_fixed_incomes(10, db_path=self.db_path)
        self.assertEqual(items_10[0]["amount"], 20_000_000.0)

        # Cashflow summary & P2 received matching (read-only on period_df)
        period_df = pd.DataFrame(
            [
                {"date": pd.Timestamp("2026-11-05"), "description": "Chuyển khoản lương chính tháng 11", "transfer_memo": "", "amount": 20_000_000.0, "type": "income", "category": "Income", "year_month": "2026-11"},
                {"date": pd.Timestamp("2026-11-08"), "description": "Tiền thuê nhà", "transfer_memo": "", "amount": 6_000_000.0, "type": "expense", "category": "Bills", "year_month": "2026-11"},
            ]
        )
        cf_healthy = inc.compute_fixed_cashflow_summary(items_10, recurring_monthly_expense=6_000_000.0, period_df=period_df, selected_month="2026-11")
        self.assertEqual(cf_healthy["fixed_income_total"], 21_500_000.0)
        self.assertEqual(cf_healthy["net_fixed_cashflow"], 15_500_000.0)
        self.assertEqual(cf_healthy["ratio_band"], "healthy")
        recv_map = {x["name"]: x["received_this_period"] for x in cf_healthy["items"]}
        self.assertTrue(recv_map["Lương chính"])
        self.assertFalse(recv_map["Phụ cấp ăn trưa"])

        cf_caution = inc.compute_fixed_cashflow_summary(items_10, recurring_monthly_expense=14_000_000.0)
        self.assertEqual(cf_caution["ratio_band"], "caution")
        cf_high = inc.compute_fixed_cashflow_summary(items_10, recurring_monthly_expense=19_000_000.0)
        self.assertEqual(cf_high["ratio_band"], "high")
        cf_zero = inc.compute_fixed_cashflow_summary([], recurring_monthly_expense=5_000_000.0)
        self.assertIsNone(cf_zero["expense_to_income_pct"])
        self.assertEqual(cf_zero["ratio_band"], "none")

    def test_02_analyze_spending_100_percent_invariant_with_fixed_incomes(self) -> None:
        dp.insert_transaction(7, "2026-11-02", "Cà phê sáng", 45_000, "expense", "Food", db_path=self.db_path)
        dp.insert_transaction(7, "2026-11-05", "Siêu thị cuối tuần", 680_000, "expense", "Shopping", db_path=self.db_path)
        dp.insert_transaction(7, "2026-11-12", "Mua tủ lạnh mới", 9_500_000, "expense", "Shopping", db_path=self.db_path)
        df = dp.load_transactions_from_db(7, db_path=self.db_path)
        fixed_exp = dp.load_fixed_expenses(7, db_path=self.db_path)

        before = an.analyze_spending(df, "2026-11", fixed_expenses=fixed_exp)
        inc.insert_fixed_income(7, "Lương cứng", 25_000_000, pay_day=5, db_path=self.db_path)
        after = an.analyze_spending(df, "2026-11", fixed_expenses=fixed_exp)

        self.assertEqual(before["total_expense"], after["total_expense"])
        self.assertEqual(before["top_category"], after["top_category"])
        self.assertEqual(before["recurring_monthly_total"], after["recurring_monthly_total"])
        self.assertEqual(before["micro_spending"]["total"], after["micro_spending"]["total"])
        self.assertEqual(len(before["anomalies"]), len(after["anomalies"]))


if __name__ == "__main__":
    prog = unittest.main(exit=False)
    os._exit(0 if prog.result.wasSuccessful() else 1)
