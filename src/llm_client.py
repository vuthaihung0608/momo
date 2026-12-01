"""Multi-Provider LLM & Vision Client for MoneyLens AI (Gemini / Vertex Express / OpenAI / Groq / OpenRouter)."""

from __future__ import annotations

import hashlib
import os
import re
from typing import Any

import requests
from dotenv import load_dotenv

from src.data_processing import get_app_setting, get_user_ai_config

load_dotenv()

# Ordered with active 2026 Gemini 3.5/3.8 Flash models first so valid keys succeed on the 1st request (~1s).
GEMINI_MODEL_CANDIDATES = (
    "gemini-3.5-flash-lite",
    "gemini-3.8-flash",
    "gemini-3.1-flash-lite",
    "gemini-3.5-flash",
    "gemini-3-flash-preview",
    "gemini-2.5-flash",
    "gemini-2.5-flash-lite",
    "gemini-2.0-flash",
)

PROVIDER_MODELS: dict[str, str] = {
    "gemini": "Google Gemini Flash",
    "openai": "OpenAI gpt-4o-mini",
    "groq": "Groq llama-3.3-70b-versatile",
    "openrouter": "OpenRouter google/gemini-2.0-flash-001",
}

# Cache `(is_vertex, model_name)` per key hash so subsequent calls hit the proven endpoint & model on the first request.
_WORKING_GEMINI_ROUTE_CACHE: dict[str, tuple[bool, str]] = {}

_ERROR_PRIORITY: dict[str, int] = {
    "quota": 60,
    "offline": 55,
    "key_restricted": 50,
    "vertex_permission": 45,
    "service_error": 30,
    "model_unavailable": 20,
    "invalid_key": 10,
}


def clean_api_key(raw_key: str) -> str:
    """Sanitize pasted API keys (strip invisible Unicode chars, quotes, `Bearer `, or `KEY=` prefixes)."""
    s = str(raw_key or "").strip()
    if not s:
        return ""
    # Strip zero-width Unicode characters commonly copied from web consoles/chat
    s = re.sub(r"[\u200b-\u200f\ufeff]", "", s).strip()
    # Strip accidental env assignment prefix such as `GEMINI_API_KEY=...`
    m_env = re.match(r"^[A-Z0-9_]{3,40}\s*=\s*(.+)$", s)
    if m_env:
        s = m_env.group(1).strip()
    # Strip surrounding quotes or backticks
    if len(s) >= 2 and s[0] == s[-1] and s[0] in {'"', "'", "`"}:
        s = s[1:-1].strip()
    if s.lower().startswith("bearer "):
        s = s[7:].strip()
    return s


def _key_cache_id(clean_key: str) -> str:
    return hashlib.sha256(clean_key.encode("utf-8")).hexdigest()[:16]


def infer_key_provider(api_key: str, explicit_provider: str = "auto") -> str:
    """Resolve provider code ('gemini' | 'openai' | 'groq' | 'openrouter') from explicit choice or key prefix."""
    prov = str(explicit_provider or "auto").strip().lower()
    if prov in {"gemini", "openai", "groq", "openrouter"}:
        return prov
    k = clean_api_key(api_key)
    if k.startswith("gsk_"):
        return "groq"
    if k.startswith("sk-or-"):
        return "openrouter"
    if k.startswith("sk-"):
        return "openai"
    return "gemini"


