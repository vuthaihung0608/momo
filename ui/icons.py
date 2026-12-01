"""Vector SVG Icons, CapyGo Mascot Brand Mark & Mini Sparkline Charts (Zero Emojis)."""

from __future__ import annotations

import base64
from functools import lru_cache
import html
from pathlib import Path

_BRAND_ASSETS_DIR = Path(__file__).resolve().parent.parent / "assets" / "brand"

_SVG_PATHS: dict[str, str] = {
    "lens": '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/><path d="M11 8v6M8 11h6"/>',
    "wallet": '<path d="M19 7V5a2 2 0 0 0-2-2H5a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-2"/><path d="M21 12a2 2 0 0 0-2-2h-4a2 2 0 0 0 0 4h4a2 2 0 0 0 2-2Z"/>',
    "arrow_down_left": '<path d="M17 7 7 17"/><path d="M17 17H7V7"/>',
    "arrow_up_right": '<path d="M7 17 17 7"/><path d="M7 7h10v10"/>',
    "landmark": '<line x1="3" x2="21" y1="22" y2="22"/><line x1="6" x2="6" y1="18" y2="11"/><line x1="10" x2="10" y1="18" y2="11"/><line x1="14" x2="14" y1="18" y2="11"/><line x1="18" x2="18" y1="18" y2="11"/><polygon points="12 2 20 7 4 7"/>',
    "target": '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="5"/><circle cx="12" cy="12" r="1.5"/>',
    "sparkles": '<path d="m12 3-1.9 5.8a2 2 0 0 1-1.3 1.3L3 12l5.8 1.9a2 2 0 0 1 1.3 1.3L12 21l1.9-5.8a2 2 0 0 1 1.3-1.3L21 12l-5.8-1.9a2 2 0 0 1-1.3-1.3L12 3Z"/>',
    "credit_card": '<rect width="20" height="14" x="2" y="5" rx="2"/><line x1="2" x2="22" y1="10" y2="10"/>',
    "award": '<circle cx="12" cy="8" r="6"/><path d="M15.5 12.9 17 22l-5-3-5 3 1.5-9.1"/>',
    "alert_triangle": '<path d="m21.7 18-8-14a2 2 0 0 0-3.4 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.7-3Z"/><line x1="12" x2="12" y1="9" y2="13"/><line x1="12" x2="12.01" y1="17" y2="17"/>',
    "repeat": '<path d="m17 2 4 4-4 4"/><path d="M3 11v-1a4 4 0 0 1 4-4h14"/><path d="m7 22-4-4 4-4"/><path d="M21 13v1a4 4 0 0 1-4 4H3"/>',
    "trending_up": '<polyline points="22 7 13.5 15.5 8.5 10.5 2 17"/><polyline points="16 7 22 7 22 13"/>',
    "calendar": '<rect width="18" height="18" x="3" y="4" rx="2"/><line x1="16" x2="16" y1="2" y2="6"/><line x1="8" x2="8" y1="2" y2="6"/><line x1="3" x2="21" y1="10" y2="10"/>',
    "receipt": '<path d="M4 2v20l2-1 2 1 2-1 2 1 2-1 2 1 2-1 2 1V2l-2 1-2-1-2 1-2-1-2 1-2-1-2 1Z"/><path d="M8 7h8M8 11h8M8 15h5"/>',
    "cpu": '<rect width="16" height="16" x="4" y="4" rx="2"/><rect width="6" height="6" x="9" y="9" rx="1"/><path d="M15 2v2M15 20v2M2 15h2M2 9h2M20 15h2M20 9h2M9 2v2M9 20v2"/>',
    "database": '<ellipse cx="12" cy="5" rx="9" ry="3"/><path d="M3 5v14a9 3 0 0 0 18 0V5"/><path d="M3 12a9 3 0 0 0 18 0"/>',
    "coffee": '<path d="M17 8h1a4 4 0 1 1 0 8h-1"/><path d="M3 8h14v9a4 4 0 0 1-4 4H7a4 4 0 0 1-4-4Z"/><line x1="6" x2="6" y1="2" y2="4"/><line x1="10" x2="10" y1="2" y2="4"/><line x1="14" x2="14" y1="2" y2="4"/>',
    "shield_check": '<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10Z"/><path d="m9 12 2 2 4-4"/>',
    "zap": '<polygon points="13 2 3 14 12 14 11 22 21 10 12 10 13 2"/>',
    "camera": '<path d="M14.5 4h-5L7 7H4a2 2 0 0 0-2 2v9a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2V9a2 2 0 0 0-2-2h-3l-2.5-3Z"/><circle cx="12" cy="13" r="3"/>',
    "bell": '<path d="M6 8a6 6 0 0 1 12 0c0 7 3 9 3 9H3s3-2 3-9"/><path d="M10.3 21a1.94 1.94 0 0 0 3.4 0"/>',
    "pie_chart": '<path d="M21.21 15.89A10 10 0 1 1 8 2.83"/><path d="M22 12A10 10 0 0 0 12 2v10z"/>',
    "home": '<path d="m3 9 9-7 9 7v11a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/><polyline points="9 22 9 12 15 12 15 22"/>',
    "settings": '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 0 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 0 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 0 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 0 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 0 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 0 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 0 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 0 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z"/>',
    "eye": '<path d="M2 12s3-7 10-7 10 7 10 7-3 7-10 7-10-7-10-7Z"/><circle cx="12" cy="12" r="3"/>',
    "eye_off": '<path d="M9.88 9.88a3 3 0 1 0 4.24 4.24"/><path d="M10.73 5.08A10.43 10.43 0 0 1 12 5c7 0 10 7 10 7a13.16 13.16 0 0 1-1.67 2.68"/><path d="M6.61 6.61A13.52 13.52 0 0 0 2 12s3 7 10 7a9.74 9.74 0 0 0 5.39-1.61"/><line x1="2" x2="22" y1="2" y2="22"/>',
    "check_circle": '<path d="M22 11.08V12a10 10 0 1 1-5.93-9.14"/><polyline points="22 4 12 14.01 9 11.01"/>',
    "undo": '<path d="M3 7v6h6"/><path d="M21 17a9 9 0 0 0-9-9 9 9 0 0 0-6 2.3L3 13"/>',
    "edit": '<path d="M12 20h9"/><path d="M16.5 3.5a2.12 2.12 0 0 1 3 3L7 19l-4 1 1-4Z"/>',
    "plus": '<line x1="12" x2="12" y1="5" y2="19"/><line x1="5" x2="19" y1="12" y2="12"/>',
    "chart_empty": '<path d="M3 3v18h18"/><path d="m7 15 4-4 3 3 5-6"/>',
    "bookmark": '<path d="m19 21-7-4-7 4V5a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2v16z"/>',
    "sliders": '<line x1="4" x2="20" y1="7" y2="7"/><line x1="4" x2="20" y1="17" y2="17"/><circle cx="9" cy="7" r="2"/><circle cx="15" cy="17" r="2"/>',
    "check_solid": '<polyline points="20 6 9 17 4 12"/>',
}


