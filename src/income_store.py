"""Per-User Fixed Monthly Income Store & Net Fixed Cashflow Calculator (`fixed_incomes`).

Features:
- Additive SQLite table `fixed_incomes` strictly scoped by `user_id` (zero cross-user leakage).
- Validates non-empty name, `0 < amount <= 10,000,000,000`, and `1 <= pay_day <= 31`.
- Clamps `pay_day` safely on short months (Feb 28/29, Apr/Jun/Sep/Nov 30) via `calendar.monthrange`.
- Read-only P2 matching against `income` transactions in the active period (`received_this_period`)
  without ever mutating `transactions` or altering `src/analysis.py`.
"""

from __future__ import annotations

import calendar
from datetime import date, datetime
from pathlib import Path
import re
import sqlite3
from typing import Any

import pandas as pd

MAX_FIXED_INCOME_VND = 10_000_000_000.0


def _resolve_db(db_path: Path | None = None) -> Path:
    if db_path is not None:
        return db_path
    from src.data_processing import DEFAULT_DB_PATH

    return DEFAULT_DB_PATH


def ensure_income_schema(db_path: Path | None = None) -> None:
    """Idempotently create `fixed_incomes` table and index."""
    target_db = _resolve_db(db_path)
    target_db.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(target_db) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS fixed_incomes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                name TEXT NOT NULL,
                amount REAL NOT NULL CHECK(amount > 0),
                pay_day INTEGER NOT NULL DEFAULT 1 CHECK(pay_day BETWEEN 1 AND 31),
                category TEXT NOT NULL DEFAULT 'Income',
                note TEXT NOT NULL DEFAULT '',
                active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_fixed_incomes_user
            ON fixed_incomes(user_id, active)
            """
        )
        conn.commit()


def clamp_pay_day(year: int, month: int, pay_day: int) -> date:
    """Return valid calendar date in `(year, month)` clamping `pay_day` (`1..31`) to month's last day."""
    d_clamped = max(1, min(int(pay_day or 1), 31))
    last_day = calendar.monthrange(int(year), int(month))[1]
    return date(int(year), int(month), min(d_clamped, last_day))


def next_expected_pay_date(pay_day: int, ref_date: date | None = None) -> date:
    """Compute the next upcoming payday from `ref_date` (safe across Feb 28/29 & 30-day months)."""
    today = ref_date or date.today()
    this_month_date = clamp_pay_day(today.year, today.month, pay_day)
    if this_month_date >= today:
        return this_month_date
    ny, nm = (today.year + 1, 1) if today.month == 12 else (today.year, today.month + 1)
    return clamp_pay_day(ny, nm, pay_day)


def _validate_fixed_income_fields(
    name: str,
    amount: float,
    pay_day: int,
    note: str = "",
) -> tuple[str, float, int, str]:
    clean_name = re.sub(r"[\r\n\t]+", " ", str(name or "")).strip()
    if not clean_name:
        raise ValueError("Tên khoản thu cố định không được để trống.")
    clean_name = clean_name[:80]

    amt = float(amount)
    if amt <= 0 or amt > MAX_FIXED_INCOME_VND:
        raise ValueError("Số tiền thu cố định phải lớn hơn 0 đ và không vượt quá 10 tỷ đ.")

    pday = int(pay_day)
    if pday < 1 or pday > 31:
        raise ValueError("Ngày nhận dự kiến phải nằm trong khoảng từ 1 đến 31.")

    clean_note = re.sub(r"[\r\n\t]+", " ", str(note or "")).strip()[:160]
    return clean_name, round(amt, 2), pday, clean_note


def load_fixed_incomes(
    user_id: int,
    *,
    active_only: bool = True,
    db_path: Path | None = None,
) -> list[dict[str, Any]]:
    """Return fixed income entries strictly owned by `user_id`."""
    target_db = _resolve_db(db_path)
    ensure_income_schema(target_db)
    uid = int(user_id)

    sql = """
        SELECT id, user_id, name, amount, pay_day, category, note, active, created_at, updated_at
        FROM fixed_incomes
        WHERE user_id = ?
    """
    params: list[Any] = [uid]
    if active_only:
        sql += " AND active = 1"
    sql += " ORDER BY amount DESC, pay_day ASC, id ASC"

    with sqlite3.connect(target_db) as conn:
        rows = conn.execute(sql, tuple(params)).fetchall()

    items: list[dict[str, Any]] = []
    for r in rows:
        pday = int(r[4] or 1)
        items.append(
            {
                "id": int(r[0]),
                "user_id": int(r[1]),
                "name": str(r[2] or ""),
                "amount": float(r[3] or 0.0),
                "pay_day": pday,
                "category": str(r[5] or "Income"),
                "note": str(r[6] or ""),
                "active": bool(int(r[7] or 0)),
                "created_at": str(r[8] or ""),
                "updated_at": str(r[9] or ""),
                "next_pay_date": next_expected_pay_date(pday),
            }
        )
    return items


def insert_fixed_income(
    user_id: int,
    name: str,
    amount: float,
    pay_day: int = 1,
    note: str = "",
    category: str = "Income",
    db_path: Path | None = None,
) -> int:
    """Insert a validated fixed monthly income entry strictly for `user_id`."""
    clean_name, amt, pday, clean_note = _validate_fixed_income_fields(name, amount, pay_day, note)
    target_db = _resolve_db(db_path)
    ensure_income_schema(target_db)
    now_iso = datetime.now().isoformat(timespec="seconds")
    cat_str = str(category or "Income").strip() or "Income"

    with sqlite3.connect(target_db) as conn:
        cur = conn.execute(
            """
            INSERT INTO fixed_incomes
            (user_id, name, amount, pay_day, category, note, active, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, 1, ?, ?)
            """,
            (int(user_id), clean_name, amt, pday, cat_str, clean_note, now_iso, now_iso),
        )
        new_id = int(cur.lastrowid)
        conn.commit()
    return new_id


