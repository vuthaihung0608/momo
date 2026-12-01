"""Product Knowledge Base & Floating Help Widget Engine (MoneyLens AI).

Provides concise app usage guidance (`+ Ghi nhanh`, receipt scanning, bank email sync,
monthly budget, preferences) and explains basic personal finance concepts in Vietnamese
or English without exposing internal technical details.
"""

from __future__ import annotations

from typing import Any

from src.llm_client import generate_universal_reply

APP_MANUAL_CONTEXT = """
HƯỚNG DẪN SỬ DỤNG ỨNG DỤNG CAPYGO:
1. GHI NHANH GIAO DỊCH (+ Ghi nhanh ở góc phải thanh trên cùng):
   - Nhập nhanh: Gõ câu tiếng Việt tự nhiên như "Xăng 100k", "Ăn phở 50k", "Bạn chuyển khoản trả nợ 2 củ". Hệ thống tự tách số tiền và phân loại vào 6 danh mục.
   - Chụp bill: Tải ảnh hoặc mở máy ảnh chụp hóa đơn in, biên lai chuyển khoản hoặc sổ ghi tay. Sau khi lưu, có thể bấm "Xem bill" ngay trên dòng giao dịch để xem lại ảnh.
   - Bank Sync: Kết nối hộp thư nhận thông báo biến động số dư ngân hàng bằng Mật khẩu ứng dụng (chế độ chỉ đọc, không dùng mật khẩu ngân hàng), quét xem trước và chọn giao dịch cần thêm.
2. NĂM TRANG CHÍNH Ở THANH BÊN TRÁI:
   - Tổng quan tài chính: Xem Tổng thu nhập, Tổng chi tiêu, Số dư hiện tại, Tiến độ ngân sách, biểu đồ dòng tiền, lọc giao dịch theo Ngày/Tháng/Năm và xóa giao dịch nhập nhầm.
   - Phân tích chi tiêu: Xem tỷ trọng danh mục thực tế, xu hướng biến động giữa các tháng, xử lý giao dịch bất thường, mở chi tiết khoản chi nhỏ và quản lý khoản chi cố định hàng tháng.
   - Dự báo tài chính: Xem xu hướng số dư 30 ngày tới, lịch khoản phải trả sắp tới và thử kịch bản tiết kiệm hoặc mua sắm lớn.
   - Trợ lý AI CapyGo: Hỏi đáp chuyên sâu trực tiếp trên số liệu chi tiêu và ngân sách của riêng bạn.
   - Cài đặt & Ngân sách: Nhập hạn mức ngân sách tháng (hiểu 3tr, 5 củ, 3.000.000), lưu khóa kết nối AI mã hóa theo tài khoản, kiểm tra kết nối và cập nhật hồ sơ.
3. ĐỔI NGÔN NGỮ & GIAO DIỆN SÁNG/TỐI:
   - Bấm nút "Ngôn ngữ & Giao diện" ở cuối thanh bên trái để chuyển Tiếng Việt / Tiếng Anh hoặc giao diện Sáng / Tối.
"""


