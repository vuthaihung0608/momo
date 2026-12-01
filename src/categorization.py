"""Transaction Auto-Categorization Engine & ML Evaluation (Member 2 — Data & AI).

Uses Scikit-learn TF-IDF (word + character n-grams) + Logistic Regression trained on a
Vietnamese & English student/young-professional FinTech corpus (216 labeled transactions),
paired with a high-precision merchant disambiguation layer and 5-fold Stratified Cross-Validation
benchmarking (Logistic Regression vs Random Forest).
"""

from __future__ import annotations

from pathlib import Path
import re
import unicodedata
from functools import lru_cache
from typing import Any

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, classification_report, confusion_matrix, f1_score
from sklearn.model_selection import StratifiedKFold, cross_val_predict, train_test_split
from sklearn.pipeline import FeatureUnion, Pipeline
from sklearn.preprocessing import OneHotEncoder, RobustScaler

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SAMPLE_CSV = PROJECT_ROOT / "data" / "sample_transactions.csv"

EXPENSE_CLASSES = ["Food", "Shopping", "Transport", "Bills", "Entertainment", "Other"]

# Realistic Vietnamese & English student/young-pro FinTech training corpus (36 samples/class = 216 rows)
TRAINING_CORPUS: list[tuple[str, str]] = [
    # Food (36)
    ("Highlands Coffee sáng", "Food"),
    ("Highlands Coffee chạy deadline", "Food"),
    ("Highlands Coffee học nhóm", "Food"),
    ("Phúc Long Tea cùng bạn", "Food"),
    ("Phúc Long trà đào buổi chiều", "Food"),
    ("Katinat Coffee & Tea", "Food"),
    ("Katinat cà phê sữa đá", "Food"),
    ("Starbucks cà phê làm việc", "Food"),
    ("Cơm tấm sườn bì chả", "Food"),
    ("Cơm tấm trưa gần trường", "Food"),
    ("Cơm văn phòng bữa trưa", "Food"),
    ("Cơm gà xối mỡ tối", "Food"),
    ("Phở bò tái bữa sáng", "Food"),
    ("Phở gà ăn sáng", "Food"),
    ("Bún bò Huế bữa trưa", "Food"),
    ("Bún đậu mắm tôm tối", "Food"),
    ("Bánh mì thịt nướng sáng", "Food"),
    ("GrabFood gà rán bữa tối", "Food"),
    ("GrabFood pizza nhóm dự án", "Food"),
    ("GrabFood bún chả trưa", "Food"),
    ("GrabFood cơm sườn tối", "Food"),
    ("ShopeeFood trà sữa Mixue", "Food"),
    ("ShopeeFood cơm gà trưa", "Food"),
    ("ShopeeFood đặt trà sữa", "Food"),
    ("ShopeeFood bánh tráng trộn", "Food"),
    ("Lẩu Haidilao sinh nhật bạn", "Food"),
    ("MoMo thanh toán lẩu băng chuyền", "Food"),
    ("MoMo thanh toán ăn nướng BBQ", "Food"),
    ("MoMo thanh toán quán ăn trưa", "Food"),
    ("Siêu thị WinMart mua đồ ăn tuần", "Food"),
    ("WinMart mua trái cây và sữa", "Food"),
    ("Siêu thị Circle K đồ ăn vặt", "Food"),
    ("Circle K mua nước suối bánh mì", "Food"),
    ("GS25 đồ ăn nhanh buổi tối", "Food"),
    ("Trà sữa Gong Cha cuối tuần", "Food"),
    ("Trà sữa Mixue kem tươi", "Food"),
    # Shopping (36)
    ("Shopee đơn hàng đồ gia dụng", "Shopping"),
    ("Shopee phụ kiện laptop chuột", "Shopping"),
    ("Shopee 10.10 giày sneaker", "Shopping"),
    ("Shopee 11.11 tai nghe Sony chống ồn", "Shopping"),
    ("Shopee 11.11 combo đồ skincare", "Shopping"),
    ("Shopee mua balo đi học", "Shopping"),
    ("Shopee mua đèn bàn học", "Shopping"),
    ("Shopee dây sạc và ốp lưng", "Shopping"),
    ("Shopee quần áo thời trang", "Shopping"),
    ("Shopee mua bàn phím cơ", "Shopping"),
    ("TikTok Shop áo thun basic", "Shopping"),
    ("TikTok Shop skincare dưỡng ẩm", "Shopping"),
    ("TikTok Shop áo khoác mùa đông", "Shopping"),
    ("TikTok Shop son dưỡng mỹ phẩm", "Shopping"),
    ("TikTok Shop giày dép sale", "Shopping"),
    ("TikTok Shop phụ kiện điện thoại", "Shopping"),
    ("Uniqlo mua sơ mi đi phỏng vấn", "Shopping"),
    ("Uniqlo mua áo thun quần tây", "Shopping"),
    ("Lazada đặt mua bàn phím chuột", "Shopping"),
    ("Lazada đơn hàng gia dụng", "Shopping"),
    ("Tiki mua tai nghe phụ kiện", "Shopping"),
    ("Tiki mua đồ dùng cá nhân", "Shopping"),
    ("Zara mua quần jean áo sơ mi", "Shopping"),
    ("H&M mua áo khoác thời trang", "Shopping"),
    ("CellphoneS mua sạc dự phòng", "Shopping"),
    ("CellphoneS mua tai nghe cáp sạc", "Shopping"),
    ("Thế Giới Di Động mua phụ kiện", "Shopping"),
    ("Guardian mua sữa rửa mặt skincare", "Shopping"),
    ("Guardian kem chống nắng mỹ phẩm", "Shopping"),
    ("Hasaki mỹ phẩm tẩy trang skincare", "Shopping"),
    ("Hasaki sữa rửa mặt dưỡng ẩm", "Shopping"),
    ("Mua giày sneaker Adidas sale", "Shopping"),
    ("Mua túi xách balo thời trang", "Shopping"),
    ("Sendo đơn hàng đồ gia dụng", "Shopping"),
    ("Mua quần áo mới đi làm", "Shopping"),
    ("Mua mỹ phẩm skincare cuối tháng", "Shopping"),
    # Transport (36)
    ("GrabBike đi làm sáng", "Transport"),
    ("GrabBike đi học tối", "Transport"),
    ("GrabBike đi thực tập", "Transport"),
    ("GrabBike về trọ trời mưa", "Transport"),
    ("GrabBike đi họp hackathon", "Transport"),
    ("GrabCar ra sân bay", "Transport"),
    ("GrabCar đi gặp khách hàng", "Transport"),
    ("Xanh SM đi gặp nhóm", "Transport"),
    ("Xanh SM đi hội thảo", "Transport"),
    ("Xanh SM đi thuyết trình", "Transport"),
    ("Xanh SM đi thực tập trời mưa", "Transport"),
    ("BeBike di chuyển đến trường", "Transport"),
    ("BeBike đi làm buổi sáng", "Transport"),
    ("Gojek đặt xe đi làm", "Transport"),
    ("Gojek di chuyển trong thành phố", "Transport"),
    ("Đổ xăng Petrolimex", "Transport"),
    ("Đổ xăng Petrolimex A95", "Transport"),
    ("Đổ xăng xe máy đầy bình", "Transport"),
    ("Đổ xăng đi học hàng tuần", "Transport"),
    ("Vé xe buýt tháng sinh viên", "Transport"),
    ("Vé xe buýt đi học", "Transport"),
    ("Vé tàu điện Metro đi làm", "Transport"),
    ("Vé tàu Metro tháng", "Transport"),
    ("Tiền gửi xe máy trường đại học", "Transport"),
    ("Gửi xe máy trung tâm thương mại", "Transport"),
    ("Phí gửi xe tháng tại phòng trọ", "Transport"),
    ("Gửi xe đi làm hàng ngày", "Transport"),
    ("Thay nhớt bảo dưỡng xe máy", "Transport"),
    ("Bảo dưỡng sửa xe máy định kỳ", "Transport"),
    ("Rửa xe máy cuối tuần", "Transport"),
    ("Vá lốp xe máy dọc đường", "Transport"),
    ("Vé xe khách về quê nghỉ lễ", "Transport"),
    ("Vé xe Phương Trang về quê", "Transport"),
    ("Taxi Mai Linh đi công việc", "Transport"),
    ("Taxi công nghệ ra bến xe", "Transport"),
    ("Đặt xe máy công nghệ về nhà", "Transport"),
    # Bills (36)
    ("Tiền thuê phòng trọ", "Bills"),
    ("Tiền thuê phòng trọ tháng này", "Bills"),
    ("Chuyển khoản tiền thuê nhà trọ", "Bills"),
    ("Thanh toán tiền trọ chủ nhà", "Bills"),
    ("Tiền điện nước phòng trọ", "Bills"),
    ("Thanh toán tiền điện nước tháng", "Bills"),
    ("Hóa đơn tiền điện EVN", "Bills"),
    ("Thanh toán hóa đơn điện EVN", "Bills"),
    ("Đóng tiền điện máy lạnh phòng trọ", "Bills"),
    ("Hóa đơn tiền nước sinh hoạt", "Bills"),
    ("Thanh toán tiền nước phòng trọ", "Bills"),
    ("Internet FPT hàng tháng", "Bills"),
    ("Cước internet FPT tháng", "Bills"),
    ("Thanh toán hóa đơn wifi FPT", "Bills"),
    ("Cước wifi VNPT phòng trọ", "Bills"),
    ("Thanh toán internet VNPT", "Bills"),
    ("Cước internet Viettel cáp quang", "Bills"),
    ("Cước 4G Viettel", "Bills"),
    ("Gia hạn gói cước 4G Viettel", "Bills"),
    ("Nạp gói data 5G Viettel", "Bills"),
    ("Cước 4G Mobifone hàng tháng", "Bills"),
    ("Nạp gói data 4G Mobifone", "Bills"),
    ("Cước điện thoại trả sau Vinaphone", "Bills"),
    ("Thanh toán cước di động Vinaphone", "Bills"),
    ("Phí dịch vụ quản lý phòng trọ", "Bills"),
    ("Tiền rác vệ sinh khu trọ", "Bills"),
    ("Hóa đơn tiền rác hàng tháng", "Bills"),
    ("Thanh toán hóa đơn điện qua MoMo", "Bills"),
    ("Thanh toán hóa đơn nước qua MoMo", "Bills"),
    ("Đóng tiền wifi chung phòng trọ", "Bills"),
    ("Hóa đơn tiền gas phòng trọ", "Bills"),
    ("Chi phí điện nước cố định tháng", "Bills"),
    ("Thanh toán hóa đơn truyền hình cáp", "Bills"),
    ("Cước thuê bao internet gia đình", "Bills"),
    ("Hóa đơn tiện ích điện nước wifi", "Bills"),
    ("Đóng tiền phòng và điện nước", "Bills"),
    # Entertainment (36)
    ("Spotify Premium", "Entertainment"),
    ("Gia hạn gói Spotify Premium", "Entertainment"),
    ("Spotify gói sinh viên hàng tháng", "Entertainment"),
    ("Netflix Standard", "Entertainment"),
    ("Gia hạn gói Netflix hàng tháng", "Entertainment"),
    ("Netflix chia sẻ gói xem phim", "Entertainment"),
    ("iCloud+ 50GB", "Entertainment"),
    ("Gia hạn dung lượng iCloud+ Apple", "Entertainment"),
    ("YouTube Premium gia hạn tháng", "Entertainment"),
    ("Đăng ký YouTube Premium", "Entertainment"),
    ("Apple Music gói sinh viên", "Entertainment"),
    ("CGV Cinemas xem phim cuối tuần", "Entertainment"),
    ("CGV Cinemas vé xem phim và bắp nước", "Entertainment"),
    ("CGV đặt vé phim chiếu rạp", "Entertainment"),
    ("Lotte Cinema vé xem phim", "Entertainment"),
    ("Galaxy Cinema xem phim cuối tuần", "Entertainment"),
    ("Beta Cinemas vé phim sinh viên", "Entertainment"),
    ("Bida cuối tuần cùng bạn", "Entertainment"),
    ("Chơi bida giải trí tối", "Entertainment"),
    ("Boardgame café cùng nhóm", "Entertainment"),
    ("Chơi boardgame cuối tuần", "Entertainment"),
    ("Karaoke sinh nhật bạn đại học", "Entertainment"),
    ("Đi hát karaoke cùng nhóm bạn", "Entertainment"),
    ("Mua game trên Steam sale", "Entertainment"),
    ("Steam mua game giải trí", "Entertainment"),
    ("Nạp thẻ game cuối tuần", "Entertainment"),
    ("Chơi net phòng máy giải trí", "Entertainment"),
    ("Vé concert ca nhạc cuối tuần", "Entertainment"),
    ("Vé liveshow âm nhạc giải trí", "Entertainment"),
    ("Công viên giải trí cuối tuần", "Entertainment"),
    ("Thuê sân cầu lông chơi thể thao", "Entertainment"),
    ("Bowling giải trí cuối tuần", "Entertainment"),
    ("Gói xem phim FPT Play tháng", "Entertainment"),
    ("Đăng ký VieON giải trí", "Entertainment"),
    ("Vé triển lãm nghệ thuật", "Entertainment"),
    ("Du lịch cắm trại cuối tuần", "Entertainment"),
    # Other (36)
    ("Nhà sách Fahasa mua giáo trình", "Other"),
    ("Fahasa mua sổ bút văn phòng phẩm", "Other"),
    ("Mua sách giáo trình đại học", "Other"),
    ("Mua sách tiếng Anh luyện thi IELTS", "Other"),
    ("Đóng lệ phí thi chứng chỉ TOEIC", "Other"),
    ("Lệ phí thi chứng chỉ tiếng Anh", "Other"),
    ("Đóng học phí học kỳ đại học", "Other"),
    ("Học phí khóa học online Coursera", "Other"),
    ("In ấn tài liệu photocopy bài tập", "Other"),
    ("Photocopy giáo trình trước kỳ thi", "Other"),
    ("Cắt tóc 30Shine", "Other"),
    ("Cắt tóc 30Shine cuối tháng", "Other"),
    ("Cắt tóc nam tiệm gần trọ", "Other"),
    ("Nhà thuốc Long Châu mua thuốc cảm", "Other"),
    ("Nhà thuốc Long Châu mua vitamin", "Other"),
    ("Long Châu mua khẩu trang thuốc nhỏ mắt", "Other"),
    ("Nhà thuốc Pharmacity mua thuốc", "Other"),
    ("Pharmacity mua vitamin sức khỏe", "Other"),
    ("Khám răng nha khoa định kỳ", "Other"),
    ("Khám sức khỏe tổng quát bệnh viện", "Other"),
    ("Chi phí khám bệnh phòng khám", "Other"),
    ("Quà tặng sinh nhật bạn thân", "Other"),
    ("Mua quà sinh nhật tặng bạn", "Other"),
    ("Mua hoa quà tặng thầy cô", "Other"),
    ("Mừng cưới anh chị cùng câu lạc bộ", "Other"),
    ("Đóng quỹ lớp và hoạt động CLB", "Other"),
    ("Đóng quỹ nhóm dự án sinh viên", "Other"),
    ("Giặt ủi quần áo tiệm gần trọ", "Other"),
    ("Giặt sấy chăn màn phòng trọ", "Other"),
    ("Ủng hộ quyên góp từ thiện", "Other"),
    ("Phí làm lại thẻ sinh viên", "Other"),
    ("Phí chuyển khoản ngân hàng", "Other"),
    ("Mua văn phòng phẩm sổ bút", "Other"),
    ("Sửa màn hình laptop bảo hành", "Other"),
    ("Vệ sinh bảo dưỡng laptop", "Other"),
    ("Gửi bưu phẩm chuyển phát nhanh về quê", "Other"),
]

