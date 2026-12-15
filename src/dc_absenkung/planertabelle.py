"""Bảng Planer theo BMK (Ausführungsplanung): đọc, tính lại, so với kết quả đội tính đã ghi.

Bảng ``*_Berechnung_Wassermenge.xlsx`` của mỗi gói Sektion gom sẵn đầu vào: HGW5 và MGW do RML giao,
Kf-Modell (Median, Mittelwert, 10 %, 90 % theo lớp). Đội tính dựng model DC-Absenkung từ đúng các lớp đó
với kf **Mittelwert** (15/15 model HE5_022_026_030 trùng từng hệ số) và ghi Q, R, chiều sâu rãnh vào các
cột cuối. Stauer của model (20–50 m) KHÔNG có trong bảng.

Có ít nhất ba bố cục (dòng tiêu đề thứ 3 hoặc 4, 3–5 lớp, có hoặc không có cột kết quả) ⇒ cột được tìm
theo chữ trong tiêu đề, không theo vị trí. Phép tính đi qua ``abschnitt.berechne_abschnitt`` như danh
sách FT2, chỉ khác ``stand="AP"``: một rãnh ở tim MỖI hào cáp, kết quả cho một hào, chiều dài = chiều
dài đoạn.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

import openpyxl

from .abschnitt import KF_DECKSCHICHT_MS, AbschnittErgebnis, berechne_abschnitt, oberkante_aquifer
from .constants import ANNAHME_TIEFE_STAUER_M
from .dba import DcModell
from .stratigraphy import GrabenGeometrie, resolve_graben_geometrie

#: Tên kf trong bảng → trường của ``PlanerSchicht``.
KF_SPALTE = {"mittelwert": "kf_mittel", "median": "kf_median", "p10": "kf_p10", "p90": "kf_p90"}
#: Nachrechnung lệch bảng hơn mức này ⇒ đèn vàng (15 BMK đối chứng: tối đa 6,6 %).
ABWEICHUNG_GELB = 0.10
#: Dò chiều sâu rãnh cần thiết: bước và mức đào thêm tối đa [m].
RINNENTIEFE_SCHRITT_M = 0.10
RINNENTIEFE_MAX_ZUSCHLAG_M = 2.0
#: Model lệch bảng hơn các mức này ⇒ model được dựng với số khác bảng.
GW_TOL_M = 0.011
LAENGE_TOL_M = 0.06
KF_TOL = 0.01

_LEER = {"", "-", "--", "—", "–"}


@dataclass
class PlanerSchicht:
    geologie: str
    von_m: float
    bis_m: float
    kf_median: float | None = None
    kf_mittel: float | None = None
    kf_p10: float | None = None
    kf_p90: float | None = None


@dataclass
class PlanerZeile:
    """Một BMK; số ``None`` = ô trống hoặc „-“ trong bảng."""

    bmk: str
    excel_zeile: int
    sektion: str | None = None
    art: str | None = None
    wh_profil: str | None = None
    laenge_m: float | None = None
    sohlentiefe_m: float | None = None
    hgw5_m_ugok: float | None = None
    mgw_m_ugok: float | None = None
    schichten: list[PlanerSchicht] = field(default_factory=list)
    hinweis_rml: str | None = None
    berechnung_notwendig: str | None = None
    anmerkung: str | None = None
    drainagentiefe_m: float | None = None
    q_ls: float | None = None
    reichweite_m: float | None = None


def _text(v: Any) -> str:
    return "" if v is None else re.sub(r"\s+", " ", str(v)).strip()


def _zahl(v: Any) -> float | None:
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v) if math.isfinite(v) else None
    t = _text(v).replace(",", ".")
    if t in _LEER:
        return None
    try:
        x = float(t)
    except ValueError:
        return None
    return x if math.isfinite(x) else None


def _zelle(z: tuple, j: int | None) -> Any:
    return z[j] if j is not None and j < len(z) else None


def lese_planertabelle(pfad: str | Path, blatt: str | None = None) -> list[PlanerZeile]:
    """Mọi dòng có ``bmk`` của sheet đầu (hoặc ``blatt``).

    Raises:
        ValueError: không có dòng tiêu đề ``bmk`` hoặc thiếu cột bắt buộc.
    """
    pfad = Path(pfad)
    wb = openpyxl.load_workbook(pfad, data_only=True, read_only=True)
    try:
        ws = wb[blatt] if blatt else wb.worksheets[0]
        zeilen = [tuple(z) for z in ws.iter_rows(values_only=True)]
    finally:
        wb.close()
    k = next((i for i, z in enumerate(zeilen) if any(_text(c) == "bmk" for c in z)), None)
    if k is None:
        raise ValueError(f"{pfad.name}: keine Kopfzeile mit „bmk“")
    kopf = [_text(c) for c in zeilen[k]]
    # Cột kết quả là ô gộp nhiều dòng: chữ nằm ở dòng trên, ô của dòng tiêu đề để trống.
    beschr = list(kopf)
    for j, t in enumerate(beschr):
        if not t:
            beschr[j] = next((_text(_zelle(zeilen[i], j)) for i in range(k - 1, -1, -1) if _text(_zelle(zeilen[i], j))), "")

    def genau(name: str) -> int | None:
        return next((j for j, t in enumerate(beschr) if t == name), None)

    def beginnt(name: str) -> int | None:
        return next((j for j, t in enumerate(beschr) if t.startswith(name)), None)

    sp = {
        "bmk": genau("bmk"), "sektion": genau("sektion"), "art": genau("art"), "wh_profil": genau("wh_profil"),
        "laenge_m": genau("Länge"), "sohlentiefe_m": genau("Sohlentiefe"), "hgw5_m_ugok": genau("HGW5 [m u. GOK]"),
        "mgw_m_ugok": genau("MGW [m u. GOK]"), "hinweis_rml": genau("Hinweis RML"),
        "berechnung_notwendig": beginnt("Berechnung notwendig"), "anmerkung": beginnt("Anmerkung zur Berechnung"),
        "drainagentiefe_m": beginnt("Drainagentiefe"), "q_ls": beginnt("Entnahmemenge Gesamt"),
        "reichweite_m": beginnt("Reichweite"),
    }
    # Đơn vị phải là l/s (ba bố cục đã biết); đơn vị khác thì KHÔNG đọc thay vì đọc sai 86,4 lần.
    if sp["q_ls"] is not None and "l/s" not in beschr[sp["q_ls"]]:
        raise ValueError(f"{pfad.name}: Spalte „{beschr[sp['q_ls']]}“ nicht in l/s")
    fehlt = [n for n in ("bmk", "wh_profil", "laenge_m", "hgw5_m_ugok") if sp[n] is None]
    if fehlt:
        raise ValueError(f"{pfad.name}: Spalten fehlen: {', '.join(fehlt)}")

    bloecke: list[dict[str, int]] = []
    for j, t in enumerate(kopf):
        if t != "Geologie":
            continue
        b = {"geologie": j}
        for jj in range(j + 1, min(j + 7, len(kopf))):  # khối lớp = 7 cột
            u = kopf[jj]
            if u == "Geologie":
                break
            for schluessel, passt in (("von", u.startswith("von")), ("bis", u.startswith("bis")),
                                      ("kf_median", "Median" in u), ("kf_mittel", "Mittelwert" in u),
                                      ("kf_p10", u.startswith("10%")), ("kf_p90", u.startswith("90%"))):
                if passt:
                    b.setdefault(schluessel, jj)
        bloecke.append(b)

    texte = ("bmk", "sektion", "art", "wh_profil", "hinweis_rml", "berechnung_notwendig", "anmerkung")
    out: list[PlanerZeile] = []
    for nr, z in enumerate(zeilen[k + 1:], start=k + 2):
        bmk = _text(_zelle(z, sp["bmk"]))
        if not bmk:
            continue
        werte: dict[str, Any] = {}
        for n, j in sp.items():
            v = _zelle(z, j)
            werte[n] = (_text(v) or None) if n in texte else _zahl(v)
        schichten = []
        for b in bloecke:
            von, bis = _zahl(_zelle(z, b.get("von"))), _zahl(_zelle(z, b.get("bis")))
            if von is None or bis is None:
                continue
            kf = {n: _zahl(_zelle(z, b.get(n))) for n in ("kf_median", "kf_mittel", "kf_p10", "kf_p90")}
            schichten.append(PlanerSchicht(_text(_zelle(z, b["geologie"])), von, bis, **kf))
        werte["bmk"] = bmk
        out.append(PlanerZeile(excel_zeile=nr, schichten=schichten, **werte))
    return out


def schichten_der_zeile(z: PlanerZeile, kf: str = "mittelwert") -> list[tuple[float, float, float]]:
    """(nóc, đáy, kf) liền nhau từ trên xuống.

    Raises:
        ValueError: không có lớp, thiếu kf, hoặc các lớp không liền nhau.
    """
    feld = KF_SPALTE[kf]
    out = []
    for s in sorted(z.schichten, key=lambda s: s.von_m):
        k = getattr(s, feld)
        if k is None or k <= 0:
            raise ValueError(f"kf ({kf}) fehlt für Schicht {s.von_m:g}–{s.bis_m:g} m")
        out.append((s.von_m, s.bis_m, k))
    if not out:
        raise ValueError("Untergrundmodell ohne Schichten")
    for i in range(1, len(out)):
        uk, (ok, bis, k) = out[i - 1][1], out[i]
        if abs(uk - ok) > 0.01:
            raise ValueError(f"Schichten nicht lückenlos: Unterkante {uk:g} m, nächste Oberkante {ok:g} m")
        out[i] = (uk, bis, k)  # lệch ≤ 1 cm: nối liền, mặt cắt số không chịu khe hở
    return out


def stauer_aus_schichten(schichten: list[tuple[float, float, float]]) -> tuple[float, str, list[tuple[float, float, float]]]:
    """(Stauer, nguồn, các lớp phía trên Stauer).

    Lớp đáy ít thấm (kf ≤ ``KF_DECKSCHICHT_MS``) dưới một lớp thấm ⇒ Stauer = nóc lớp đó. Không thì bảng
    không biết Stauer ⇒ ``max(20 m, đáy mô hình)`` như nhánh FT2 (``annahme_20m``), lớp cuối kéo dài xuống.
    """
    sch = sorted(schichten)
    i = len(sch)
    while i > 1 and sch[i - 1][2] <= KF_DECKSCHICHT_MS:
        i -= 1
    if i < len(sch) and any(k > KF_DECKSCHICHT_MS for *_, k in sch[:i]):
        return sch[i][0], "Basisschicht des Untergrundmodells", sch[:i]
    return max(ANNAHME_TIEFE_STAUER_M, sch[-1][1]), "Annahme", sch


def _bis_stauer(schichten: list[tuple[float, float, float]], stauer: float) -> list[tuple[float, float, float]]:
    return [(ok, min(uk, stauer), k) for ok, uk, k in schichten if ok < stauer - 1e-9]


def _nan(v: float | None) -> float:
    return math.nan if v is None else float(v)


def pruefe_zeile(
    z: PlanerZeile,
    *,
    katalog: dict[str, Any],
    modelle: dict[str, Any] | None = None,
    dc_modell: DcModell | None = None,
    querschnitt: bool = True,
    sicherheitsabstand_m: float = 0.50,
    details: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Một dòng kết quả, tên cột như ``calc_wasserhaltung`` để dùng chung ``reporting``.

    Q chính: HGW5, kf Mittelwert, chiều sâu rãnh của bảng (không có: của model DC, không có nữa: chiều
    sâu cần thiết). Thêm: Q với kf 90 %, Q ở MGW và lượng bơm mỗi ngày ở MGW.

    Args:
        details: dict trống ⇒ được điền thứ phép tính chính đã dùng, để vẽ mà không tính lại: ``geom``
            (``GrabenGeometrie``, chiều sâu rãnh đã chọn), ``schichten`` (nóc, đáy, kf) tới Stauer, ``stauer_m_ugok``,
            ``stauer_quelle``, ``rinnentiefe_m``, ``ergebnis`` (``AbschnittErgebnis``, có ``querschnitte``).
            Không điền khi bảng không có lớp dùng được.
    """
    zeile: dict[str, Any] = dict(
        bmk=z.bmk, sektion=z.sektion, wh_profil=z.wh_profil, laenge_m=_nan(z.laenge_m), szenario="HGW5",
        rechenwert_m=_nan(z.hgw5_m_ugok), mgw_m_ugok=_nan(z.mgw_m_ugok), q_dc_ls=_nan(z.q_ls),
        r_dc_m=_nan(z.reichweite_m), rinnentiefe_tabelle_m=_nan(z.drainagentiefe_m), excel_zeile=z.excel_zeile,
        delta_q_pct=math.nan,
    )
    geom: GrabenGeometrie = resolve_graben_geometrie(z.wh_profil, katalog, None, modelle, stand="AP")
    if z.sohlentiefe_m:
        geom = replace(geom, grabentiefe_m=z.sohlentiefe_m)
    zeile.update(grabentiefe_m=_nan(geom.grabentiefe_m), geometrie_quelle=geom.geometrie_quelle)

    try:
        mittel = schichten_der_zeile(z, "mittelwert")
    except ValueError as exc:
        return {**zeile, "status_berechnet": "unbekannt", "ampel": "grau", "warnungen": str(exc)}
    if dc_modell is not None:
        stauer, quelle, sch = dc_modell.stauer_m_ugok, "DC-Modell", _bis_stauer(mittel, dc_modell.stauer_m_ugok)
    else:
        stauer, quelle, sch = stauer_aus_schichten(mittel)
    zeile.update(stauer_m_ugok=stauer, stauer_quelle=quelle)

    def rechne(gw: float | None, schichten: list, tiefe: float | None, quer: bool) -> AbschnittErgebnis:
        g = replace(geom, rinnentiefe_m=tiefe) if geom.art == "rinne" and tiefe else geom
        return berechne_abschnitt(
            g, laenge_m=z.laenge_m or math.nan, gw_m_ugok=gw, schichten=schichten, stauer_m_ugok=stauer,
            aquifer_ok_m_ugok=oberkante_aquifer(schichten), sicherheitsabstand_m=sicherheitsabstand_m,
            querschnitt=quer, stand="AP",
        )

    erforderlich = None
    if geom.art == "rinne" and geom.grabentiefe_m is not None and z.hgw5_m_ugok is not None and z.laenge_m:
        start = max(geom.rinnentiefe_m or 0.0, geom.grabentiefe_m + sicherheitsabstand_m + RINNENTIEFE_SCHRITT_M)
        start = math.ceil(round(start / RINNENTIEFE_SCHRITT_M, 6)) * RINNENTIEFE_SCHRITT_M
        for i in range(int(RINNENTIEFE_MAX_ZUSCHLAG_M / RINNENTIEFE_SCHRITT_M) + 1):
            t = round(start + i * RINNENTIEFE_SCHRITT_M, 2)
            probe = rechne(z.hgw5_m_ugok, sch, t, False)
            if probe.status != "berechnen" or not probe.q_ls == probe.q_ls:
                break
            if not any(h.startswith("Rinne zu flach") for h in probe.hinweise):
                erforderlich = t
                break
    zeile["rinnentiefe_erf_m"] = _nan(erforderlich)

    modell_tiefe = dc_modell.rinne.tiefe_m if dc_modell is not None and dc_modell.rinne is not None else None
    tiefe = z.drainagentiefe_m or modell_tiefe or erforderlich or geom.rinnentiefe_m
    e = rechne(z.hgw5_m_ugok, sch, tiefe, querschnitt)
    if details is not None:
        details.update(
            geom=replace(geom, rinnentiefe_m=tiefe) if geom.art == "rinne" and tiefe else geom,
            schichten=list(sch), stauer_m_ugok=stauer, stauer_quelle=quelle, rinnentiefe_m=tiefe, ergebnis=e,
        )
    if geom.art == "rinne" and e.methode:
        e.methode += " je Kabelgraben"
    if z.anmerkung and "ausstehend" in z.anmerkung.lower():
        e.melde(f"Planertabelle: „{z.anmerkung}“; Geometrie aus den Modellen der Feintrassierung.", "gelb")
    if quelle == "Annahme":
        e.melde(
            f"Stauer nicht im Untergrundmodell (bis {mittel[-1][1]:g} m): {stauer:g} m angesetzt; "
            "Q hängt über L ≥ 3H davon ab."
        )
    if dc_modell is not None:
        _vergleiche_modell(e, z, dc_modell, sch, tiefe)
    for text in pruefe_kf_plausibel(z):
        e.melde(text, "gelb")

    if z.q_ls is not None and e.q_ls == e.q_ls:
        if z.q_ls > 0 and e.q_ls > 0:
            delta = e.q_ls / z.q_ls - 1.0
            zeile["delta_q_pct"] = 100.0 * delta
            if abs(delta) > ABWEICHUNG_GELB:
                e.melde(f"Nachrechnung {e.q_ls:.2f} l/s weicht um {100 * delta:+.0f} % von der Tabelle ({z.q_ls:.2f} l/s) ab.", "gelb")
        elif e.q_ls == 0 and z.q_ls > 0:
            e.melde(f"Nachrechnung trocken, Tabelle {z.q_ls:.2f} l/s.", "gelb")
        elif z.q_ls <= 0 < e.q_ls:
            e.melde(f"Tabelle 0 l/s, nachgerechnet {e.q_ls:.2f} l/s.", "gelb")
    elif e.status == "berechnen" and e.q_ls > 0 and (z.berechnung_notwendig or "").lower() == "nein":
        e.melde(f"Tabelle: keine Berechnung notwendig; nachgerechnet {e.q_ls:.2f} l/s.", "gelb")

    q90 = math.nan
    try:
        p90 = _bis_stauer(schichten_der_zeile(z, "p90"), stauer)[: len(sch)]
        q90 = rechne(z.hgw5_m_ugok, p90, tiefe, False).q_ls
    except ValueError:
        pass
    q_mgw = math.nan
    if z.mgw_m_ugok is not None:
        q_mgw = rechne(z.mgw_m_ugok, sch, tiefe, False).q_ls

    zeile.update(
        status_berechnet=e.status, situation_gw=e.situation, kf_ms=e.kf_ms, methode_calc=e.methode,
        q_calc_ls=e.q_ls, q_halten_ls=e.q_halten_ls, q_sicher_ls=e.q_sicher_ls, q_kf90_ls=q90,
        q_2d_ls=e.q_2d_ls, q_2d_aniso_ls=e.q_2d_aniso_ls, q_stirn_ls=e.q_stirn_ls, r_calc_m=e.reichweite_m,
        reichweite_30d_m=e.reichweite_30d_m, z_entnahme_ugok=e.wasserstand_entnahme_m,
        z_mitte_ugok=e.wasserstand_mitte_m, entnahmetiefe_m=e.entnahmetiefe_m, n_brunnen=e.n_brunnen,
        upl_mu=e.upl_mu, q_mgw_ls=q_mgw, v_mgw_m3d=q_mgw * 86.4 if q_mgw == q_mgw else math.nan,
        ampel=e.ampel, warnungen=" | ".join(e.hinweise),
    )
    return zeile