def validate_key_provider_match(api_key: str, provider: str = "auto", lang: str = "vi") -> str | None:
    """Verify key prefix matches the explicitly selected provider. Returns error text or None."""
    k = clean_api_key(api_key)
    if not k:
        return None
    prov = str(provider or "auto").strip().lower()
    if prov == "auto":
        return None
    if prov == "gemini" and not k.startswith(("AIza", "AQ.")):
        return (
            "Khóa không khớp nhà cung cấp Gemini (thường bắt đầu bằng `AIza` hoặc `AQ.`)."
            if lang == "vi"
            else "Key prefix does not match Gemini (expected `AIza` or `AQ.`)."
        )
    if prov == "openai" and (not k.startswith("sk-") or k.startswith("sk-or-")):
        return (
            "Khóa không khớp nhà cung cấp OpenAI (cần bắt đầu bằng `sk-`)."
            if lang == "vi"
            else "Key prefix does not match OpenAI (expected `sk-`)."
        )
    if prov == "groq" and not k.startswith("gsk_"):
        return (
            "Khóa không khớp nhà cung cấp Groq (cần bắt đầu bằng `gsk_`)."
            if lang == "vi"
            else "Key prefix does not match Groq (expected `gsk_`)."
        )
    if prov == "openrouter" and not k.startswith("sk-or-"):
        return (
            "Khóa không khớp nhà cung cấp OpenRouter (cần bắt đầu bằng `sk-or-`)."
            if lang == "vi"
            else "Key prefix does not match OpenRouter (expected `sk-or-`)."
        )
    return None


def describe_active_ai_runtime(api_key: str, provider: str = "auto") -> str:
    """Return active provider/model summary for Developer Mode diagnostics."""
    clean = clean_api_key(api_key)
    if not clean:
        return "Offline / Local Engine (chưa gắn khóa cá nhân)"
    resolved = infer_key_provider(clean, provider)
    return PROVIDER_MODELS.get(resolved, resolved)


def _build_single_gemini_client(clean_key: str, use_vertex: bool, timeout_ms: int = 18_000):
    """Construct a single `google.genai.Client` with proper API version (`v1beta` for AI Studio, `v1beta1` for Vertex)."""
    from google import genai
    from google.genai import types

    api_ver = "v1beta1" if use_vertex else "v1beta"
    try:
        http_opts = types.HttpOptions(
            api_version=api_ver,
            timeout=timeout_ms,
            retry_options=types.HttpRetryOptions(attempts=1),
        )
    except Exception:
        http_opts = None

    if use_vertex:
        client = (
            genai.Client(vertexai=True, api_key=clean_key, http_options=http_opts)
            if http_opts is not None
            else genai.Client(vertexai=True, api_key=clean_key)
        )
        return client, "Google Vertex", True

    client = (
        genai.Client(api_key=clean_key, http_options=http_opts)
        if http_opts is not None
        else genai.Client(api_key=clean_key)
    )
    return client, "Google", False


def _iter_gemini_clients(api_key: str, timeout_ms: int = 18_000):
    """Yield Google GenAI client(s): try fast Gemini `v1beta` first (1 hop abort if Vertex-only), then Vertex `v1beta1`."""
    clean_key = clean_api_key(api_key)
    if not clean_key:
        return

    cached = _WORKING_GEMINI_ROUTE_CACHE.get(_key_cache_id(clean_key))
    if cached is not None:
        pref_vertex = cached[0]
        order = (pref_vertex, not pref_vertex)
    else:
        # Both `AIza...` and modern `AQ.` keys work on `v1beta` (`generativelanguage.googleapis.com`) in 1 hop;
        # if a key is strictly Vertex-only, `v1beta` fast-fails in 1 request and falls over to `vertexai=True`.
        order = (False, True)

    for use_vtx in order:
        try:
            yield _build_single_gemini_client(clean_key, use_vertex=use_vtx, timeout_ms=timeout_ms)
        except Exception:
            continue