# Priority-ordered semantic disambiguation rules (evaluated on normalized unaccented word-padded text
# so BOTH accented Vietnamese, unaccented bank transfer memos, and colloquial abbreviations match!)
# NOTE: Food delivery ('grabfood', 'shopeefood') intentionally precedes generic 'grab' / 'shopee'.
SEMANTIC_DISAMBIGUATION_RULES: list[tuple[str, tuple[str, ...]]] = [
    (
        "Food",
        (
            "grabfood", "shopeefood", "befood", "baemin", "gofood",
            "highlands", "phuc long", "katinat", "starbucks", "the coffee house", "cheese coffee",
            "mixue", "gong cha", "koi the", "tocotoco", "phe la",
            "haidilao", "gogi", "kichi", "manwah", "kfc", "lotteria", "jollibee", "pizza",
            "winmart", "circle k", "gs25", "familymart", "bach hoa xanh", "di cho", "sieu thi",
            "an sang", "an trua", "an toi", "an dem", "an vat", "an uong", "an pho", "an bun", "an com", "an lau", "an nuong",
            "tien an", "di an", "an$",
            "pho ", "pho$", "bun ", "bun$", "com tam", "com ga", "com suon", "com trua", "com van phong", "com binh dan",
            "banh mi", "banh cuon", "banh trang", "hu tieu", "mi cay", "mi quang", "chao ", "xoi ",
            "tra sua", "tra dao", "ca phe", "cafe", "coffee", " cf ", "lau ", "nuong bbq", "nhau ", "bia ",
        ),
    ),
    (
        "Bills",
        (
            "thue phong", "thue nha", "tien tro", "phong tro", "tien phong", "tien nha", "chu tro", "chu nha",
            "tien dien", "dien nuoc", "tien nuoc", "evn", "hoa don dien", "hoa don nuoc",
            "internet", "wifi", "cap quang", "fpt telecom", "cuoc fpt", "vnpt", "viettel", "mobifone", "vinaphone",
            "4g", "5g", "nap dt", "nap dien thoai", "the cao", "cuoc di dong", "tra sau",
            "tien rac", "phi quan ly", "phi chung cu", "tien gas", "truyen hinh cap", "the tin dung", "tra gop",
        ),
    ),
    (
        "Entertainment",
        (
            "spotify", "netflix", "icloud", "youtube premium", "apple music", "vieon", "fpt play", "chatgpt plus",
            "cgv", "lotte cinema", "galaxy cinema", "beta cinema", "bhd star", "xem phim", "ve phim",
            "boardgame", "bida", "bi a", "karaoke", "hat karaoke", "steam", "nap game", "quan net", "choi game",
            "cau long", "san bong", "bong da", "pickeball", "pickleball", "gym", "yoga", "bowling",
            "concert", "liveshow", "trien lam", "du lich", "cam trai", "homestay",
        ),
    ),
    (
        "Transport",
        (
            "grabbike", "grabcar", "grab ", "xanh sm", "xanhsm", "bebike", "becar", "gojek", "uber",
            "mai linh", "vinasun", "taxi", "xe om", "dat xe", "cuoc xe",
            "petrolimex", "pvoil", "do xang", "xang ", "xang$", "dau diesel",
            "xe buyt", "xe bus", "metro", "tau dien", "ve xe", "phuong trang", "ve tau", "ve may bay",
            "gui xe", "bai xe", "giu xe", "thay nhot", "sua xe", "rua xe", "va lop", "va xe", "bao duong xe",
            "vetc", "epass", "tram thu phi",
        ),
    ),
    (
        "Shopping",
        (
            "shopee", "tiktok shop", "tiktokshop", "lazada", "tiki", "sendo", "taobao",
            "uniqlo", "zara", "h&m", "routine", "coolmate", "yody",
            "cellphones", "the gioi di dong", "tgdd", "fpt shop", "phong vu", "gearvn",
            "guardian", "hasaki", "watsons", "sociolla", "skincare", "my pham", "son moi", "kem chong nang", "sua rua mat",
            "quan ao", "mua ao", "ao thun", "ao khoac", "so mi", "quan jean", "giay ", "sneaker", "dep ",
            "tui xach", "balo", "tai nghe", "ban phim", "chuot ", "op lung", "sac du phong", "cap sac", "do gia dung",
        ),
    ),
    (
        "Other",
        (
            "fahasa", "nha sach", "giao trinh", "hoc phi", "le phi", "toeic", "ielts", "coursera", "udemy", "khoa hoc",
            "in an", "photocopy", "van phong pham",
            "30shine", "cat toc", "goi dau", "tiem toc", "barber",
            "long chau", "pharmacity", "an khang", "nha thuoc", "mua thuoc", "thuoc cam", "vitamin",
            "kham benh", "benh vien", "phong kham", "nha khoa", "kham rang",
            "qua tang", "sinh nhat", "mung cuoi", "phong bi", "dam cuoi", "lich su", "li xi",
            "quy lop", "quy nhom", "tu thien", "ung ho", "quyen gop",
            "giat ui", "giat say", "sua laptop", "ve sinh laptop", "buu dien", "chuyen phat",
            "tra no", "cho vay", "cho muon", " vay ", "vay$", " muon ", "muon$", "bieu ", "bắn cho", "ban cho",
        ),
    ),
]


