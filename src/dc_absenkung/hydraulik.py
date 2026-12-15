"""Lõi thuỷ lực hạ mực nước ngầm cho rãnh thấm và nhiều giếng.

Tái lập phép tính của phần mềm DC-Absenkung, giải mã ngày 14.12.2026 từ 958 model ``.dba``
(Feintrassierung Stufe 2), 15 đoạn Ausführungsplanung và 4 hố Konverter; số kiểm chứng nằm ở
``docs/Verifikation_und_Quellen.md``, test hồi quy ở ``tests/test_referenzfaelle.py``.

**Rãnh thấm** (UFC 3-220-05 Fig. 4-3 c, Eq. 3; "Verfahren nach Chapman")::

    Q = [0,73 + 0,27·s/H] · k · x · (H² − (H−s)²) / L        L = max(R, 3H),  R = 1500·s·√k

``k`` = lớp CHỨA rãnh, ``H`` = Stauer − GW, ``s`` = độ hạ TRONG rãnh. ``R`` là trị số DC in ra,
``L`` mới là chiều dài đi vào Q.

**Nhiều giếng** (Forchheimer + Weyrauch)::

    Q = π·k·(H² − (H−s)²) / (ln R − 1/n · Σ ln x_i)          R = 1,5·√(H·k·t/p)

Ở đây ``H`` = ĐÁY GIẾNG − GW (không phải Stauer), ``x_i`` tính tới điểm bất lợi nhất trên đáy hố.
Sổ FT2 ghi lưu lượng giai đoạn hạ = 1,375 × giai đoạn giữ.

**Có áp**: khi nóc tầng chứa thấp hơn mực áp, ``H² − h²`` được thay bằng hiệu thế Girinskij
(UFC Fig. 4-3 d, dòng hỗn hợp có áp/không áp). DC-Absenkung trong hồ sơ RML luôn chạy chế độ "frei".

Những gì công thức KHÔNG thấy: lớp thấm mạnh dưới đáy rãnh (``querschnitt.pruefe_schichtwechsel``),
tầng chứa còn tiếp tục dưới đáy giếng, nước vào từ hai đầu hào (``stirnzufluss_ls``) và thời gian
(``instationaer``).

Câu cảnh báo viết bằng tiếng Đức vì chúng đi thẳng vào file giao cho đội tính.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Sequence

import numpy as np
from scipy.special import erfcinv

from .constants import (
    ANNAHME_SPEICHERKOEFFIZIENT,
    ANNAHME_TIEFE_STAUER_M,
    REICHWEITE_C_BRUNNEN,
    REICHWEITE_C_SICKERSCHLITZ,
)
from .geotechnik import DIN4124_GW_SICHERHEITSABSTAND_M

#: C1·C2 của UFC Fig. 4-5 (mực nước dâng giữa hai rãnh). DC-Absenkung tương ứng 0,745;
#: đọc từ biểu đồ ra ~1,3. Lời giải số nằm giữa ⇒ 1,3 dùng làm phía an toàn.
C1C2_DC = 0.745
C1C2_SICHER = 1.3

#: Lưu lượng giai đoạn hạ / giai đoạn giữ trong DC-Absenkung. Đo: 12,06/8,77, 9,77/7,11,
#: 7,96/5,79 (Konverter) và trung vị 1,379 trên 229 ca giếng FT2.
FAKTOR_ABSENKPHASE = 1.375

#: Thời gian bơm mặc định trong công thức R của Weyrauch [d].
PUMPDAUER_D = 30.0


@dataclass
class SickerschlitzErgebnis:
    """Kết quả một đoạn hào có rãnh thấm. Độ sâu tính m u. GOK."""

    q_ls: float
    q_je_m_ls: float
    absenkung_rinne_m: float
    wasserstand_rinne_m_ugok: float
    wasserstand_mitte_m_ugok: float
    wasserstand_rand_m_ugok: float
    reichweite_m: float
    wirklaenge_m: float
    h_aquifer_m: float
    chapman_faktor: float
    absenkziel_m_ugok: float
    absenkziel_erreicht: bool
    q_sicher_ls: float
    wasserstand_rinne_sicher_m_ugok: float
    warnungen: list[str] = field(default_factory=list)


@dataclass
class MehrbrunnenErgebnis:
    """Kết quả hệ nhiều giếng. ``q_halten`` = giữ mực nước, ``q_absenken`` = giai đoạn hạ.

    ``ersatzradius_m`` = khoảng cách trung bình (hình học) từ giếng tới điểm bất lợi nhất.
    """

    q_halten_ls: float
    q_absenken_ls: float
    absenkung_m: float
    h_aquifer_m: float
    reichweite_m: float
    n_brunnen: int
    q_je_brunnen_ls: float
    filterhoehe_erf_m: float
    reserve_m: float
    ersatzradius_m: float
    warnungen: list[str] = field(default_factory=list)


def klassifiziere_abschnitt(
    rechenwert_m: float | None,
    grabentiefe_m: float | None,
    *,
    sicherheitsabstand_m: float = DIN4124_GW_SICHERHEITSABSTAND_M,
) -> tuple[str, str]:
    """``kein_profil`` / ``unbekannt`` / ``trocken`` / ``berechnen`` kèm lý do."""
    if grabentiefe_m is None or math.isnan(grabentiefe_m):
        return "kein_profil", "Aushubtiefe fehlt."
    if rechenwert_m is None or math.isnan(rechenwert_m):
        return "unbekannt", "Wasserstand fehlt."
    ziel = grabentiefe_m + sicherheitsabstand_m
    if rechenwert_m >= ziel:
        return "trocken", f"GW {rechenwert_m:.2f} m u. GOK liegt nicht höher als das Absenkziel {ziel:.2f} m."
    return "berechnen", f"GW {rechenwert_m:.2f} m u. GOK, Absenkung mindestens {ziel - rechenwert_m:.2f} m."


def berechne_reichweite(absenkung_s_m: float, kf_ms: float, *, modus: str = "sickerschlitz") -> float:
    """``R = C·s·√k`` với C = 1500 (rãnh) hoặc 3000 (giếng, Sichardt)."""
    if absenkung_s_m <= 0 or kf_ms <= 0:
        return 0.0
    c = REICHWEITE_C_BRUNNEN if modus == "brunnen" else REICHWEITE_C_SICKERSCHLITZ
    return float(c) * absenkung_s_m * math.sqrt(kf_ms)


def reichweite_weyrauch(h_m: float, kf_ms: float, dauer_d: float, speicherkoeffizient: float) -> float:
    """``R = 1,5·√(H·k·t/p)`` — bán kính theo thời gian bơm."""
    return 1.5 * math.sqrt(h_m * kf_ms * dauer_d * 86400.0 / speicherkoeffizient)


def wirklaenge(s_m: float, kf_ms: float, h_m: float) -> float:
    """Chiều dài L đi vào Q: ``max(1500·s·√k, 3H)`` (công thức UFC chỉ đúng khi L ≥ 3H)."""
    return max(berechne_reichweite(s_m, kf_ms), 3.0 * h_m)


def kf_der_rinnenschicht(
    schichten: Sequence[tuple[float, float, float]], rinnentiefe_m: float
) -> float:
    """k của lớp chứa đáy rãnh; ``schichten`` = (nóc, đáy, k) m u. GOK. Rãnh đúng ranh giới ⇒ lớp trên (như DC)."""
    if not schichten:
        raise ValueError("schichten ist leer")
    for _ok, uk, k in sorted(schichten):
        if rinnentiefe_m <= uk + 1e-9:
            return float(k)
    return float(sorted(schichten)[-1][2])


def _potentialdifferenz(h: float, s: float, d: float) -> float:
    """``F(h) − F(h−s)`` với F = h² khi không áp (h ≤ D), 2Dh − D² khi có áp. D = bề dày tầng chứa."""

    def f(y: float) -> float:
        return y * y if y <= d else 2.0 * d * y - d * d

    return f(h) - f(h - s)


def _q_rinne_ls(s: float, h: float, kf: float, x: float, d: float) -> float:
    if s <= 0:
        return 0.0
    return (0.73 + 0.27 * s / h) * kf * x * _potentialdifferenz(h, s, d) / wirklaenge(s, kf, h) * 1000.0


def stirnzufluss_ls(s_m: float, h_m: float, kf_ms: float, halbabstand_m: float, d_m: float | None = None) -> float:
    """Nước vào thêm từ HAI đầu hào (hai nửa hình tròn), công thức rãnh phẳng bỏ qua phần này.

    Ước lượng phía trên cho một đoạn bơm riêng lẻ; đoạn kề cũng đang bơm thì không có phần này.
    """
    if s_m <= 0:
        return 0.0
    l = wirklaenge(s_m, kf_ms, h_m)
    r0 = max(halbabstand_m, 0.5)
    return (
        (0.73 + 0.27 * s_m / h_m) * math.pi * kf_ms * _potentialdifferenz(h_m, s_m, d_m or h_m)
        / math.log((l + r0) / r0) * 1000.0
    )


def instationaer(
    s_m: float, transmissivitaet_m2s: float, speicherkoeffizient: float, dauer_d: float, *, grenze_m: float = 0.10
) -> tuple[float, float, float]:
    """Dòng không dừng 1D tới hào dài, mực nước hạ tức thời (Edelman/Ferris).

    Returns:
        (q hai phía [l/s·m], thể tích hai phía [m³/m], khoảng cách mà độ hạ còn ``grenze_m`` [m]).
        Rãnh coi như hoàn chỉnh và không có bổ cập ⇒ q đầu kỳ và khoảng cách là chặn trên.
    """
    if s_m <= 0:
        return 0.0, 0.0, 0.0
    t = dauer_d * 86400.0
    ts = transmissivitaet_m2s * speicherkoeffizient
    q = 2.0 * s_m * math.sqrt(ts / (math.pi * t)) * 1000.0
    v = 4.0 * s_m * math.sqrt(ts * t / math.pi)
    r = 2.0 * math.sqrt(transmissivitaet_m2s * t / speicherkoeffizient) * float(erfcinv(grenze_m / s_m)) if s_m > grenze_m else 0.0
    return q, v, r


def _anstieg_mitte(s: float, h: float, kf: float, c1c2: float) -> float:
    """Mực nước giữa hai rãnh cao hơn trong rãnh bao nhiêu [m] (UFC Fig. 4-5)."""
    return c1c2 * (h - s) * s / wirklaenge(s, kf, h) if s > 0 else 0.0


def _absenkung_rinne(
    s_ziel: float, h: float, kf: float, *, n_rinnen: int, abstand_kontrollpunkt_m: float, c1c2: float
) -> float:
    """Độ hạ trong rãnh để điểm khống chế đạt ``s_ziel``."""
    if n_rinnen == 1:
        # s·(1 − d/R) = s_ziel với R = 1500·s·√k ⇒ nghiệm kín.
        return s_ziel + abstand_kontrollpunkt_m / (REICHWEITE_C_SICKERSCHLITZ * math.sqrt(kf))
    s = s_ziel
    for _ in range(200):
        neu = s_ziel + _anstieg_mitte(min(s, h), h, kf, c1c2)
        if abs(neu - s) < 1e-7:
            break
        s = neu
    return s


def berechne_sickerschlitz(
    *,
    laenge_m: float,
    aushubtiefe_m: float,
    gw_m_ugok: float,
    kf_ms: float,
    stauer_m_ugok: float = ANNAHME_TIEFE_STAUER_M,
    n_rinnen: int = 2,
    rinnenabstand_m: float | None = None,
    randabstand_m: float = 0.0,
    rinnentiefe_m: float | None = None,
    sicherheitsabstand_m: float = DIN4124_GW_SICHERHEITSABSTAND_M,
    aquifer_ok_m_ugok: float | None = None,
    dc_einschritt: bool = False,
) -> SickerschlitzErgebnis:
    """Lưu lượng và mực nước cho một đoạn hào có 1 hoặc 2 rãnh thấm ngang.

    Args:
        laenge_m: chiều dài rãnh (DC: chiều dài đoạn + 2 × chiều sâu hào khi hào có mái đầu).
        n_rinnen: 2 = hai rãnh hai bên cụm hào, khống chế ở tim; 1 = rãnh ở tim hào, khống chế ở góc đáy.
        rinnenabstand_m: khoảng cách hai rãnh, chỉ để báo mực nước tại mép đáy hào.
        randabstand_m: ``n_rinnen=2``: từ rãnh tới góc đáy hào gần nhất; ``n_rinnen=1``: nửa bề rộng đáy.
        rinnentiefe_m: đáy rãnh dự kiến. Không cho ⇒ không kiểm rãnh có đủ sâu không.
        aquifer_ok_m_ugok: nóc tầng chứa; thấp hơn ``gw_m_ugok`` ⇒ tính có áp.
        dc_einschritt: cách DC làm khi model có NHIỀU hào: mức dâng ở tim chỉ tính một lần từ mực nước
            = đáy rãnh, không lặp. Chỉ dùng để đối chiếu với hồ sơ cũ; Q cao hơn khi rãnh sâu.
    """
    if not (laenge_m > 0 and kf_ms > 0 and math.isfinite(laenge_m) and math.isfinite(kf_ms)):
        raise ValueError("laenge_m und kf_ms müssen endliche Zahlen > 0 sein")
    if n_rinnen not in (1, 2):
        raise ValueError("n_rinnen muss 1 oder 2 sein")
    h = stauer_m_ugok - gw_m_ugok
    if h <= 0:
        raise ValueError(f"Stauer ({stauer_m_ugok:.2f} m) liegt nicht tiefer als der Wasserstand ({gw_m_ugok:.2f} m)")

    d = h
    if aquifer_ok_m_ugok is not None and aquifer_ok_m_ugok > gw_m_ugok:
        d = stauer_m_ugok - aquifer_ok_m_ugok
        if d <= 0:
            raise ValueError("Grundwasserleiter hat keine Mächtigkeit (Oberkante nicht über dem Stauer)")

    ziel = aushubtiefe_m + sicherheitsabstand_m
    s_ziel = ziel - gw_m_ugok
    warn: list[str] = []
    if s_ziel <= 0:
        return SickerschlitzErgebnis(
            0.0, 0.0, 0.0, gw_m_ugok, gw_m_ugok, gw_m_ugok, 0.0, 0.0, h, 0.73, ziel, True, 0.0, gw_m_ugok
        )

    def loese(c1c2: float) -> float:
        return _absenkung_rinne(
            s_ziel, h, kf_ms, n_rinnen=n_rinnen, abstand_kontrollpunkt_m=randabstand_m, c1c2=c1c2
        )

    if dc_einschritt and n_rinnen == 2:
        if rinnentiefe_m is None:
            raise ValueError("dc_einschritt braucht rinnentiefe_m")
        s = s_ziel + _anstieg_mitte(min(max(rinnentiefe_m - gw_m_ugok, 0.0), h), h, kf_ms, C1C2_DC)
    else:
        s = loese(C1C2_DC)
    s_sicher = max(s, loese(C1C2_SICHER))

    grenze = h
    if s > h:
        warn.append("Absenkziel liegt am oder unter dem Stauer: Restwasser auf dem Stauer, offene Wasserhaltung vorsehen.")
    if rinnentiefe_m is not None:
        if gw_m_ugok + s > rinnentiefe_m + 1e-6:
            warn.append(
                f"Rinne zu flach: erforderlicher Wasserstand in der Rinne {gw_m_ugok + s:.2f} m, "
                f"Rinnensohle {rinnentiefe_m:.2f} m u. GOK."
            )
        elif gw_m_ugok + s_sicher > rinnentiefe_m + 1e-6:
            warn.append(
                f"Rinnentiefe {rinnentiefe_m:.2f} m reicht nur bei günstigem Ansatz; "
                f"auf der sicheren Seite {gw_m_ugok + s_sicher:.2f} m u. GOK."
            )
        if not dc_einschritt:
            grenze = min(h, max(rinnentiefe_m - gw_m_ugok, 0.0))
    s = min(s, grenze)
    s_sicher = min(s_sicher, grenze)
    if s_ziel < 0.2:
        warn.append("Wasserstand weniger als 0,20 m über dem Absenkziel: Ergebnis reagiert stark auf den Wasserstand.")

    reichweite = berechne_reichweite(s, kf_ms)
    if n_rinnen == 2:
        anstieg = _anstieg_mitte(s, h, kf_ms, C1C2_DC)
        z_mitte = gw_m_ugok + s - anstieg
        if dc_einschritt:
            # DC in mực nước tim như khi rãnh hút cạn tới đáy (h0 = 0), dù Q tính với s ở trên.
            s_t = min(max(rinnentiefe_m - gw_m_ugok, 0.0), h)
            z_mitte = rinnentiefe_m - _anstieg_mitte(s_t, h, kf_ms, C1C2_DC)
        a = 0.5 * rinnenabstand_m if rinnenabstand_m else None
        u = min(1.0, randabstand_m / a) if a else 1.0
        z_rand = gw_m_ugok + s - anstieg * (1.0 - (1.0 - u) ** 2)
    else:
        z_mitte = gw_m_ugok + s
        z_rand = gw_m_ugok + s * (1.0 - min(1.0, randabstand_m / reichweite)) if reichweite > 0 else gw_m_ugok

    q = _q_rinne_ls(s, h, kf_ms, laenge_m, d)
    return SickerschlitzErgebnis(
        q_ls=q,
        q_je_m_ls=q / laenge_m,
        absenkung_rinne_m=s,
        wasserstand_rinne_m_ugok=gw_m_ugok + s,
        wasserstand_mitte_m_ugok=z_mitte,
        wasserstand_rand_m_ugok=z_rand,
        reichweite_m=reichweite,
        wirklaenge_m=wirklaenge(s, kf_ms, h),
        h_aquifer_m=h,
        chapman_faktor=0.73 + 0.27 * s / h,
        absenkziel_m_ugok=ziel,
        absenkziel_erreicht=min(z_mitte, z_rand) >= ziel - 1e-3,
        q_sicher_ls=_q_rinne_ls(s_sicher, h, kf_ms, laenge_m, d),
        wasserstand_rinne_sicher_m_ugok=gw_m_ugok + s_sicher,
        warnungen=warn,
    )


def brunnen_in_zwei_reihen(
    laenge_m: float, reihenabstand_m: float, n_brunnen: int
) -> list[tuple[float, float]]:
    """Toạ độ giếng: hai hàng song song dọc hố, chia đều; gốc toạ độ ở tim hố."""
    if n_brunnen < 2:
        raise ValueError("n_brunnen muss mindestens 2 sein")
    oben = (n_brunnen + 1) // 2
    xy: list[tuple[float, float]] = []
    for n, x in ((oben, -0.5 * reihenabstand_m), (n_brunnen - oben, 0.5 * reihenabstand_m)):
        ys = np.linspace(-0.5 * laenge_m, 0.5 * laenge_m, n) if n > 1 else np.array([0.0])
        xy.extend((x, float(y)) for y in ys)
    return xy


def _unguenstigster_punkt(
    brunnen: np.ndarray, sohle: tuple[float, float, float, float]
) -> float:
    """max của trung bình ln(khoảng cách tới giếng) trên đáy hố.

    ln r là hàm điều hoà nên cực đại nằm trên BIÊN đáy hố ⇒ chỉ cần quét chu vi.
    """
    x0, y0, x1, y1 = sohle
    t = np.linspace(0.0, 1.0, 201)
    px = np.concatenate([x0 + t * (x1 - x0), x0 + t * (x1 - x0), np.full(201, x0), np.full(201, x1)])
    py = np.concatenate([np.full(201, y0), np.full(201, y1), y0 + t * (y1 - y0), y0 + t * (y1 - y0)])
    r = np.hypot(px[:, None] - brunnen[None, :, 0], py[:, None] - brunnen[None, :, 1])
    return float(np.log(np.maximum(r, 0.1)).mean(axis=1).max())


def berechne_mehrbrunnenanlage(
    *,
    brunnen_xy: Sequence[tuple[float, float]],
    sohle: tuple[float, float, float, float],
    brunnentiefe_m: float,
    aushubtiefe_m: float,
    gw_m_ugok: float,
    kf_ms: float,
    durchmesser_m: float = 0.20,
    dauer_d: float = PUMPDAUER_D,
    speicherkoeffizient: float = ANNAHME_SPEICHERKOEFFIZIENT,
    reichweite_m: float | None = None,
    stauer_m_ugok: float | None = None,
    aquifer_ok_m_ugok: float | None = None,
    sicherheitsabstand_m: float = DIN4124_GW_SICHERHEITSABSTAND_M,
    _ln_x: float | None = None,
) -> MehrbrunnenErgebnis:
    """Lưu lượng hệ nhiều giếng quanh hố đào (mặt thoáng).

    Args:
        sohle: hình chữ nhật ĐÁY hố (x0, y0, x1, y1), cùng hệ toạ độ với ``brunnen_xy``.
        brunnentiefe_m: đáy giếng; DC coi đây là đáy tầng chứa.
        reichweite_m: cho sẵn (vd Sichardt); mặc định theo Weyrauch với ``dauer_d``.
        stauer_m_ugok: chỉ để cảnh báo khi tầng chứa còn tiếp tục dưới đáy giếng.
        aquifer_ok_m_ugok: nóc tầng chứa; thấp hơn ``gw_m_ugok`` ⇒ tính có áp.
    """
    if not (kf_ms > 0 and math.isfinite(kf_ms)) or len(brunnen_xy) == 0:
        raise ValueError("kf_ms > 0 und mindestens ein Brunnen erforderlich")
    h = brunnentiefe_m - gw_m_ugok
    s = aushubtiefe_m + sicherheitsabstand_m - gw_m_ugok
    n = len(brunnen_xy)
    warn: list[str] = []
    if s <= 0:
        return MehrbrunnenErgebnis(0.0, 0.0, 0.0, h, 0.0, n, 0.0, 0.0, h, 0.0)
    if s >= h:
        raise ValueError(
            f"Brunnen zu flach: Absenkziel {gw_m_ugok + s:.2f} m liegt nicht über der Brunnensohle {brunnentiefe_m:.2f} m"
        )
    d = h
    if aquifer_ok_m_ugok is not None and aquifer_ok_m_ugok > gw_m_ugok:
        d = brunnentiefe_m - aquifer_ok_m_ugok
        if d <= 0:
            raise ValueError("Brunnen zu flach: er erreicht den Grundwasserleiter nicht")
    r = reichweite_m or reichweite_weyrauch(d, kf_ms, dauer_d, speicherkoeffizient)
    ln_x = _ln_x if _ln_x is not None else _unguenstigster_punkt(np.asarray(brunnen_xy, float), sohle)
    nenner = math.log(r) - ln_x
    if nenner <= 0.05:
        raise ValueError(
            f"Reichweite {r:.0f} m ist kleiner als der mittlere Brunnenabstand zum ungünstigsten Punkt; "
            "die Mehrbrunnenformel gilt hier nicht"
        )
    q_halten = math.pi * kf_ms * _potentialdifferenz(h, s, d) / nenner * 1000.0
    q_absenken = FAKTOR_ABSENKPHASE * q_halten
    q_einzeln = q_absenken / n
    filterhoehe = q_einzeln / 1000.0 / (math.pi * durchmesser_m * math.sqrt(kf_ms) / 15.0)
    reserve = h - s - filterhoehe
    if reserve < 0:
        warn.append(
            f"Fassungsvermögen nach Sichardt überschritten: benetzte Filterhöhe {filterhoehe:.2f} m nötig, "
            f"{h - s:.2f} m vorhanden. Mehr oder tiefere Brunnen."
        )
    if stauer_m_ugok is not None and stauer_m_ugok - brunnentiefe_m > 1.0:
        warn.append(
            f"Grundwasserleiter reicht {stauer_m_ugok - brunnentiefe_m:.1f} m unter die Brunnensohle; "
            "der Zustrom von unten ist in der Brunnenformel nicht enthalten (Q zu klein)."
        )
    return MehrbrunnenErgebnis(
        q_halten, q_absenken, s, h, r, n, q_einzeln, filterhoehe, reserve, math.exp(ln_x), warn
    )


def waehle_brunnentiefe(
    *, stauer_m_ugok: float, zuschlag_m: float = 0.40, schritt_m: float = 0.10, **anlage
) -> MehrbrunnenErgebnis | None:
    """Giếng nông nhất (bước ``schritt_m``) còn đủ công suất Sichardt, cộng ``zuschlag_m``.

    Đội tính chọn sâu hơn mức tối thiểu 0,1–0,7 m, trung vị 0,4 m (231 ca FT2) ⇒ đó là ``zuschlag_m``.
    Trả ``None`` khi không có độ sâu nào trong tầng chứa thoả.
    """
    start = anlage["aushubtiefe_m"] + anlage.get("sicherheitsabstand_m", DIN4124_GW_SICHERHEITSABSTAND_M)
    n = int((stauer_m_ugok - start) / schritt_m)
    anlage["_ln_x"] = _unguenstigster_punkt(np.asarray(anlage["brunnen_xy"], float), anlage["sohle"])
    for i in range(1, n + 1):
        try:
            erg = berechne_mehrbrunnenanlage(brunnentiefe_m=start + i * schritt_m, **anlage)
        except ValueError:
            continue
        if erg.reserve_m >= 0:
            tiefe = min(round(start + i * schritt_m + zuschlag_m, 2), stauer_m_ugok)
            return berechne_mehrbrunnenanlage(brunnentiefe_m=tiefe, stauer_m_ugok=stauer_m_ugok, **anlage)
    return None
