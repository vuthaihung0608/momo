"""Intelligent Transaction Capture Engine (Quick Text, Bill Image OCR & Online Bank Transfer Analysis).

Replaces manual CSV uploads with 3 real-world capture channels:
1. Quick Text Offline Entry (e.g. "Xăng 100k", "Highlands 45k", "Nhận lương 8.5tr")
2. Receipt / Bill Image OCR via Gemini 2.5 Flash Vision (with editable offline fallback)
3. Online Bank Transfer / Balance Alert Parser + AI Memo Analyzer (MB, VCB, TCB, ACB, TPBank, MoMo...)
"""

from __future__ import annotations

import io
import json
import os
import re
from datetime import date, datetime, timedelta
from typing import Any

from src.categorization import (
    classify_confidence_level,
    predict_single_transaction,
    strip_vietnamese_accents,
)
from src.llm_client import generate_gemini_vision, generate_universal_reply, resolve_saved_api_key

MAX_QUICK_TX_AMOUNT = 100_000_000_000.0  # 100 billion VND ceiling per quick-text entry

INCOME_KEYWORDS = (
    "lương", "luong", "thu nhập", "thu nhap", "nhận ", "nhan ", "trợ cấp", "tro cap",
    "freelance", "thưởng", "thuong", "hoàn tiền", "hoan tien", "cộng ", "cong ", "salary",
    "bonus", "income", "tiền về", "tien ve", "chuyển đến", "chuyen den", "ghi có", "ghi co",
)

SAMPLE_BANK_NOTIFICATIONS: list[dict[str, str]] = [
    {
        "label": "MBBank · Chuyển tiền phòng trọ",
        "text": "MBBank: TK 0988xxx686 -3,200,000 VND luc 08:15 22/11/2026. SD: 12,451,000 VND. ND: Chuyen khoan tien thue phong tro thang 12",
    },
    {
        "label": "Vietcombank · Nhận lương thực tập",
        "text": "VCB: TK 1029xxx441 +8,500,000 VND luc 09:00 22/11/2026. ND: CTY CONG NGHE ABC thanh toan luong thuc tap thang 11/2026",
    },
    {
        "label": "Techcombank · Thanh toán Shopee",
        "text": "Techcombank: TK 1903xxx882 -485,000 VND ngay 22/11/2026. Noi dung: Thanh toan don hang Shopee ban phim co va chuot khong day",
    },
    {
        "label": "MoMo · Chia tiền lẩu nhóm",
        "text": "MoMo: Ban vua chuyen thanh cong -360,000d cho TRAN THI LAN luc 20:45 21/11/2026. Loi nhan: Chia tien an lau Haidilao nhom du an",
    },
]


def _mask_non_monetary_spans(text: str) -> str:
    """Replace dates, clock times, phone/account IDs, and liquid fuel volumes with equal-length spaces.

    Preserves exact character indices so monetary slicing on the original string remains 100% exact.
    """
    buf = list(text)

    def _blank(pattern: str) -> None:
        cur = "".join(buf)
        for m in re.finditer(pattern, cur, flags=re.IGNORECASE):
            for i in range(m.start(), m.end()):
                buf[i] = " "

    # 1. Full dates (DD/MM/YYYY, YYYY-MM-DD) & clock timestamps (08:15, 19:01:19, 8h30)
    _blank(r"\b\d{1,2}[/-]\d{1,2}[/-]20\d{2}\b")
    _blank(r"\b20\d{2}[/-]\d{1,2}[/-]\d{1,2}\b")
    _blank(r"\b\d{1,2}:\d{2}(?::\d{2})?\b")
    _blank(r"\b\d{1,2}h\d{1,2}\b")
    # 2. Short dates DD/MM (not part of a 3-part number) & "tháng 11" / "quý 3"
    _blank(r"(?<![\d/])(?:0?[1-9]|[12]\d|3[01])/(?:0?[1-9]|1[0-2])(?![\d/])")
    _blank(r"\b(?:tháng|thang|quý|quy)\s*\d{1,2}\b")
    # 3. Phone numbers (098..., 03...), account numbers, reference IDs
    _blank(r"\b(?:TK|STK|MGD|Mã GD|Ma GD|Số tham chiếu|Ref|SDT|SĐT)\s*[:\-]?\s*[A-Za-z0-9*xX._\-]{4,28}\b")
    _blank(r"\b0\d{8,10}\b")
    # 4. Liquid volumes ("2 lít xăng", "1.5 lít sữa") so "lít" isn't misread as 100,000 VND
    _blank(r"\b\d+(?:[.,]\d+)?\s*(?:lít|lit)\s+(?:xăng|xang|dầu|dau|nước|nuoc|sữa|sua|bia|rượu|ruou)\b")
    return "".join(buf)


def _parse_vn_number(raw_num: str, has_unit_multiplier: bool) -> float:
    clean = raw_num.replace(" ", "")
    if re.match(r"^[+-]?\d{1,3}(?:[.,]\d{3})+$", clean):
        return abs(float(clean.replace(",", "").replace(".", "")))
    if has_unit_multiplier:
        return abs(float(clean.replace(",", ".")))
    return abs(float(clean.replace(",", "").replace(".", "")))


def _parse_amount_from_text(text: str) -> tuple[float | None, str]:
    """Extract VND numeric value (including Vietnamese slang: củ, lít, xị, cành, k, tr, rưỡi, 1tr5...)
    and return `(amount, remaining_description)`.
    """
    s = str(text or "").strip()
    if not s:
        return None, ""

    masked = _mask_non_monetary_spans(s)

    # Tier A: Compound colloquial forms ("2 củ rưỡi", "1tr5", "1 củ 2", "3 lít rưỡi", "45k5")
    compound_patterns: list[tuple[str, float, str]] = [
        (r"([+-]?\s*\d+)\s*(?:củ|cu|triệu|trieu|tr|chai|m)\s*(?:rưỡi|ruoi)\b", 1_000_000.0, "half"),
        (r"([+-]?\s*\d+)\s*(?:củ|cu|triệu|trieu|tr|chai|m)\s*(\d{1,3})\b", 1_000_000.0, "frac"),
        (r"([+-]?\s*\d+)\s*(?:lít|lit|lốp|lop)\s*(?:rưỡi|ruoi)\b", 100_000.0, "half"),
        (r"([+-]?\s*\d+)\s*(?:lít|lit|lốp|lop)\s*(\d{1,2})\b", 100_000.0, "frac"),
        (r"([+-]?\s*\d+)\s*(?:xị|xi)\s*(?:rưỡi|ruoi)\b", 10_000.0, "half"),
        (r"([+-]?\s*\d+)\s*(?:nghìn|nghin|ngàn|ngan|cành|canh|k)\s*(?:rưỡi|ruoi)\b", 1_000.0, "half"),
        (r"([+-]?\s*\d+)\s*k\s*(\d{1,2})\b", 1_000.0, "frac"),
    ]
    for pat, mult, mode in compound_patterns:
        m = re.search(pat, masked, flags=re.IGNORECASE)
        if m:
            try:
                whole = abs(int(m.group(1).replace(" ", "")))
                if mode == "half":
                    val = (whole + 0.5) * mult
                else:
                    frac_s = m.group(2)
                    val = (whole + int(frac_s) / (10 ** len(frac_s))) * mult
                if val > 0:
                    remainder = (s[: m.start()] + " " + s[m.end() :]).strip()
                    remainder = re.sub(r"\s+", " ", remainder).strip(" -,:;.")
                    return round(val), remainder
            except ValueError:
                continue

    # Tier B: Standard unit multipliers & formatted VND amounts
    # Note: unit 'k/tr/củ/cành/nghìn/ngàn/vnd/đ' takes priority over bare numbers so "mua 2 bát phở 70k" picks 70k!
    unit_patterns: list[tuple[str, float, bool]] = [
        (r"([+-]?\s*\d+(?:[.,]\d+)?)\s*(?:tỷ|ty|tỉ)\b", 1_000_000_000.0, True),
        (r"([+-]?\s*\d+(?:[.,]\d+)?)\s*(?:củ|cu|triệu|trieu|tr|chai|m)\b", 1_000_000.0, True),
        (r"([+-]?\s*\d+(?:[.,]\d+)?)\s*(?:nghìn|nghin|ngàn|ngan|cành|canh|k|ng|xu)\b", 1_000.0, True),
        (r"([+-]?\s*\d+(?:[.,]\d+)?)\s*(?:lít|lit|lốp|lop)\b", 100_000.0, True),
        (r"([+-]?\s*\d+(?:[.,]\d+)?)\s*xị\b", 10_000.0, True),
        (r"([+-]?\s*\d{1,3}(?:[.,]\d{3})+)\s*(?:vnd|vnđ|đồng|dong|đ|d)?\b", 1.0, False),
        (r"([+-]?\s*\d{3,10})\s*(?:vnd|vnđ|đồng|dong|đ|d)\b", 1.0, False),
        (r"([+-]?\s*[1-9]\d{3,8})\b", 1.0, False),
    ]
    for pat, mult, has_unit in unit_patterns:
        m = re.search(pat, masked, flags=re.IGNORECASE)
        if m:
            try:
                val = _parse_vn_number(m.group(1), has_unit) * mult
                if val > 0:
                    remainder = (s[: m.start()] + " " + s[m.end() :]).strip()
                    remainder = re.sub(r"\s+", " ", remainder).strip(" -,:;.")
                    return round(val), remainder
            except ValueError:
                continue
    return None, s


