"""Data Processing & Multi-User SQLite Persistence Layer (MoneyLens AI).

Stores per-user transactions (supporting Quick Text, Bill OCR, Bank Transfer Sync, and Demo seed),
user accounts, transfer memos, AI notes, and budget preferences in `data/moneylens.db`.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import re
import secrets
import sqlite3
import uuid
from datetime import date, datetime
from pathlib import Path
from typing import Any

from cryptography.fernet import Fernet
import numpy as np
import pandas as pd

REQUIRED_COLUMNS = ["date", "description", "amount", "type", "category"]
CANONICAL_EXPENSE_CATEGORIES = ["Food", "Shopping", "Transport", "Bills", "Entertainment", "Other"]

CATEGORY_ALIASES: dict[str, str] = {
    "food": "Food",
    "ăn uống": "Food",
    "an uong": "Food",
    "dining": "Food",
    "coffee": "Food",
    "shopping": "Shopping",
    "mua sắm": "Shopping",
    "mua sam": "Shopping",
    "transport": "Transport",
    "di chuyển": "Transport",
    "di chuyen": "Transport",
    "travel": "Transport",
    "bills": "Bills",
    "hóa đơn": "Bills",
    "hoa don": "Bills",
    "utilities": "Bills",
    "rent": "Bills",
    "entertainment": "Entertainment",
    "giải trí": "Entertainment",
    "giai tri": "Entertainment",
    "subscription": "Entertainment",
    "other": "Other",
    "khác": "Other",
    "khac": "Other",
    "education": "Other",
    "health": "Other",
    "income": "Income",
    "thu nhập": "Income",
    "thu nhap": "Income",
}

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH = Path(os.getenv("MONEYLENS_DB_PATH") or (PROJECT_ROOT / "data" / "moneylens.db"))
SEED_DATA_PATH = PROJECT_ROOT / "data" / "sample_transactions.csv"
FERNET_KEY_PATH = PROJECT_ROOT / "data" / ".email_sync.key"
MAX_BILL_IMAGE_BYTES = 8 * 1024 * 1024


def is_dev_mode() -> bool:
    """Return True strictly when `MONEYLENS_DEV=1` is set in the environment (default OFF)."""
    return os.getenv("MONEYLENS_DEV", "0").strip() == "1"


def _get_shared_fernet() -> Fernet:
    FERNET_KEY_PATH.parent.mkdir(parents=True, exist_ok=True)
    if FERNET_KEY_PATH.exists():
        key = FERNET_KEY_PATH.read_bytes().strip()
    else:
        key = Fernet.generate_key()
        FERNET_KEY_PATH.write_bytes(key)
    return Fernet(key)


def encrypt_secret(raw_secret: str) -> str:
    """Encrypt sensitive credentials (Email App Password, per-user AI API Key) via local Fernet."""
    clean = str(raw_secret or "").strip()
    if not clean:
        return ""
    return _get_shared_fernet().encrypt(clean.encode("utf-8")).decode("utf-8")


def decrypt_secret(enc_secret: str) -> str:
    """Decrypt a Fernet-encrypted secret safely without raising or logging plaintext."""
    if not enc_secret:
        return ""
    try:
        return _get_shared_fernet().decrypt(str(enc_secret).encode("utf-8")).decode("utf-8")
    except Exception:
        return ""


def normalize_category_value(raw_cat: Any, tx_type: str) -> str:
    """Normalize a raw category cell to a canonical group or empty string."""
    if tx_type == "income":
        return "Income"
    if raw_cat is None or (isinstance(raw_cat, float) and np.isnan(raw_cat)):
        return ""
    cleaned = str(raw_cat).strip()
    if not cleaned or cleaned.lower() in {"nan", "none", "null", "n/a", "-"}:
        return ""
    return CATEGORY_ALIASES.get(
        cleaned.lower(),
        cleaned if cleaned in CANONICAL_EXPENSE_CATEGORIES else "Other",
    )


def parse_csv_source(file_source: Any) -> tuple[pd.DataFrame | None, str | None]:
    """Read internal seed CSV or DataFrame safely across encodings."""
    try:
        if isinstance(file_source, pd.DataFrame):
            return file_source.copy(), None
        if isinstance(file_source, (str, Path)):
            raw_bytes = Path(file_source).read_bytes()
        elif hasattr(file_source, "getvalue"):
            raw_bytes = file_source.getvalue()
        else:
            raw_bytes = file_source.read()

        if isinstance(raw_bytes, bytes):
            decoded = None
            for enc in ("utf-8-sig", "utf-8", "cp1258", "latin1"):
                try:
                    decoded = raw_bytes.decode(enc)
                    break
                except UnicodeDecodeError:
                    continue
            if decoded is None:
                return None, "Không thể giải mã dữ liệu."
            return pd.read_csv(io.StringIO(decoded), dtype={"category": str}), None
        return pd.read_csv(io.StringIO(str(raw_bytes)), dtype={"category": str}), None
    except Exception as exc:
        return None, f"Lỗi đọc dữ liệu: {exc}"


def clean_transactions(df: pd.DataFrame) -> pd.DataFrame:
    """Validate and clean a transaction DataFrame adhering strictly to the 5-column core schema."""
    cleaned = df.copy()
    cleaned.columns = [str(c).strip().lower() for c in cleaned.columns]

    missing = [c for c in REQUIRED_COLUMNS if c not in cleaned.columns]
    if missing:
        raise ValueError(f"Thiếu cột bắt buộc: {', '.join(missing)}.")

    extra_cols = [c for c in ("id", "source_type", "transfer_memo", "ai_note", "category_confidence") if c in cleaned.columns]
    cleaned = cleaned[REQUIRED_COLUMNS + extra_cols].copy()
    cleaned["date"] = pd.to_datetime(cleaned["date"], errors="coerce")
    cleaned["description"] = cleaned["description"].fillna("").astype(str).str.strip()

    amt_str = (
        cleaned["amount"]
        .astype(str)
        .str.replace("₫", "", regex=False)
        .str.replace("vnd", "", case=False, regex=False)
        .str.replace(" ", "", regex=False)
        .str.replace(",", "", regex=False)
    )
    cleaned["amount"] = pd.to_numeric(amt_str, errors="coerce")
    cleaned["type"] = cleaned["type"].fillna("").astype(str).str.strip().str.lower()

    valid_mask = (
        cleaned["date"].notna()
        & cleaned["amount"].notna()
        & (cleaned["amount"] != 0)
        & cleaned["type"].isin(["income", "expense"])
        & (cleaned["description"] != "")
    )
    dropped_rows = int((~valid_mask).sum())
    cleaned = cleaned.loc[valid_mask].copy()
    if cleaned.empty:
        raise ValueError("Không có giao dịch hợp lệ.")

    neg_count = int((cleaned["amount"] < 0).sum())
    cleaned["amount"] = cleaned["amount"].abs().astype(float)
    cleaned["category"] = [
        normalize_category_value(cat, tx_type)
        for cat, tx_type in zip(cleaned["category"], cleaned["type"])
    ]
    cleaned["is_auto_categorized"] = cleaned["category"] == ""
    if "source_type" not in cleaned.columns:
        cleaned["source_type"] = "bank_sync"
    if "transfer_memo" not in cleaned.columns:
        cleaned["transfer_memo"] = ""
    if "ai_note" not in cleaned.columns:
        cleaned["ai_note"] = ""

    cleaned["signed_amount"] = np.where(cleaned["type"] == "income", cleaned["amount"], -cleaned["amount"])
    cleaned["year_month"] = cleaned["date"].dt.strftime("%Y-%m")
    cleaned = cleaned.sort_values("date").reset_index(drop=True)
    cleaned.attrs["dropped_rows"] = dropped_rows
    cleaned.attrs["normalized_negative_rows"] = neg_count
    return cleaned


# ---------------------------------------------------------------------------
# Multi-User SQLite Persistence (`data/moneylens.db`)
# ---------------------------------------------------------------------------
def _ensure_column(conn: sqlite3.Connection, table: str, col_name: str, col_def: str) -> None:
    cols = {row[1] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}
    if col_name not in cols:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {col_name} {col_def}")


def init_db(db_path: Path = DEFAULT_DB_PATH) -> Path:
    """Initialize/migrate SQLite tables for multi-user Google/Email accounts, transactions & live webhooks."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                email TEXT UNIQUE NOT NULL,
                full_name TEXT NOT NULL DEFAULT '',
                password_hash TEXT NOT NULL DEFAULT '',
                salt TEXT NOT NULL DEFAULT '',
                plan TEXT NOT NULL DEFAULT 'Personal',
                monthly_budget REAL NOT NULL DEFAULT 8000000,
                auth_provider TEXT NOT NULL DEFAULT 'google',
                google_sub TEXT NOT NULL DEFAULT '',
                avatar_url TEXT NOT NULL DEFAULT '',
                occupation TEXT NOT NULL DEFAULT '',
                monthly_income REAL NOT NULL DEFAULT 0,
                financial_goal TEXT NOT NULL DEFAULT '',
                preferred_banks TEXT NOT NULL DEFAULT '',
                onboarding_completed INTEGER NOT NULL DEFAULT 0,
                webhook_token TEXT NOT NULL DEFAULT '',
                webhook_secret TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS transactions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL DEFAULT 1,
                date TEXT NOT NULL,
                description TEXT NOT NULL,
                amount REAL NOT NULL,
                type TEXT NOT NULL CHECK(type IN ('income', 'expense')),
                category TEXT NOT NULL,
                is_auto_categorized INTEGER NOT NULL DEFAULT 0,
                category_confidence REAL NOT NULL DEFAULT 1.0,
                source_type TEXT NOT NULL DEFAULT 'bank_sync',
                transfer_memo TEXT NOT NULL DEFAULT '',
                ai_note TEXT NOT NULL DEFAULT '',
                external_ref TEXT NOT NULL DEFAULT '',
                tx_timestamp TEXT NOT NULL DEFAULT '',
                counterparty TEXT NOT NULL DEFAULT '',
                bill_image_path TEXT NOT NULL DEFAULT '',
                source_name TEXT NOT NULL DEFAULT 'moneylens',
                created_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS webhook_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                provider TEXT NOT NULL,
                status TEXT NOT NULL,
                tx_id INTEGER,
                summary TEXT NOT NULL,
                amount REAL NOT NULL DEFAULT 0,
                tx_type TEXT NOT NULL DEFAULT 'expense',
                received_at TEXT NOT NULL
            )
            """
        )

        # Safe migrations for pre-existing databases
        _ensure_column(conn, "users", "auth_provider", "TEXT NOT NULL DEFAULT 'password'")
        _ensure_column(conn, "users", "google_sub", "TEXT NOT NULL DEFAULT ''")
        _ensure_column(conn, "users", "avatar_url", "TEXT NOT NULL DEFAULT ''")
        _ensure_column(conn, "users", "occupation", "TEXT NOT NULL DEFAULT ''")
        _ensure_column(conn, "users", "monthly_income", "REAL NOT NULL DEFAULT 0")
        _ensure_column(conn, "users", "financial_goal", "TEXT NOT NULL DEFAULT ''")
        _ensure_column(conn, "users", "preferred_banks", "TEXT NOT NULL DEFAULT ''")
        _ensure_column(conn, "users", "onboarding_completed", "INTEGER NOT NULL DEFAULT 1")
        _ensure_column(conn, "users", "webhook_token", "TEXT NOT NULL DEFAULT ''")
        _ensure_column(conn, "users", "webhook_secret", "TEXT NOT NULL DEFAULT ''")

        _ensure_column(conn, "transactions", "user_id", "INTEGER NOT NULL DEFAULT 1")
        _ensure_column(conn, "transactions", "source_type", "TEXT NOT NULL DEFAULT 'bank_sync'")
        _ensure_column(conn, "transactions", "transfer_memo", "TEXT NOT NULL DEFAULT ''")
        _ensure_column(conn, "transactions", "ai_note", "TEXT NOT NULL DEFAULT ''")
        _ensure_column(conn, "transactions", "external_ref", "TEXT NOT NULL DEFAULT ''")
        _ensure_column(conn, "transactions", "tx_timestamp", "TEXT NOT NULL DEFAULT ''")
        _ensure_column(conn, "transactions", "counterparty", "TEXT NOT NULL DEFAULT ''")
        _ensure_column(conn, "transactions", "bill_image_path", "TEXT NOT NULL DEFAULT ''")

        # Partial unique index: enforces atomicity ONLY on non-empty sync keys (manual entries with '' are never blocked!)
        conn.execute(
            """
            DELETE FROM transactions
            WHERE external_ref != ''
              AND id NOT IN (
                  SELECT MIN(id) FROM transactions WHERE external_ref != '' GROUP BY user_id, external_ref
              )
            """
        )
        conn.execute(
            """
            CREATE UNIQUE INDEX IF NOT EXISTS idx_transactions_user_extref_unique
            ON transactions (user_id, external_ref)
            WHERE external_ref != ''
            """
        )

        # Backfill missing webhook tokens for any existing users
        missing_tok_rows = conn.execute(
            "SELECT id FROM users WHERE webhook_token IS NULL OR webhook_token = ''"
        ).fetchall()
        for (uid,) in missing_tok_rows:
            tok = f"ml_{secrets.token_urlsafe(16)}"
            conn.execute("UPDATE users SET webhook_token = ? WHERE id = ?", (tok, int(uid)))

        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS app_settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS user_sessions (
                token TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS fixed_expenses (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                name TEXT NOT NULL,
                amount REAL NOT NULL,
                category TEXT NOT NULL DEFAULT 'Bills',
                due_day INTEGER NOT NULL DEFAULT 1,
                note TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS email_sync_configs (
                user_id INTEGER PRIMARY KEY,
                email_address TEXT NOT NULL DEFAULT '',
                app_password_enc TEXT NOT NULL DEFAULT '',
                imap_host TEXT NOT NULL DEFAULT 'imap.gmail.com',
                imap_port INTEGER NOT NULL DEFAULT 993,
                enabled INTEGER NOT NULL DEFAULT 0,
                last_uid INTEGER NOT NULL DEFAULT 0,
                last_checked_at TEXT NOT NULL DEFAULT '',
                last_status TEXT NOT NULL DEFAULT '',
                last_error TEXT NOT NULL DEFAULT '',
                synced_count INTEGER NOT NULL DEFAULT 0,
                updated_at TEXT NOT NULL
            )
            """
        )
        conn.commit()
    from src.auth import ensure_auth_schema
    from src.avatar_store import ensure_avatar_schema
    from src.chat_store import ensure_chat_schema
    from src.income_store import ensure_income_schema

    ensure_auth_schema(db_path)
    ensure_avatar_schema(db_path)
    ensure_chat_schema(db_path)
    ensure_income_schema(db_path)
    return db_path