def _discover_available_gemini_models(client: Any, limit: int = 4) -> list[str]:
    """Query `client.models.list()` to dynamically discover active text/multimodal Gemini models if defaults 404."""
    discovered: list[str] = []
    skip_tokens = ("embedding", "imagen", "veo", "-tts", "aqa", "bison", "gecko", "gemini-live-", "-live-preview", "-audio")
    try:
        for m in client.models.list():
            raw_name = str(getattr(m, "name", "") or "").strip()
            if not raw_name:
                continue
            # Normalize `models/gemini-...` or `publishers/google/models/gemini-...` -> `gemini-...`
            short = raw_name.split("/")[-1]
            low = short.lower()
            if not low.startswith("gemini-"):
                continue
            if any(tok in low for tok in skip_tokens):
                continue
            actions = [str(a).lower() for a in (getattr(m, "supported_actions", None) or [])]
            if actions and not any("generatecontent" in a for a in actions):
                continue
            if short not in discovered:
                discovered.append(short)
    except Exception:
        return []

    # Prefer `flash` variants first for speed & cost efficiency, then remaining Gemini models
    flash_first = [m for m in discovered if "flash" in m.lower()]
    others = [m for m in discovered if "flash" not in m.lower()]
    return (flash_first + others)[:limit]


def resolve_saved_api_key(explicit_key: str = "", user_id: int | None = None) -> str:
    """Resolve API key from explicit arg, per-user encrypted config, env vars, or legacy app_settings."""
    cleaned_explicit = clean_api_key(explicit_key)
    if cleaned_explicit:
        return cleaned_explicit
    if user_id is not None:
        cfg = get_user_ai_config(int(user_id))
        if cfg.get("api_key"):
            return clean_api_key(cfg["api_key"])
    for cand in (
        os.getenv("GEMINI_API_KEY", ""),
        os.getenv("OPENAI_API_KEY", ""),
        os.getenv("GROQ_API_KEY", ""),
        os.getenv("OPENROUTER_API_KEY", ""),
        get_app_setting("ai_api_key", ""),
    ):
        val = clean_api_key(cand)
        if val:
            return val
    return ""


def _normalize_history(history: list[dict[str, Any]] | None, max_turns: int = 10) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    if not history:
        return out
    for msg in history[-max_turns:]:
        role = str(msg.get("role", "")).strip().lower()
        content = str(msg.get("content", "")).strip()
        if role in {"user", "assistant"} and content:
            out.append({"role": role, "content": content[:2500]})
    return out


def _classify_error_kind(
    status_code: int | None,
    err_text: str,
    status_label: str = "",
    is_vertex_aq: bool = False,
) -> str:
    """Classify provider failure into specific actionable kinds:
    `'offline' | 'quota' | 'model_not_found' | 'key_restricted' | 'vertex_permission' | 'invalid_key' | 'service_error'`.
    """
    low = str(err_text or "").lower()
    st_up = str(status_label or "").strip().upper()

    # 1. Network / DNS / Connection / Timeout
    if any(
        tok in low
        for tok in (
            "connectionerror",
            "connecterror",
            "nameresolutionerror",
            "failed to establish a new connection",
            "max retries exceeded",
            "timed out",
            "timeout",
            "network is unreachable",
            "connection aborted",
            "connection reset",
            "getaddrinfo failed",
            "temporary failure in name resolution",
            "serverdisconnectederror",
        )
    ):
        return "offline"

    # 2. Quota / Rate limit
    if status_code in (402, 429) or st_up == "RESOURCE_EXHAUSTED" or any(
        tok in low
        for tok in (
            "resource_exhausted",
            "quota",
            "rate_limit",
            "rate limit",
            "insufficient_quota",
            "too many requests",
        )
    ):
        return "quota"

    # 3. Model retired / unavailable on this endpoint (NOT an invalid key!)
    if (
        status_code == 404
        or st_up == "NOT_FOUND"
        or (
            any(tok in low for tok in ("not found", "was not found", "does not exist", "not supported for generatecontent"))
            and "api key" not in low
            and "api_key" not in low
        )
    ):
        return "model_not_found"

    # 4. API key restricted by IP / HTTP referrer / API target in Google Cloud Console
    if any(
        tok in low
        for tok in (
            "api_key_service_blocked",
            "api_key_http_referrer_blocked",
            "api_key_ip_address_blocked",
            "api_key_android_app_blocked",
            "api_key_ios_app_blocked",
            "are blocked",
        )
    ):
        return "key_restricted"

    # 5. Explicitly invalid / expired / revoked API key
    if status_code == 401 or st_up == "UNAUTHENTICATED" or any(
        tok in low
        for tok in (
            "api_key_invalid",
            "invalid_api_key",
            "invalid api key",
            "api key not valid",
            "api key expired",
            "incorrect api key",
            "unauthenticated",
            "unauthorized",
            "revoked",
        )
    ):
        return "invalid_key"

    # 6. Google Cloud / Vertex AI API disabled, missing billing, or project IAM permission denied (`403`)
    if any(
        tok in low
        for tok in (
            "service_disabled",
            "billing_disabled",
            "has not been used in project",
            "vertex ai api has not been used",
            "enable it by visiting",
            "consumer_invalid",
            "billing account",
            "project is not billed",
        )
    ) or ((status_code == 403 or st_up == "PERMISSION_DENIED" or "permission_denied" in low) and (is_vertex_aq or "aiplatform" in low or "vertex" in low or "project" in low)):
        return "vertex_permission"

    if status_code == 403 or st_up == "PERMISSION_DENIED" or "permission_denied" in low:
        return "invalid_key"

    return "service_error"