def _detect_date_from_text(text: str) -> str:
    """Detect DD/MM/YYYY, YYYY-MM-DD, short DD/MM, or relative Vietnamese dates ('hôm qua', 'hôm kia')."""
    s = str(text or "")
    today = date.today()
    ascii_s = strip_vietnamese_accents(s)

    if re.search(r"\bhom kia\b", ascii_s):
        return (today - timedelta(days=2)).strftime("%Y-%m-%d")
    if re.search(r"\b(?:hom qua|toi qua|dem qua)\b", ascii_s):
        return (today - timedelta(days=1)).strftime("%Y-%m-%d")

    m_dmy = re.search(r"\b(\d{1,2})[/-](\d{1,2})[/-](20\d{2})\b", s)
    if m_dmy:
        d, mo, y = int(m_dmy.group(1)), int(m_dmy.group(2)), int(m_dmy.group(3))
        try:
            return date(y, mo, d).strftime("%Y-%m-%d")
        except ValueError:
            pass
    m_ymd = re.search(r"\b(20\d{2})[/-](\d{1,2})[/-](\d{1,2})\b", s)
    if m_ymd:
        y, mo, d = int(m_ymd.group(1)), int(m_ymd.group(2)), int(m_ymd.group(3))
        try:
            return date(y, mo, d).strftime("%Y-%m-%d")
        except ValueError:
            pass
    m_short = re.search(r"(?<![\d/])(\d{1,2})[/-](\d{1,2})(?![\d/])", s)
    if m_short:
        d, mo = int(m_short.group(1)), int(m_short.group(2))
        if 1 <= d <= 31 and 1 <= mo <= 12:
            try:
                return date(today.year, mo, d).strftime("%Y-%m-%d")
            except ValueError:
                pass
    return today.strftime("%Y-%m-%d")


def extract_transaction_reference(text: str) -> str:
    """Extract official bank Transaction ID / Reference Code (Priority 1 unique key)."""
    s = str(text or "")
    if not s.strip():
        return ""
    labeled_patterns = [
        r"\b(?:Số tham chiếu|So tham chieu|Reference number|Ref(?:erence)?\s*(?:No\.?|Code|ID)|Mã giao dịch|Ma giao dich|Mã GD|Ma GD|MGD|Transaction\s*ID|Trans\s*ID|Số chứng từ|So chung tu|Trace\s*(?:No\.?|ID)?)\b\s*[:\-]?\s*(?:(?:Reference number|Transaction ID|Ref No\.?)\s*[:\-]?\s*)?([A-Za-z0-9][A-Za-z0-9._/\-]{4,48})",
    ]
    for pat in labeled_patterns:
        for m in re.finditer(pat, s, flags=re.IGNORECASE):
            cand = m.group(1).strip(" .,:;-")
            if len(cand) >= 5 and any(ch.isdigit() for ch in cand):
                return cand
    # Unlabeled well-known Vietnam banking trace IDs (FT..., MBVCB...., BIDV...)
    m_known = re.search(r"\b(FT\d{8,18}|MBVCB\.\d{6,18}|\d{4}BIDV[A-Z0-9]{6,18})\b", s)
    if m_known:
        return m_known.group(1).strip()
    return ""


def extract_exact_timestamp(text: str, fallback_date: str = "") -> str:
    """Extract precise YYYY-MM-DD HH:MM:SS timestamp from bank alert/email text."""
    s = str(text or "")
    # 1. DD/MM/YYYY HH:MM[:SS] or DD-MM-YYYY HH:MM[:SS]
    m1 = re.search(r"\b(\d{1,2})[/-](\d{1,2})[/-](20\d{2})[\s,T]+(\d{1,2}):(\d{2})(?::(\d{2}))?\b", s)
    if m1:
        d, mo, y, hh, mm, ss = int(m1.group(1)), int(m1.group(2)), int(m1.group(3)), int(m1.group(4)), int(m1.group(5)), int(m1.group(6) or 0)
        try:
            return datetime(y, mo, d, hh, mm, ss).strftime("%Y-%m-%d %H:%M:%S")
        except ValueError:
            pass
    # 2. YYYY-MM-DD HH:MM[:SS] or ISO
    m2 = re.search(r"\b(20\d{2})[/-](\d{1,2})[/-](\d{1,2})[\s,T]+(\d{1,2}):(\d{2})(?::(\d{2}))?\b", s)
    if m2:
        y, mo, d, hh, mm, ss = int(m2.group(1)), int(m2.group(2)), int(m2.group(3)), int(m2.group(4)), int(m2.group(5)), int(m2.group(6) or 0)
        try:
            return datetime(y, mo, d, hh, mm, ss).strftime("%Y-%m-%d %H:%M:%S")
        except ValueError:
            pass
    # 3. HH:MM[:SS] ... DD/MM/YYYY (e.g. "luc 08:15 22/11/2026" or "20:45 ngay 21/11/2026")
    m3 = re.search(r"\b(\d{1,2}):(\d{2})(?::(\d{2}))?\s*(?:ngay|ngày)?\s*(\d{1,2})[/-](\d{1,2})[/-](20\d{2})\b", s, flags=re.IGNORECASE)
    if m3:
        hh, mm, ss, d, mo, y = int(m3.group(1)), int(m3.group(2)), int(m3.group(3) or 0), int(m3.group(4)), int(m3.group(5)), int(m3.group(6))
        try:
            return datetime(y, mo, d, hh, mm, ss).strftime("%Y-%m-%d %H:%M:%S")
        except ValueError:
            pass
    return fallback_date


def extract_account_or_counterparty(text: str) -> str:
    """Extract recipient/sender name or account number for composite deduplication."""
    s = str(text or "")
    parts: list[str] = []
    # Beneficiary / Recipient / Sender name (supports multi-line bilingual bank HTML tables like BIDV)
    m_name = re.search(
        r"(?:Tên người thụ hưởng|Ten nguoi thu huong|Beneficiary name|Người nhận|Nguoi nhan|Người gửi|Nguoi gui|Sender name)\s*[:\-]?\s*(?:(?:Beneficiary name|Recipient name|Sender name)\s*[:\-]?\s*)?([^\n]{2,64})",
        s,
        flags=re.IGNORECASE,
    )
    if m_name:
        nm = m_name.group(1).strip(" :;-")
        if nm and nm.lower() not in {"beneficiary name", "sender name"}:
            parts.append(nm)
    else:
        m_cho = re.search(r"\b(?:cho|tới|toi|từ|tu)\s+([A-ZÀ-Ỹ][A-ZÀ-Ỹ\s]{3,42})(?:\s+(?:luc|lúc|ngay|ngày|vao|vào)\b|[.,\n])", s)
        if m_cho:
            parts.append(m_cho.group(1).strip())

    # Beneficiary / Source account number
    m_ben_acc = re.search(
        r"(?:Số tài khoản(?:/Số thẻ)? thụ hưởng|Tài khoản thụ hưởng|Beneficiary account(?:/ Card number)?|TK nhận)\s*[:\-]?\s*(?:(?:Beneficiary account(?:/ Card number)?)\s*[:\-]?\s*)?([A-Za-z0-9*xX]{5,24})",
        s,
        flags=re.IGNORECASE,
    )
    if m_ben_acc:
        parts.append(m_ben_acc.group(1).strip())
    else:
        m_tk = re.search(r"\b(?:TK|Tài khoản nguồn|Debit account)\s*[:\-]?\s*(?:Debit account\s*[:\-]?\s*)?([A-Za-z0-9*xX]{5,20})", s, flags=re.IGNORECASE)
        if m_tk:
            parts.append(m_tk.group(1).strip())

    return " | ".join(dict.fromkeys(p for p in parts if p))