def icon_svg(name: str, color: str = "currentColor", size: int = 18) -> str:
    """Return crisp inline SVG icon string with consistent 1.75px stroke."""
    paths = _SVG_PATHS.get(name, _SVG_PATHS["sparkles"])
    return (
        f'<svg aria-hidden="true" width="{size}" height="{size}" viewBox="0 0 24 24" '
        f'fill="none" stroke="{color}" stroke-width="1.75" stroke-linecap="round" '
        f'stroke-linejoin="round" style="display:block;flex-shrink:0;">{paths}</svg>'
    )


@lru_cache(maxsize=8)
def _load_logo_data_uri(filename: str) -> str:
    path = _BRAND_ASSETS_DIR / filename
    if not path.exists():
        return ""
    raw = path.read_bytes()
    b64 = base64.b64encode(raw).decode("ascii")
    return f"data:image/png;base64,{b64}"


def get_favicon_path() -> str:
    """Return path to CapyGo 32x32 PNG favicon if present, else fallback Material icon."""
    fav = _BRAND_ASSETS_DIR / "capygo_favicon_32.png"
    return str(fav) if fav.exists() else ":material/savings:"


def capygo_logo_html(
    size: int = 38,
    variant: str = "squircle",
    theme_mode: str = "light",
    alt: str = "CapyGo",
) -> str:
    """Render CapyGo mascot:
    - `variant='sidebar_hero'`: large transparent mascot directly on sidebar gradient with soft halo glow (no white box).
    - `variant='sidebar'` / `'hero'` / `'squircle'`: calm theme-aware squircle badge.
    """
    asset_file = "capygo_logo.png" if (size >= 48 or variant == "sidebar_hero") else "capygo_icon_64.png"
    uri = _load_logo_data_uri(asset_file) or _load_logo_data_uri("capygo_logo.png")
    if not uri:
        return icon_svg("wallet", color="#DB2777", size=size)

    is_dark = str(theme_mode).lower() == "dark"

    if variant == "sidebar_hero":
        glow_filter = (
            "drop-shadow(0 0 1.4px rgba(255, 245, 250, 0.92)) "
            "drop-shadow(0 6px 14px rgba(0, 0, 0, 0.45))"
            if is_dark
            else "drop-shadow(0 0 1.5px rgba(255, 255, 255, 0.90)) "
            "drop-shadow(0 6px 14px rgba(74, 4, 36, 0.28))"
        )
        return (
            f'<span class="cg-sb-mascot-hero" style="width:{size}px;height:{size}px;'
            f'display:inline-flex;align-items:center;justify-content:center;flex-shrink:0;">'
            f'<img src="{uri}" alt="{html.escape(alt)}" '
            f'style="width:100%;height:100%;object-fit:contain;display:block;filter:{glow_filter};" />'
            f'</span>'
        )

    radius = max(8, round(size * 0.27))
    pad = max(2, round(size * 0.06))

    if variant == "sidebar":
        bg_css = (
            "linear-gradient(145deg, rgba(253, 242, 248, 0.94), rgba(252, 231, 243, 0.88))"
            if is_dark
            else "rgba(255, 250, 253, 0.95)"
        )
        border_css = (
            "1px solid rgba(244, 114, 182, 0.45)"
            if is_dark
            else "1px solid rgba(255, 255, 255, 0.62)"
        )
        shadow_css = (
            "0 2px 10px rgba(0, 0, 0, 0.36)"
            if is_dark
            else "0 2px 8px rgba(80, 7, 36, 0.20)"
        )
    elif variant == "hero":
        bg_css = (
            "linear-gradient(145deg, rgba(253, 242, 248, 0.95), rgba(252, 231, 243, 0.90))"
            if is_dark
            else "linear-gradient(145deg, #FFFFFF, #FDF2F8)"
        )
        border_css = (
            "1px solid rgba(244, 114, 182, 0.42)"
            if is_dark
            else "1px solid #F5B6D2"
        )
        shadow_css = "0 4px 14px rgba(194, 24, 91, 0.14)"
    else:
        bg_css = "rgba(253, 242, 248, 0.93)" if is_dark else "#FDF2F8"
        border_css = (
            "1px solid rgba(244, 114, 182, 0.38)"
            if is_dark
            else "1px solid #F5B6D2"
        )
        shadow_css = "0 2px 6px rgba(194, 24, 91, 0.10)"

    return (
        f'<span class="cg-logo-badge" style="width:{size}px;height:{size}px;border-radius:{radius}px;'
        f'padding:{pad}px;box-sizing:border-box;display:inline-flex;align-items:center;'
        f'justify-content:center;flex-shrink:0;background:{bg_css};border:{border_css};'
        f'box-shadow:{shadow_css};overflow:hidden;">'
        f'<img src="{uri}" alt="{html.escape(alt)}" '
        f'style="width:100%;height:100%;object-fit:contain;display:block;" />'
        f'</span>'
    )


