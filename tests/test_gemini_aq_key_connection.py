"""Unit tests for Gemini / Vertex Express (`AQ.` & `AIza`) API key routing, 404 model fallback, and error classification."""

from __future__ import annotations

from pathlib import Path
import sys
import unittest
from unittest.mock import MagicMock, patch

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import src.llm_client as lc


class _FakeGenAIError(Exception):
    def __init__(self, code: int, status: str, msg: str) -> None:
        super().__init__(f"{code} {status}. {msg}")
        self.code = code
        self.status = status


class TestGeminiAQAndAIzaConnection(unittest.TestCase):
    def setUp(self) -> None:
        lc._WORKING_GEMINI_ROUTE_CACHE.clear()

    def test_clean_api_key_sanitizes_common_paste_artifacts(self) -> None:
        self.assertEqual(lc.clean_api_key('  "AQ.Ab8RN6L_test"\u200b\n'), "AQ.Ab8RN6L_test")
        self.assertEqual(lc.clean_api_key("GEMINI_API_KEY='AIzaSy123456'"), "AIzaSy123456")
        self.assertEqual(lc.clean_api_key("Bearer sk-proj-xyz"), "sk-proj-xyz")

    def test_client_order_and_cached_route_preference(self) -> None:
        calls: list[tuple[bool, str]] = []

        def fake_build(clean_key: str, use_vertex: bool, timeout_ms: int = 18000):
            calls.append((use_vertex, clean_key))
            return MagicMock(), ("Google Vertex" if use_vertex else "Google"), use_vertex

        with patch.object(lc, "_build_single_gemini_client", side_effect=fake_build):
            list(lc._iter_gemini_clients("AQ.Ab8RN6L_vertex_key"))
            self.assertEqual([c[0] for c in calls], [False, True])

            # Once a key is cached as Vertex, Vertex is tried first on all future calls
            calls.clear()
            lc._WORKING_GEMINI_ROUTE_CACHE[lc._key_cache_id("AQ.Ab8RN6L_vertex_key")] = (True, "gemini-3.5-flash-lite")
            list(lc._iter_gemini_clients("AQ.Ab8RN6L_vertex_key"))
            self.assertEqual([c[0] for c in calls], [True, False])

    def test_404_retired_models_do_not_trigger_false_invalid_key_and_discover_live_model(self) -> None:
        fake_vtx_client = MagicMock()

        def gen_side_effect(*, model: str, contents, config):
            if model == "gemini-4.0-flash":
                resp = MagicMock()
                resp.text = "OK"
                return resp
            raise _FakeGenAIError(404, "NOT_FOUND", f"Publisher Model `{model}` was not found.")

        fake_vtx_client.models.generate_content.side_effect = gen_side_effect
        m_item = MagicMock()
        m_item.name = "publishers/google/models/gemini-4.0-flash"
        m_item.supported_actions = ["generateContent"]
        fake_vtx_client.models.list.return_value = [m_item]

        with patch.object(
            lc,
            "_iter_gemini_clients",
            return_value=iter([(fake_vtx_client, "Google Vertex", True)]),
        ):
            res = lc.check_ai_connection("AQ.Ab8RN6L_valid_future", provider="gemini", lang="vi")
            self.assertTrue(res["ok"], f"Expected ok=True, got: {res}")
            self.assertEqual(res["message"], "Kết nối thành công")
            self.assertIn("gemini-4.0-flash", res["model"])

    def test_aq_vertex_permission_not_overwritten_by_fallback_invalid_key(self) -> None:
        vtx_client = MagicMock()
        vtx_client.models.generate_content.side_effect = _FakeGenAIError(
            403,
            "PERMISSION_DENIED",
            "Vertex AI API has not been used in project 12345 before or it is disabled. SERVICE_DISABLED",
        )
        std_client = MagicMock()
        std_client.models.generate_content.side_effect = _FakeGenAIError(
            400,
            "INVALID_ARGUMENT",
            "API key not valid. Please pass a valid API key. API_KEY_INVALID",
        )

        with patch.object(
            lc,
            "_iter_gemini_clients",
            return_value=iter([(vtx_client, "Google Vertex", True), (std_client, "Google", False)]),
        ):
            res = lc.check_ai_connection("AQ.Ab8RN6L_unbilled", provider="gemini", lang="vi")
            self.assertFalse(res["ok"])
            self.assertEqual(res["kind"], "vertex_permission")
            self.assertIn("Vertex AI API", res["message"])
            self.assertNotEqual(res["message"], "Khóa không đúng hoặc đã bị thu hồi")

    def test_key_restricted_and_truly_invalid_key_classification(self) -> None:
        restricted_client = MagicMock()
        restricted_client.models.generate_content.side_effect = _FakeGenAIError(
            403,
            "PERMISSION_DENIED",
            "Requests to this API aiplatform.googleapis.com method are blocked. API_KEY_SERVICE_BLOCKED",
        )
        with patch.object(
            lc,
            "_iter_gemini_clients",
            return_value=iter([(restricted_client, "Google Vertex", True)]),
        ):
            res_r = lc.check_ai_connection("AQ.Ab8RN6L_restricted", provider="gemini", lang="vi")
            self.assertFalse(res_r["ok"])
            self.assertEqual(res_r["kind"], "key_restricted")
            self.assertIn("Credentials", res_r["message"])

        bad_client = MagicMock()
        bad_client.models.generate_content.side_effect = _FakeGenAIError(
            400,
            "INVALID_ARGUMENT",
            "API key not valid. Please pass a valid API key. API_KEY_INVALID",
        )
        with patch.object(
            lc,
            "_iter_gemini_clients",
            return_value=iter([(bad_client, "Google Vertex", True), (bad_client, "Google", False)]),
        ):
            res_bad = lc.check_ai_connection("AQ.Ab8RN6L_revoked", provider="gemini", lang="vi")
            self.assertFalse(res_bad["ok"])
            self.assertEqual(res_bad["kind"], "invalid_key")
            self.assertEqual(res_bad["message"], "Khóa không đúng hoặc đã bị thu hồi")


if __name__ == "__main__":
    unittest.main()