def _split_freeform_clauses(raw_text: str) -> list[str]:
    """Split multi-line and multi-clause single-line inputs into individual transaction clauses.

    Splits on commas / conjunctions ('rồi', 'xong', 'sau đó') ONLY when both resulting sides
    independently contain a monetary expression — so 'mua cam, táo hết 50k' stays 1 item while
    'sáng ăn bún 40k, đổ xăng 70 nghìn, chiều bạn ck trả nợ 2 củ' cleanly splits into 3 items!
    """
    clauses: list[str] = []
    raw_lines = [ln.strip() for ln in re.split(r"[\r\n;]+", str(raw_text or "")) if ln.strip()]
    sep_pattern = re.compile(
        r"(?<!\d),(?!\d)|\s+(?:rồi|roi|xong|sau đó|sau do|tiếp theo|va\s+(?=(?:sáng|trưa|chiều|tối|mua|ăn|đổ|nhận|ck|bạn|mẹ|khách))|và\s+(?=(?:sáng|trưa|chiều|tối|mua|ăn|đổ|nhận|ck|bạn|mẹ|khách)))\s+",
        flags=re.IGNORECASE,
    )
    for line in raw_lines:
        parts = [p.strip() for p in sep_pattern.split(line) if p and p.strip()]
        if len(parts) <= 1:
            clauses.append(line)
            continue
        merged: list[str] = []
        acc = parts[0]
        for nxt in parts[1:]:
            amt_acc, _ = _parse_amount_from_text(acc)
            amt_nxt, _ = _parse_amount_from_text(nxt)
            if amt_acc and amt_nxt:
                merged.append(acc)
                acc = nxt
            else:
                acc = f"{acc}, {nxt}"
        merged.append(acc)
        clauses.extend(merged)
    return clauses


def _infer_semantic_direction(clause: str) -> str:
    """Infer 'income' vs 'expense' from subject-verb-object cashflow semantics (not naive keywords)."""
    raw = str(clause or "").strip()
    if not raw:
        return "expense"
    if raw.startswith("+"):
        return "income"
    if raw.startswith("-"):
        return "expense"
    if re.search(r"(?:^|\s)\+\s*\d", raw):
        return "income"
    if re.search(r"(?:^|\s)-\s*\d", raw):
        return "expense"

    low = re.sub(r"\s+", " ", raw.lower()).strip()
    u = strip_vietnamese_accents(low)

    # Strip leading time/filler adverbs to inspect the true grammatical subject/verb at the head of the clause
    time_prefix = r"^(?:(?:hom nay|hom qua|hom kia|nay|sang nay|trua nay|chieu nay|toi nay|toi qua|dem qua|sang|trua|chieu|toi|dem|vua moi|vua|luc nay|hoi nay|moi)\s+)*"
    head_u = re.sub(time_prefix, "", u).strip()
    head_low = re.sub(
        r"^(?:(?:hôm nay|hôm qua|hôm kia|nay|sáng nay|trưa nay|chiều nay|tối nay|tối qua|đêm qua|sáng|trưa|chiều|tối|đêm|vừa mới|vừa|lúc nãy|hồi nãy|mới)\s+)*",
        "",
        low,
    ).strip()

    # 1. Explicit outgoing action where the USER is the sender/payer (e.g. "ck trả nợ bạn", "bắn cho mẹ", "trả nợ thẻ", "cho bạn vay")
    if re.match(
        r"^(?:(?:minh|toi|to|tao)\s+)?(?:ck|chuyen khoan|chuyen tien|chuyen|gui tien|gui|dua tien|dua)\s+(?:tra|cho|toi|sang|vao|tien|khoan|no)\b",
        head_u,
    ):
        return "expense"
    if re.match(r"^(?:(?:mình|tôi|tớ|tao)\s+)?bắn\s+(?:tiền\s+)?(?:cho|trả|sang|vào)\b", head_low):
        return "expense"
    if re.match(r"^(?:(?:minh|toi|to|tao)\s+)?ban tien\b", head_u):
        return "expense"
    if re.match(
        r"^(?:(?:minh|toi|to|tao)\s+)?(?:tra no|tra tien|tra gop|tra luong|thanh toan|dong tien|dong hoc phi|dong quy|nop tien|nop phat|ung tien|dat coc|coc tien|coc phong|mung cuoi|bieu|tang)\b",
        head_u,
    ):
        return "expense"
    if re.match(
        r"^(?:(?:mình|tôi|tớ|tao)\s+)?cho\s+(?:bạn|đứa bạn|em|anh|chị|cháu|mẹ|bố|ba|má|người nhà|\w+\s+(?:vay|mượn))\b",
        head_low,
    ):
        return "expense"
    if re.match(r"^(?:(?:minh|toi|to|tao)\s+)?cho\s+\w+\s+(?:vay|muon)\b", head_u):
        return "expense"

    # 2. Third-party subject sending/repaying/gifting/refunding money TO the user
    # Accented check first to distinguish 'bạn' (friend) vs 'bắn' (shoot/transfer) vs 'bán' (sell)
    if re.search(
        r"\b(?:bạn|đứa bạn|nhỏ bạn|thằng\s+\w+|con\s+\w+|anh\s+\w+|chị\s+\w+|em\s+\w+|cô\s+\w+|chú\s+\w+|bác\s+\w+|mẹ|bố|ba|má|ông|bà|gia đình|người nhà|khách|khách hàng|sếp|công ty|cty|shop|shopee|lazada|tiki|tiktok|momo|zalopay|ngân hàng)\s+(?:vừa\s+|mới\s+)?(?:ck|chuyển khoản|chuyển|bắn|gửi|cho|tặng|biếu|lì xì|trả nợ|trả tiền|trả lại|trả|hoàn|hoàn tiền|cọc|đặt cọc|thanh toán|trả lương)\b",
        head_low,
    ):
        return "income"
    # Unaccented third-party subject check (for unaccented typing like "ban ck tra no 2 cu", "khach coc don 500k", "me chuyen 2tr")
    if re.search(
        r"\b(?:ban|dua ban|thang\s+\w+|anh\s+\w+|chi\s+\w+|me|bo|khach|khach hang|sep|cong ty|cty|shop|shopee|lazada|tiki|tiktok|ngan hang)\s+(?:vua\s+|moi\s+)?(?:ck|chuyen khoan|chuyen|gui|tang|bieu|li xi|tra no|tra tien|tra lai|hoan|hoan tien|coc|dat coc|thanh toan|tra luong)\b",
        head_u,
    ):
        return "income"
    if re.search(r"\b(?:mẹ|bố|ba|má|ông|bà|sếp|bạn)\s+cho\b", head_low):
        return "income"

    # 3. Direct incoming verbs / income nouns (excluding outgoing 'trả lương ...')
    if re.search(r"\bbán\s+.+\s+được\b", head_low) or re.search(r"\bban\s+(?:do cu|thanh ly|may|xe|dien thoai)\b", head_u):
        return "income"
    if re.search(
        r"\b(?:nhan luong|luong ve|luong thang|tien luong|ung luong|thuong tet|thuong du an|tien thuong|nhan thuong|bonus|salary|thu nhap|freelance|tro cap|hoc bong|co tuc|lai tiet kiem|tien lai|hoan tien|duoc hoan|duoc cho|duoc tang|duoc tra|duoc li xi|nhan duoc|nhan tien|nhan ck|tien ve|chuyen den|ghi co|trung thuong|thu no|doi duoc no|khach tra)\b",
        head_u,
    ):
        return "income"
    if re.search(r"(?<!tra )(?<!trả )\bluong\b", head_u):
        return "income"

    return "expense"


