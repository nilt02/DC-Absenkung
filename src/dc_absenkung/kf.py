"""kf từ đường cong hạt — kèm CỜ HIỆU LỰC bắt buộc.

Công thức thực nghiệm (Beyer, Hazen) chỉ đúng trong một dải cỡ hạt nhất định.
Ngoài dải, chúng vẫn cho ra một con số trông hợp lý — đó là kiểu hỏng im lặng
nguy hiểm nhất. Đo trên nguồn BoMe Anhang 6:

    Beyer  483 giá trị, 69 (14 %) NGOÀI dải áp dụng
    Hazen  357 giá trị, 30 ( 8 %) NGOÀI dải áp dụng

Quy tắc của repo (docs/Datenerfassung_Plan.md §4.4 Paket 4):

1. parquet phải có cột ``*_gueltig`` + ``gueltigkeit_grund``
2. mọi chỗ HIỂN THỊ hoặc XUẤT giá trị ngoài dải phải kèm cảnh báo nhìn thấy được
3. hàm trả kf KHÔNG được im lặng trả giá trị ngoài dải
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

# ---------------------------------------------------------------------------
# Dải áp dụng
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Gueltigkeitsbereich:
    """Dải áp dụng của một công thức kf thực nghiệm."""

    name: str
    u_min: float | None
    u_max: float | None
    d10_min_mm: float | None
    d10_max_mm: float | None
    quelle: str


#: U = Ungleichförmigkeitsgrad (d60/d10); d10 = Korndurchmesser bei 10 % Durchgang.
BEREICHE: dict[str, Gueltigkeitsbereich] = {
    "beyer": Gueltigkeitsbereich("Beyer", 1.0, 20.0, 0.06, 0.60, "Beyer (1964)"),
    "hazen": Gueltigkeitsbereich("Hazen", None, 5.0, 0.10, 3.00, "Hazen (1892)"),
    # Seiler / Seelheim / USBR: dải áp dụng chưa xác nhận bằng văn liệu trong tay
    # -> KHÔNG bịa ngưỡng. Trả gueltig = pd.NA (chưa kiểm), không phải True.
    "seiler": Gueltigkeitsbereich("Seiler", None, None, None, None, "chưa xác nhận"),
    "seelheim": Gueltigkeitsbereich("Seelheim", None, None, None, None, "chưa xác nhận"),
    "usbr": Gueltigkeitsbereich("USBR", None, None, None, None, "chưa xác nhận"),
}


class KfAusserhalbGueltigkeitsbereich(ValueError):
    """Ném khi gọi ở chế độ nghiêm ngặt mà giá trị nằm ngoài dải áp dụng."""


# ---------------------------------------------------------------------------
# Kiểm một giá trị
# ---------------------------------------------------------------------------


def pruefe_gueltigkeit(
    methode: str, u: float | None, d10_mm: float | None
) -> tuple[bool | None, str]:
    """Trả ``(gueltig, grund)``.

    ``gueltig`` là ``None`` khi **chưa kiểm được** — thiếu U/d10, hoặc công thức
    chưa có dải áp dụng xác nhận. ``None`` ≠ ``True``: chưa kiểm không phải là đạt.
    """
    b = BEREICHE.get(methode.lower())
    if b is None:
        return None, f"phương pháp lạ: {methode}"
    if b.u_max is None and b.d10_min_mm is None:
        return None, "dải áp dụng chưa xác nhận bằng văn liệu"

    if u is None or (isinstance(u, float) and np.isnan(u)):
        return None, "thiếu Ungleichförmigkeitsgrad"
    if d10_mm is None or (isinstance(d10_mm, float) and np.isnan(d10_mm)):
        return None, "thiếu d10"

    gruende: list[str] = []
    if b.u_min is not None and u <= b.u_min:
        gruende.append(f"U={u:.1f} ≤ {b.u_min:g}")
    if b.u_max is not None and u >= b.u_max:
        gruende.append(f"U={u:.1f} ≥ {b.u_max:g}")
    if b.d10_min_mm is not None and d10_mm < b.d10_min_mm:
        gruende.append(f"d10={d10_mm:.3f} < {b.d10_min_mm:g} mm")
    if b.d10_max_mm is not None and d10_mm > b.d10_max_mm:
        gruende.append(f"d10={d10_mm:.3f} > {b.d10_max_mm:g} mm")

    if gruende:
        return False, "ngoài dải: " + ", ".join(gruende)
    return True, ""


def kf_mit_flag(
    methode: str,
    kf_ms: float | None,
    u: float | None,
    d10_mm: float | None,
    *,
    strict: bool = False,
) -> tuple[float | None, bool | None, str]:
    """Trả ``(kf, gueltig, grund)`` — kf KHÔNG BAO GIỜ trả trần không kèm cờ.

    ``strict=True`` ném :class:`KfAusserhalbGueltigkeitsbereich` khi ngoài dải,
    dùng cho đường tính toán; mặc định ``False`` cho đường hiển thị/xuất báo cáo,
    nơi giá trị vẫn hiện nhưng phải kèm cảnh báo.
    """
    gueltig, grund = pruefe_gueltigkeit(methode, u, d10_mm)
    if strict and gueltig is not True:
        raise KfAusserhalbGueltigkeitsbereich(
            f"kf nach {methode}: {grund or 'chưa kiểm được'}"
        )
    return kf_ms, gueltig, grund


def warnsymbol(gueltig: bool | None) -> str:
    """Ký hiệu cảnh báo cho UI / cột ``Warnung`` trong Excel-PDF xuất ra."""
    if gueltig is True:
        return ""
    if gueltig is False:
        return "⚠ ngoài dải áp dụng"
    return "? chưa kiểm được"


# ---------------------------------------------------------------------------
# Kiểm cả bảng
# ---------------------------------------------------------------------------


def flags_fuer_dataframe(
    df: pd.DataFrame,
    *,
    u_col: str = "u",
    d10_col: str = "d10_mm",
    methoden: tuple[str, ...] = ("beyer", "hazen", "seiler", "seelheim", "usbr"),
) -> pd.DataFrame:
    """Thêm cột ``<methode>_gueltig`` + ``<methode>_grund`` cho từng phương pháp.

    Chỉ đánh giá dòng thật sự CÓ giá trị kf của phương pháp đó (cột ``kf_<methode>``);
    dòng không có kf thì cờ để ``pd.NA`` — tránh đếm nhầm "vi phạm" ở dòng trống.
    """
    out = df.copy()
    for methode in methoden:
        kf_col = f"kf_{methode}"
        if kf_col not in out.columns:
            continue
        gueltig: list[object] = []
        grund: list[str] = []
        for _, row in out.iterrows():
            if pd.isna(row[kf_col]):
                gueltig.append(pd.NA)
                grund.append("")
                continue
            g, r = pruefe_gueltigkeit(
                methode,
                None if pd.isna(row.get(u_col)) else float(row[u_col]),
                None if pd.isna(row.get(d10_col)) else float(row[d10_col]),
            )
            gueltig.append(pd.NA if g is None else bool(g))
            grund.append(r)
        out[f"{methode}_gueltig"] = pd.array(gueltig, dtype="boolean")
        out[f"{methode}_grund"] = grund
    return out