def brand_logo_svg(size: int = 36, on_dark_magenta: bool = False, theme_mode: str = "light") -> str:
    """Render CapyGo brand mascot mark (backward-compatible wrapper)."""
    eff_size = max(int(size), 34)
    variant = "sidebar" if on_dark_magenta else "squircle"
    return capygo_logo_html(size=eff_size, variant=variant, theme_mode=theme_mode)


def sparkline_svg(direction: str = "up") -> str:
    """Render clean inline mini sparkline curve with stroke-draw animation for KPI cards."""
    if direction == "down":
        return (
            '<svg class="ml-spark-svg" aria-hidden="true" width="68" height="28" viewBox="0 0 68 28" fill="none">'
            '<path d="M2 7 C13 6, 19 15, 30 14 C41 13, 49 21, 62 21 L62 27 L2 27 Z" fill="#DC2626" fill-opacity="0.09"/>'
            '<path class="ml-spark-line" d="M2 7 C13 6, 19 15, 30 14 C41 13, 49 21, 62 21" stroke="#DC2626" stroke-width="1.85" stroke-linecap="round"/>'
            '<circle cx="62" cy="21" r="2.6" fill="#DC2626"/>'
            '</svg>'
        )
    return (
        '<svg class="ml-spark-svg" aria-hidden="true" width="68" height="28" viewBox="0 0 68 28" fill="none">'
        '<path d="M2 22 C13 20, 19 13, 30 15 C41 17, 49 9, 62 5 L62 27 L2 27 Z" fill="#059669" fill-opacity="0.10"/>'
        '<path class="ml-spark-line" d="M2 22 C13 20, 19 13, 30 15 C41 17, 49 9, 62 5" stroke="#059669" stroke-width="1.85" stroke-linecap="round"/>'
        '<circle cx="62" cy="5" r="2.6" fill="#059669"/>'
        '</svg>'
    )