def _condense_core_description(remainder: str, tx_type: str) -> str:
    """Condense messy conversational remainder into a clean, natural core transaction description."""
    s = str(remainder or "")
    # Remove explicit date tokens & relative date words
    s = re.sub(r"\b\d{1,2}[/-]\d{1,2}[/-]20\d{2}\b", " ", s)
    s = re.sub(r"\b20\d{2}[/-]\d{1,2}[/-]\d{1,2}\b", " ", s)
    s = re.sub(r"(?<![\d/])\d{1,2}[/-]\d{1,2}(?![\d/])", " ", s)
    s = re.sub(
        r"\b(?:hôm nay|hom nay|hôm qua|hom qua|hôm kia|hom kia|sáng nay|sang nay|trưa nay|trua nay|chiều nay|chieu nay|tối nay|toi nay|tối qua|toi qua|đêm qua|dem qua)\b",
        " ",
        s,
        flags=re.IGNORECASE,
    )
    s = re.sub(r"\s+", " ", s).strip(" -,:;.!?+")

    # Strip leading conversational / time-of-day fillers (keeps 'ăn sáng' intact because 'ăn' is first!)
    prev = None
    while prev != s:
        prev = s
        s = re.sub(
            r"^(?:nay|sáng|sang|trưa|trua|chiều|chieu|tối|toi|đêm|dem|vừa mới|vua moi|vừa|vua|lúc nãy|luc nay|hồi nãy|hoi nay|mới|moi|mình|minh|tôi|toi|tớ|to)\s+",
            "",
            s,
            flags=re.IGNORECASE,
        ).strip(" -,:;.!?+")

    # Strip leading 'đi ' ONLY before action verbs (so 'đi ăn phở' -> 'ăn phở', while 'đi chợ' / 'đi taxi' stays intact!)
    s = re.sub(
        r"^(?:đi|di)\s+(?=(?:ăn|an|uống|uong|mua|đổ|do|cắt|cat|gội|goi|khám|kham|xem|hát|hat|chơi|choi|tập|tap|nhậu|nhau|gửi|gui|rửa|rua|sửa|sua|thay|đóng|dong|nộp|nop|làm|lam|in|photocopy)\b)",
        "",
        s,
        flags=re.IGNORECASE,
    )

    # Strip trailing price-connector filler words ('hết', 'mất', 'tốn', 'tầm', 'khoảng'...)
    prev = None
    while prev != s:
        prev = s
        s = re.sub(
            r"\s+(?:hết|het|mất|mat|tốn|ton|tầm|tam|khoảng|khoang|cỡ|co|với giá|voi gia|giá|gia|tổng cộng|tong cong|tổng|tong|là|la|vào lúc|vao luc|lúc|luc|ngày|ngay)$",
            "",
            s,
            flags=re.IGNORECASE,
        ).strip(" -,:;.!?+")

    # Strip mid-sentence 'hết / mất / tốn' left behind when amount sat before a location phrase
    s = re.sub(
        r"\s+\b(?:hết|mất|tốn|tầm|khoảng)\b(?=\s+(?:ở|tại|cùng|với|cho|ngoài|trong|gần)\b)",
        "",
        s,
        flags=re.IGNORECASE,
    )

    # Expand common shorthand into clean Vietnamese
    shorthand_map = [
        (r"\bck\b", "chuyển khoản"),
        (r"\bcf\b", "cà phê"),
        (r"\bts\b", "trà sữa"),
        (r"\bđt\b", "điện thoại"),
    ]
    for pat, repl in shorthand_map:
        s = re.sub(pat, repl, s, flags=re.IGNORECASE)

    s = re.sub(r"\s+", " ", s).strip(" -,:;.!?+")
    if not s:
        return "Thu nhập nhanh" if tx_type == "income" else "Chi tiêu tiền mặt"
    return s[0].upper() + s[1:]


def _extract_quick_text_with_llm(raw_text: str, api_key: str) -> list[dict[str, Any]] | None:
    """Tier-1 AI Semantic Extraction using Structured JSON output when an API key is configured."""
    active_key = resolve_saved_api_key(api_key)
    if not active_key:
        return None
    today_str = date.today().strftime("%Y-%m-%d")
    yesterday_str = (date.today() - timedelta(days=1)).strftime("%Y-%m-%d")
    prompt = (
        "Phân tích văn bản ghi chép tài chính tự do tiếng Việt dưới đây và bóc tách thành danh sách giao dịch JSON.\n"
        f"Ngày hôm nay: {today_str} (hôm qua: {yesterday_str}).\n"
        "QUY TẮC BẮT BUỘC:\n"
        "1. Hiểu đúng tiếng lóng tiền tệ VN: k/ngàn/nghìn/cành=1.000, xị=10.000, lít=100.000, củ/tr/triệu/chai/m=1.000.000, 'rưỡi'=+0.5 đơn vị (VD '2 củ rưỡi'=2500000, '1tr5'=1500000, '70 nghìn'=70000). Không lấy nhầm số lượng món ('2 bát') hay ngày tháng ('23/11') làm số tiền.\n"
        "2. Phân biệt chuẩn xác `type` theo NGỮ CẢNH DÒNG TIỀN CỦA NGƯỜI DÙNG:\n"
        "   - `income`: tiền chảy VÀO túi người dùng (VD: 'bạn ck trả nợ 2 củ', 'mẹ cho 1tr5', 'khách cọc 500k', 'nhận lương', 'hoàn tiền'). Khi `type`='income' thì `category`='Income'.\n"
        "   - `expense`: tiền chảy RA khỏi túi người dùng (VD: 'ck trả nợ bạn 2 củ', 'nay đi ăn phở hết 50k', 'đổ xăng 70 nghìn', 'cho bạn vay 500k', 'đóng tiền trọ').\n"
        "3. `description`: Cô đọng ngắn gọn, sạch đẹp, bỏ từ thừa ('nay', 'đi', 'hết', 'mất', số tiền), viết hoa chữ đầu, mở rộng 'ck' -> 'chuyển khoản' (VD: 'nay đi ăn phở hết 50k' -> 'Ăn phở'; 'bạn ck trả nợ 2 củ' -> 'Bạn chuyển khoản trả nợ').\n"
        "4. Nếu câu có nhiều khoản chi/thu (ngăn bởi dấu phẩy, xuống dòng, 'rồi'...), tách đủ từng giao dịch.\n"
        "5. `category` chi tiêu chỉ chọn 1 trong: Food, Shopping, Transport, Bills, Entertainment, Other.\n\n"
        "Trả về DUY NHẤT JSON hợp lệ dạng:\n"
        '{"transactions": [{"date": "YYYY-MM-DD", "description": "Ăn phở", "amount": 50000, "type": "expense", "category": "Food", "ai_note": "nhận xét ngắn 1 câu"}]}\n\n'
        f"Văn bản người dùng nhập:\n{raw_text.strip()}"
    )
    llm_txt, llm_src = generate_universal_reply(
        user_message=prompt,
        system_instruction="Bạn là bộ NLU bóc tách giao dịch tài chính cá nhân tiếng Việt chính xác tuyệt đối. Chỉ trả về JSON hợp lệ.",
        api_key=active_key,
        max_tokens=650,
        temperature=0.05,
    )
    if not llm_txt:
        return None
    m_json = re.search(r"\{.*\}", llm_txt, flags=re.S)
    if not m_json:
        return None
    try:
        payload = json.loads(m_json.group(0))
        raw_items = payload.get("transactions")
        if not isinstance(raw_items, list) or not raw_items:
            return None
        valid_cats = {"Food", "Shopping", "Transport", "Bills", "Entertainment", "Other"}
        parsed_out: list[dict[str, Any]] = []
        for it in raw_items:
            if not isinstance(it, dict):
                continue
            amt = _parse_numeric_amount_safe(it.get("amount"))
            if amt <= 0 or amt > MAX_QUICK_TX_AMOUNT:
                continue
            tx_type = "income" if str(it.get("type", "")).strip().lower() == "income" else "expense"
            desc = str(it.get("description") or "").strip()
            if not desc:
                desc = "Thu nhập nhanh" if tx_type == "income" else "Chi tiêu tiền mặt"
            desc = desc[0].upper() + desc[1:]
            raw_dt = str(it.get("date") or "").strip()
            tx_date = raw_dt if re.match(r"^20\d{2}-\d{2}-\d{2}$", raw_dt) else _detect_date_from_text(raw_dt or raw_text)
            cat = str(it.get("category") or "").strip()
            if tx_type == "income":
                cat = "Income"
            elif cat not in valid_cats:
                cat, _, _ = predict_single_transaction(desc, tx_type, amount=amt)
            parsed_out.append(
                {
                    "date": tx_date,
                    "description": desc,
                    "amount": float(round(amt)),
                    "type": tx_type,
                    "category": cat,
                    "confidence": 0.98,
                    "method": f"AI Semantic ({llm_src})",
                    "source_type": "quick_text",
                    "transfer_memo": "",
                    "ai_note": str(it.get("ai_note") or f"AI ({llm_src}) nhận diện ngữ cảnh tự động."),
                }
            )
        return parsed_out if parsed_out else None
    except Exception:
        return None


