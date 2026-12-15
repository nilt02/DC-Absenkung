"""Đọc file dự án ``*.dba`` của phần mềm DC-Absenkung (chỉ ĐỌC, không bao giờ ghi).

``.dba`` là một OLE container có đúng một stream ``Contents`` (MFC CArchive). Cấu trúc dưới
đây được giải mã ngày 14.12.2026 từ 958 file của Feintrassierung Stufe 2; cả 958 file đọc
được tới đúng 4 byte cuối, nên các vị trí trường là chắc chắn cho ``ver = 12003``.

Giá trị: hố đào (nhiều hố), rãnh thấm HOẶC giếng, GW, Stauer, p, các lớp kf. File KHÔNG lưu
Q và R (hai số này nằm trong PDF/sổ Excel), nhưng mỗi giếng có lưu ``h_filter_m`` — chiều cao
lọc ngập cần thiết = q_i / (2·π·r·√k/15), nên Σq của ca giếng suy lại được từ chính file.
"""

from __future__ import annotations

import math
import struct
from dataclasses import dataclass, field
from pathlib import Path

VERSION_BEKANNT = 12003
_NA = -99999.0
#: Trường 0x98 sau danh sách giếng; suy ra từ 612 model hai rãnh, 21 model một rãnh/vòng có ghi chú trong sổ.
ANORDNUNG = {0: "einzel", 1: "doppel", 2: "ring"}
_LEER = bytes.fromhex("fffeff00")


@dataclass
class Baugrube:
    tiefe_m: float
    boeschung_grad: float
    punkte: list[tuple[float, float]]

    @property
    def breite_oben_m(self) -> float:
        return max(p[0] for p in self.punkte) - min(p[0] for p in self.punkte)

    @property
    def laenge_oben_m(self) -> float:
        return max(p[1] for p in self.punkte) - min(p[1] for p in self.punkte)


@dataclass
class Rinne:
    anordnung: str  # einzel | doppel | ring
    abstand_m: float
    tiefe_m: float
    breite_m: float
    h0_m: float
    x1: float
    y1: float
    x2: float
    y2: float

    @property
    def anzahl(self) -> int:
        return 2 if self.anordnung == "doppel" else 1

    @property
    def laenge_m(self) -> float:
        return ((self.x2 - self.x1) ** 2 + (self.y2 - self.y1) ** 2) ** 0.5


@dataclass
class Brunnen:
    name: str
    x: float
    y: float
    durchmesser_mm: float
    tiefe_m: float
    restabsenkung_m: float
    h_filter_m: float


@dataclass
class Schicht:
    name: str
    unterkante_m: float
    k_ms: float


@dataclass
class DcModell:
    version: int
    gw_m_ugok: float
    stauer_m_ugok: float
    speicherkoeffizient: float
    sicherheitsabstand_m: float
    baugruben: list[Baugrube] = field(default_factory=list)
    rinne: Rinne | None = None
    brunnen: list[Brunnen] = field(default_factory=list)
    schichten: list[Schicht] = field(default_factory=list)

    @property
    def art(self) -> str:
        return "brunnen" if self.brunnen else ("rinne" if self.rinne else "leer")


class _Leser:
    def __init__(self, b: bytes) -> None:
        self.b, self.i = b, 0

    def int(self) -> int:
        v = struct.unpack_from("<i", self.b, self.i)[0]
        self.i += 4
        return v

    def wort(self) -> int:
        v = struct.unpack_from("<H", self.b, self.i)[0]
        self.i += 2
        return v

    def dbl(self) -> float:
        v = struct.unpack_from("<d", self.b, self.i)[0]
        self.i += 8
        return v

    def text(self) -> str:
        if self.b[self.i : self.i + 3] != b"\xff\xfe\xff":
            raise ValueError(f"CString erwartet bei 0x{self.i:x}")
        n = self.b[self.i + 3]
        self.i += 4
        if n == 255:
            n = self.wort()
        v = self.b[self.i : self.i + 2 * n].decode("utf-16le")
        self.i += 2 * n
        return v