def strip_vietnamese_accents(text: str) -> str:
    """Convert Vietnamese string to lowercase ASCII (preserving word spacing) for robust matching."""
    s = str(text or "").replace("đ", "d").replace("Đ", "D")
    nfd = unicodedata.normalize("NFD", s)
    no_marks = "".join(ch for ch in nfd if unicodedata.category(ch) != "Mn")
    return re.sub(r"\s+", " ", no_marks.lower()).strip()


def _matches_rule_token(padded_ascii: str, raw_ascii: str, token: str) -> bool:
    if token.endswith("$"):
        stem = token[:-1].strip()
        return raw_ascii.endswith(f" {stem}") or raw_ascii == stem
    if token.startswith(" ") or token.endswith(" "):
        return token in padded_ascii
    return bool(re.search(rf"(?<![a-z0-9]){re.escape(token)}(?![a-z0-9])", raw_ascii))


def _build_vectorizer() -> FeatureUnion:
    return FeatureUnion(
        [
            ("word_tfidf", TfidfVectorizer(lowercase=True, ngram_range=(1, 2), sublinear_tf=True)),
            ("char_tfidf", TfidfVectorizer(lowercase=True, analyzer="char_wb", ngram_range=(2, 5), sublinear_tf=True)),
        ]
    )


def _build_logreg_pipeline() -> Pipeline:
    return Pipeline(
        [
            ("features", _build_vectorizer()),
            ("clf", LogisticRegression(max_iter=1000, C=4.0, random_state=42)),
        ]
    )


