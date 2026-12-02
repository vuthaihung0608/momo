"""Secure Per-User Avatar Storage, Server-Side Square Cropper & CapyGo Mascot Presets.

Features:
- Strict validation via Pillow (`verify()`, `MAX_IMAGE_PIXELS` anti-decompression-bomb, <= 2 MB, PNG/JPG/WEBP only; rejects SVG, animated GIF, and spoofed files).
- Interactive square crop parameters (`zoom` 1.0..3.0, `offset_x` -1.0..1.0, `offset_y` -1.0..1.0) rendered to 256x256 WebP with 100% EXIF/metadata stripped.
- Strict per-user directory isolation (`<data>/avatars/<user_id>/<uuid>.webp`) preventing path traversal or cross-user reads, with automatic cleanup of old files.
- 8 built-in CapyGo mascot & fintech vector presets derived strictly from local `assets/brand/` assets.
- Fallback priority: Uploaded custom avatar -> Selected CapyGo preset -> Google `avatar_url` -> Initials badge.
"""

from __future__ import annotations

import base64
from functools import lru_cache
import hashlib
import html
import io
from pathlib import Path
import sqlite3
from typing import Any
import uuid

from PIL import Image, ImageDraw, ImageOps

MAX_AVATAR_BYTES = 2 * 1024 * 1024  # 2 MB
MAX_AVATAR_PIXELS = 16_000_000      # 4000 x 4000 anti-bomb ceiling
AVATAR_OUTPUT_SIZE = 256
ALLOWED_PIL_FORMATS = {"PNG", "JPEG", "JPG", "WEBP"}

_BRAND_DIR = Path(__file__).resolve().parent.parent / "assets" / "brand"

# 8 built-in presets (4 Capybara mascot colorways + 4 CapyGo geometric fintech crests)
CAPYGO_AVATAR_PRESETS: list[dict[str, str]] = [
    {"id": "capy_blush", "label_vi": "Capy Hồng Đào", "label_en": "Blush Capy", "bg1": "#FCE7F3", "bg2": "#F9A8D4", "kind": "mascot"},
    {"id": "capy_berry", "label_vi": "Capy Mâm Xôi", "label_en": "Berry Capy", "bg1": "#DB2777", "bg2": "#831843", "kind": "mascot"},
    {"id": "capy_mint", "label_vi": "Capy Bạc Hà", "label_en": "Mint Capy", "bg1": "#D1FAE5", "bg2": "#34D399", "kind": "mascot"},
    {"id": "capy_plum", "label_vi": "Capy Tím Đêm", "label_en": "Plum Capy", "bg1": "#3B1D5E", "bg2": "#1E1136", "kind": "mascot"},
    {"id": "crest_star", "label_vi": "Sao Thịnh Vượng", "label_en": "Sparkle Crest", "bg1": "#EC4899", "bg2": "#9D174D", "kind": "svg_star"},
    {"id": "crest_shield", "label_vi": "Khiên An Toàn", "label_en": "Vault Shield", "bg1": "#059669", "bg2": "#065F46", "kind": "svg_shield"},
    {"id": "crest_target", "label_vi": "Mục Tiêu Chuẩn", "label_en": "Goal Target", "bg1": "#8B5CF6", "bg2": "#5B21B6", "kind": "svg_target"},
    {"id": "crest_gem", "label_vi": "Ngọc Tích Lũy", "label_en": "Savings Gem", "bg1": "#F59E0B", "bg2": "#B45309", "kind": "svg_gem"},
]
PRESET_IDS: set[str] = {p["id"] for p in CAPYGO_AVATAR_PRESETS}


