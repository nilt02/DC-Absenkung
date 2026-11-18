"""Hằng số dùng chung — khai MỘT chỗ, không hardcode lại ở script.

Xem ``docs/Datenerfassung_Plan.md`` §4b.2 (hệ toạ độ) và §4b.4 (sentinel).
"""

from __future__ import annotations

import os
from pathlib import Path

# ---------------------------------------------------------------------------
# Hệ quy chiếu — §4b.2
# ---------------------------------------------------------------------------

#: Hệ toạ độ mặt bằng của toàn dự án (ETRS89 / UTM zone 32N).
#: Căn cứ: cột ``x_koor_utm_25832_gepl`` trong ``station_mapping.xlsx``.
CRS_PROJEKT = "EPSG:25832"

#: Hệ cao độ. Mọi trị số ``*_m_nn`` phải quy về đây.
HOEHENBEZUG = "DHHN2016"

# ---------------------------------------------------------------------------
# Đường dẫn
# ---------------------------------------------------------------------------

REPO_ROOT = Path(__file__).resolve().parents[2]
CONFIG_DIR = REPO_ROOT / "config"
REPORTS_DIR = REPO_ROOT / "reports"


#: Tệp/thư mục xác nhận đã tìm đúng gốc ``1_MONITORING_MANAGE``.
_MARKERS = ("main.py", "config/station_mapping.xlsx")

MONITORING_DIRNAME = "1_MONITORING_MANAGE"


def _is_monitoring_root(p: Path) -> bool:
    return p.is_dir() and all((p / m).exists() for m in _MARKERS)


def monitoring_root() -> Path:
    """Gốc repo ``1_MONITORING_MANAGE`` (nguồn dữ liệu thô).

    Repo này nằm ở ``1_MONITORING_MANAGE/external_repos/DC-Absenkung/``, nhưng cũng
    có thể được đặt ngang hàng. Vì vậy KHÔNG suy đường dẫn bằng một phép ``parent``
    cố định — leo cây thư mục lên và **xác nhận bằng marker**, để chuyển chỗ repo
    không làm mọi script chết.

    Thứ tự: biến môi trường ``RML_MONITORING_ROOT`` → tổ tiên có tên đúng →
    thư mục con ``1_MONITORING_MANAGE`` của một tổ tiên bất kỳ.
    """
    env = os.environ.get("RML_MONITORING_ROOT")
    if env:
        return Path(env)

    for parent in [REPO_ROOT, *REPO_ROOT.parents]:
        if parent.name == MONITORING_DIRNAME and _is_monitoring_root(parent):
            return parent
        cand = parent / MONITORING_DIRNAME
        if _is_monitoring_root(cand):
            return cand

    raise FileNotFoundError(
        f"Không tìm thấy {MONITORING_DIRNAME} từ {REPO_ROOT}. "
        "Đặt biến môi trường RML_MONITORING_ROOT trỏ tới gốc repo đó."
    )


def source_bome() -> Path:
    """Bản ``BoMe_Anhang_6_Datenbankauszug_V<n>.xlsx`` có số phiên bản LỚN NHẤT.

    Chọn theo số ``V<n>``, không theo mtime (chép lại file cũ làm mtime mới hơn).
    Không có bản nào -> trả đường dẫn V2 để thông báo lỗi còn chỉ đúng chỗ.
    """
    import re

    d = monitoring_root() / "downloads"
    # Cùng số V (17.11.2026: V3 nháp 24.09 ở ``downloads/`` + V3 mới trong
    # ``downloads/03-12_GeoDIN_Hydro/``) ⇒ lấy bản sửa SAU CÙNG. Bản cũ chỉ quét
    # ``downloads/`` nên bản mới (+27 % dòng) không bao giờ được đọc.
    best: tuple[tuple[int, float], Path] | None = None
    for f in [*d.glob("BoMe_Anhang_6_Datenbankauszug_V*.xlsx"),
              *d.glob("*/BoMe_Anhang_6_Datenbankauszug_V*.xlsx")]:
        m = re.search(r"_V(\d+)\.xlsx$", f.name)
        if not m or f.name.startswith("~$"):
            continue
        rang = (int(m.group(1)), f.stat().st_mtime)
        if best is None or rang > best[0]:
            best = (rang, f)
    return best[1] if best else d / "BoMe_Anhang_6_Datenbankauszug_V2.xlsx"


def source_dc_absenkung() -> Path:
    return monitoring_root() / "downloads" / "DC Absenkung"


# ---------------------------------------------------------------------------
# Giá trị đặc biệt — §4b.4
# ---------------------------------------------------------------------------

#: Sentinel số. Gặp là đổi thành NaN + bật cờ, KHÔNG bao giờ để lọt vào phép tính.
SENTINEL_NUMERIC = (-999.0, -9999.0)

#: Chuỗi nghĩa là "không có dữ liệu", không phải một giá trị.
SENTINEL_TEXT = {
    "", "-", "--", "n.b.", "nb", "k.a.", "ka",
    "keine info", "keine angabe", "nan", "none", "null",
}

#: Chuỗi trạng thái trong các cột lẽ ra là số của sổ Excel.
#: Phải tách sang cột trạng thái, KHÔNG ép thành số.
STATUS_TOKENS = {
    "trocken": "trocken",
    "kein profil": "kein_profil",
    "keinprofil": "kein_profil",
    "kein porfil": "kein_profil",      # lỗi gõ có thật trong nguồn
    "berechnen": "berechnen",
}

# ---------------------------------------------------------------------------
# Mức tin cậy — §4b.1
# ---------------------------------------------------------------------------

#: Thứ tự xấu dần. Mức tổng = mức XẤU NHẤT trong ba chiều, không lấy trung bình.
SRC_WASSERSTAND = ("raster", "nachbarstation", "annahme")
SRC_SCHICHTUNG = ("bohrung", "interpoliert", "annahme_20m")
SRC_KF = ("feldversuch", "koernung", "annahme_2e-4")

#: Giả định đang được áp đồng loạt trong hồ sơ DC-Absenkung hiện tại.
ANNAHME_TIEFE_STAUER_M = 20.00
ANNAHME_SPEICHERKOEFFIZIENT = 0.20
ANNAHME_KF_MS = 2.0e-4

# ---------------------------------------------------------------------------
# Công thức
# ---------------------------------------------------------------------------

#: Hệ số bán kính ảnh hưởng ``R = C * s * sqrt(k)``.
#: 1500 = rãnh thấm / dòng tuyến tính (hào dài) — ĐÂY là thứ hồ sơ dùng.
#: 3000 = Sichardt, giếng đơn đối xứng trục. Dùng nhầm là lệch gấp đôi.
REICHWEITE_C_SICKERSCHLITZ = 1500
REICHWEITE_C_BRUNNEN = 3000