_NEG_AMOUNT_RE = re.compile(
    r"(?:^|[\s,;:(])[-\u2212]\s*\d+(?:[.,]\d+)?\s*"
    r"(?:tỷ|ty|tỉ|củ|cu|triệu|trieu|tr|chai|m|nghìn|nghin|ngàn|ngan|cành|canh|k|ng|xu|lít|lit|lốp|lop|xị|xi|vnd|vnđ|đồng|dong|đ|d)?\b",
    flags=re.IGNORECASE,
)


def validate_quick_text_bounds(raw_text: str, lang: str = "vi") -> str | None:
    """Reject explicit negative amounts (e.g. `mua đồ -500k`) and amounts > 100B VND before quick-text parsing."""
    text_clean = str(raw_text or "").strip()
    if not text_clean:
        return None
    is_en = str(lang or "vi").strip().lower() == "en"
    for clause in _split_freeform_clauses(text_clean):
        masked = _mask_non_monetary_spans(clause)
        if _NEG_AMOUNT_RE.search(masked):
            return (
                "Amount cannot be negative. Please enter a positive amount (e.g. `shopping 500k`)."
                if is_en
                else "Số tiền không được là số âm. Vui lòng nhập số dương (ví dụ: `mua đồ 500k`)."
            )
        amt, _ = _parse_amount_from_text(clause)
        if amt is not None and amt > MAX_QUICK_TX_AMOUNT:
            return (
                "Amount exceeds the maximum allowed limit (100B VND per transaction)."
                if is_en
                else "Số tiền vượt quá giới hạn cho phép (tối đa 100 tỷ đ mỗi giao dịch)."
            )
    return None


def parse_quick_text(raw_text: str, api_key: str = "", use_ai: bool = True) -> list[dict[str, Any]]:
    """Parse free-form Vietnamese financial text (slang, typos, inverted word order, multi-item sentences).

    Uses Hybrid AI-First Semantic Extraction:
    - Tier 1: LLM Structured JSON when an API key is available and `use_ai=True`.
    - Tier 2: Deterministic Vietnamese Financial NLU + Scikit-learn ML (instant, 100% offline-capable).
    """
    text_clean = str(raw_text or "").strip()
    if not text_clean:
        return []

    # Always compute deterministic NLU result first (fast <2ms baseline & cross-check)
    local_results: list[dict[str, Any]] = []
    valid_clauses: list[str] = []
    for clause in _split_freeform_clauses(text_clean):
        masked_clause = _mask_non_monetary_spans(clause)
        if _NEG_AMOUNT_RE.search(masked_clause):
            continue
        amt, remainder = _parse_amount_from_text(clause)
        if amt is None or amt <= 0 or amt > MAX_QUICK_TX_AMOUNT:
            continue
        valid_clauses.append(clause)
        tx_type = _infer_semantic_direction(clause)
        tx_date = _detect_date_from_text(clause)
        desc_clean = _condense_core_description(remainder, tx_type)
        cat, conf, method = predict_single_transaction(f"{desc_clean} {clause}", tx_type, amount=amt)
        local_results.append(
            {
                "date": tx_date,
                "description": desc_clean,
                "amount": float(amt),
                "type": tx_type,
                "category": cat,
                "confidence": conf,
                "confidence_level": classify_confidence_level(conf),
                "needs_confirmation": bool(conf < 0.5),
                "method": method,
                "source_type": "quick_text",
                "transfer_memo": "",
                "ai_note": f"Bóc tách ngữ nghĩa tự động ({method}, độ tin cậy {int(round(conf * 100))}%).",
            }
        )

    if not valid_clauses:
        return []

    # Tier 1 LLM Semantic Extraction when API key is configured
    if use_ai and resolve_saved_api_key(api_key):
        llm_results = _extract_quick_text_with_llm("\n".join(valid_clauses), api_key=api_key)
        if llm_results:
            return llm_results

    return local_results