def update_fixed_income(
    income_id: int,
    user_id: int,
    name: str,
    amount: float,
    pay_day: int = 1,
    note: str = "",
    active: bool = True,
    db_path: Path | None = None,
) -> bool:
    """Update a fixed income entry strictly owned by `user_id`."""
    clean_name, amt, pday, clean_note = _validate_fixed_income_fields(name, amount, pay_day, note)
    target_db = _resolve_db(db_path)
    ensure_income_schema(target_db)
    now_iso = datetime.now().isoformat(timespec="seconds")

    with sqlite3.connect(target_db) as conn:
        cur = conn.execute(
            """
            UPDATE fixed_incomes
            SET name = ?, amount = ?, pay_day = ?, note = ?, active = ?, updated_at = ?
            WHERE id = ? AND user_id = ?
            """,
            (
                clean_name,
                amt,
                pday,
                clean_note,
                1 if active else 0,
                now_iso,
                int(income_id),
                int(user_id),
            ),
        )
        conn.commit()
        return cur.rowcount > 0


def delete_fixed_income(
    income_id: int,
    user_id: int,
    db_path: Path | None = None,
) -> bool:
    """Delete a fixed income entry strictly owned by `user_id`."""
    target_db = _resolve_db(db_path)
    ensure_income_schema(target_db)
    with sqlite3.connect(target_db) as conn:
        cur = conn.execute(
            "DELETE FROM fixed_incomes WHERE id = ? AND user_id = ?",
            (int(income_id), int(user_id)),
        )
        conn.commit()
        return cur.rowcount > 0


def _match_income_received_in_period(
    item: dict[str, Any],
    inc_df: pd.DataFrame,
    selected_month: str = "",
) -> bool:
    """Read-only heuristic matching whether `item` already appeared in `inc_df` (`type == 'income'`)."""
    if inc_df is None or inc_df.empty:
        return False

    target_amt = float(item.get("amount") or 0.0)
    if target_amt <= 0:
        return False
    pday = int(item.get("pay_day") or 1)
    raw_name = str(item.get("name") or "").strip().lower()
    tokens = [tok for tok in re.split(r"\W+", raw_name) if len(tok) >= 3]

    ym_match = re.match(r"^(\d{4})-(\d{2})$", str(selected_month or "").strip())

    for _, row in inc_df.iterrows():
        tx_amt = abs(float(row.get("amount") or 0.0))
        desc_blob = f"{row.get('description', '')} {row.get('transfer_memo', '')}".lower()
        amt_close = abs(tx_amt - target_amt) <= (target_amt * 0.12)

        # Match A: Name / keyword match + reasonable amount (>= 50% of expected)
        if raw_name and (raw_name in desc_blob or (tokens and all(t in desc_blob for t in tokens[:2]))):
            if tx_amt >= target_amt * 0.5:
                return True

        # Match B: Amount within ±12% AND date within ±6 days of clamped pay_day
        if amt_close:
            tx_dt = pd.to_datetime(row.get("date"), errors="coerce")
            if pd.notna(tx_dt):
                tx_d = tx_dt.date()
                exp_d = (
                    clamp_pay_day(int(ym_match.group(1)), int(ym_match.group(2)), pday)
                    if ym_match
                    else clamp_pay_day(tx_d.year, tx_d.month, pday)
                )
                if abs((tx_d - exp_d).days) <= 6:
                    return True
    return False


def compute_fixed_cashflow_summary(
    fixed_incomes: list[dict[str, Any]],
    recurring_monthly_expense: float,
    period_df: pd.DataFrame | None = None,
    selected_month: str = "",
) -> dict[str, Any]:
    """Compute monthly Fixed Income, Fixed Expense, Discretionary Net, Commitment Ratio, and P2 received flags."""
    active_items = [dict(it) for it in (fixed_incomes or []) if it.get("active", True)]

    inc_rows = pd.DataFrame()
    if period_df is not None and not period_df.empty and "type" in period_df.columns:
        inc_rows = period_df.loc[
            period_df["type"].astype(str).str.strip().str.lower() == "income"
        ].copy()

    enriched_items: list[dict[str, Any]] = []
    for it in active_items:
        it["received_this_period"] = _match_income_received_in_period(it, inc_rows, selected_month=selected_month)
        enriched_items.append(it)

    inc_total = round(sum(float(it.get("amount") or 0.0) for it in enriched_items), 2)
    exp_total = round(max(0.0, float(recurring_monthly_expense or 0.0)), 2)
    net_fixed = round(inc_total - exp_total, 2)

    if inc_total > 0:
        ratio_pct = round((exp_total / inc_total) * 100.0, 1)
        if ratio_pct < 50.0:
            band = "healthy"
        elif ratio_pct <= 80.0:
            band = "caution"
        else:
            band = "high"
    else:
        ratio_pct = None
        band = "none"

    return {
        "items": enriched_items,
        "count": len(enriched_items),
        "fixed_income_total": inc_total,
        "fixed_income_annual": round(inc_total * 12.0, 2),
        "fixed_expense_total": exp_total,
        "net_fixed_cashflow": net_fixed,
        "expense_to_income_pct": ratio_pct,
        "ratio_band": band,
    }