def _pick_higher_priority_error(prev_kind: str, new_kind: str) -> str:
    if not prev_kind:
        return new_kind
    if _ERROR_PRIORITY.get(new_kind, 0) > _ERROR_PRIORITY.get(prev_kind, 0):
        return new_kind
    return prev_kind


def _error_kind_to_message(kind: str, lang: str = "vi") -> str:
    if kind == "quota":
        return "Đã hết hạn mức, thử lại sau" if lang == "vi" else "Quota exceeded, please try again later"
    if kind == "offline":
        return "Không có mạng" if lang == "vi" else "Network unavailable"
    if kind == "key_restricted":
        return (
            "Khóa đang bị giới hạn quyền API hoặc địa chỉ IP trên Google Cloud (hãy mở mục Credentials để gỡ giới hạn cho khóa)."
            if lang == "vi"
            else "This API key has API or IP restrictions in Google Cloud Console (remove restrictions under Credentials)."
        )
    if kind == "vertex_permission":
        return (
            "Khóa Google Cloud (AQ.) chưa bật Vertex AI API hoặc chưa gắn thanh toán trên dự án Google Cloud (hãy bật Vertex AI API, hoặc tạo khóa AIza... miễn phí tại aistudio.google.com)."
            if lang == "vi"
            else "This Google Cloud key (AQ.) needs Vertex AI API & billing enabled on its project (or create a free AIza... key at aistudio.google.com)."
        )
    if kind in ("model_not_found", "model_unavailable"):
        return (
            "Tài khoản này hiện chưa có mô hình Gemini khả dụng trên cổng kết nối đã chọn."
            if lang == "vi"
            else "No compatible Gemini model is currently available for this key."
        )
    if kind == "service_error":
        return (
            "Dịch vụ AI tạm thời gián đoạn hoặc từ chối yêu cầu, vui lòng thử lại sau."
            if lang == "vi"
            else "AI service temporarily unavailable, please try again shortly."
        )
    return "Khóa không đúng hoặc đã bị thu hồi" if lang == "vi" else "Invalid or revoked API key"


def _extract_genai_exc_info(exc: Exception) -> tuple[int | None, str, str]:
    code = getattr(exc, "code", None)
    code_int = int(code) if isinstance(code, int) else None
    status_lbl = str(getattr(exc, "status", "") or "")
    err_str = f"{exc.__class__.__name__}: {exc}"
    return code_int, status_lbl, err_str