def _build_rf_pipeline() -> Pipeline:
    from sklearn.ensemble import RandomForestClassifier

    return Pipeline(
        [
            ("features", _build_vectorizer()),
            ("clf", RandomForestClassifier(n_estimators=200, random_state=42)),
        ]
    )


def _build_multifeature_pipeline() -> Pipeline:
    """Multi-feature ColumnTransformer pipeline using description TF-IDF + RobustScaler(amount) + OneHotEncoder(type)."""
    preprocessor = ColumnTransformer(
        transformers=[
            (
                "text",
                FeatureUnion(
                    [
                        ("word", TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True)),
                        ("char", TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 4), sublinear_tf=True)),
                    ]
                ),
                "description",
            ),
            ("num", RobustScaler(), ["amount"]),
            ("cat", OneHotEncoder(handle_unknown="ignore"), ["type"]),
        ]
    )
    return Pipeline(
        [
            ("preprocessor", preprocessor),
            (
                "classifier",
                LogisticRegression(
                    C=3.0,
                    max_iter=2000,
                    class_weight="balanced",
                    random_state=42,
                ),
            ),
        ]
    )


def classify_confidence_level(confidence: float) -> str:
    """Map numeric prediction confidence (0-1) to High / Medium / Low tier."""
    conf = float(confidence)
    if conf >= 0.8:
        return "High"
    if conf >= 0.5:
        return "Medium"
    return "Low"