def ensure_avatar_schema(db_path: Path) -> None:
    """Idempotently add `avatar_path` and `avatar_preset` columns to `users`."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(db_path) as conn:
        cols = {row[1] for row in conn.execute("PRAGMA table_info(users)").fetchall()}
        if cols:
            if "avatar_path" not in cols:
                conn.execute("ALTER TABLE users ADD COLUMN avatar_path TEXT NOT NULL DEFAULT ''")
            if "avatar_preset" not in cols:
                conn.execute("ALTER TABLE users ADD COLUMN avatar_preset TEXT NOT NULL DEFAULT ''")
            conn.commit()


def _looks_like_svg_or_script(raw: bytes) -> bool:
    head = raw[:512].lstrip().lower()
    return (
        head.startswith(b"<svg")
        or head.startswith(b"<?xml")
        or head.startswith(b"<!doctype")
        or head.startswith(b"<html")
        or b"<svg" in head
        or b"<script" in head
    )


def validate_and_open_avatar_image(image_bytes: bytes, lang: str = "vi") -> tuple[Image.Image | None, str | None]:
    """Strictly verify magic bytes, format, animation, size <= 2MB, and pixel count."""
    if not image_bytes:
        return None, ("Tệp ảnh trống." if lang == "vi" else "Image file is empty.")
    if len(image_bytes) > MAX_AVATAR_BYTES:
        return None, (
            "Kích thước ảnh vượt quá giới hạn 2 MB. Vui lòng chọn ảnh nhẹ hơn."
            if lang == "vi"
            else "Image exceeds the 2 MB limit. Please upload a smaller file."
        )
    if _looks_like_svg_or_script(image_bytes):
        return None, (
            "Không hỗ trợ định dạng SVG hoặc tệp văn bản. Chỉ chấp nhận PNG, JPG, WEBP."
            if lang == "vi"
            else "SVG and script files are not allowed. Use PNG, JPG, or WEBP."
        )

    old_max = Image.MAX_IMAGE_PIXELS
    Image.MAX_IMAGE_PIXELS = MAX_AVATAR_PIXELS
    try:
        probe = Image.open(io.BytesIO(image_bytes))
        fmt = (probe.format or "").upper()
        is_anim = bool(getattr(probe, "is_animated", False)) and int(getattr(probe, "n_frames", 1)) > 1
        w, h = probe.size
        if fmt not in ALLOWED_PIL_FORMATS:
            return None, (
                "Định dạng ảnh không hợp lệ (chỉ chấp nhận PNG, JPG, WEBP)."
                if lang == "vi"
                else "Unsupported image format (PNG, JPG, WEBP only)."
            )
        if is_anim:
            return None, (
                "Không hỗ trợ ảnh động. Vui lòng chọn ảnh tĩnh PNG, JPG hoặc WEBP."
                if lang == "vi"
                else "Animated images are not supported. Please upload a static PNG, JPG, or WEBP."
            )
        if w <= 0 or h <= 0 or (w * h) > MAX_AVATAR_PIXELS:
            return None, (
                "Độ phân giải ảnh vượt quá giới hạn an toàn (tối đa 16 MP)."
                if lang == "vi"
                else "Image resolution exceeds the 16 MP safety limit."
            )
        probe.verify()

        img = Image.open(io.BytesIO(image_bytes))
        img.load()
        img = ImageOps.exif_transpose(img)
        return img, None
    except Image.DecompressionBombError:
        return None, (
            "Ảnh có kích thước giải nén quá lớn (không an toàn)."
            if lang == "vi"
            else "Image decompression size exceeds safety limits."
        )
    except Exception:
        return None, (
            "Tệp tải lên không phải là ảnh hợp lệ hoặc đã bị hỏng."
            if lang == "vi"
            else "Uploaded file is not a valid image or is corrupted."
        )
    finally:
        Image.MAX_IMAGE_PIXELS = old_max


def render_cropped_webp_bytes(
    img: Image.Image,
    zoom: float = 1.0,
    offset_x: float = 0.0,
    offset_y: float = 0.0,
    out_size: int = AVATAR_OUTPUT_SIZE,
) -> bytes:
    """Crop a square region with zoom (1..3x) & pan (-1..1), strip EXIF via clean RGB copy, and encode WebP."""
    if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
        rgba = img.convert("RGBA")
        canvas = Image.new("RGBA", rgba.size, (253, 242, 248, 255))
        canvas.alpha_composite(rgba)
        rgb_src = canvas.convert("RGB")
    else:
        rgb_src = img.convert("RGB")

    w, h = rgb_src.size
    z = max(1.0, min(float(zoom or 1.0), 3.0))
    ox = max(-1.0, min(float(offset_x or 0.0), 1.0))
    oy = max(-1.0, min(float(offset_y or 0.0), 1.0))

    side = max(1.0, min(w, h) / z)
    max_dx = max(0.0, (w - side) / 2.0)
    max_dy = max(0.0, (h - side) / 2.0)

    cx = (w / 2.0) + ox * max_dx
    cy = (h / 2.0) + oy * max_dy

    left = max(0.0, min(cx - side / 2.0, w - side))
    top = max(0.0, min(cy - side / 2.0, h - side))
    cropped = rgb_src.crop((int(round(left)), int(round(top)), int(round(left + side)), int(round(top + side))))
    resized = cropped.resize((out_size, out_size), Image.Resampling.LANCZOS)

    # Copy pixels onto a fresh RGB buffer so zero EXIF/ICC/XMP metadata survives
    clean_out = Image.new("RGB", (out_size, out_size))
    clean_out.paste(resized, (0, 0))

    buf = io.BytesIO()
    clean_out.save(buf, format="WEBP", quality=88, method=4)
    return buf.getvalue()


def build_crop_preview_data_uri(
    image_bytes: bytes,
    zoom: float = 1.0,
    offset_x: float = 0.0,
    offset_y: float = 0.0,
    lang: str = "vi",
) -> tuple[str | None, str | None]:
    """Validate & return `(data_uri, error_msg)` for live circular crop preview before saving."""
    img, err = validate_and_open_avatar_image(image_bytes, lang=lang)
    if err or img is None:
        return None, err
    webp_bytes = render_cropped_webp_bytes(img, zoom=zoom, offset_x=offset_x, offset_y=offset_y)
    b64 = base64.b64encode(webp_bytes).decode("ascii")
    return f"data:image/webp;base64,{b64}", None


def _user_avatar_dir(user_id: int, db_path: Path) -> Path:
    data_root = db_path.resolve().parent
    return (data_root / "avatars" / str(int(user_id))).resolve()


def resolve_user_avatar_path(user_id: int, rel_path: str, db_path: Path) -> Path | None:
    """Strictly verify `rel_path` belongs to `user_id`, has no traversal, and exists as a `.webp` file."""
    raw = str(rel_path or "").strip().replace("\\", "/")
    if not raw or ".." in raw or raw.startswith("/"):
        return None
    expected_prefix = f"avatars/{int(user_id)}/"
    if not raw.startswith(expected_prefix) or not raw.endswith(".webp"):
        return None
    data_root = db_path.resolve().parent
    user_dir = _user_avatar_dir(int(user_id), db_path)
    cand = (data_root / raw).resolve()
    try:
        if cand.is_relative_to(user_dir) and cand.is_file():
            return cand
    except Exception:
        return None
    return None


def _cleanup_user_avatar_files(user_id: int, db_path: Path, keep_filename: str = "") -> None:
    user_dir = _user_avatar_dir(int(user_id), db_path)
    if not user_dir.exists():
        return
    for f in user_dir.glob("*.webp"):
        if f.name != keep_filename:
            try:
                f.unlink(missing_ok=True)
            except Exception:
                pass


def save_uploaded_user_avatar(
    user_id: int,
    image_bytes: bytes,
    zoom: float = 1.0,
    offset_x: float = 0.0,
    offset_y: float = 0.0,
    lang: str = "vi",
    db_path: Path | None = None,
) -> tuple[str, str | None]:
    """Validate, crop to 256x256 WebP, save to `data/avatars/<user_id>/<uuid>.webp`, update DB, and delete old files."""
    from src.data_processing import DEFAULT_DB_PATH

    target_db = db_path or DEFAULT_DB_PATH
    ensure_avatar_schema(target_db)

    img, err = validate_and_open_avatar_image(image_bytes, lang=lang)
    if err or img is None:
        return "", err

    webp_bytes = render_cropped_webp_bytes(img, zoom=zoom, offset_x=offset_x, offset_y=offset_y)
    uid = int(user_id)
    user_dir = _user_avatar_dir(uid, target_db)
    user_dir.mkdir(parents=True, exist_ok=True)

    fname = f"{uuid.uuid4().hex}.webp"
    dest = (user_dir / fname).resolve()
    if not dest.is_relative_to(user_dir):
        return "", ("Đường dẫn lưu ảnh không hợp lệ." if lang == "vi" else "Invalid avatar storage path.")

    dest.write_bytes(webp_bytes)
    rel_path = f"avatars/{uid}/{fname}"

    with sqlite3.connect(target_db) as conn:
        conn.execute("UPDATE users SET avatar_path = ? WHERE id = ?", (rel_path, uid))
        conn.commit()

    _cleanup_user_avatar_files(uid, target_db, keep_filename=fname)
    return rel_path, None


def select_preset_user_avatar(
    user_id: int,
    preset_id: str,
    db_path: Path | None = None,
) -> tuple[bool, str | None]:
    """Select one of the built-in CapyGo presets (clears any custom uploaded file so the preset shows immediately)."""
    from src.data_processing import DEFAULT_DB_PATH

    target_db = db_path or DEFAULT_DB_PATH
    ensure_avatar_schema(target_db)
    pid = str(preset_id or "").strip()
    if pid not in PRESET_IDS:
        return False, "Mẫu ảnh đại diện không tồn tại."

    uid = int(user_id)
    _cleanup_user_avatar_files(uid, target_db, keep_filename="")
    with sqlite3.connect(target_db) as conn:
        conn.execute(
            "UPDATE users SET avatar_path = '', avatar_preset = ? WHERE id = ?",
            (pid, uid),
        )
        conn.commit()
    return True, None


def remove_user_avatar_step(
    user_id: int,
    db_path: Path | None = None,
) -> str:
    """Step-down removal following priority chain:
    - If uploaded `avatar_path` exists -> delete file & clear `avatar_path` (falls back to `avatar_preset` -> Google -> initials).
    - Else if `avatar_preset` exists -> clear `avatar_preset` (falls back to Google -> initials).
    - Else if `avatar_url` exists -> clear `avatar_url` (falls back to initials).
    Returns the layer that was removed ('uploaded' | 'preset' | 'google' | 'none').
    """
    from src.data_processing import DEFAULT_DB_PATH

    target_db = db_path or DEFAULT_DB_PATH
    ensure_avatar_schema(target_db)
    uid = int(user_id)
    with sqlite3.connect(target_db) as conn:
        row = conn.execute(
            "SELECT avatar_path, avatar_preset, avatar_url FROM users WHERE id = ?",
            (uid,),
        ).fetchone()
        if not row:
            return "none"
        av_path, av_preset, av_url = str(row[0] or ""), str(row[1] or ""), str(row[2] or "")
        if av_path:
            _cleanup_user_avatar_files(uid, target_db, keep_filename="")
            conn.execute("UPDATE users SET avatar_path = '' WHERE id = ?", (uid,))
            conn.commit()
            return "uploaded"
        if av_preset:
            conn.execute("UPDATE users SET avatar_preset = '' WHERE id = ?", (uid,))
            conn.commit()
            return "preset"
        if av_url:
            conn.execute("UPDATE users SET avatar_url = '' WHERE id = ?", (uid,))
            conn.commit()
            return "google"
    return "none"


@lru_cache(maxsize=16)
def get_preset_avatar_data_uri(preset_id: str) -> str:
    """Build deterministic 256x256 WebP/SVG data URI for any built-in CapyGo preset."""
    spec = next((p for p in CAPYGO_AVATAR_PRESETS if p["id"] == preset_id), None)
    if spec is None:
        return ""

    c1, c2, kind = spec["bg1"], spec["bg2"], spec["kind"]
    if kind == "mascot":
        logo_file = _BRAND_DIR / "capygo_logo.png"
        if logo_file.exists():
            size = 256
            bg = Image.new("RGBA", (size, size), (255, 255, 255, 255))
            draw = ImageDraw.Draw(bg)
            r1, g1, b1 = int(c1[1:3], 16), int(c1[3:5], 16), int(c1[5:7], 16)
            r2, g2, b2 = int(c2[1:3], 16), int(c2[3:5], 16), int(c2[5:7], 16)
            for y in range(size):
                t = y / max(size - 1, 1)
                rc = int(r1 + (r2 - r1) * t)
                gc = int(g1 + (g2 - g1) * t)
                bc = int(b1 + (b2 - b1) * t)
                draw.line([(0, y), (size, y)], fill=(rc, gc, bc, 255))
            mascot = Image.open(logo_file).convert("RGBA")
            m_size = int(size * 0.82)
            mascot = mascot.resize((m_size, m_size), Image.Resampling.LANCZOS)
            pad = (size - m_size) // 2
            bg.alpha_composite(mascot, (pad, pad + 4))
            buf = io.BytesIO()
            bg.convert("RGB").save(buf, format="WEBP", quality=88)
            return f"data:image/webp;base64,{base64.b64encode(buf.getvalue()).decode('ascii')}"

    svg_shapes = {
        "svg_star": '<path d="m128 46 19 54 57 3-44 35 15 56-47-31-47 31 15-56-44-35 57-3Z" fill="#FFFFFF" fill-opacity="0.95"/>',
        "svg_shield": '<path d="M128 44 64 72v52c0 46 30 78 64 92 34-14 64-46 64-92V72L128 44Zm-10 108-26-26 11-11 15 15 35-35 11 11-46 46Z" fill="#FFFFFF" fill-opacity="0.95"/>',
        "svg_target": '<circle cx="128" cy="128" r="68" stroke="#FFFFFF" stroke-width="14" fill="none"/><circle cx="128" cy="128" r="36" stroke="#FFFFFF" stroke-width="14" fill="none"/><circle cx="128" cy="128" r="14" fill="#FFFFFF"/>',
        "svg_gem": '<polygon points="88,58 168,58 202,106 128,202 54,106" fill="#FFFFFF" fill-opacity="0.94"/>',
    }
    shape = svg_shapes.get(kind, svg_shapes["svg_star"])
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="256" height="256" viewBox="0 0 256 256">'
        f'<defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1">'
        f'<stop offset="0%" stop-color="{c1}"/><stop offset="100%" stop-color="{c2}"/>'
        f'</linearGradient></defs>'
        f'<rect width="256" height="256" rx="128" fill="url(#g)"/>{shape}</svg>'
    )
    return f"data:image/svg+xml;base64,{base64.b64encode(svg.encode('utf-8')).decode('ascii')}"


@lru_cache(maxsize=64)
def _read_webp_data_uri_cached(abs_path_str: str, mtime_ns: int) -> str:
    _ = mtime_ns
    raw = Path(abs_path_str).read_bytes()
    return f"data:image/webp;base64,{base64.b64encode(raw).decode('ascii')}"


def resolve_user_avatar_src(user: dict[str, Any] | None, db_path: Path | None = None) -> str:
    """Return resolved image `src` (`data:...` or `https://...`) following strict fallback order, or `''` for initials."""
    if not user:
        return ""
    from src.data_processing import DEFAULT_DB_PATH

    target_db = db_path or DEFAULT_DB_PATH
    uid = int(user.get("id") or 0)
    av_path = str(user.get("avatar_path") or "").strip()
    if uid > 0 and av_path:
        resolved = resolve_user_avatar_path(uid, av_path, target_db)
        if resolved is not None:
            try:
                st_ns = resolved.stat().st_mtime_ns
                return _read_webp_data_uri_cached(str(resolved), st_ns)
            except Exception:
                pass

    av_preset = str(user.get("avatar_preset") or "").strip()
    if av_preset in PRESET_IDS:
        uri = get_preset_avatar_data_uri(av_preset)
        if uri:
            return uri

    av_url = str(user.get("avatar_url") or "").strip()
    if av_url.startswith(("https://", "http://", "data:image/")):
        return av_url
    return ""


def compute_user_initials(full_name: str, email: str = "") -> str:
    clean = str(full_name or "").strip()
    if clean:
        parts = [w for w in clean.split() if w]
        if len(parts) >= 2:
            return (parts[0][0] + parts[-1][0]).upper()
        return clean[:2].upper()
    em = str(email or "CG").strip()
    return em[:2].upper() if em else "CG"


def avatar_gradient_for_seed(seed: str) -> str:
    palettes = [
        "linear-gradient(135deg, #EC4899, #9D174D)",
        "linear-gradient(135deg, #8B5CF6, #5B21B6)",
        "linear-gradient(135deg, #059669, #065F46)",
        "linear-gradient(135deg, #F59E0B, #B45309)",
        "linear-gradient(135deg, #3B82F6, #1D4ED8)",
    ]
    idx = int(hashlib.md5(str(seed or "capygo").lower().encode("utf-8")).hexdigest()[:6], 16) % len(palettes)
    return palettes[idx]


def render_user_avatar_html(
    user: dict[str, Any] | None,
    size: int = 36,
    border_css: str = "1.5px solid rgba(255, 255, 255, 0.55)",
    extra_class: str = "",
    db_path: Path | None = None,
) -> str:
    """Render consistent circular user avatar HTML (`<img>` with cache-busted data-URI or gradient initials)."""
    if not user:
        initials = "CG"
        grad = avatar_gradient_for_seed("capygo")
        src = ""
    else:
        initials = compute_user_initials(str(user.get("full_name") or ""), str(user.get("email") or ""))
        grad = avatar_gradient_for_seed(str(user.get("email") or user.get("id") or "capygo"))
        src = resolve_user_avatar_src(user, db_path=db_path)

    fsize = max(10, round(size * 0.36))
    cls = f"ml-avatar-circle {extra_class}".strip()
    inner = (
        f'<img src="{html.escape(src)}" alt="avatar" style="width:100%;height:100%;object-fit:cover;display:block;"/>'
        if src
        else html.escape(initials)
    )
    bg = "transparent" if src else grad
    return (
        f'<div class="{html.escape(cls)}" style="width:{int(size)}px;height:{int(size)}px;'
        f'min-width:{int(size)}px;min-height:{int(size)}px;border-radius:50%;'
        f'background:{bg};color:#FFFFFF;font-weight:700;font-size:{fsize}px;'
        f'display:inline-flex;align-items:center;justify-content:center;flex-shrink:0;'
        f'overflow:hidden;border:{border_css};">{inner}</div>'
    )