def _call_gemini(
    messages: list[dict[str, str]],
    system_instruction: str,
    api_key: str,
    max_tokens: int,
    temperature: float,
    timeout_ms: int = 18_000,
) -> tuple[str | None, str, str]:
    """Return `(reply_text, provider_label, error_kind)`."""
    clean_key = clean_api_key(api_key)
    if not clean_key:
        return None, "", "invalid_key"

    cache_id = _key_cache_id(clean_key)
    cached_route = _WORKING_GEMINI_ROUTE_CACHE.get(cache_id)
    is_aq = clean_key.startswith("AQ.")
    best_err_kind = ""

    try:
        from google.genai import types

        contents = [
            types.Content(
                role="model" if m["role"] == "assistant" else "user",
                parts=[types.Part.from_text(text=m["content"])],
            )
            for m in messages
        ]
        gen_cfg = types.GenerateContentConfig(
            system_instruction=system_instruction,
            temperature=temperature,
        )

        for client, vendor, is_vtx in _iter_gemini_clients(clean_key, timeout_ms=timeout_ms):
            candidates = list(GEMINI_MODEL_CANDIDATES)
            if cached_route is not None and cached_route[0] == is_vtx and cached_route[1] in candidates:
                candidates.remove(cached_route[1])
                candidates.insert(0, cached_route[1])
            elif cached_route is not None and cached_route[0] == is_vtx:
                candidates.insert(0, cached_route[1])

            saw_model_404 = False
            aborted_client = False

            for model_name in candidates:
                try:
                    resp = client.models.generate_content(
                        model=model_name,
                        contents=contents,
                        config=gen_cfg,
                    )
                    txt = (getattr(resp, "text", None) or "").strip()
                    if txt:
                        _WORKING_GEMINI_ROUTE_CACHE[cache_id] = (is_vtx, model_name)
                        return txt, f"{vendor} {model_name}", ""
                except Exception as exc:
                    code_i, st_lbl, err_s = _extract_genai_exc_info(exc)
                    kind = _classify_error_kind(
                        code_i,
                        err_s,
                        status_label=st_lbl,
                        is_vertex_aq=(is_aq and is_vtx),
                    )
                    if kind == "model_not_found":
                        saw_model_404 = True
                        best_err_kind = _pick_higher_priority_error(best_err_kind, "model_unavailable")
                        continue
                    best_err_kind = _pick_higher_priority_error(best_err_kind, kind)
                    # Auth/permission/quota/network failures apply to every model on this client; stop trying more models here!
                    if kind in ("invalid_key", "vertex_permission", "key_restricted", "quota", "offline"):
                        aborted_client = True
                        break

            # If hardcoded model IDs 404'd (e.g. retired generation), dynamically discover live models via `models.list()`!
            if saw_model_404 and not aborted_client:
                extra_models = [
                    m for m in _discover_available_gemini_models(client) if m not in candidates
                ]
                for dyn_model in extra_models:
                    try:
                        resp = client.models.generate_content(
                            model=dyn_model,
                            contents=contents,
                            config=gen_cfg,
                        )
                        txt = (getattr(resp, "text", None) or "").strip()
                        if txt:
                            _WORKING_GEMINI_ROUTE_CACHE[cache_id] = (is_vtx, dyn_model)
                            return txt, f"{vendor} {dyn_model}", ""
                    except Exception as exc:
                        code_i, st_lbl, err_s = _extract_genai_exc_info(exc)
                        kind = _classify_error_kind(
                            code_i,
                            err_s,
                            status_label=st_lbl,
                            is_vertex_aq=(is_aq and is_vtx),
                        )
                        if kind != "model_not_found":
                            best_err_kind = _pick_higher_priority_error(best_err_kind, kind)
                            break

            if best_err_kind in ("offline", "quota"):
                break
    except Exception as exc:
        code_i, st_lbl, err_s = _extract_genai_exc_info(exc)
        best_err_kind = _pick_higher_priority_error(
            best_err_kind,
            _classify_error_kind(code_i, err_s, status_label=st_lbl, is_vertex_aq=is_aq),
        )

    return None, "", (best_err_kind or "invalid_key")


