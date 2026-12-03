"""Shared Vietnamese Currency, Date, Relative-Time & Plotly Axis Formatting Utilities.

Pure Python/Pandas helpers (zero Streamlit dependency) shared across both backend (`src/`)
and UI (`ui/`, `pages/`) so currency symbols (`đ`), compact units (`k`, `tr`, `tỷ`),
Unicode minus (`−`, U+2212), and Vietnamese dates (`DD/MM` vs `DD/MM/YYYY`) stay 100% consistent.
"""

from __future__ import annotations

import math
import re
from datetime import date, datetime, timedelta
from typing import Any, Sequence

import pandas as pd

UNICODE_MINUS = "\u2212"


def _fmt_vi_decimal_one(val: float) -> str:
    """Format a positive float to at most 1 decimal place using Vietnamese comma separator."""
    rounded = round(val, 1)
    if abs(rounded - round(rounded)) < 1e-9:
        return f"{int(round(rounded)):,}".replace(",", ".")
    int_part, dec_part = f"{rounded:.1f}".split(".")
    int_fmt = f"{int(int_part):,}".replace(",", ".")
    return f"{int_fmt},{dec_part}"


def _fmt_en_decimal_one(val: float) -> str:
    """Format a positive float to at most 1 decimal place using English dot separator."""
    rounded = round(val, 1)
    if abs(rounded - round(rounded)) < 1e-9:
        return f"{int(round(rounded)):,}"
    return f"{rounded:,.1f}"


def format_vnd_short(amount: float | int | None, show_sign: bool = False, lang: str = "vi") -> str:
    """Format VND concisely: `1,7 tr` / `1.7M`, `2 tr` / `2M`, `350k`, `1,2 tỷ` / `1.2B`, `0 đ`."""
    is_en = str(lang or "vi").strip().lower() == "en"
    if amount is None:
        return "0 đ"
    try:
        value = float(amount)
    except (TypeError, ValueError):
        return "0 đ"
    if math.isnan(value) or math.isinf(value):
        return "0 đ"

    rounded_int = int(round(value))
    if rounded_int == 0:
        return "0 đ"

    sign = ""
    if value < 0:
        sign = UNICODE_MINUS
    elif show_sign and value > 0:
        sign = "+"

    abs_val = abs(value)
    dec_fn = _fmt_en_decimal_one if is_en else _fmt_vi_decimal_one
    bil_u = "B" if is_en else " tỷ"
    mil_u = "M" if is_en else " tr"

    if abs_val >= 1_000_000_000:
        return f"{sign}{dec_fn(abs_val / 1_000_000_000.0)}{bil_u}"

    if abs_val >= 1_000_000:
        tr_round = round(abs_val / 1_000_000.0, 1)
        if tr_round >= 1000.0:
            return f"{sign}{dec_fn(abs_val / 1_000_000_000.0)}{bil_u}"
        return f"{sign}{dec_fn(abs_val / 1_000_000.0)}{mil_u}"

    if abs_val >= 1_000:
        if abs_val < 10_000:
            k_round = round(abs_val / 1_000.0, 1)
            return f"{sign}{dec_fn(k_round)}k"
        k_int = int(round(abs_val / 1_000.0))
        if k_int >= 1000:
            return f"{sign}1{mil_u}"
        return f"{sign}{k_int}k"

    return f"{sign}{int(round(abs_val))} đ"


def format_vnd(
    amount: float | int | None,
    show_sign: bool = False,
    compact: bool = False,
    lang: str = "vi",
) -> str:
    """Format full VND amount as `1.708.659 đ` (or delegate to `format_vnd_short` when `compact=True`)."""
    if amount is None:
        return "0 đ"
    try:
        value = float(amount)
    except (TypeError, ValueError):
        return "0 đ"
    if math.isnan(value) or math.isinf(value):
        return "0 đ"

    if compact:
        return format_vnd_short(value, show_sign=show_sign, lang=lang)

    rounded_int = int(round(value))
    if rounded_int == 0:
        return "0 đ"

    sign = ""
    if rounded_int < 0:
        sign = UNICODE_MINUS
    elif show_sign and rounded_int > 0:
        sign = "+"

    formatted = f"{abs(rounded_int):,}".replace(",", ".")
    return f"{sign}{formatted} đ"