def clean_labeled_data(df: pd.DataFrame) -> pd.DataFrame:
    """Validate and clean labeled transaction data for multi-feature ML training/evaluation."""
    out = df.copy()
    required_columns = ["description", "amount", "type", "category"]
    for col in required_columns:
        if col not in out.columns:
            raise ValueError(f"Missing column: {col}")

    out["description"] = out["description"].fillna("").astype(str).str.strip().str.lower()
    out["type"] = out["type"].fillna("").astype(str).str.strip().str.lower()
    out["amount"] = pd.to_numeric(out["amount"], errors="coerce")
    out["category"] = out["category"].fillna("").astype(str).str.strip()

    out = out[
        (out["description"] != "")
        & (out["type"] != "")
        & (out["category"] != "")
        & (out["amount"].notna())
    ].copy()
    out = out[np.isfinite(out["amount"])].copy()
    return out


def _resolve_labeled_df(source: str | Path | pd.DataFrame | None = None) -> pd.DataFrame:
    if isinstance(source, pd.DataFrame):
        return clean_labeled_data(source)
    path = Path(source) if source is not None else DEFAULT_SAMPLE_CSV
    if not path.exists():
        raise FileNotFoundError(f"Training dataset not found: {path}")
    return clean_labeled_data(pd.read_csv(path))