def parse_bank_notification(
    raw_alert: str,
    monthly_budget: float = 9_500_000,
    api_key: str = "",
    *,
    lang: str = "vi",
) -> dict[str, Any] | None:
    """Parse a Vietnamese bank/e-wallet notification and run AI analysis on transfer content (memo)."""
    text = str(raw_alert).strip()
    if not text:
        return None

    # 1. Detect bank / e-wallet provider
    banks = [
        ("MBBank", ["mbbank", "mb bank", "mb:"]),
        ("Vietcombank", ["vietcombank", "vcb:", "vcb ", "vcbdigibank"]),
        ("Techcombank", ["techcombank", "tcb:", "tcb "]),
        ("ACB", ["acb:", "ngan hang acb", "acb "]),
        ("TPBank", ["tpbank", "tpb:"]),
        ("VPBank", ["vpbank", "vpb:"]),
        ("BIDV", ["bidv", "smartbanking"]),
        ("VietinBank", ["vietinbank", "ctg:", "ipay"]),
        ("Agribank", ["agribank"]),
        ("Sacombank", ["sacombank", "stb:"]),
        ("VIB", ["vib:", "myvib"]),
        ("MoMo", ["momo"]),
        ("ZaloPay", ["zalopay"]),
        ("VNPay", ["vnpay"]),
    ]
    bank_name = "Ngân hàng trực tuyến"
    low = text.lower()
    for name, kws in banks:
        if any(k in low for k in kws):
            bank_name = name
            break

    # Strip balance/fee segments on a temporary copy so 'SD: 12,451,000 VND' is NEVER mistaken for transaction amount
    text_no_balance = re.sub(
        r"\b(?:SD|Số dư(?:\s*khả dụng|\s*cuối)?|So du(?:\s*kha dung|\s*cuoi)?|Available balance|Ending balance|Current balance|Phí giao dịch|Phi giao dich|Transaction fee)\b\s*[:\-]?\s*(?:(?:Available balance|Transaction fee)\s*[:\-]?\s*)?[+-]?\s*\d[\d.,]*\s*(?:vnd|vnđ|đ|d)?",
        " ",
        text,
        flags=re.IGNORECASE,
    )

    # 2. Detect direction (+ income vs - expense) & signed amount
    tx_type = "expense"
    amount = None
    m_signed = re.search(
        r"(?:^|[\s:(])([+-])\s*(\d{1,3}(?:[.,]\d{3})+|\d+(?:[.,]\d+)?\s*(?:tr|triệu|trieu|củ|nghìn|nghin|ngàn|k)|\d{4,10}\s*(?:vnd|vnđ|đ|d\b))\s*(?:vnd|vnđ|đ|d\b)?",
        text_no_balance,
        flags=re.IGNORECASE,
    )
    if m_signed:
        sign = m_signed.group(1)
        tx_type = "income" if sign == "+" else "expense"
        amt_parsed, _ = _parse_amount_from_text(m_signed.group(2))
        amount = amt_parsed
    if amount is None:
        m_labeled_amt = re.search(
            r"(?:Số tiền giao dịch|So tien giao dich|Transaction amount|Số tiền thanh toán|Số tiền|So tien)\s*[:\-]?\s*(?:Transaction amount\s*[:\-]?\s*)?([+-]?\s*\d{1,3}(?:[.,]\d{3})+|\d+(?:[.,]\d+)?\s*(?:tr|triệu|k)|\d{4,10})\s*(?:vnd|vnđ|đ|d)?",
            text_no_balance,
            flags=re.IGNORECASE,
        )
        if m_labeled_amt:
            raw_lbl = m_labeled_amt.group(1).strip()
            if raw_lbl.startswith("+"):
                tx_type = "income"
            elif raw_lbl.startswith("-"):
                tx_type = "expense"
            amount, _ = _parse_amount_from_text(raw_lbl)
    if amount is None:
        amount, _ = _parse_amount_from_text(text_no_balance)

    if not m_signed:
        is_explicit_outgoing = any(
            k in low
            for k in (
                "chuyển tiền ngoài", "chuyen tien ngoai", "chuyển tiền trong", "chuyen tien trong",
                "interbank transfer", "tài khoản nguồn", "tai khoan nguon", "debit account",
                "ghi nợ", "ghi no", "thanh toán", "thanh toan", "chuyển thành công", "chuyen thanh cong",
                "bạn vừa chuyển", "ban vua chuyen", "trừ tiền", "tru tien",
            )
        )
        if not is_explicit_outgoing and (
            any(
                k in low
                for k in (
                    "ghi có", "ghi co", "nhận tiền", "nhan tien", "vừa nhận", "vua nhan",
                    "chuyển đến", "chuyen den", "cộng tiền", "cong tien", "cộng ", "hoàn tiền", "hoan tien",
                )
            )
            or _infer_semantic_direction(text) == "income"
        ):
            tx_type = "income"

    if amount is None or amount <= 0:
        return None

    tx_date = _detect_date_from_text(text)

    # 3. Extract transfer memo (supports single-line SMS and bilingual multi-line bank HTML tables)
    memo = ""
    m_memo = re.search(
        r"\b(?:Nội dung giao dịch|Noi dung giao dich|Nội dung chuyển khoản|Noi dung chuyen khoan|Nội dung chuyển tiền|Noi dung chuyen tien|Transaction remark)\b\s*[:\-]?\s*(?:Transaction remark\s*[:\-]?\s*)?([^\n]+)",
        text,
        flags=re.IGNORECASE,
    )
    if not m_memo:
        m_memo = re.search(
            r"\b(?:ND|Nội dung|Noi dung|Lời nhắn|Loi nhan|Content)\b\s*[:\-]\s*([^\n]+)",
            text,
            flags=re.IGNORECASE,
        )
    if m_memo:
        memo = m_memo.group(1).strip()
    else:
        memo = text[:140]

    # Strip technical bank routing noise (e.g. 'MBVCB.12345.6789 ', 'IBFT ') ONLY for display/ML, keeping raw `memo` intact
    clean_memo_display = re.sub(r"^(?:MBVCB\.\d+(?:\.\d+)*|IBFT|QR\s*-\s*)\s*", "", memo, flags=re.IGNORECASE).strip(" .:-") or memo
    short_desc = f"{bank_name} · {clean_memo_display[:64]}" if clean_memo_display else f"Giao dịch {bank_name}"
    cat, conf, method = predict_single_transaction(f"{bank_name} {clean_memo_display}", tx_type, amount=amount)

    # 4. AI Contextual Analysis of Transfer Content
    budget_pct = (amount / monthly_budget * 100.0) if monthly_budget > 0 else 0.0
    memo_low = memo.lower()

    is_en = str(lang or "vi").strip().lower() == "en"
    cat_vi_map = {
        "Food": "Ăn uống",
        "Shopping": "Mua sắm",
        "Transport": "Di chuyển",
        "Bills": "Hóa đơn",
        "Entertainment": "Giải trí",
        "Other": "Khác",
        "Income": "Thu nhập",
    }
    cat_en_map = {
        "Food": "Food & Dining",
        "Shopping": "Shopping",
        "Transport": "Transport",
        "Bills": "Bills & Rent",
        "Entertainment": "Entertainment",
        "Other": "Other",
        "Income": "Income",
    }
    cat_disp = cat_en_map.get(cat, cat) if is_en else cat_vi_map.get(cat, cat)

    # Intent tagging
    if tx_type == "income":
        if any(k in memo_low for k in ("luong", "lương", "salary", "thuc tap")):
            intent_tag = "Recurring income (Salary / Internship)" if is_en else "Thu nhập định kỳ (Lương / Thực tập)"
            advice = (
                "Consider setting aside 20% into your emergency fund first."
                if is_en
                else "Nên trích ngay 20% vào quỹ dự phòng trước khi chi tiêu trong tháng."
            )
        elif any(k in memo_low for k in ("hoan tien", "hoàn tiền", "refund")):
            intent_tag = "Order refund" if is_en else "Hoàn tiền đơn hàng"
            advice = (
                "Refund recorded — helps offset your monthly spending budget."
                if is_en
                else "Khoản hoàn tiền đã giúp bù đắp lại ngân sách chi tiêu."
            )
        else:
            intent_tag = "Incoming bank transfer" if is_en else "Chuyển khoản nhận tiền"
            advice = (
                "Additional income logged — net cashflow improved."
                if is_en
                else "Ghi nhận nguồn thu bổ sung — dòng tiền tích lũy tăng tích cực."
            )
    else:
        if any(k in memo_low for k in ("chia tien", "chia tiền", "campuchia", "nhom", "nhóm")):
            intent_tag = "Group dining / shared bill" if is_en else "Chia tiền ăn uống / sinh hoạt nhóm"
            advice = (
                "Group outings add up quickly on weekends — consider a weekly cap."
                if is_en
                else "Giao dịch nhóm dễ phát sinh lặp lại cuối tuần — cân nhắc đặt hạn mức đi chơi mỗi tuần."
            )
        elif any(k in memo_low for k in ("phong tro", "phòng trọ", "thue nha", "thuê nhà", "dien nuoc", "điện nước")):
            intent_tag = "Recurring rent / utility bill" if is_en else "Thanh toán hóa đơn cố định định kỳ"
            advice = (
                "Essential fixed bill — automatically factored into next month's forecast."
                if is_en
                else "Khoản cố định thiết yếu — CapyGo sẽ tự động đưa vào lịch dự báo chi phí tháng sau."
            )
        elif any(k in memo_low for k in ("shopee", "tiktok", "lazada", "tiki", "don hang", "đơn hàng")):
            intent_tag = "E-commerce shopping" if is_en else "Mua sắm thương mại điện tử"
            advice = (
                "Double-check whether this was planned or an impulse flash-sale purchase."
                if is_en
                else "Kiểm tra lại xem món đồ nằm trong kế hoạch hay mua theo cảm hứng flash-sale."
            )
        elif any(k in memo_low for k in ("tra no", "trả nợ", "vay", "muon", "mượn")):
            intent_tag = "Personal loan / repayment transfer" if is_en else "Chuyển khoản vay / trả nợ cá nhân"
            advice = (
                "Keep a clear recipient note to separate debt repayment from regular consumption."
                if is_en
                else "Ghi chú rõ người nhận để tránh nhầm lẫn vào chi tiêu tiêu dùng hàng tháng."
            )
        else:
            intent_tag = f"Online payment ({cat_disp})" if is_en else f"Thanh toán trực tuyến ({cat_disp})"
            advice = (
                "Auto-categorized and applied to your current period cashflow."
                if is_en
                else "Đã phân loại tự động và cập nhật vào dòng tiền tháng hiện tại."
            )

    risk_flag = ""
    if tx_type == "expense" and budget_pct >= 25.0:
        risk_flag = (
            f" Warning: This single transaction uses {budget_pct:.1f}% of your monthly budget!"
            if is_en
            else f" Cảnh báo: Giao dịch đơn lẻ này chiếm tới {budget_pct:.1f}% ngân sách cả tháng!"
        )

    ai_analysis = (
        f"**Bank / Wallet:** {bank_name} · **Context:** {intent_tag}. "
        f"Impact ~{budget_pct:.1f}% of monthly budget.{risk_flag} **Tip:** {advice}"
        if is_en
        else f"**Ngân hàng / Ví:** {bank_name} · **Ngữ cảnh:** {intent_tag}. "
        f"Tác động ~{budget_pct:.1f}% ngân sách tháng.{risk_flag} **Gợi ý:** {advice}"
    )

    # Optional LLM deep analysis of transfer memo when API key is configured (accepts AQ., AIza, sk-, gsk_)
    active_key = resolve_saved_api_key(api_key)
    if active_key:
        prompt = (
            f"Phân tích ngắn gọn (2-3 câu tiếng Việt) nội dung chuyển khoản ngân hàng sau:\n"
            f"- Ngân hàng: {bank_name}\n"
            f"- Số tiền: {'+' if tx_type == 'income' else '-'}{int(amount):,} VND (tương đương {budget_pct:.1f}% ngân sách tháng)\n"
            f"- Nội dung chuyển khoản: \"{memo}\"\n"
            f"- Danh mục ML dự đoán: {cat}\n"
            "Hãy chỉ ra: (1) Mục đích giao dịch thực tế, (2) Có dấu hiệu bất thường/rủi ro hoặc lặp lại không, (3) 1 lời khuyên ngắn gọn."
        )
        llm_txt, _ = generate_universal_reply(
            user_message=prompt,
            system_instruction="Bạn là chuyên gia phân tích giao dịch tài chính cá nhân tại Việt Nam.",
            api_key=active_key,
            max_tokens=260,
            temperature=0.3,
        )
        if llm_txt:
            ai_analysis = llm_txt

    ref_code = extract_transaction_reference(text)
    tx_ts = extract_exact_timestamp(text, fallback_date=tx_date)
    counterparty = extract_account_or_counterparty(text)

    return {
        "bank_name": bank_name,
        "date": tx_date,
        "tx_timestamp": tx_ts,
        "reference_code": ref_code,
        "counterparty": counterparty,
        "description": short_desc,
        "amount": float(amount),
        "type": tx_type,
        "category": cat,
        "confidence": conf,
        "method": method,
        "source_type": "bank_sync",
        "transfer_memo": memo,
        "intent_tag": intent_tag,
        "ai_note": ai_analysis,
    }