def pruefe_kf_plausibel(z: PlanerZeile) -> list[str]:
    """Median và Mittelwert phải nằm giữa 10 % và 90 % (bắt lỗi chép số, ví dụ HE5-WHB-0264: 8,8e-08 / 8,8e-04)."""
    out = []
    for s in z.schichten:
        if s.kf_p10 is None or s.kf_p90 is None:
            continue
        for name, k in (("Mittelwert", s.kf_mittel), ("Median", s.kf_median)):
            if k is not None and not s.kf_p10 / (1 + KF_TOL) <= k <= s.kf_p90 * (1 + KF_TOL):
                out.append(
                    f"Kf-Modell, Schicht {s.von_m:g}–{s.bis_m:g} m: {name} {k:.1e} m/s liegt außerhalb "
                    f"10–90 % ({s.kf_p10:.1e}–{s.kf_p90:.1e} m/s); Tabelle prüfen."
                )
    return out


def _vergleiche_modell(e: AbschnittErgebnis, z: PlanerZeile, m: DcModell, sch: list, tiefe: float | None) -> None:
    """Model DC dựng với số khác bảng (mực nước đã cập nhật, chiều dài, kf) ⇒ vàng."""
    if z.hgw5_m_ugok is not None and abs(m.gw_m_ugok - z.hgw5_m_ugok) > GW_TOL_M:
        e.melde(f"DC-Modell rechnet mit GW {m.gw_m_ugok:.2f} m, Tabelle HGW5 {z.hgw5_m_ugok:.2f} m.", "gelb")
    if m.rinne is not None and z.laenge_m and abs(m.rinne.laenge_m - z.laenge_m) > LAENGE_TOL_M:
        e.melde(f"DC-Modell: Rinnenlänge {m.rinne.laenge_m:.1f} m, Tabelle {z.laenge_m:.1f} m.", "gelb")
    if m.schichten and tiefe:
        k_m = next((s.k_ms for s in m.schichten if s.unterkante_m >= tiefe - 1e-9), m.schichten[-1].k_ms)
        k_t = next((k for ok, uk, k in sch if uk >= tiefe - 1e-9), sch[-1][2])
        if abs(k_m / k_t - 1.0) > KF_TOL:
            e.melde(f"DC-Modell: kf der Rinnenschicht {k_m:.1e} m/s, Tabelle (Mittelwert) {k_t:.1e} m/s.", "gelb")