def format_daily_rate(amount: float | int | None, lang: str = "vi") -> str:
    """Format daily rate cleanly without duplicate `đ` (e.g. `350k đ/ngày`, `0 đ/ngày`)."""
    short = format_vnd_short(amount, lang=lang)
    unit = "đ/ngày" if lang == "vi" else "VND/day"
    if short.endswith(" đ"):
        base = short[:-2].strip()
        return f"{base} {unit}"
    return f"{short} {unit}"


def format_budget_approx(amount: float | int | None, lang: str = "vi") -> str:
    """Format secondary budget line, e.g. `≈ 100 triệu đ / tháng` or `≈ 7.5M VND / month`."""
    is_en = str(lang or "vi").strip().lower() == "en"
    if amount is None:
        return "≈ 0 VND / month" if is_en else "≈ 0 đ / tháng"
    val = abs(float(amount))
    suffix = "VND / month" if is_en else "đ / tháng"
    dec_fn = _fmt_en_decimal_one if is_en else _fmt_vi_decimal_one
    if val >= 1_000_000_000:
        unit_b = "B" if is_en else " tỷ"
        return f"≈ {dec_fn(val / 1_000_000_000.0)}{unit_b} {suffix}"
    if val >= 1_000_000:
        unit_m = "M" if is_en else " triệu"
        return f"≈ {dec_fn(val / 1_000_000.0)}{unit_m} {suffix}"
    int_fmt = f"{int(round(val)):,}" if is_en else f"{int(round(val)):,}".replace(",", ".")
    return f"≈ {int_fmt} {suffix}"


def _coerce_to_date(d: Any) -> date | None:
    if d is None:
        return None
    if isinstance(d, pd.Timestamp):
        if pd.isna(d):
            return None
        return d.date()
    if isinstance(d, datetime):
        return d.date()
    if isinstance(d, date):
        return d
    s = str(d).strip()
    if not s:
        return None
    m_dmy = re.match(r"^(\d{1,2})[/-](\d{1,2})[/-](\d{4})", s)
    if m_dmy:
        try:
            return date(int(m_dmy.group(3)), int(m_dmy.group(2)), int(m_dmy.group(1)))
        except ValueError:
            return None
    try:
        ts = pd.Timestamp(s)
        return None if pd.isna(ts) else ts.date()
    except Exception:
        return None


def format_date(d: Any, ref_year: int | None = None) -> str:
    """Format date as `29/11` when in the current year, or `29/11/2025` when in another year."""
    dt = _coerce_to_date(d)
    if dt is None:
        return ""
    cur_year = int(ref_year) if ref_year is not None else date.today().year
    if dt.year == cur_year:
        return f"{dt.day:02d}/{dt.month:02d}"
    return f"{dt.day:02d}/{dt.month:02d}/{dt.year:04d}"


def format_date_full(d: Any) -> str:
    """Format explicit full calendar date `DD/MM/YYYY` where year clarity is always needed."""
    dt = _coerce_to_date(d)
    if dt is None:
        return ""
    return f"{dt.day:02d}/{dt.month:02d}/{dt.year:04d}"