def _prepare_vision_image(image_bytes: bytes, mime_type: str) -> tuple[bytes, str]:
    """Fix EXIF rotation (important for phone photos of handwritten notes/bills) & ensure crisp JPEG/PNG."""
    try:
        from PIL import Image, ImageOps

        img = Image.open(io.BytesIO(image_bytes))
        img = ImageOps.exif_transpose(img)
        if img.mode not in ("RGB", "L"):
            img = img.convert("RGB")
        # Resize oversized camera images while keeping handwriting crisp (max 1600px)
        max_side = 1600
        if max(img.size) > max_side:
            img.thumbnail((max_side, max_side))
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=92)
        return buf.getvalue(), "image/jpeg"
    except Exception:
        return image_bytes, mime_type or "image/jpeg"


def _parse_numeric_amount_safe(raw_val: Any) -> float:
    """Safely parse integer/float/formatted VND amount from Vision JSON."""
    if isinstance(raw_val, (int, float)):
        return abs(float(raw_val))
    s = str(raw_val or "").strip()
    if not s:
        return 0.0
    parsed, _ = _parse_amount_from_text(s)
    if parsed:
        return float(parsed)
    digits = re.sub(r"[^\d]", "", s)
    return float(digits) if digits else 0.0


def parse_budget_input(raw_text: str, lang: str = "vi") -> tuple[float | None, str | None]:
    """Parse free-form monthly budget text ('3000000', '3.000.000', '3tr', '3 triệu', '3 củ', '5tr5').

    Validates strict bounds [100,000 VND .. 10,000,000,000 VND] and rejects negative or non-numeric junk.
    Returns `(budget_amount, error_message)`.
    """
    s = str(raw_text or "").strip()
    if not s:
        return None, (
            "Vui lòng nhập số tiền ngân sách (VD: 3.000.000, 3tr, 5 củ, 5tr5)."
            if lang == "vi"
            else "Please enter a monthly budget amount (e.g. 3,000,000, 3tr, 5tr5)."
        )
    if s.startswith("-") or re.search(r"(?:^|\s)-\s*\d", s):
        return None, (
            "Ngân sách phải là số tiền dương lớn hơn 0."
            if lang == "vi"
            else "Monthly budget must be a positive amount."
        )

    # Allow plain multi-digit numbers (including 10-12 digits for 1B-10B VND) as well as colloquial units
    compact_digits = re.sub(r"\s+", "", s)
    if re.fullmatch(r"\+?\d{1,13}", compact_digits):
        val, rem = float(int(compact_digits.lstrip("+"))), ""
    else:
        val, rem = _parse_amount_from_text(s)
    rem_clean = re.sub(r"\b(?:vnd|vnđ|đồng|dong|đ|d|tháng|thang|month|mo|/)\b", "", str(rem or ""), flags=re.IGNORECASE)
    rem_clean = re.sub(r"[\s.,:/\-]+", "", rem_clean)
    if val is None or rem_clean:
        return None, (
            "Định dạng số tiền không hợp lệ. Hãy nhập như: `3.000.000`, `3tr`, `3 triệu`, `3 củ` hoặc `5tr5`."
            if lang == "vi"
            else "Invalid budget format. Try `3,000,000`, `3tr`, `3.5tr`, or `5000000`."
        )
    if val < 100_000:
        return None, (
            "Ngân sách tối thiểu là 100.000 đ / tháng."
            if lang == "vi"
            else "Minimum monthly budget is 100,000 đ."
        )
    if val > 10_000_000_000:
        return None, (
            "Ngân sách tối đa là 10.000.000.000 đ (10 tỷ đ) / tháng."
            if lang == "vi"
            else "Maximum monthly budget is 10,000,000,000 đ."
        )
    return float(round(val)), None


def parse_strict_vnd_input(
    raw_text: Any,
    *,
    min_val: float = 0.0,
    max_val: float = 10_000_000_000.0,
    lang: str = "vi",
    label_vi: str = "Số tiền",
    label_en: str = "Amount",
) -> tuple[float | None, str | None]:
    """Parse numeric or shorthand VND input strictly (rejects empty, 'abc', negative, or out-of-range)."""
    is_en = str(lang or "vi").strip().lower() == "en"
    lbl = label_en if is_en else label_vi
    s = str(raw_text if raw_text is not None else "").strip()
    if not s:
        return None, (
            f"Please enter {lbl.lower()}."
            if is_en
            else f"Vui lòng nhập {lbl.lower()}."
        )
    if s.startswith("-") or s.startswith("\u2212") or re.search(r"(?:^|\s)[-\u2212]\s*\d", s):
        min_fmt = f"{int(round(min_val)):,}" if is_en else f"{int(round(min_val)):,}".replace(",", ".")
        max_fmt = f"{int(round(max_val)):,}" if is_en else f"{int(round(max_val)):,}".replace(",", ".")
        return None, (
            f"{lbl} must be between {min_fmt} and {max_fmt} VND."
            if is_en
            else f"{lbl} phải từ {min_fmt} đ đến {max_fmt} đ."
        )

    compact_digits = re.sub(r"\s+", "", s)
    if re.fullmatch(r"\+?0+", compact_digits):
        val, rem = 0.0, ""
    elif re.fullmatch(r"\+?\d{1,13}", compact_digits):
        val, rem = float(int(compact_digits.lstrip("+"))), ""
    elif re.fullmatch(r"\+?\d{1,3}(?:[.,]\d{3})+", compact_digits):
        digits_only = re.sub(r"[.,]", "", compact_digits.lstrip("+"))
        val, rem = float(int(digits_only)), ""
    else:
        val, rem = _parse_amount_from_text(s)

    rem_clean = re.sub(r"\b(?:vnd|vnđ|đồng|dong|đ|d|tháng|thang|month|mo|/)\b", "", str(rem or ""), flags=re.IGNORECASE)
    rem_clean = re.sub(r"[\s.,:/\-]+", "", rem_clean)
    if val is None or rem_clean:
        return None, (
            f"Invalid {lbl.lower()} format. Enter numbers or shorthand (e.g. 500,000, 500k, 10tr)."
            if is_en
            else f"{lbl} không đúng định dạng. Vui lòng nhập số hợp lệ (VD: 500.000, 500k, 10tr)."
        )

    if val < min_val or val > max_val:
        min_fmt = f"{int(round(min_val)):,}" if is_en else f"{int(round(min_val)):,}".replace(",", ".")
        max_fmt = f"{int(round(max_val)):,}" if is_en else f"{int(round(max_val)):,}".replace(",", ".")
        return None, (
            f"{lbl} must be between {min_fmt} and {max_fmt} VND."
            if is_en
            else f"{lbl} phải từ {min_fmt} đ đến {max_fmt} đ."
        )
    return float(round(val)), None