def lese_contents(b: bytes) -> DcModell:
    """Giải mã stream ``Contents``. Cấu trúc lạ -> ValueError, không đoán."""
    r = _Leser(b)
    ver = r.int()
    if ver != VERSION_BEKANNT:
        raise ValueError(f"Unbekannte .dba-Version {ver} (bekannt: {VERSION_BEKANNT})")
    for _ in range(r.int()):
        r.text()
    r.text()
    for _ in range(abs(r.int())):
        r.i += 20  # điểm: x, y, số thứ tự
    sicher = r.dbl()
    r.i += 8 + 8 + 4 + 8
    r.text()
    r.i += 16
    brunnen = []
    for _ in range(r.int()):
        name = r.text()
        r.i += 12
        x, y, d, t, a, h = (r.dbl() for _ in range(6))
        r.i += 8
        # −99999 = trường để trống trong DC (gặp ở h_filter_m, 8 model FT2).
        x, y, d, t, a, h = (math.nan if v == _NA else v for v in (x, y, d, t, a, h))
        brunnen.append(Brunnen(name, x, y, d, t, a, h))

    p0 = r.i

    def d(off: int) -> float:
        return struct.unpack_from("<d", b, p0 + off)[0]

    rinne = None
    anzahl = struct.unpack_from("<i", b, p0 + 0x84)[0]
    lage = struct.unpack_from("<i", b, p0 + 0x98)[0]
    if not brunnen and anzahl >= 1:
        rinne = Rinne(
            anordnung=ANORDNUNG.get(lage, f"unbekannt_{lage}"),
            # Khoảng cách vẫn còn trị số cũ trong file khi chỉ có một rãnh ⇒ chỉ đọc khi là cặp rãnh.
            abstand_m=abs(d(0x88)) if lage == 1 else 0.0,
            tiefe_m=d(0x9C),
            breite_m=d(0xA4),
            h0_m=d(0xB0),
            x1=d(0xB8),
            y1=d(0xC0),
            x2=d(0xC8),
            y2=d(0xD0),
        )

    i = b.find(_LEER * 60, p0)
    if i < 0:
        raise ValueError("Trennblock nicht gefunden")
    while b[i : i + 4] == _LEER:
        i += 4
    r.i = i
    gruben = []
    for _ in range(r.int()):
        tiefe = r.dbl()
        r.i += 4 + 8 + 12 + 8 + 8 + 8 + 4 + 8
        pts = []
        for _ in range(r.int()):
            x, y = r.dbl(), r.dbl()
            r.i += 4
            pts.append((x, y))
        r.i += 4
        gruben.append(Baugrube(tiefe, r.dbl(), pts))
    r.i += 4
    gw, stauer, p = r.dbl(), r.dbl(), r.dbl()
    r.i += 14 + 8 + 28 + 8
    schichten: list[Schicht] = []
    for _ in range(r.wort()):
        name = r.text()
        # File lưu ĐÁY LỚP [m u. GOK]; PDF của cùng model in ra bề dày ("Schichthöhe h": 1,00/1,50/26,50
        # cho 1,0/2,5/29,0 ở HE5-WHB-0303) ⇒ không cộng dồn.
        unterkante = r.dbl()
        r.i += 8
        k = r.dbl()
        r.i += 2 + 24
        if schichten and unterkante <= schichten[-1].unterkante_m:
            raise ValueError("Schichtunterkanten nehmen nicht zu")
        schichten.append(Schicht(name, unterkante, k))
    rest = len(b) - r.i
    if rest != 4:
        raise ValueError(f"Struktur passt nicht: {rest} Byte Rest (erwartet 4)")
    return DcModell(ver, gw, stauer, p, sicher, gruben, rinne, brunnen, schichten)


def lese_dba(pfad: str | Path) -> DcModell:
    """Đọc một file ``.dba``."""
    import olefile

    with olefile.OleFileIO(str(pfad)) as o:
        return lese_contents(o.openstream("Contents").read())