def train_classifier(file_path: str | Path | pd.DataFrame | None = None) -> Pipeline:
    """Train the multi-feature (description + amount + type) Logistic Regression classifier."""
    df = _resolve_labeled_df(file_path)
    if df.empty or df["category"].nunique() < 2:
        raise ValueError("Not enough labeled data to train the model!")
    X = df[["description", "amount", "type"]]
    y = df["category"]
    model = _build_multifeature_pipeline()
    model.fit(X, y)
    return model


def predict_category(
    model: Pipeline,
    description: str,
    amount: float,
    transaction_type: str = "expense",
) -> dict[str, Any]:
    """Predict category and confidence tier using a trained multi-feature classifier."""
    transaction = pd.DataFrame(
        {
            "description": [str(description or "").strip().lower()],
            "amount": [float(amount)],
            "type": [str(transaction_type or "expense").strip().lower()],
        }
    )
    probabilities = model.predict_proba(transaction)[0]
    best_index = int(np.argmax(probabilities))
    category = str(model.classes_[best_index])
    confidence = float(probabilities[best_index])
    level = classify_confidence_level(confidence)
    return {
        "category": category,
        "confidence": confidence,
        "confidence_level": level,
        "needs_confirmation": bool(confidence < 0.5),
    }


@lru_cache(maxsize=1)
def get_trained_classifier() -> Pipeline:
    """Train and cache the Scikit-learn TF-IDF + LogisticRegression text corpus classifier."""
    texts = [t for t, _ in TRAINING_CORPUS]
    labels = [y for _, y in TRAINING_CORPUS]
    pipe = _build_logreg_pipeline()
    pipe.fit(texts, labels)
    return pipe


@lru_cache(maxsize=1)
def get_multifeature_classifier() -> Pipeline | None:
    """Train and cache the multi-feature (description + amount + type) classifier on the sample dataset."""
    if not DEFAULT_SAMPLE_CSV.exists():
        return None
    try:
        return train_classifier(DEFAULT_SAMPLE_CSV)
    except Exception:
        return None


def predict_single_transaction(
    description: str,
    tx_type: str = "expense",
    amount: float | None = None,
) -> tuple[str, float, str]:
    """Predict category, confidence score (0-1), and method for one transaction.

    Combines:
    1. Text-only 216-sample Vietnamese/English corpus TF-IDF + Logistic Regression
    2. Multi-feature ColumnTransformer (description TF-IDF + RobustScaler(amount) + OneHotEncoder(type))
       when `amount` is provided
    3. Priority-ordered Vietnamese semantic disambiguation rules
    """
    tx_norm = str(tx_type or "expense").strip().lower()
    if tx_norm == "income":
        return "Income", 1.0, "Rule (Income)"

    raw_desc = str(description or "").strip()
    raw_ascii = strip_vietnamese_accents(raw_desc)
    padded_ascii = f" {raw_ascii} "

    clf = get_trained_classifier()
    text_probs = clf.predict_proba([raw_desc])[0]
    text_classes = [str(c) for c in clf.classes_]
    prob_map: dict[str, float] = {cls: float(p) for cls, p in zip(text_classes, text_probs)}

    used_multifeature = False
    if amount is not None:
        try:
            amt_val = float(amount)
        except (TypeError, ValueError):
            amt_val = -1.0
        if np.isfinite(amt_val) and amt_val > 0:
            mf_clf = get_multifeature_classifier()
            if mf_clf is not None:
                tx_frame = pd.DataFrame(
                    {
                        "description": [raw_desc.lower()],
                        "amount": [amt_val],
                        "type": [tx_norm],
                    }
                )
                mf_probs = mf_clf.predict_proba(tx_frame)[0]
                mf_classes = [str(c) for c in mf_clf.classes_]
                # Keep only expense classes when tx_type == 'expense' and renormalize
                exp_mf = {c: float(p) for c, p in zip(mf_classes, mf_probs) if c != "Income"}
                exp_total = sum(exp_mf.values())
                if exp_total > 0:
                    used_multifeature = True
                    all_cats = sorted(set(prob_map.keys()) | set(exp_mf.keys()))
                    prob_map = {
                        c: 0.45 * prob_map.get(c, 0.0) + 0.55 * (exp_mf.get(c, 0.0) / exp_total)
                        for c in all_cats
                    }

    ml_label = max(prob_map, key=prob_map.get)
    ml_conf = float(prob_map[ml_label])

    for rule_cat, tokens in SEMANTIC_DISAMBIGUATION_RULES:
        if any(_matches_rule_token(padded_ascii, raw_ascii, tok) for tok in tokens):
            if rule_cat == ml_label:
                method = "ML (Multi-Feature) + Semantic Agreement" if used_multifeature else "ML + Semantic Agreement"
                return ml_label, min(0.99, max(ml_conf, 0.95)), method
            return rule_cat, max(0.93, ml_conf), "Semantic NLU + ML"

    method = "Scikit-learn Multi-Feature ML" if used_multifeature else "Scikit-learn ML"
    return ml_label, round(ml_conf, 3), method