def generate_gemini_vision(
    image_bytes: bytes,
    mime_type: str,
    prompt: str,
    api_key: str = "",
    max_tokens: int = 800,
    temperature: float = 0.1,
) -> tuple[str | None, str, str]:
    """Run multimodal Vision OCR (printed bills, bank screenshots, handwriting) with saved API key."""
    import base64

    key = resolve_saved_api_key(api_key)
    if not key:
        return None, "", "Chưa nhập khóa kết nối AI."

    if key.startswith("sk-or-") or key.startswith("sk-"):
        url = (
            "https://openrouter.ai/api/v1/chat/completions"
            if key.startswith("sk-or-")
            else "https://api.openai.com/v1/chat/completions"
        )
        model = "google/gemini-2.5-flash" if key.startswith("sk-or-") else "gpt-4o-mini"
        b64 = base64.b64encode(image_bytes).decode("ascii")
        payload = {
            "model": model,
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {"type": "image_url", "image_url": {"url": f"data:{mime_type};base64,{b64}"}},
                    ],
                }
            ],
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        try:
            resp = requests.post(
                url,
                json=payload,
                headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
                timeout=30.0,
            )
            if resp.status_code == 200:
                txt = str((resp.json().get("choices") or [{}])[0].get("message", {}).get("content") or "").strip()
                if txt:
                    return txt, model, ""
            kind = _classify_error_kind(resp.status_code, resp.text[:300])
            return None, "", _error_kind_to_message(kind)
        except requests.RequestException as exc:
            return None, "", _error_kind_to_message(_classify_error_kind(None, f"ConnectionError: {exc}"))

    cache_id = _key_cache_id(key)
    cached_route = _WORKING_GEMINI_ROUTE_CACHE.get(cache_id)
    is_aq = key.startswith("AQ.")
    best_err_kind = ""

    try:
        from google.genai import types

        img_part = types.Part.from_bytes(data=image_bytes, mime_type=mime_type)
        for client, vendor, is_vtx in _iter_gemini_clients(key):
            candidates = list(GEMINI_MODEL_CANDIDATES)
            if cached_route is not None and cached_route[0] == is_vtx and cached_route[1] in candidates:
                candidates.remove(cached_route[1])
                candidates.insert(0, cached_route[1])
            elif cached_route is not None and cached_route[0] == is_vtx:
                candidates.insert(0, cached_route[1])

            saw_model_404 = False
            aborted_client = False

            for model_name in candidates:
                try:
                    resp = client.models.generate_content(
                        model=model_name,
                        contents=[img_part, prompt],
                        config=types.GenerateContentConfig(temperature=temperature),
                    )
                    txt = (getattr(resp, "text", None) or "").strip()
                    if txt:
                        _WORKING_GEMINI_ROUTE_CACHE[cache_id] = (is_vtx, model_name)
                        return txt, f"{vendor} {model_name}", ""
                except Exception as exc:
                    code_i, st_lbl, err_s = _extract_genai_exc_info(exc)
                    kind = _classify_error_kind(code_i, err_s, status_label=st_lbl, is_vertex_aq=(is_aq and is_vtx))
                    if kind == "model_not_found":
                        saw_model_404 = True
                        best_err_kind = _pick_higher_priority_error(best_err_kind, "model_unavailable")
                        continue
                    best_err_kind = _pick_higher_priority_error(best_err_kind, kind)
                    if kind in ("invalid_key", "vertex_permission", "key_restricted", "quota", "offline"):
                        aborted_client = True
                        break

            if saw_model_404 and not aborted_client:
                extra_models = [
                    m for m in _discover_available_gemini_models(client) if m not in candidates
                ]
                for dyn_model in extra_models:
                    try:
                        resp = client.models.generate_content(
                            model=dyn_model,
                            contents=[img_part, prompt],
                            config=types.GenerateContentConfig(temperature=temperature),
                        )
                        txt = (getattr(resp, "text", None) or "").strip()
                        if txt:
                            _WORKING_GEMINI_ROUTE_CACHE[cache_id] = (is_vtx, dyn_model)
                            return txt, f"{vendor} {dyn_model}", ""
                    except Exception as exc:
                        code_i, st_lbl, err_s = _extract_genai_exc_info(exc)
                        kind = _classify_error_kind(code_i, err_s, status_label=st_lbl, is_vertex_aq=(is_aq and is_vtx))
                        if kind != "model_not_found":
                            best_err_kind = _pick_higher_priority_error(best_err_kind, kind)
                            break

            if best_err_kind in ("offline", "quota"):
                break
    except Exception as exc:
        code_i, st_lbl, err_s = _extract_genai_exc_info(exc)
        best_err_kind = _pick_higher_priority_error(
            best_err_kind,
            _classify_error_kind(code_i, err_s, status_label=st_lbl, is_vertex_aq=is_aq),
        )

    return None, "", _error_kind_to_message(best_err_kind or "invalid_key")