def save_transactions_to_db(
    df: pd.DataFrame,
    source_name: str = "moneylens",
    user_id: int = 1,
    db_path: Path = DEFAULT_DB_PATH,
) -> int:
    """Replace active user's transactions snapshot in SQLite."""
    init_db(db_path)
    now_iso = datetime.now().isoformat(timespec="seconds")
    rows = []
    for _, r in df.iterrows():
        dt_str = pd.Timestamp(r["date"]).strftime("%Y-%m-%d")
        rows.append(
            (
                int(user_id),
                dt_str,
                str(r["description"]),
                float(r["amount"]),
                str(r["type"]),
                str(r["category"]),
                1 if bool(r.get("is_auto_categorized", False)) else 0,
                float(r.get("category_confidence", 1.0)),
                str(r.get("source_type", "bank_sync")),
                str(r.get("transfer_memo", "")),
                str(r.get("ai_note", "")),
                source_name,
                now_iso,
            )
        )

    with sqlite3.connect(db_path) as conn:
        conn.execute("DELETE FROM transactions WHERE user_id = ?", (int(user_id),))
        conn.executemany(
            """
            INSERT INTO transactions
            (user_id, date, description, amount, type, category, is_auto_categorized,
             category_confidence, source_type, transfer_memo, ai_note, source_name, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            rows,
        )
        conn.commit()
    return len(rows)


def _norm_dedup_text(val: Any) -> str:
    return re.sub(r"\s+", " ", str(val or "").strip().lower())


def build_transaction_unique_key(
    user_id: int,
    date_str: str,
    amount: float,
    tx_type: str,
    transfer_memo: str = "",
    tx_timestamp: str = "",
    counterparty: str = "",
    reference_code: str = "",
    provider: str = "",
) -> str:
    """Build canonical deduplication key following strict 2-tier priority:

    Priority 1: Official Transaction ID / Reference Code (`ref:<provider>:<ref_code>`).
    Priority 2: Composite SHA-256 fingerprint (`fp:<sha256>`) over ALL 5 fields:
        exact timestamp + direction (IN/OUT) + amount + transfer memo + counterparty/account.
    If ANY single field differs, a distinct key is produced so valid new transactions are NEVER skipped.
    """
    ref_raw = re.sub(r"\s+", "", str(reference_code or "").strip()).upper()
    if ref_raw and len(ref_raw) >= 4:
        prov_clean = re.sub(r"[^a-z0-9]+", "_", str(provider or "tx").strip().lower()).strip("_") or "tx"
        return f"ref:{prov_clean}:{ref_raw[:96]}"

    ts_clean = str(tx_timestamp or "").strip()
    if not ts_clean:
        try:
            ts_clean = pd.Timestamp(date_str).strftime("%Y-%m-%d")
        except Exception:
            ts_clean = str(date_str or "").strip()
    direction = "IN" if str(tx_type or "").strip().lower() in {"income", "in", "credit", "+"} else "OUT"
    amt_int = int(round(abs(float(amount))))
    memo_norm = _norm_dedup_text(transfer_memo)
    cp_norm = _norm_dedup_text(counterparty)

    composite = f"{int(user_id)}|{ts_clean}|{direction}|{amt_int}|{memo_norm}|{cp_norm}"
    return "fp:" + hashlib.sha256(composite.encode("utf-8")).hexdigest()


def save_user_bill_image(
    user_id: int,
    image_bytes: bytes,
    db_path: Path | None = None,
) -> tuple[str, str | None]:
    """Validate, EXIF-normalize, compress, and store a scanned receipt image under `<data>/bill_images/<user_id>/<uuid>.jpg`.

    Uses a random UUID filename (never user-supplied filename) to prevent path traversal.
    Returns `(relative_posix_path, error_message)`.
    """
    target_db = db_path or DEFAULT_DB_PATH
    if not image_bytes:
        return "", "Dữ liệu ảnh trống."
    if len(image_bytes) > MAX_BILL_IMAGE_BYTES:
        return "", "Kích thước ảnh vượt quá giới hạn 8MB."

    try:
        from PIL import Image, ImageOps

        img = Image.open(io.BytesIO(image_bytes))
        fmt = (img.format or "").upper()
        if fmt not in {"JPEG", "JPG", "PNG", "WEBP", "MPO"}:
            return "", "Định dạng ảnh không hỗ trợ (chỉ nhận PNG, JPG, JPEG, WEBP)."
        img = ImageOps.exif_transpose(img)
        if img.mode != "RGB":
            img = img.convert("RGB")
        max_side = 1600
        if max(img.size) > max_side:
            img.thumbnail((max_side, max_side))

        data_root = target_db.resolve().parent
        user_dir = (data_root / "bill_images" / str(int(user_id))).resolve()
        user_dir.mkdir(parents=True, exist_ok=True)
        fname = f"{uuid.uuid4().hex}.jpg"
        dest = (user_dir / fname).resolve()
        if not dest.is_relative_to(user_dir):
            return "", "Đường dẫn lưu ảnh không hợp lệ."

        img.save(dest, format="JPEG", quality=90, optimize=True)
        return f"bill_images/{int(user_id)}/{fname}", None
    except Exception as exc:
        return "", f"Không thể xử lý tệp ảnh: {exc}"


def resolve_user_bill_image_path(
    user_id: int,
    rel_path: str,
    db_path: Path | None = None,
) -> Path | None:
    """Resolve and strictly verify that `rel_path` belongs to `user_id` and exists on disk."""
    target_db = db_path or DEFAULT_DB_PATH
    raw = str(rel_path or "").strip().replace("\\", "/")
    if not raw or ".." in raw or raw.startswith("/"):
        return None
    expected_prefix = f"bill_images/{int(user_id)}/"
    if not raw.startswith(expected_prefix):
        return None
    data_root = target_db.resolve().parent
    user_dir = (data_root / "bill_images" / str(int(user_id))).resolve()
    cand = (data_root / raw).resolve()
    try:
        if cand.is_relative_to(user_dir) and cand.is_file():
            return cand
    except Exception:
        return None
    return None


def can_view_bill_for_row(
    row: Any,
    user_id: int,
    db_path: Path | None = None,
) -> bool:
    """Return True strictly when a transaction came from `bill_ocr` AND has a valid saved bill image."""
    target_db = db_path or DEFAULT_DB_PATH
    src = str(row.get("source_type", "") if hasattr(row, "get") else getattr(row, "source_type", ""))
    if src != "bill_ocr":
        return False
    bpath = str((row.get("bill_image_path", "") if hasattr(row, "get") else getattr(row, "bill_image_path", "")) or "").strip()
    if not bpath:
        return False
    return resolve_user_bill_image_path(user_id=user_id, rel_path=bpath, db_path=target_db) is not None


def _unlink_bill_image_safe(user_id: int, rel_path: str, db_path: Path | None = None) -> bool:
    target_db = db_path or DEFAULT_DB_PATH
    resolved = resolve_user_bill_image_path(user_id=user_id, rel_path=rel_path, db_path=target_db)
    if resolved is not None:
        try:
            resolved.unlink(missing_ok=True)
            return True
        except OSError:
            return False
    return False


def _normalize_iso_date_str(date_val: Any) -> str:
    """Safely normalize `date`/`datetime`/ISO `'YYYY-MM-DD'` or Vietnamese `'DD/MM/YYYY'` to `'YYYY-MM-DD'`.

    Prevents `pd.Timestamp('08/11/2026')` from swapping Vietnamese day/month into August 11.
    """
    if isinstance(date_val, (datetime, pd.Timestamp)):
        return pd.Timestamp(date_val).strftime("%Y-%m-%d")
    if isinstance(date_val, date):
        return date_val.strftime("%Y-%m-%d")

    s = str(date_val or "").strip()
    if not s:
        return date.today().strftime("%Y-%m-%d")

    m_iso = re.match(r"^(\d{4})[/-](\d{1,2})[/-](\d{1,2})", s)
    if m_iso:
        y, mo, d = int(m_iso.group(1)), int(m_iso.group(2)), int(m_iso.group(3))
        try:
            return date(y, mo, d).strftime("%Y-%m-%d")
        except ValueError:
            pass

    m_vn = re.match(r"^(\d{1,2})[/-](\d{1,2})[/-](\d{4})", s)
    if m_vn:
        d, mo, y = int(m_vn.group(1)), int(m_vn.group(2)), int(m_vn.group(3))
        try:
            return date(y, mo, d).strftime("%Y-%m-%d")
        except ValueError:
            pass

    try:
        return pd.Timestamp(s).strftime("%Y-%m-%d")
    except Exception:
        return date.today().strftime("%Y-%m-%d")


def insert_transaction(
    user_id: int,
    date_str: str | date,
    description: str,
    amount: float,
    tx_type: str,
    category: str,
    is_auto_categorized: bool = True,
    category_confidence: float = 0.95,
    source_type: str = "quick_text",
    transfer_memo: str = "",
    ai_note: str = "",
    external_ref: str = "",
    tx_timestamp: str = "",
    counterparty: str = "",
    bill_image_path: str = "",
    db_path: Path = DEFAULT_DB_PATH,
) -> int:
    """Insert one newly captured transaction (Quick Text / Bill OCR / Bank Sync / Webhook) into SQLite."""
    init_db(db_path)
    now_iso = datetime.now().isoformat(timespec="seconds")
    iso_date = _normalize_iso_date_str(date_str)
    clean_desc = str(description or "").strip() or ("Hóa đơn quét AI" if source_type == "bill_ocr" else "Giao dịch")
    safe_bill_path = str(bill_image_path or "").strip() if str(source_type) == "bill_ocr" else ""
    with sqlite3.connect(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO transactions
            (user_id, date, description, amount, type, category, is_auto_categorized,
             category_confidence, source_type, transfer_memo, ai_note, external_ref,
             tx_timestamp, counterparty, bill_image_path, source_name, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                int(user_id),
                iso_date,
                clean_desc,
                abs(float(amount)),
                "income" if tx_type == "income" else "expense",
                str(category or "Other"),
                1 if is_auto_categorized else 0,
                float(category_confidence),
                str(source_type),
                str(transfer_memo or ""),
                str(ai_note or ""),
                str(external_ref or "").strip(),
                str(tx_timestamp or "").strip(),
                str(counterparty or "").strip(),
                safe_bill_path,
                source_type,
                now_iso,
            ),
        )
        conn.commit()
        return int(cur.lastrowid)


def find_active_transaction_by_refs(
    user_id: int,
    candidate_refs: list[str],
    db_path: Path = DEFAULT_DB_PATH,
) -> int | None:
    """Check strictly against ACTIVE rows in `transactions` whether any candidate ref already exists.

    If a user deletes a synced transaction from `transactions`, this immediately returns None so
    the next Bank Sync preview scan re-discovers it cleanly.
    """
    clean_refs = list(dict.fromkeys(str(r or "").strip() for r in candidate_refs if str(r or "").strip()))
    if not clean_refs:
        return None
    init_db(db_path)
    placeholders = ",".join("?" for _ in clean_refs)
    with sqlite3.connect(db_path) as conn:
        row = conn.execute(
            f"SELECT id FROM transactions WHERE user_id = ? AND external_ref IN ({placeholders}) LIMIT 1",
            [int(user_id), *clean_refs],
        ).fetchone()
    return int(row[0]) if row else None


def insert_transaction_dedup(
    user_id: int,
    date_str: str,
    description: str,
    amount: float,
    tx_type: str,
    category: str,
    is_auto_categorized: bool = True,
    category_confidence: float = 0.95,
    source_type: str = "sepay_webhook",
    transfer_memo: str = "",
    ai_note: str = "",
    external_ref: str = "",
    tx_timestamp: str = "",
    counterparty: str = "",
    reference_code: str = "",
    provider: str = "",
    legacy_refs: list[str] | None = None,
    db_path: Path = DEFAULT_DB_PATH,
) -> tuple[int, bool]:
    """Insert a synced transaction with strict 2-tier deduplication & DB-level atomic uniqueness.

    Returns `(tx_id, is_duplicate)`.
    """
    init_db(db_path)
    ref_clean = str(external_ref or "").strip()
    if not ref_clean:
        ref_clean = build_transaction_unique_key(
            user_id=user_id,
            date_str=date_str,
            amount=amount,
            tx_type=tx_type,
            transfer_memo=transfer_memo,
            tx_timestamp=tx_timestamp,
            counterparty=counterparty,
            reference_code=reference_code,
            provider=provider or source_type,
        )

    candidate_refs = [ref_clean] + [str(r).strip() for r in (legacy_refs or []) if str(r or "").strip()]
    unique_candidates = list(dict.fromkeys(candidate_refs))

    with sqlite3.connect(db_path) as conn:
        placeholders = ",".join("?" for _ in unique_candidates)
        existing = conn.execute(
            f"SELECT id, external_ref FROM transactions WHERE user_id = ? AND external_ref IN ({placeholders}) LIMIT 1",
            [int(user_id), *unique_candidates],
        ).fetchone()
        if existing:
            ex_id, ex_ref = int(existing[0]), str(existing[1] or "")
            # Upgrade matched legacy key cleanly to the new canonical key so future rescans match directly
            if ex_ref != ref_clean:
                try:
                    conn.execute(
                        "UPDATE transactions SET external_ref = ?, tx_timestamp = CASE WHEN tx_timestamp='' THEN ? ELSE tx_timestamp END, counterparty = CASE WHEN counterparty='' THEN ? ELSE counterparty END WHERE id = ?",
                        (ref_clean, str(tx_timestamp).strip(), str(counterparty).strip(), ex_id),
                    )
                    conn.commit()
                except sqlite3.IntegrityError:
                    pass
            return ex_id, True

    try:
        tx_id = insert_transaction(
            user_id=user_id,
            date_str=date_str,
            description=description,
            amount=amount,
            tx_type=tx_type,
            category=category,
            is_auto_categorized=is_auto_categorized,
            category_confidence=category_confidence,
            source_type=source_type,
            transfer_memo=transfer_memo,
            ai_note=ai_note,
            external_ref=ref_clean,
            tx_timestamp=tx_timestamp,
            counterparty=counterparty,
            db_path=db_path,
        )
        return tx_id, False
    except sqlite3.IntegrityError:
        with sqlite3.connect(db_path) as conn:
            existing = conn.execute(
                "SELECT id FROM transactions WHERE user_id = ? AND external_ref = ? LIMIT 1",
                (int(user_id), ref_clean),
            ).fetchone()
            if existing:
                return int(existing[0]), True
        raise


def log_webhook_event(
    user_id: int,
    provider: str,
    status: str,
    summary: str,
    amount: float = 0.0,
    tx_type: str = "expense",
    tx_id: int | None = None,
    db_path: Path = DEFAULT_DB_PATH,
) -> int:
    """Record an incoming legal webhook / forwarding event for the live sync feed."""
    init_db(db_path)
    now_iso = datetime.now().isoformat(timespec="seconds")
    with sqlite3.connect(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO webhook_events (user_id, provider, status, tx_id, summary, amount, tx_type, received_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                int(user_id),
                str(provider),
                str(status),
                int(tx_id) if tx_id is not None else None,
                str(summary)[:180],
                abs(float(amount)),
                "income" if tx_type == "income" else "expense",
                now_iso,
            ),
        )
        conn.commit()
        return int(cur.lastrowid)


def get_recent_webhook_events(
    user_id: int,
    limit: int = 5,
    db_path: Path = DEFAULT_DB_PATH,
) -> list[dict[str, Any]]:
    """Fetch recent auto-sync webhook/forwarding events for a user."""
    init_db(db_path)
    with sqlite3.connect(db_path) as conn:
        rows = conn.execute(
            """
            SELECT id, provider, status, tx_id, summary, amount, tx_type, received_at
            FROM webhook_events
            WHERE user_id = ?
              AND (tx_id IS NULL OR tx_id IN (SELECT id FROM transactions WHERE user_id = ?))
            ORDER BY id DESC
            LIMIT ?
            """,
            (int(user_id), int(user_id), int(limit)),
        ).fetchall()
    return [
        {
            "id": int(r[0]),
            "provider": r[1],
            "status": r[2],
            "tx_id": r[3],
            "summary": r[4],
            "amount": float(r[5]),
            "tx_type": r[6],
            "received_at": r[7],
        }
        for r in rows
    ]


def get_user_sync_signature(user_id: int, db_path: Path = DEFAULT_DB_PATH) -> tuple[int, int, float, float]:
    """Fast content-aware signature `(tx_count, max_tx_id, total_income, total_expense)` for instant balance & table sync."""
    if not db_path.exists():
        return 0, 0, 0.0, 0.0
    try:
        with sqlite3.connect(db_path) as conn:
            row = conn.execute(
                """
                SELECT COUNT(*),
                       COALESCE(MAX(id), 0),
                       COALESCE(ROUND(SUM(CASE WHEN LOWER(TRIM(type)) = 'income' THEN ABS(amount) ELSE 0 END), 2), 0),
                       COALESCE(ROUND(SUM(CASE WHEN LOWER(TRIM(type)) != 'income' THEN ABS(amount) ELSE 0 END), 2), 0)
                FROM transactions
                WHERE user_id = ?
                """,
                (int(user_id),),
            ).fetchone()
        return (
            int(row[0] or 0),
            int(row[1] or 0),
            float(row[2] or 0.0),
            float(row[3] or 0.0),
        )
    except Exception:
        return 0, 0, 0.0, 0.0


def get_transactions_since_id(
    user_id: int,
    since_id: int,
    db_path: Path = DEFAULT_DB_PATH,
) -> list[dict[str, Any]]:
    """Fetch transactions inserted after `since_id` so the UI can toast live incoming updates."""
    if not db_path.exists():
        return []
    with sqlite3.connect(db_path) as conn:
        rows = conn.execute(
            """
            SELECT id, date, description, amount, type, category, source_type, transfer_memo
            FROM transactions
            WHERE user_id = ? AND id > ?
            ORDER BY id ASC
            """,
            (int(user_id), int(since_id)),
        ).fetchall()
    return [
        {
            "id": int(r[0]),
            "date": r[1],
            "description": r[2],
            "amount": float(r[3]),
            "type": r[4],
            "category": r[5],
            "source_type": r[6],
            "transfer_memo": r[7],
        }
        for r in rows
    ]


def delete_transaction(tx_id: int, user_id: int, db_path: Path = DEFAULT_DB_PATH) -> bool:
    """Hard-delete a single transaction belonging to user_id, unlink its bill image (if any), and clean up its sync feed link."""
    init_db(db_path)
    with sqlite3.connect(db_path) as conn:
        img_row = conn.execute(
            "SELECT bill_image_path FROM transactions WHERE id = ? AND user_id = ?",
            (int(tx_id), int(user_id)),
        ).fetchone()
        cur = conn.execute("DELETE FROM transactions WHERE id = ? AND user_id = ?", (int(tx_id), int(user_id)))
        conn.execute("DELETE FROM webhook_events WHERE user_id = ? AND tx_id = ?", (int(user_id), int(tx_id)))
        conn.commit()
        deleted = cur.rowcount > 0
    if deleted and img_row and img_row[0]:
        _unlink_bill_image_safe(user_id=int(user_id), rel_path=str(img_row[0]), db_path=db_path)
    return deleted


def load_transactions_from_db(
    user_id: int = 1,
    db_path: Path = DEFAULT_DB_PATH,
) -> pd.DataFrame:
    """Load all transactions for a given user_id from SQLite."""
    init_db(db_path)
    with sqlite3.connect(db_path) as conn:
        df = pd.read_sql_query(
            """
            SELECT id, date, description, amount, type, category,
                   is_auto_categorized, category_confidence,
                   source_type, transfer_memo, ai_note,
                   COALESCE(bill_image_path, '') AS bill_image_path
            FROM transactions
            WHERE user_id = ?
            ORDER BY date ASC, id ASC
            """,
            conn,
            params=(int(user_id),),
        )
    if df.empty:
        return pd.DataFrame(
            columns=[
                "id", "date", "description", "amount", "type", "category",
                "is_auto_categorized", "category_confidence",
                "source_type", "transfer_memo", "ai_note", "bill_image_path",
                "signed_amount", "year_month",
            ]
        )
    df["date"] = pd.to_datetime(df["date"])
    df["type"] = np.where(df["type"].astype(str).str.strip().str.lower() == "income", "income", "expense")
    df["amount"] = pd.to_numeric(df["amount"], errors="coerce").fillna(0.0).abs()
    df["is_auto_categorized"] = df["is_auto_categorized"].astype(bool)
    df["bill_image_path"] = df["bill_image_path"].fillna("").astype(str)
    df["signed_amount"] = np.where(df["type"] == "income", df["amount"], -df["amount"])
    df["year_month"] = df["date"].dt.strftime("%Y-%m")
    return df


def compute_current_balance(df: pd.DataFrame) -> float:
    """Compute exact Current Balance = Sum(all Income) - Sum(all Expense) across ALL active DB transactions."""
    if df is None or df.empty:
        return 0.0
    norm_type = df["type"].astype(str).str.strip().str.lower()
    amt = pd.to_numeric(df["amount"], errors="coerce").fillna(0.0).abs()
    total_inc = float(amt.loc[norm_type == "income"].sum())
    total_exp = float(amt.loc[norm_type != "income"].sum())
    return round(total_inc - total_exp, 2)


def filter_transactions_by_period(
    df: pd.DataFrame,
    mode: str = "all",
    target_value: Any = None,
    fallback_month: str = "ALL",
) -> pd.DataFrame:
    """Pure period filter over a user's full transactions DataFrame.

    Supported `mode` values:
    - `'day'`: `target_value` is a `date`/`datetime`/`'YYYY-MM-DD'` -> matches exact calendar day.
    - `'month'`: `target_value` is `'YYYY-MM'` (or `(year, month)`) -> matches exact calendar month.
    - `'year'`: `target_value` is `YYYY` (`int` or `str`) -> matches exact calendar year.
    - `'all'` (default): uses `fallback_month` (`'ALL'` returns all rows; `'YYYY-MM'` filters that month).
    """
    if df is None or df.empty:
        return df.copy() if df is not None else pd.DataFrame()

    out = df.copy()
    if not pd.api.types.is_datetime64_any_dtype(out["date"]):
        out["date"] = pd.to_datetime(out["date"], errors="coerce")
    if "year_month" not in out.columns:
        out["year_month"] = out["date"].dt.strftime("%Y-%m")

    m = str(mode or "all").strip().lower()
    if m == "day" and target_value is not None:
        day_iso = pd.Timestamp(target_value).strftime("%Y-%m-%d")
        return out.loc[out["date"].dt.strftime("%Y-%m-%d") == day_iso].copy()
    if m == "month" and target_value is not None:
        if isinstance(target_value, (tuple, list)) and len(target_value) == 2:
            ym_str = f"{int(target_value[0]):04d}-{int(target_value[1]):02d}"
        else:
            ym_str = str(target_value).strip()[:7]
        return out.loc[out["year_month"] == ym_str].copy()
    if m == "year" and target_value is not None:
        yr = int(str(target_value).strip()[:4])
        return out.loc[out["date"].dt.year == yr].copy()

    fb = str(fallback_month or "ALL").strip()
    if fb.upper() == "LAST3":
        anchor = str(out["year_month"].dropna().max())
        y0, m0 = int(anchor[:4]), int(anchor[5:7])
        last3 = []
        for delta in range(3):
            tot = (y0 * 12 + (m0 - 1)) - delta
            ny, nm = divmod(tot, 12)
            last3.append(f"{ny:04d}-{nm + 1:02d}")
        return out.loc[out["year_month"].isin(last3)].copy()
    if fb and fb.upper() != "ALL":
        return out.loc[out["year_month"] == fb].copy()
    return out


def summarize_transaction_totals(df: pd.DataFrame) -> dict[str, Any]:
    """Compute exact Income, Expense, Net Balance, and Row Count across the ENTIRE filtered DataFrame."""
    if df is None or df.empty:
        return {
            "total_income": 0.0,
            "total_expense": 0.0,
            "net_amount": 0.0,
            "tx_count": 0,
        }
    inc = float(df.loc[df["type"] == "income", "amount"].sum())
    exp = float(df.loc[df["type"] == "expense", "amount"].sum())
    return {
        "total_income": round(inc, 2),
        "total_expense": round(exp, 2),
        "net_amount": round(inc - exp, 2),
        "tx_count": int(len(df)),
    }


def seed_user_demo_transactions(user_id: int, db_path: Path = DEFAULT_DB_PATH) -> int:
    """Seed realistic Vietnamese 4-month transactions for a user account."""
    from src.categorization import categorize_transactions

    raw_df, err = parse_csv_source(SEED_DATA_PATH)
    if err or raw_df is None:
        return 0
    cleaned = clean_transactions(raw_df)
    categorized = categorize_transactions(cleaned)
    # Tag realistic source types (online bank transfers vs offline quick capture)
    online_kws = ("shopee", "tiktok", "momo", "spotify", "netflix", "icloud", "viettel", "fpt", "thuê phòng", "lương", "trợ cấp", "freelance", "grab", "xanh sm")
    sources = []
    memos = []
    for desc, tx_type in zip(categorized["description"], categorized["type"]):
        low = str(desc).lower()
        if any(k in low for k in online_kws):
            sources.append("bank_sync")
            if tx_type == "income":
                memos.append(f"CK DEN · {desc}")
            else:
                memos.append(f"TT ONLINE · {desc}")
        else:
            sources.append("quick_text")
            memos.append("")
    categorized["source_type"] = sources
    categorized["transfer_memo"] = memos
    return save_transactions_to_db(categorized, source_name="demo_seed", user_id=user_id, db_path=db_path)


def get_db_summary(user_id: int = 1, db_path: Path = DEFAULT_DB_PATH) -> dict[str, Any]:
    """Return quick SQLite metadata for the active user."""
    if not db_path.exists():
        return {"exists": False, "rows": 0, "path": db_path.name}
    try:
        with sqlite3.connect(db_path) as conn:
            cur = conn.execute(
                "SELECT COUNT(*), MAX(created_at) FROM transactions WHERE user_id = ?",
                (int(user_id),),
            )
            count, updated = cur.fetchone()
        return {"exists": True, "rows": int(count or 0), "updated_at": updated or "", "path": db_path.name}
    except Exception:
        return {"exists": False, "rows": 0, "path": db_path.name}


# ---------------------------------------------------------------------------
# App Settings, Fixed Monthly Expenses & Email Bank Sync Persistence
# ---------------------------------------------------------------------------
def get_app_setting(key: str, default: str = "", db_path: Path = DEFAULT_DB_PATH) -> str:
    """Read a persisted key-value setting (e.g. API key) from SQLite."""
    init_db(db_path)
    with sqlite3.connect(db_path) as conn:
        row = conn.execute("SELECT value FROM app_settings WHERE key = ?", (str(key),)).fetchone()
    return str(row[0]) if row else default


def set_app_setting(key: str, value: str, db_path: Path = DEFAULT_DB_PATH) -> None:
    """Persist a key-value setting in SQLite."""
    init_db(db_path)
    now_iso = datetime.now().isoformat(timespec="seconds")
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """
            INSERT INTO app_settings (key, value, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at
            """,
            (str(key), str(value), now_iso),
        )
        conn.commit()


def _mask_api_key(raw_key: str) -> str:
    clean = str(raw_key or "").strip()
    if not clean:
        return ""
    tail = clean[-4:] if len(clean) >= 4 else clean
    return f"••••{tail}"


def get_user_ai_config(user_id: int, db_path: Path | None = None) -> dict[str, str]:
    """Load per-user Fernet-encrypted AI API key & provider from `app_settings`.

    On first access for a user without a per-user key, migrates any legacy global
    `app_settings['ai_api_key']` into their encrypted per-user entry and clears the plain-text global row.
    """
    target_db = db_path or DEFAULT_DB_PATH
    uid = int(user_id)
    enc_key_name = f"user:{uid}:ai_api_key_enc"
    prov_key_name = f"user:{uid}:ai_provider"
    mig_key_name = f"user:{uid}:ai_migrated"

    enc_val = get_app_setting(enc_key_name, "", db_path=target_db)
    prov_val = get_app_setting(prov_key_name, "auto", db_path=target_db) or "auto"
    migrated = get_app_setting(mig_key_name, "", db_path=target_db)

    raw_key = decrypt_secret(enc_val) if enc_val else ""

    if not raw_key and migrated != "1":
        legacy_plain = get_app_setting("ai_api_key", "", db_path=target_db).strip()
        if legacy_plain:
            raw_key = legacy_plain
            set_app_setting(enc_key_name, encrypt_secret(legacy_plain), db_path=target_db)
            set_app_setting("ai_api_key", "", db_path=target_db)
        set_app_setting(mig_key_name, "1", db_path=target_db)

    return {
        "api_key": raw_key,
        "provider": prov_val if prov_val in {"auto", "gemini", "openai", "groq", "openrouter"} else "auto",
        "masked": _mask_api_key(raw_key),
    }


def save_user_ai_config(
    user_id: int,
    api_key: str,
    provider: str = "auto",
    db_path: Path | None = None,
) -> dict[str, str]:
    """Encrypt and store an AI API key & provider strictly scoped to `user_id` (zero plaintext in DB)."""
    target_db = db_path or DEFAULT_DB_PATH
    uid = int(user_id)
    clean_key = str(api_key or "").strip()
    clean_prov = str(provider or "auto").strip().lower()
    if clean_prov not in {"auto", "gemini", "openai", "groq", "openrouter"}:
        clean_prov = "auto"

    enc_val = encrypt_secret(clean_key) if clean_key else ""
    set_app_setting(f"user:{uid}:ai_api_key_enc", enc_val, db_path=target_db)
    set_app_setting(f"user:{uid}:ai_provider", clean_prov, db_path=target_db)
    set_app_setting(f"user:{uid}:ai_migrated", "1", db_path=target_db)
    return {
        "api_key": clean_key,
        "provider": clean_prov,
        "masked": _mask_api_key(clean_key),
    }


def load_fixed_expenses(user_id: int, db_path: Path = DEFAULT_DB_PATH) -> list[dict[str, Any]]:
    """Load all user-defined fixed monthly expenses from SQLite."""
    init_db(db_path)
    with sqlite3.connect(db_path) as conn:
        rows = conn.execute(
            """
            SELECT id, name, amount, category, due_day, note, created_at
            FROM fixed_expenses
            WHERE user_id = ?
            ORDER BY amount DESC, id ASC
            """,
            (int(user_id),),
        ).fetchall()
    return [
        {
            "id": int(r[0]),
            "name": str(r[1]),
            "amount": float(r[2]),
            "category": str(r[3]),
            "due_day": int(r[4]),
            "note": str(r[5] or ""),
            "created_at": str(r[6]),
        }
        for r in rows
    ]


def insert_fixed_expense(
    user_id: int,
    name: str,
    amount: float,
    category: str = "Bills",
    due_day: int = 1,
    note: str = "",
    db_path: Path = DEFAULT_DB_PATH,
) -> int:
    """Insert a new user-defined fixed monthly expense."""
    init_db(db_path)
    now_iso = datetime.now().isoformat(timespec="seconds")
    clean_day = min(max(int(due_day), 1), 31)
    with sqlite3.connect(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO fixed_expenses (user_id, name, amount, category, due_day, note, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                int(user_id),
                str(name).strip(),
                abs(float(amount)),
                str(category).strip() or "Bills",
                clean_day,
                str(note).strip(),
                now_iso,
            ),
        )
        conn.commit()
        return int(cur.lastrowid)


def update_transaction_category(
    tx_id: int,
    user_id: int,
    new_category: str,
    db_path: Path = DEFAULT_DB_PATH,
) -> bool:
    """Update the expense/income category of a single transaction owned by `user_id`."""
    init_db(db_path)
    clean_cat = str(new_category or "").strip()
    if not clean_cat:
        return False
    canonical = CATEGORY_ALIASES.get(clean_cat.lower(), clean_cat)
    with sqlite3.connect(db_path) as conn:
        cur = conn.execute(
            """
            UPDATE transactions
            SET category = ?, is_auto_categorized = 0
            WHERE id = ? AND user_id = ?
            """,
            (canonical, int(tx_id), int(user_id)),
        )
        conn.commit()
        return cur.rowcount > 0


def get_ignored_anomalies(
    user_id: int,
    db_path: Path = DEFAULT_DB_PATH,
) -> set[str]:
    """Read per-user ignored anomaly keys stored in `app_settings` (never mutating transaction rows)."""
    raw = get_app_setting(f"user:{int(user_id)}:ignored_anomalies", default="[]", db_path=db_path)
    try:
        parsed = json.loads(raw) if raw else []
        if isinstance(parsed, list):
            return {str(k).strip() for k in parsed if str(k).strip()}
    except Exception:
        pass
    return set()


def set_ignored_anomalies(
    user_id: int,
    ignored_keys: set[str] | list[str],
    db_path: Path = DEFAULT_DB_PATH,
) -> None:
    """Persist per-user ignored anomaly keys in `app_settings`."""
    cleaned = sorted({str(k).strip() for k in (ignored_keys or []) if str(k).strip()})
    set_app_setting(
        f"user:{int(user_id)}:ignored_anomalies",
        json.dumps(cleaned, ensure_ascii=False),
        db_path=db_path,
    )


def update_fixed_expense(
    fixed_id: int,
    user_id: int,
    name: str,
    amount: float,
    category: str = "Bills",
    due_day: int = 1,
    note: str = "",
    db_path: Path = DEFAULT_DB_PATH,
) -> bool:
    """Update an existing user-defined fixed monthly expense owned by `user_id`."""
    init_db(db_path)
    clean_name = str(name or "").strip()
    if not clean_name or float(amount) <= 0:
        return False
    clean_day = min(max(int(due_day), 1), 31)
    with sqlite3.connect(db_path) as conn:
        cur = conn.execute(
            """
            UPDATE fixed_expenses
            SET name = ?, amount = ?, category = ?, due_day = ?, note = ?
            WHERE id = ? AND user_id = ?
            """,
            (
                clean_name,
                abs(float(amount)),
                str(category or "Bills").strip() or "Bills",
                clean_day,
                str(note or "").strip(),
                int(fixed_id),
                int(user_id),
            ),
        )
        conn.commit()
        return cur.rowcount > 0


def delete_fixed_expense(fixed_id: int, user_id: int, db_path: Path = DEFAULT_DB_PATH) -> bool:
    """Delete a user-defined fixed monthly expense."""
    init_db(db_path)
    with sqlite3.connect(db_path) as conn:
        cur = conn.execute(
            "DELETE FROM fixed_expenses WHERE id = ? AND user_id = ?",
            (int(fixed_id), int(user_id)),
        )
        conn.commit()
        return cur.rowcount > 0


def delete_transactions_bulk(tx_ids: list[int], user_id: int, db_path: Path = DEFAULT_DB_PATH) -> int:
    """Hard-delete one or more transactions belonging to user_id, unlink their bill images, and clean up sync feed links."""
    init_db(db_path)
    ids = [int(i) for i in tx_ids]
    if not ids:
        return 0
    placeholders = ",".join("?" for _ in ids)
    with sqlite3.connect(db_path) as conn:
        img_rows = conn.execute(
            f"SELECT bill_image_path FROM transactions WHERE user_id = ? AND id IN ({placeholders})",
            [int(user_id), *ids],
        ).fetchall()
        cur = conn.execute(
            f"DELETE FROM transactions WHERE user_id = ? AND id IN ({placeholders})",
            [int(user_id), *ids],
        )
        conn.execute(
            f"DELETE FROM webhook_events WHERE user_id = ? AND tx_id IN ({placeholders})",
            [int(user_id), *ids],
        )
        conn.commit()
        deleted_cnt = int(cur.rowcount)
    for (bpath,) in img_rows:
        if bpath:
            _unlink_bill_image_safe(user_id=int(user_id), rel_path=str(bpath), db_path=db_path)
    return deleted_cnt


def get_email_sync_config(user_id: int, db_path: Path = DEFAULT_DB_PATH) -> dict[str, Any] | None:
    """Return Email Bank Auto-Sync config for user_id, or None if not configured."""
    init_db(db_path)
    with sqlite3.connect(db_path) as conn:
        row = conn.execute(
            """
            SELECT user_id, email_address, app_password_enc, imap_host, imap_port,
                   enabled, last_uid, last_checked_at, last_status, last_error, synced_count
            FROM email_sync_configs
            WHERE user_id = ?
            """,
            (int(user_id),),
        ).fetchone()
    if not row:
        return None
    return {
        "user_id": int(row[0]),
        "email_address": str(row[1]),
        "app_password_enc": str(row[2]),
        "imap_host": str(row[3] or "imap.gmail.com"),
        "imap_port": int(row[4] or 993),
        "enabled": bool(int(row[5] or 0)),
        "last_uid": int(row[6] or 0),
        "last_checked_at": str(row[7] or ""),
        "last_status": str(row[8] or ""),
        "last_error": str(row[9] or ""),
        "synced_count": int(row[10] or 0),
    }


def save_email_sync_config(
    user_id: int,
    email_address: str,
    app_password_enc: str,
    imap_host: str = "imap.gmail.com",
    imap_port: int = 993,
    enabled: bool = True,
    db_path: Path = DEFAULT_DB_PATH,
) -> None:
    """Create or update a user's Email Bank Auto-Sync configuration."""
    init_db(db_path)
    now_iso = datetime.now().isoformat(timespec="seconds")
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """
            INSERT INTO email_sync_configs
            (user_id, email_address, app_password_enc, imap_host, imap_port, enabled, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                email_address = excluded.email_address,
                app_password_enc = CASE WHEN excluded.app_password_enc != '' THEN excluded.app_password_enc ELSE email_sync_configs.app_password_enc END,
                imap_host = excluded.imap_host,
                imap_port = excluded.imap_port,
                enabled = excluded.enabled,
                updated_at = excluded.updated_at
            """,
            (
                int(user_id),
                str(email_address).strip().lower(),
                str(app_password_enc),
                str(imap_host).strip() or "imap.gmail.com",
                int(imap_port),
                1 if enabled else 0,
                now_iso,
            ),
        )
        conn.commit()


def update_email_sync_status(
    user_id: int,
    last_uid: int | None = None,
    last_status: str = "",
    last_error: str = "",
    added_count: int = 0,
    db_path: Path = DEFAULT_DB_PATH,
) -> None:
    """Update last scan timestamp, UID watermark, status & error for a user's email sync."""
    init_db(db_path)
    now_iso = datetime.now().isoformat(timespec="seconds")
    with sqlite3.connect(db_path) as conn:
        if last_uid is not None:
            conn.execute(
                """
                UPDATE email_sync_configs
                SET last_uid = ?, last_checked_at = ?, last_status = ?, last_error = ?,
                    synced_count = synced_count + ?, updated_at = ?
                WHERE user_id = ?
                """,
                (int(last_uid), now_iso, str(last_status), str(last_error), int(added_count), now_iso, int(user_id)),
            )
        else:
            conn.execute(
                """
                UPDATE email_sync_configs
                SET last_checked_at = ?, last_status = ?, last_error = ?,
                    synced_count = synced_count + ?, updated_at = ?
                WHERE user_id = ?
                """,
                (now_iso, str(last_status), str(last_error), int(added_count), now_iso, int(user_id)),
            )
        conn.commit()


def list_enabled_email_sync_configs(db_path: Path = DEFAULT_DB_PATH) -> list[dict[str, Any]]:
    """Return all active Email Bank Sync configs for background polling."""
    init_db(db_path)
    with sqlite3.connect(db_path) as conn:
        rows = conn.execute(
            """
            SELECT user_id, email_address, app_password_enc, imap_host, imap_port,
                   enabled, last_uid, last_checked_at, last_status, last_error, synced_count
            FROM email_sync_configs
            WHERE enabled = 1 AND email_address != '' AND app_password_enc != ''
            """
        ).fetchall()
    return [
        {
            "user_id": int(r[0]),
            "email_address": str(r[1]),
            "app_password_enc": str(r[2]),
            "imap_host": str(r[3] or "imap.gmail.com"),
            "imap_port": int(r[4] or 993),
            "enabled": bool(int(r[5] or 0)),
            "last_uid": int(r[6] or 0),
            "last_checked_at": str(r[7] or ""),
            "last_status": str(r[8] or ""),
            "last_error": str(r[9] or ""),
            "synced_count": int(r[10] or 0),
        }
        for r in rows
    ]