def predict_transaction_detail(
    description: str,
    amount: float | None = None,
    tx_type: str = "expense",
    model: Pipeline | None = None,
) -> dict[str, Any]:
    """Return structured prediction including `confidence_level` (High/Medium/Low) and `needs_confirmation`."""
    if model is not None:
        res = predict_category(model, description, float(amount or 0.0), tx_type)
        res["method"] = "Custom Multi-Feature ML"
        return res
    cat, conf, method = predict_single_transaction(description, tx_type=tx_type, amount=amount)
    return {
        "category": cat,
        "confidence": float(conf),
        "confidence_level": classify_confidence_level(conf),
        "needs_confirmation": bool(conf < 0.5),
        "method": method,
    }


def categorize_transactions(df: pd.DataFrame) -> pd.DataFrame:
    """Fill missing/blank `category` cells using the trained Scikit-learn Multi-Feature ML + Hybrid pipeline."""
    out = df.copy()
    if "is_auto_categorized" not in out.columns:
        out["is_auto_categorized"] = (out["category"].fillna("").astype(str).str.strip() == "") & (out["type"] == "expense")
    if "category_confidence" not in out.columns:
        out["category_confidence"] = 1.0
    if "categorization_method" not in out.columns:
        out["categorization_method"] = "User Provided"
    if "confidence_level" not in out.columns:
        out["confidence_level"] = out["category_confidence"].map(classify_confidence_level)
    if "needs_confirmation" not in out.columns:
        out["needs_confirmation"] = out["category_confidence"].astype(float) < 0.5

    out.loc[out["type"] == "income", "category"] = "Income"
    out.loc[out["type"] == "income", "category_confidence"] = 1.0
    out.loc[out["type"] == "income", "confidence_level"] = "High"
    out.loc[out["type"] == "income", "needs_confirmation"] = False

    blank_mask = (out["type"] == "expense") & (out["category"].fillna("").astype(str).str.strip() == "")
    if blank_mask.any():
        preds, confs, methods, levels, confirms = [], [], [], [], []
        amounts_iter = out.loc[blank_mask, "amount"] if "amount" in out.columns else [None] * int(blank_mask.sum())
        for desc, tx_type, amt in zip(
            out.loc[blank_mask, "description"],
            out.loc[blank_mask, "type"],
            amounts_iter,
        ):
            cat, conf, method = predict_single_transaction(desc, tx_type, amount=amt)
            preds.append(cat)
            confs.append(conf)
            methods.append(method)
            levels.append(classify_confidence_level(conf))
            confirms.append(bool(conf < 0.5))
        out.loc[blank_mask, "category"] = preds
        out.loc[blank_mask, "category_confidence"] = confs
        out.loc[blank_mask, "categorization_method"] = methods
        out.loc[blank_mask, "confidence_level"] = levels
        out.loc[blank_mask, "needs_confirmation"] = confirms
        out.loc[blank_mask, "is_auto_categorized"] = True

    return out


def evaluate_multifeature_classifier(
    train_data: str | Path | pd.DataFrame | None = None,
    check_data: str | Path | pd.DataFrame | None = None,
    test_size: float = 0.2,
    random_state: int = 42,
) -> dict[str, Any]:
    """Evaluate the multi-feature (description + amount + type) classifier with stratified split & optional external check."""
    df_train = _resolve_labeled_df(train_data)
    if df_train.empty:
        raise ValueError("No valid training data available!")

    X = df_train[["description", "amount", "type"]]
    y = df_train["category"]

    class_counts = y.value_counts()
    if int(class_counts.min()) < 2:
        raise ValueError("Each category requires at least 2 samples for stratified Train/Test split.")

    X_train, X_test, y_train, y_test = train_test_split(
        X,
        y,
        test_size=test_size,
        random_state=random_state,
        stratify=y,
    )
    model = _build_multifeature_pipeline()
    model.fit(X_train, y_train)
    y_pred = model.predict(X_test)
    labels = [str(c) for c in model.classes_]

    result: dict[str, Any] = {
        "train_total_rows": int(len(df_train)),
        "category_counts": {str(k): int(v) for k, v in class_counts.items()},
        "test_accuracy": round(float(accuracy_score(y_test, y_pred)), 4),
        "test_accuracy_pct": round(float(accuracy_score(y_test, y_pred)) * 100.0, 2),
        "test_macro_f1": round(float(f1_score(y_test, y_pred, average="macro", zero_division=0)), 4),
        "test_weighted_f1": round(float(f1_score(y_test, y_pred, average="weighted", zero_division=0)), 4),
        "test_classification_report": classification_report(y_test, y_pred, output_dict=True, zero_division=0),
        "test_confusion_matrix": confusion_matrix(y_test, y_pred, labels=labels).tolist(),
        "labels": labels,
        "model": model,
    }

    if check_data is not None:
        df_check = _resolve_labeled_df(check_data)
        if df_check.empty:
            raise ValueError("Check dataset has no valid labeled transactions!")

        X_check = df_check[["description", "amount", "type"]]
        y_check = df_check["category"]
        unknown_categories = sorted(set(y_check.unique()) - set(labels))

        y_check_pred = model.predict(X_check)
        check_probs = model.predict_proba(X_check)
        check_confidences = check_probs.max(axis=1)
        correct_mask = y_check.to_numpy() == y_check_pred

        analysis_df = df_check.copy()
        analysis_df["predicted_category"] = y_check_pred
        analysis_df["confidence"] = check_confidences
        analysis_df["confidence_level"] = [classify_confidence_level(c) for c in check_confidences]
        analysis_df["needs_confirmation"] = analysis_df["confidence"] < 0.5
        analysis_df["is_correct"] = correct_mask

        # Signed amount export format (expense negative, income positive)
        predicted_results_df = analysis_df[["description", "amount", "type", "predicted_category"]].copy()
        predicted_results_df.loc[predicted_results_df["type"] == "expense", "amount"] = (
            -predicted_results_df.loc[predicted_results_df["type"] == "expense", "amount"].abs()
        )
        predicted_results_df.loc[predicted_results_df["type"] == "income", "amount"] = (
            predicted_results_df.loc[predicted_results_df["type"] == "income", "amount"].abs()
        )
        predicted_results_df = predicted_results_df[["description", "amount", "predicted_category"]]

        wrong_df = analysis_df.loc[~analysis_df["is_correct"]].copy()
        conf_counts = {str(k): int(v) for k, v in analysis_df["confidence_level"].value_counts().items()}
        conf_acc = {
            str(k): round(float(v), 4)
            for k, v in analysis_df.groupby("confidence_level", observed=False)["is_correct"].mean().items()
        }

        result["check_evaluation"] = {
            "total_count": int(len(df_check)),
            "correct_count": int(correct_mask.sum()),
            "accuracy": round(float(accuracy_score(y_check, y_check_pred)), 4),
            "accuracy_pct": round(float(accuracy_score(y_check, y_check_pred)) * 100.0, 2),
            "macro_f1": round(float(f1_score(y_check, y_check_pred, average="macro", zero_division=0)), 4),
            "weighted_f1": round(float(f1_score(y_check, y_check_pred, average="weighted", zero_division=0)), 4),
            "unknown_categories": unknown_categories,
            "confidence_distribution": conf_counts,
            "accuracy_by_confidence": conf_acc,
            "prediction_analysis": analysis_df,
            "predicted_results": predicted_results_df,
            "wrong_predictions": wrong_df,
        }

    return result