def _call_openai_compatible(
    url: str,
    model: str,
    messages: list[dict[str, str]],
    system_instruction: str,
    api_key: str = "",
    max_tokens: int = 900,
    temperature: float = 0.55,
    timeout: float = 22.0,
    label: str = "CapyGo",
    minimal_payload: bool = False,
) -> tuple[str | None, str, str]:
    """Return `(reply_text, provider_label_or_code, error_kind)`."""
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    payload: dict[str, Any] = {
        "model": model,
        "messages": [{"role": "system", "content": system_instruction}, *messages],
    }
    if not minimal_payload:
        payload["temperature"] = temperature
        payload["max_tokens"] = max_tokens
    try:
        resp = requests.post(url, json=payload, headers=headers, timeout=timeout)
        if resp.status_code == 402:
            return None, "RATE_LIMIT_402", "quota"
        if resp.status_code != 200:
            return None, "", _classify_error_kind(resp.status_code, resp.text[:300])
        data = resp.json()
        choices = data.get("choices") or []
        if choices:
            msg = choices[0].get("message") or {}
            txt = str(msg.get("content") or "").strip()
            if txt:
                return txt, label, ""
        return None, "", "service_error"
    except requests.RequestException as exc:
        return None, "", _classify_error_kind(None, f"ConnectionError {exc.__class__.__name__}: {exc}")
    except Exception as exc:
        return None, "", _classify_error_kind(None, str(exc))


def _call_user_provider_strict(
    messages: list[dict[str, str]],
    system_instruction: str,
    api_key: str,
    provider: str = "auto",
    max_tokens: int = 900,
    temperature: float = 0.55,
    timeout: float = 18.0,
) -> tuple[str | None, str, str]:
    """Call ONLY the user's configured provider (never falls back to any public gateway)."""
    clean_key = clean_api_key(api_key)
    resolved = infer_key_provider(clean_key, provider)
    if resolved == "groq":
        return _call_openai_compatible(
            url="https://api.groq.com/openai/v1/chat/completions",
            model="llama-3.3-70b-versatile",
            messages=messages,
            system_instruction=system_instruction,
            api_key=clean_key,
            max_tokens=max_tokens,
            temperature=temperature,
            timeout=timeout,
            label="Groq AI",
        )
    if resolved == "openrouter":
        return _call_openai_compatible(
            url="https://openrouter.ai/api/v1/chat/completions",
            model="google/gemini-2.0-flash-001",
            messages=messages,
            system_instruction=system_instruction,
            api_key=clean_key,
            max_tokens=max_tokens,
            temperature=temperature,
            timeout=timeout,
            label="OpenRouter AI",
        )
    if resolved == "openai":
        return _call_openai_compatible(
            url="https://api.openai.com/v1/chat/completions",
            model="gpt-4o-mini",
            messages=messages,
            system_instruction=system_instruction,
            api_key=clean_key,
            max_tokens=max_tokens,
            temperature=temperature,
            timeout=timeout,
            label="OpenAI",
        )
    return _call_gemini(
        messages=messages,
        system_instruction=system_instruction,
        api_key=clean_key,
        max_tokens=max_tokens,
        temperature=temperature,
        timeout_ms=int(timeout * 1000),
    )