def parse_bill_image(
    image_bytes: bytes,
    filename: str = "receipt.jpg",
    mime_type: str = "image/jpeg",
    api_key: str = "",
) -> dict[str, Any]:
    """Extract receipt, bank transfer screenshot, or handwritten note via Multimodal Vision AI."""
    active_key = resolve_saved_api_key(api_key)
    today_str = date.today().strftime("%Y-%m-%d")
    vision_err = ""

    if active_key:
        norm_bytes, norm_mime = _prepare_vision_image(image_bytes, mime_type)
        prompt = (
            "Bạn là chuyên gia OCR tài chính đa phương thức tại Việt Nam — đọc chính xác CẢ 3 LOẠI ẢNH:\n"
            "1) Biên lai / ảnh chụp màn hình ngân hàng & ví điện tử (Agribank, MBBank, Vietcombank, Techcombank, VietinBank, BIDV, ACB, TPBank, VPBank, MoMo, ZaloPay...)\n"
            "2) Hóa đơn in siêu thị, nhà hàng, quán ăn, cà phê, điện nước, dịch vụ\n"
            "3) SỔ CHI TIÊU / GHI CHÚ CHỮ VIẾT TAY tiếng Việt (có dấu hoặc không dấu, viết tắt kiểu 35k, 70 nghìn, 2 củ, 1tr5, 50.000đ...; bỏ qua các dòng bị gạch xóa).\n\n"
            "QUY TẮC BÓC TÁCH NGHIÊM NGẶT:\n"
            "- Trường `amount`: CHỈ lấy TỔNG SỐ TIỀN THANH TOÁN THỰC TẾ CUỐI CÙNG (`Tổng cộng` / `Thành tiền` / `Thực trả` / `Số tiền giao dịch`) bằng số nguyên dương VND (nếu ghi chú viết tay liệt kê nhiều món chưa cộng tổng thì tự tính tổng chính xác).\n"
            "- TUYỆT ĐỐI KHÔNG lấy nhầm: Tiền khách đưa, Tiền thừa trả khách, Tạm tính trước giảm giá, Mã giao dịch (`MGD`/`FT...`), Số tài khoản (`TK`/`STK`), Số điện thoại, Số bàn, Mã hóa đơn hay Barcode làm `amount`.\n"
            "- Trường `type`: Phân biệt chính xác chiều dòng tiền của người dùng:\n"
            "  + `'expense'`: Hóa đơn mua hàng/ăn uống/dịch vụ HOẶC biên lai chuyển tiền đi / thanh toán thành công.\n"
            "  + `'income'`: Biên lai báo NHẬN TIỀN / GHI CÓ (`+`) / tiền chuyển đến tài khoản người dùng / ghi chú thu nhập.\n"
            "- Trường `merchant`: Tên cửa hàng/quán ăn gọn sạch, hoặc `'Ngân hàng → Tên người nhận'` trên biên lai chuyển khoản, hoặc tiêu đề cô đọng của khoản ghi tay.\n"
            "- Trường `category`: Nếu `type`='income' thì đặt `'Income'`; nếu `type`='expense' thì suy luận thông minh từ tên quán + món ăn + nội dung CK vào đúng 1 trong: `Food`, `Shopping`, `Transport`, `Bills`, `Entertainment`, `Other`.\n"
            "- Trường `transfer_memo`: Nội dung chuyển tiền gốc trên biên lai HOẶC tóm tắt món trên hóa đơn.\n"
            "- Trường `handwritten_text`: Chép lại đầy đủ từng dòng chữ viết tay đọc được (nếu không có chữ viết tay thì để `\"\"`).\n"
            "- Trường `date`: Định dạng `YYYY-MM-DD` từ ngày/thời gian giao dịch trên ảnh (nếu không có năm thì lấy năm hiện tại; nếu không có ngày dùng "
            f"{today_str}).\n\n"
            "Trả về DUY NHẤT một khối JSON hợp lệ đúng cấu trúc sau (không kèm chữ giải thích bên ngoài):\n"
            '{"doc_type": "bank_transfer|printed_receipt|handwritten_note", '
            '"merchant": "tên cửa hàng hoặc ngân hàng → người nhận", '
            '"date": "YYYY-MM-DD", '
            '"amount": 357000, '
            '"type": "expense", '
            '"category": "Food|Shopping|Transport|Bills|Entertainment|Other|Income", '
            '"reference_code": "mã giao dịch nếu có", '
            '"transfer_memo": "nội dung chuyển tiền hoặc tóm tắt hóa đơn", '
            '"handwritten_text": "toàn bộ nội dung chữ viết tay đọc được nếu có", '
            '"items_summary": "liệt kê ngắn các món / chi tiết chính", '
            '"ai_note": "nhận xét ngắn 1-2 câu bằng tiếng Việt về giao dịch này"}'
        )

        raw_txt, provider_used, vision_err = generate_gemini_vision(
            image_bytes=norm_bytes,
            mime_type=norm_mime,
            prompt=prompt,
            api_key=active_key,
            max_tokens=900,
            temperature=0.1,
        )
        if raw_txt:
            m_json = re.search(r"\{.*\}", raw_txt, flags=re.S)
            if m_json:
                try:
                    data = json.loads(m_json.group(0))
                    merchant = str(data.get("merchant") or "Hóa đơn quét AI").strip()
                    amt = _parse_numeric_amount_safe(data.get("amount"))
                    tx_type = "income" if str(data.get("type", "")).lower() == "income" else "expense"
                    memo = str(data.get("transfer_memo") or "").strip()
                    handwritten = str(data.get("handwritten_text") or "").strip()
                    items = str(data.get("items_summary") or "").strip()
                    doc_type = str(data.get("doc_type") or "printed_receipt").strip()

                    cat = str(data.get("category") or "").strip()
                    if tx_type == "income":
                        cat = "Income"
                    elif cat not in {"Food", "Shopping", "Transport", "Bills", "Entertainment", "Other"}:
                        cat, _, _ = predict_single_transaction(f"{merchant} {memo} {items} {handwritten}", tx_type, amount=amt)

                    raw_dt = str(data.get("date") or "").strip()
                    tx_date = _detect_date_from_text(raw_dt) if raw_dt else today_str

                    combined_memo = memo
                    if handwritten and handwritten.lower() not in combined_memo.lower():
                        combined_memo = f"{combined_memo}\n[Chữ viết tay]: {handwritten}".strip() if combined_memo else handwritten
                    if not combined_memo and items:
                        combined_memo = items

                    desc = merchant
                    if items and doc_type != "bank_transfer" and items.lower() not in merchant.lower():
                        desc = f"{merchant} ({items[:45]})"

                    note_prefix = f"[{provider_used}] " if provider_used else ""
                    ai_note = note_prefix + str(
                        data.get("ai_note") or "Đã trích xuất tự động từ ảnh hóa đơn / chữ viết tay bằng AI Vision."
                    )
                    return {
                        "used_vision_ai": True,
                        "doc_type": doc_type,
                        "date": tx_date,
                        "description": desc,
                        "amount": amt if amt > 0 else 50_000.0,
                        "type": tx_type,
                        "category": cat,
                        "confidence": 0.97,
                        "source_type": "bill_ocr",
                        "transfer_memo": combined_memo,
                        "handwritten_text": handwritten,
                        "ai_note": ai_note,
                    }
                except Exception as exc:
                    vision_err = f"Lỗi đọc JSON từ AI Vision: {exc}"

    # Safe fallback: NEVER extract random long numeric Zalo/Facebook image IDs as VND amounts or descriptions!
    clean_name = re.sub(r"\.[a-zA-Z0-9]+$", "", str(filename)).replace("_", " ").replace("-", " ").strip()
    looks_like_random_id = bool(re.search(r"\d{8,}", clean_name)) or (
        sum(ch.isdigit() for ch in clean_name) > max(len(clean_name) * 0.45, 6)
    )
    if looks_like_random_id or not clean_name or clean_name.lower() in {"receipt", "bill", "image", "photo", "img", "capture"}:
        desc_guess = "Hóa đơn / Biên lai (nhập lại thủ công)"
        amt_guess = None
    else:
        amt_guess, desc_guess = _parse_amount_from_text(clean_name)
        if amt_guess and amt_guess > 500_000_000:
            amt_guess = None
        if not desc_guess:
            desc_guess = "Hóa đơn / Biên lai"

    cat, conf, _ = predict_single_transaction(desc_guess, "expense", amount=amt_guess)
    err_detail = f" (Chi tiết: {vision_err})" if vision_err else ""
    fallback_note = (
        f"Không gọi được nhận diện ảnh trực tuyến{err_detail}. Bạn hãy kiểm tra khóa tại trang **Cài đặt & Ngân sách** hoặc chỉnh nhanh số tiền và nội dung bên dưới trước khi lưu."
        if active_key
        else "Chế độ xem trước ngoại tuyến (chưa kết nối khóa AI). Bạn có thể chỉnh trực tiếp số tiền bên dưới để lưu ngay, hoặc thêm khóa tại **Cài đặt & Ngân sách** để đọc hóa đơn tự động!"
    )

    return {
        "used_vision_ai": False,
        "doc_type": "unknown",
        "date": today_str,
        "description": desc_guess,
        "amount": float(amt_guess) if amt_guess else 50_000.0,
        "type": "expense",
        "category": cat,
        "confidence": conf,
        "source_type": "bill_ocr",
        "transfer_memo": "",
        "handwritten_text": "",
        "ai_note": fallback_note,
    }