@lru_cache(maxsize=1)
def evaluate_categorization_model() -> dict[str, Any]:
    """Run 5-fold Stratified Cross-Validation benchmarking Logistic Regression vs Random Forest + Multi-Feature check."""
    texts = [t for t, _ in TRAINING_CORPUS]
    labels = [y for _, y in TRAINING_CORPUS]
    cv = StratifiedKFold(n_splits=5, shuffle=True, random_state=42)

    lr_preds = cross_val_predict(_build_logreg_pipeline(), texts, labels, cv=cv)
    lr_acc = float(accuracy_score(labels, lr_preds))
    lr_f1 = float(f1_score(labels, lr_preds, average="macro"))

    try:
        rf_preds = cross_val_predict(_build_rf_pipeline(), texts, labels, cv=cv)
        rf_acc = float(accuracy_score(labels, rf_preds))
        rf_f1 = float(f1_score(labels, rf_preds, average="macro"))
    except Exception:
        rf_acc = 0.0
        rf_f1 = 0.0

    report_dict = classification_report(labels, lr_preds, labels=EXPENSE_CLASSES, output_dict=True, zero_division=0)
    per_class = [
        {
            "category": cls,
            "precision": round(float(report_dict[cls]["precision"]) * 100, 1),
            "recall": round(float(report_dict[cls]["recall"]) * 100, 1),
            "f1_score": round(float(report_dict[cls]["f1-score"]) * 100, 1),
            "support": int(report_dict[cls]["support"]),
        }
        for cls in EXPENSE_CLASSES
    ]
    cm = confusion_matrix(labels, lr_preds, labels=EXPENSE_CLASSES).tolist()

    mf_summary: dict[str, Any] | None = None
    if DEFAULT_SAMPLE_CSV.exists():
        try:
            mf_res = evaluate_multifeature_classifier(DEFAULT_SAMPLE_CSV)
            mf_summary = {
                "train_total_rows": mf_res["train_total_rows"],
                "test_accuracy_pct": mf_res["test_accuracy_pct"],
                "test_macro_f1": mf_res["test_macro_f1"],
                "test_weighted_f1": mf_res["test_weighted_f1"],
                "labels": mf_res["labels"],
            }
        except Exception:
            mf_summary = None

    return {
        "active_model": "TF-IDF (Word + Char N-gram) + Amount/Type Multi-Feature Logistic Regression",
        "corpus_size": len(TRAINING_CORPUS),
        "cv_folds": 5,
        "accuracy_pct": round(lr_acc * 100, 1),
        "macro_f1_pct": round(lr_f1 * 100, 1),
        "rf_comparison_accuracy_pct": round(rf_acc * 100, 1),
        "rf_comparison_f1_pct": round(rf_f1 * 100, 1),
        "per_class": per_class,
        "confusion_matrix": cm,
        "classes": EXPENSE_CLASSES,
        "multifeature_eval": mf_summary,
    }
