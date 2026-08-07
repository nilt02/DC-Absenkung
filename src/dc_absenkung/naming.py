"""Chuẩn hoá tên trạm, bí danh hố khoan, mã mặt cắt hào.

Xem ``docs/Grabenprofil_Katalog.md`` (mã mặt cắt) và
``docs/Datenerfassung_Plan.md`` §4b.4 (bí danh).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .constants import SENTINEL_TEXT

# ---------------------------------------------------------------------------
# Trạm
# ---------------------------------------------------------------------------


def station_key(station_id: str | None) -> str:
    """Khoá so khớp tên giếng, bỏ hoa/thường và dấu ngăn cách.

    Giữ nguyên định nghĩa của ``1_MONITORING_MANAGE`` (``hydro_extract.aufmass``)
    để hai repo ghép được với nhau. Đổi ở đây mà không đổi bên kia là hỏng ngầm.
    """
    return re.sub(r"[^a-z0-9]", "", str(station_id or "").lower())


# ---------------------------------------------------------------------------
# Bí danh hố khoan trong sổ Excel:  "Epp 05" -> "P09-Epp-BK-0005"
# ---------------------------------------------------------------------------

#: Tiền tố vùng -> mã dự án. ``Gin``/``Rue`` chưa xác nhận, để script tự báo.
_ORT_PREFIX = {
    "bis": "P09", "epp": "P09", "hoc": "P09", "hof": "P09", "wib": "P09",
    "ber": "P09", "gin": "P09", "rue": "P09",
    "bib": "P10", "bue": "P10", "ger": "P10", "tre": "P10",
}

#: Tách chuỗi thành các token chữ / số, giữ nguyên thứ tự xuất hiện.
_ALIAS_TOKEN = re.compile(r"(?P<word>[A-Za-zÄÖÜäöüß]{2,})|(?P<num>\d{1,4})")


@dataclass
class BohrungAlias:
    """Kết quả phân giải một ô ``Bohrung``.

    ``stations`` LUÔN là danh sách — ô ghép nhiều hố (``"Bis 19/20/18"``) là
    chuyện bình thường trong sổ, không phải ngoại lệ.
    """

    raw: str
    stations: list[str] = field(default_factory=list)
    unmapped: bool = False
    note: str = ""


def normalize_bohrung(raw: str | None) -> BohrungAlias:
    """``"Bis 19/20/18"`` → 3 station_id; ``"keine Info"`` → unmapped.

    Không ép đoán: dạng lạ (``"Hoc-KRB-01"`` — KRB không phải BK) trả về
    ``unmapped=True`` để người duyệt điền tay, chứ không tự gán bừa một BK.
    """
    text = str(raw or "").strip()
    if not text or text.lower() in SENTINEL_TEXT:
        return BohrungAlias(raw=text, unmapped=True, note="ô trống / keine Info")

    # "Hoc-KRB-01", "Wib-RKS-3" ... — mã công trình khác BK, không suy được
    if re.search(r"\b(krb|rks|skb|dpl)\b", text, re.IGNORECASE):
        return BohrungAlias(raw=text, unmapped=True, note="mã công trình không phải BK")

    # Quét tuần tự chữ/số. Tên vùng gặp sau cùng áp cho mọi số theo sau nó, nên
    # "Bis 19/20/18" ra ba hố Bis, còn "Hoc 33/ Hoc 38" ra hai hố Hoc.
    stations: list[str] = []
    unknown_orte: list[str] = []
    cur_ort: str | None = None
    for tok in _ALIAS_TOKEN.finditer(text):
        word, num = tok.group("word"), tok.group("num")
        if word:
            low = word.lower()
            if low in _ORT_PREFIX:
                cur_ort = low
            else:
                unknown_orte.append(word)
                cur_ort = None      # tên vùng lạ: không gán số cho vùng trước đó
        elif num and cur_ort:
            sid = f"{_ORT_PREFIX[cur_ort]}-{cur_ort.capitalize()}-BK-{int(num):04d}"
            if sid not in stations:
                stations.append(sid)

    if unknown_orte and not stations:
        return BohrungAlias(
            raw=text, unmapped=True, note=f"tên vùng chưa biết: {', '.join(unknown_orte)}"
        )
    if not stations:
        return BohrungAlias(raw=text, unmapped=True, note="không phân giải được")
    note = "ô ghép nhiều hố" if len(stations) > 1 else ""
    return BohrungAlias(raw=text, stations=stations, unmapped=False, note=note)


# ---------------------------------------------------------------------------
# Mã mặt cắt hào  ->  hình học
# ---------------------------------------------------------------------------

#: Hậu tố số có HAI nghĩa tuỳ họ — xem docs/Grabenprofil_Katalog.md §2.
#: KP_*  -> Grabentiefe (bản vẽ ghi thẳng "Grabentiefe 4,0 m" cạnh nhãn)
#: HDD_* -> Achsabstand (bản vẽ ghi "Achsabstand bis 5,4 m"; hào chỉ sâu 1,80 m)
_SUFFIX_MEANING = {
    "KP_ALL": "grabentiefe_m",
    "KP_MSP": "grabentiefe_m",
    "MSP": "grabentiefe_m",
    "HDD_ANGL": "achsabstand_m",
    "RV_ANGL": None,
    "RG_OBW": None,
    "RG_MUF": None,
}

_PROFIL = re.compile(
    r"^WH[_ ]?(?:(?P<sys>\d)S)?[_ ]?(?P<form>.*?)"
    r"(?:[_ ](?P<num>\d+(?:[,.]\d+)?)\s*m)?$",
    re.IGNORECASE,
)


@dataclass
class ProfilCode:
    raw: str
    n_systeme: int | None = None
    bauform: str = ""
    suffix_value: float | None = None
    suffix_means: str | None = None
    is_schubgrube: bool = False
    is_sonderbau: bool = False
    is_header_row: bool = False
    note: str = ""

    @property
    def canonical(self) -> str:
        """Dạng chuẩn để ghép sổ Excel ↔ bản vẽ.

        Sổ ghi ``WH_2S_KP_ALL_4m``, bản vẽ ghi ``WH_2S_KP_ALL_4,0m`` — CÙNG một
        mặt cắt, chỉ khác cách viết số. So chuỗi thô sẽ báo "không có bản vẽ" cho
        hơn 4,6 km hào thực tế đã có hình.
        """
        if self.is_sonderbau or self.is_header_row or not self.bauform:
            return self.raw
        parts = ["WH"]
        if self.n_systeme:
            parts.append(f"{self.n_systeme}S")
        parts.append(self.bauform)
        if self.suffix_value is not None:
            parts.append(f"{self.suffix_value:.1f}m".replace(".", ","))
        code = "_".join(parts)
        return f"{code}_Schubgrube" if self.is_schubgrube else code


def parse_wh_profil(raw: str | None) -> ProfilCode:
    """Giải mã ``"WH_2S_HDD_ANGL_5,4m"`` → 2 hệ thống, HDD_ANGL, 5.4 m = Achsabstand.

    KHÔNG suy ra chiều sâu từ hậu tố của họ HDD — hào đó sâu 1,80 m, còn 5,4 m là
    khoảng cách trục. Đọc nhầm là sai luôn kết luận trocken/berechnen.
    """
    text = str(raw or "").strip()
    if not text:
        return ProfilCode(raw=text, note="ô trống")
    if text.lower() == "wh_profil":
        return ProfilCode(raw=text, is_header_row=True, note="dòng tiêu đề lọt vào dữ liệu")

    # Công trình riêng, không phải hào tuyến
    if text.upper() in {"BETRIEBSGEBÄUDE", "LÖSCHWASSERBECKEN", "LWL NEBENACHSE"}:
        return ProfilCode(raw=text, is_sonderbau=True, bauform=text.upper())

    note = ""
    work = text
    if "-->" in work:                      # "WH_2S_HDD_ANGL --> OFFEN" = ghi chú tay
        work, _, rest = work.partition("-->")
        work, note = work.strip(), f"ghi chú: {rest.strip()}"

    m = _PROFIL.match(work)
    if not m:
        return ProfilCode(raw=text, note="không khớp mẫu tên")

    form = (m.group("form") or "").strip("_ ").upper().replace(" ", "_")
    # Schubgrube = hố đẩy ống, hình học khác hào tuyến -> giữ làm cờ riêng,
    # không để rơi mất khi chuẩn hoá bauform.
    is_schubgrube = bool(re.search(r"SCHUBGRUBE$", form))
    if is_schubgrube:
        form = re.sub(r"_?SCHUBGRUBE$", "", form) or "SCHUBGRUBE"
    num = m.group("num")
    val = float(num.replace(",", ".")) if num else None

    means = None
    for key, meaning in _SUFFIX_MEANING.items():
        if form.startswith(key):
            means = meaning
            break
    if val is not None and means is None:
        note = (note + "; " if note else "") + "hậu tố số chưa rõ nghĩa cho họ này"

    return ProfilCode(
        raw=text,
        n_systeme=int(m.group("sys")) if m.group("sys") else None,
        bauform=form,
        suffix_value=val,
        suffix_means=means,
        is_schubgrube=is_schubgrube,
        note=note,
    )