def format_relative_time_vi(ts: Any, now: datetime | None = None, lang: str = "vi") -> str:
    """Format an ISO timestamp into relative Vietnamese time: `vừa xong`, `N phút trước`, `N giờ trước`, `hôm qua`."""
    if ts is None:
        return "vừa xong" if lang == "vi" else "just now"
    raw = str(ts).strip()
    if not raw:
        return "vừa xong" if lang == "vi" else "just now"

    parsed: datetime | None = None
    if isinstance(ts, datetime):
        parsed = ts
    else:
        try:
            parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        except Exception:
            try:
                p_ts = pd.Timestamp(raw)
                if not pd.isna(p_ts):
                    parsed = p_ts.to_pydatetime()
            except Exception:
                parsed = None

    if parsed is None:
        return "vừa xong" if lang == "vi" else "just now"

    ref_now = now or datetime.now(parsed.tzinfo)
    if parsed.tzinfo is not None and ref_now.tzinfo is None:
        parsed = parsed.replace(tzinfo=None)
    elif parsed.tzinfo is None and ref_now.tzinfo is not None:
        ref_now = ref_now.replace(tzinfo=None)

    diff_sec = max(0.0, (ref_now - parsed).total_seconds())
    day_gap = (ref_now.date() - parsed.date()).days

    if diff_sec < 60:
        return "vừa xong" if lang == "vi" else "just now"
    if diff_sec < 3600:
        mins = max(1, int(diff_sec // 60))
        return f"{mins} phút trước" if lang == "vi" else f"{mins}m ago"
    if day_gap == 0 or (day_gap == 1 and diff_sec < 6 * 3600):
        hrs = max(1, int(diff_sec // 3600))
        return f"{hrs} giờ trước" if lang == "vi" else f"{hrs}h ago"
    if day_gap == 1 or diff_sec < 48 * 3600:
        return "hôm qua" if lang == "vi" else "yesterday"
    days = max(2, day_gap)
    return f"{days} ngày trước" if lang == "vi" else f"{days}d ago"


def compute_vnd_ticks(
    values: Sequence[float | int],
    include_zero: bool = True,
    target_ticks: int = 5,
    lang: str = "vi",
) -> tuple[list[float], list[str]]:
    """Compute clean numeric `tickvals` and `format_vnd_short` `ticktext` for Plotly axes."""
    is_en = str(lang or "vi").strip().lower() == "en"
    clean: list[float] = []
    for v in values:
        try:
            fv = float(v)
            if not math.isnan(fv) and not math.isinf(fv):
                clean.append(fv)
        except (TypeError, ValueError):
            continue

    if not clean:
        return [0.0], ["0 đ"]

    lo = min(clean)
    hi = max(clean)
    if include_zero:
        lo = min(lo, 0.0)
        hi = max(hi, 0.0)

    if abs(hi - lo) < 1e-6:
        if abs(hi) < 1e-6:
            return [0.0, 1_000_000.0], ["0 đ", "1M" if is_en else "1 tr"]
        pad = max(abs(hi) * 0.25, 100_000.0)
        lo -= pad
        hi += pad

    raw_step = (hi - lo) / max(target_ticks - 1, 2)
    mag = 10.0 ** math.floor(math.log10(max(raw_step, 1.0)))
    norm = raw_step / mag
    if norm <= 1.0:
        nice_mult = 1.0
    elif norm <= 2.0:
        nice_mult = 2.0
    elif norm <= 2.5:
        nice_mult = 2.5
    elif norm <= 5.0:
        nice_mult = 5.0
    else:
        nice_mult = 10.0
    step = max(nice_mult * mag, 1_000.0)

    start_idx = int(math.floor(lo / step))
    end_idx = int(math.ceil(hi / step))
    tick_vals = [round(i * step, 2) for i in range(start_idx, end_idx + 1)]
    if include_zero and 0.0 not in tick_vals and lo <= 0.0 <= hi:
        tick_vals = sorted(set(tick_vals + [0.0]))

    tick_text = [format_vnd_short(tv, lang=lang) for tv in tick_vals]
    return tick_vals, tick_text


def compute_date_ticks(
    dates: Sequence[Any],
    max_ticks: int = 7,
    ref_year: int | None = None,
) -> tuple[list[pd.Timestamp], list[str]]:
    """Compute evenly spaced Plotly date `tickvals` and Vietnamese `format_date` `ticktext` (never `Nov 29`)."""
    parsed: list[pd.Timestamp] = []
    for item in dates:
        dt = _coerce_to_date(item)
        if dt is not None:
            parsed.append(pd.Timestamp(dt))

    unique_sorted = sorted(set(parsed))
    if not unique_sorted:
        return [], []
    if len(unique_sorted) <= max_ticks:
        chosen = unique_sorted
    else:
        indices = [round(i * (len(unique_sorted) - 1) / (max_ticks - 1)) for i in range(max_ticks)]
        chosen = sorted({unique_sorted[idx] for idx in indices})

    labels = [format_date(ts, ref_year=ref_year) for ts in chosen]
    return chosen, labels


def format_year_month_short(ym: str, lang: str = "vi") -> str:
    """Format `2026-11` for compact chart axes (`T11/2026` in VI, `11/2026` in EN)."""
    s = str(ym or "").strip()
    parts = s.split("-")
    if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit():
        return f"T{int(parts[1]):02d}/{parts[0]}" if lang == "vi" else f"{int(parts[1]):02d}/{parts[0]}"
    return s