def google_logo_svg(size: int = 20) -> str:
    """Authentic 4-color Google 'G' vector mark for Google Sign-In CTA."""
    return (
        f'<svg aria-hidden="true" width="{size}" height="{size}" viewBox="0 0 24 24" '
        f'xmlns="http://www.w3.org/2000/svg" style="display:block;flex-shrink:0;">'
        f'<path fill="#4285F4" d="M23.745 12.27c0-.79-.07-1.54-.19-2.27h-11.3v4.51h6.47c-.29 1.48-1.14 2.73-2.4 3.58v3h3.86c2.26-2.09 3.56-5.17 3.56-8.82Z"/>'
        f'<path fill="#34A853" d="M12.255 24c3.24 0 5.95-1.08 7.93-2.91l-3.86-3c-1.08.72-2.45 1.16-4.07 1.16-3.13 0-5.78-2.11-6.73-4.96h-3.98v3.09C3.515 21.3 7.565 24 12.255 24Z"/>'
        f'<path fill="#FBBC05" d="M5.525 14.29c-.25-.72-.38-1.49-.38-2.29s.14-1.57.38-2.29V6.62h-3.98a11.86 11.86 0 0 0 0 10.76l3.98-3.09Z"/>'
        f'<path fill="#EA4335" d="M12.255 4.75c1.77 0 3.35.61 4.6 1.8l3.42-3.42C18.205 1.19 15.495 0 12.255 0c-4.69 0-8.74 2.7-10.71 6.62l3.98 3.09c.95-2.85 3.6-4.96 6.73-4.96Z"/>'
        f'</svg>'
    )