def answer_help_question(
    question: str,
    lang: str = "vi",
    api_key: str = "",
    history: list[dict[str, Any]] | None = None,
    provider: str = "auto",
) -> str:
    """Answer CapyGo product usage questions and basic personal finance concepts."""
    q = str(question).strip()
    if not q:
        return (
            "Bạn hãy nhập câu hỏi về cách dùng ứng dụng hoặc khái niệm tài chính cá nhân nhé!"
            if lang == "vi"
            else "Ask a question about using CapyGo or a personal finance concept!"
        )

    lang_inst = (
        "Trả lời ngắn gọn, thân thiện bằng Tiếng Việt tự nhiên, không dùng thuật ngữ lập trình."
        if lang == "vi"
        else "Reply concisely and clearly in friendly English without technical developer jargon."
    )
    system_instruction = (
        "Bạn là mục Trợ giúp của ứng dụng quản lý tài chính cá nhân CapyGo.\n"
        "- Nhiệm vụ của bạn: (1) hướng dẫn người dùng sử dụng các tính năng của CapyGo chính xác theo tài liệu bên dưới; "
        "(2) giải thích dễ hiểu các khái niệm tài chính cá nhân cơ bản (ngân sách, quỹ dự phòng, quy tắc 50/30/20, lãi kép, kiểm soát chi tiêu...).\n"
        "- Nếu người dùng hỏi chủ đề hoàn toàn ngoài phạm vi hướng dẫn ứng dụng và tài chính cá nhân, hãy từ chối lịch sự trong 1 câu và gợi ý họ hỏi về cách dùng ứng dụng hoặc quản lý tài chính.\n"
        f"- {lang_inst}\n\n"
        f"{APP_MANUAL_CONTEXT}"
    )

    if str(api_key or "").strip():
        llm_reply, _ = generate_universal_reply(
            user_message=q,
            system_instruction=system_instruction,
            history=history,
            api_key=api_key,
            max_tokens=500,
            temperature=0.4,
            provider=provider,
            allow_public_gateway=False,
        )
        if llm_reply:
            return llm_reply

    low = q.lower()

    if any(k in low for k in ("xăng", "100k", "nhập nhanh", "ghi nhanh", "bill", "ảnh", "chụp", "hóa đơn", "xem bill", "receipt", "photo")):
        if lang == "en":
            return (
                "**Quick Log & Receipt Scanning:**\n"
                "1. Click **+ Quick Log** at the top-right header and choose **Quick Text** to type natural phrases like `Gas 100k` or `Lunch 50k`.\n"
                "2. Switch to **Scan Bill** to upload or photograph a receipt. Once saved, click **View Bill** right on the transaction row to inspect the receipt anytime."
            )
        return (
            "**Cách ghi nhanh giao dịch và chụp ảnh hóa đơn:**\n"
            "1. Bấm nút **+ Ghi nhanh** (màu hồng ở góc phải trên cùng) → mục **Nhập nhanh**, gõ tự nhiên như `Xăng 100k`, `Ăn phở 50k` hoặc `Bạn trả nợ 2 củ`.\n"
            "2. Chuyển sang mục **Chụp bill** để tải ảnh hoặc chụp hóa đơn. Sau khi lưu, bạn có thể bấm **Xem bill** ngay trên dòng giao dịch ở bảng Tổng quan."
        )

    if any(k in low for k in ("ngân hàng", "bank", "đồng bộ", "email", "phạm pháp", "hợp pháp", "chuyển khoản", "mật khẩu ứng dụng", "legal", "sync")):
        if lang == "en":
            return (
                "**Safe Read-Only Bank Email Sync:**\n"
                "- Click **+ Quick Log** → **Bank Sync** (or click the **Bank not connected** chip in the header).\n"
                "- Connect your email inbox with a 16-character **App Password** (read-only mode — never uses your banking password).\n"
                "- Scan to preview transactions first, then check the items you want to add."
            )
        return (
            "**Kết nối đồng bộ ngân hàng an toàn (chỉ đọc):**\n"
            "- Bấm **+ Ghi nhanh** → mục **Bank Sync** (hoặc bấm chip **Chưa kết nối ngân hàng** trên thanh đầu trang).\n"
            "- Nhập địa chỉ email nhận thông báo biến động số dư kèm **Mật khẩu ứng dụng** 16 ký tự (chỉ đọc email thông báo, tuyệt đối không dùng mật khẩu ngân hàng).\n"
            "- Hệ thống quét xem trước để bạn tích chọn các giao dịch muốn đưa vào sổ."
        )

    if any(k in low for k in ("ngân sách", "50/30/20", "dự phòng", "tiết kiệm", "budget", "emergency")):
        if lang == "en":
            return (
                "**Monthly Budget & Personal Finance Tips:**\n"
                "- Go to **Settings & Budget** on the left sidebar and type your target (e.g. `5tr`, `8,000,000`) and press **Save**.\n"
                "- A common guideline is **50/30/20**: 50% essentials (rent, bills, food), 30% flexible wants, and 20% savings / emergency fund (3–6 months of core expenses)."
            )
        return (
            "**Thiết lập ngân sách & Mẹo quản lý chi tiêu:**\n"
            "- Vào mục **Cài đặt & Ngân sách** ở thanh bên trái, gõ hạn mức mong muốn (`3tr`, `5 củ`, `8.000.000`) rồi bấm **Lưu**.\n"
            "- Nguyên tắc phổ biến **50/30/20**: 50% nhu cầu thiết yếu (ăn ở, hóa đơn), 30% chi tiêu linh hoạt và 20% tiết kiệm / lập **quỹ dự phòng** (tương đương 3–6 tháng chi phí cơ bản)."
        )

    if any(k in low for k in ("dark", "light", "tối", "sáng", "giao diện", "ngôn ngữ", "tiếng anh", "language", "theme")):
        if lang == "en":
            return (
                "**Switch Language & Light/Dark Appearance:**\n"
                "- Click **Language & Theme** at the bottom of the left sidebar (above Profile / Sign Out) to switch between **VI / EN** and **Light / Dark** mode."
            )
        return (
            "**Đổi ngôn ngữ và giao diện Sáng / Tối:**\n"
            "- Bấm mục **Ngôn ngữ & Giao diện** ở cuối thanh bên trái (ngay phía trên nút Hồ sơ / Đăng xuất) để chuyển nhanh Tiếng Việt / Tiếng Anh hoặc chế độ **Sáng / Tối**."
        )

    if any(k in low for k in ("khóa", "api", "kết nối ai", "kiểm tra kết nối", "key")):
        if lang == "en":
            return (
                "**Personal AI Connection:**\n"
                "- Open **Settings & Budget** → **AI Connection**, choose your provider (or leave *Auto-detect*), paste your key, click **Save Key**, and use **Test Connection** to verify."
            )
        return (
            "**Kết nối khóa AI cá nhân:**\n"
            "- Mở trang **Cài đặt & Ngân sách** → khung **Kết nối AI**, chọn nhà cung cấp (hoặc để *Tự nhận theo khóa*), dán khóa rồi bấm **Lưu khóa** và **Kiểm tra kết nối**."
        )

    if lang == "en":
        return (
            "Welcome to **CapyGo Help**! You can ask me about:\n"
            "- Logging transactions via **+ Quick Log** & scanning receipts\n"
            "- Connecting **Bank Sync** safely via email alerts\n"
            "- Setting your **Monthly Budget** & personal AI key in **Settings**\n"
            "- Basic finance concepts (50/30/20 rule, emergency fund, recurring bills)"
        )
    return (
        "Mình là mục **Trợ giúp** của CapyGo! Bạn có thể hỏi về:\n"
        "- Cách dùng nút **+ Ghi nhanh** (nhập câu ngắn, chụp ảnh hóa đơn, xem lại bill)\n"
        "- Cách kết nối **Bank Sync** qua email biến động số dư an toàn\n"
        "- Cách đặt **Ngân sách tháng**, đổi giao diện **Sáng / Tối** hoặc kết nối khóa AI ở mục **Cài đặt & Ngân sách**\n"
        "- Các khái niệm tài chính cơ bản (quy tắc 50/30/20, quỹ dự phòng, kiểm soát chi định kỳ)"
    )