def generate_universal_reply(
    user_message: str,
    system_instruction: str,
    history: list[dict[str, Any]] | None = None,
    api_key: str = "",
    max_tokens: int = 900,
    temperature: float = 0.55,
    provider: str = "auto",
    allow_public_gateway: bool = True,
) -> tuple[str | None, str]:
    """Generate an LLM response using the user's API key (with optional public gateway fallback)."""
    q = str(user_message).strip()
    if not q:
        return None, ""

    msgs = _normalize_history(history, max_turns=10)
    if not msgs or msgs[-1]["role"] != "user" or msgs[-1]["content"] != q:
        msgs.append({"role": "user", "content": q})

    key = clean_api_key(api_key) if not allow_public_gateway else resolve_saved_api_key(api_key)
    if key:
        txt, src, err_kind = _call_user_provider_strict(
            messages=msgs,
            system_instruction=system_instruction,
            api_key=key,
            provider=provider,
            max_tokens=max_tokens,
            temperature=temperature,
        )
        if txt:
            return txt, src
        if not allow_public_gateway:
            return None, f"ERROR:{err_kind}"

    if not allow_public_gateway:
        return None, "ERROR:missing_key"

    saw_rate_limit = False
    for pub_model in ("openai", "openai-fast"):
        txt, src, _ = _call_openai_compatible(
            url="https://text.pollinations.ai/openai",
            model=pub_model,
            messages=msgs,
            system_instruction=system_instruction,
            api_key="",
            timeout=22.0,
            label="CapyGo",
            minimal_payload=True,
        )
        if txt:
            return txt, src
        if src == "RATE_LIMIT_402":
            saw_rate_limit = True
            break

    if saw_rate_limit:
        return None, "RATE_LIMIT_402"
    return None, ""


def check_ai_connection(
    api_key: str,
    provider: str = "auto",
    lang: str = "vi",
) -> dict[str, Any]:
    """Detailed connection verifier returning `{'ok': bool, 'kind': str, 'message': str, 'model': str}`."""
    cleaned = clean_api_key(api_key)
    if not cleaned:
        return {
            "ok": False,
            "kind": "missing_key",
            "message": (
                "Vui lòng nhập khóa kết nối trước khi kiểm tra."
                if lang == "vi"
                else "Please enter an API key before testing."
            ),
            "model": "",
        }

    prefix_err = validate_key_provider_match(cleaned, provider=provider, lang=lang)
    if prefix_err:
        return {
            "ok": False,
            "kind": "prefix_mismatch",
            "message": prefix_err,
            "model": "",
        }

    txt, used_model, err_kind = _call_user_provider_strict(
        messages=[{"role": "user", "content": "Trả lời ngắn: OK"}],
        system_instruction="Chỉ trả lời đúng từ OK.",
        api_key=cleaned,
        provider=provider,
        max_tokens=8,
        temperature=0.0,
        timeout=15.0,
    )
    if txt:
        return {
            "ok": True,
            "kind": "ok",
            "message": "Kết nối thành công" if lang == "vi" else "Connection successful",
            "model": used_model,
        }

    final_kind = err_kind or "invalid_key"
    return {
        "ok": False,
        "kind": final_kind,
        "message": _error_kind_to_message(final_kind, lang=lang),
        "model": "",
    }


def test_ai_connection(
    api_key: str,
    provider: str = "auto",
    lang: str = "vi",
) -> tuple[bool, str]:
    """Verify a user's personal API key with `allow_public_gateway=False` (zero public fallback)."""
    res = check_ai_connection(api_key=api_key, provider=provider, lang=lang)
    return bool(res["ok"]), str(res["message"])
