"""Tính MỘT đoạn hạ nước: tái lập DC-Absenkung + các kiểm tra mà DC-Absenkung không làm.

Dùng chung cho danh sách FT2 (``scripts/calc_wasserhaltung.py``) và bảng Planer theo BMK
(``scripts/pruefe_planertabelle.py``), để hai đường không bao giờ ra hai con số khác nhau.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

from . import hydraulik as hy
from .geotechnik import nachweis_auftrieb_upl
from .querschnitt import WECHSEL_FAKTOR, WECHSEL_TIEFE_M, k_aequivalent, loese_querschnitt, pruefe_schichtwechsel
from .stratigraphy import GrabenGeometrie

#: kf ≤ trị số này coi là lớp phủ ít thấm (DIN 18130: "schwach durchlässig" trở xuống).
KF_DECKSCHICHT_MS = 1e-6
#: Dị hướng kh/kv của phương án thứ hai trong lời giải số (cát sỏi phân lớp: 3–10).
KH_ZU_KV = 10.0
#: Khoảng cách từ mép hố tới hàng giếng trong các model FT2 (0,5–1,0 m, đa số 0,7 m).
BRUNNEN_RANDABSTAND_M = 0.70
#: Bước giếng mặc định trong model FT2 [m] (trung vị 3,0–3,3 m).
BRUNNENSCHRITT_M = 3.0
#: Q số / Q công thức từ mức này trở lên ⇒ cờ đỏ.
FAKTOR_ROT = 2.0
#: Sai số cân bằng của mặt cắt số từ mức này trở lên ⇒ chỉ coi là số tham khảo.
BILANZ_GRENZE = 0.01

Schichten = list[tuple[float, float, float]]


@dataclass
class AbschnittErgebnis:
    """Các trường ``q_2d*`` là NaN khi không chạy mặt cắt số."""

    status: str
    methode: str = ""
    situation: str = "unbekannt"
    kf_ms: float = math.nan
    q_ls: float = math.nan
    q_halten_ls: float = math.nan
    q_sicher_ls: float = math.nan
    q_je_m_ls: float = math.nan
    reichweite_m: float = math.nan
    absenkung_m: float = math.nan
    wasserstand_entnahme_m: float = math.nan
    wasserstand_mitte_m: float = math.nan
    entnahmetiefe_m: float = math.nan
    n_brunnen: float = math.nan
    q_2d_ls: float = math.nan
    q_2d_aniso_ls: float = math.nan
    q_stirn_ls: float = math.nan
    reichweite_30d_m: float = math.nan
    upl_mu: float = math.nan
    ampel: str = "grau"
    hinweise: list[str] = field(default_factory=list)
    #: (tên phương án, ``QuerschnittErgebnis``) của mặt cắt số — để vẽ đường hạ. x đo từ trục đối xứng:
    #: rãnh thấm = giữa hai rãnh (một rãnh: tim rãnh), giếng = trục giếng thay thế. Rỗng khi không chạy.
    querschnitte: list[tuple[str, Any]] = field(default_factory=list)

    def melde(self, text: str, stufe: str = "info") -> None:
        """Ghi một câu cho đội tính; ``stufe`` = info | gelb | rot (đèn chỉ lên, không xuống; info không đổi đèn)."""
        if text and text not in self.hinweise:
            self.hinweise.append(text)
        rang = {"grau": 0, "gruen": 1, "gelb": 2, "rot": 3}
        if stufe in ("gelb", "rot") and rang[stufe] > rang.get(self.ampel, 0):
            self.ampel = stufe


def _variante(kh_zu_kv: float) -> str:
    return "isotrop" if kh_zu_kv == 1.0 else f"kh/kv = {kh_zu_kv:g}"


def oberkante_aquifer(schichten: Schichten) -> float | None:
    """Nóc lớp đầu tiên có kf > ``KF_DECKSCHICHT_MS``; ``None`` nếu mọi lớp đều ít thấm."""
    return next((ok for ok, _uk, k in sorted(schichten) if k > KF_DECKSCHICHT_MS), None)


def berechne_abschnitt(
    geom: GrabenGeometrie,
    *,
    laenge_m: float,
    gw_m_ugok: float | None,
    schichten: Schichten,
    stauer_m_ugok: float,
    aquifer_ok_m_ugok: float | None = None,
    sicherheitsabstand_m: float = 0.50,
    querschnitt: bool = True,
    stand: str = "FT2",
) -> AbschnittErgebnis:
    """Q như DC-Absenkung, Q số nhiều lớp, và cờ.

    Args:
        laenge_m: chiều dài đoạn. FT2 cộng thêm mái hai đầu (2 × chiều sâu) như đội tính đã làm.
        schichten: (nóc, đáy, kf) liền nhau từ mặt đất.
        stauer_m_ugok: đáy tầng chứa; lớp cuối ngắn hơn thì được kéo dài tới đây.
        aquifer_ok_m_ugok: nóc tầng chứa. ``None`` = không biết ⇒ tính "frei" và GHI RÕ là không biết.
    """
    if aquifer_ok_m_ugok is not None and not math.isfinite(aquifer_ok_m_ugok):
        aquifer_ok_m_ugok = None
    if gw_m_ugok is not None and not math.isfinite(gw_m_ugok):
        gw_m_ugok = None
    status, _ = hy.klassifiziere_abschnitt(gw_m_ugok, geom.grabentiefe_m, sicherheitsabstand_m=sicherheitsabstand_m)
    e = AbschnittErgebnis(status=status)
    if status == "trocken":
        e.q_ls = e.q_halten_ls = e.q_sicher_ls = e.q_je_m_ls = e.reichweite_m = 0.0
        e.methode, e.ampel = "trocken", "gruen"
        return e
    if status != "berechnen":
        e.melde("Wasserstand fehlt." if status == "unbekannt" else "Grabenprofil fehlt.")
        return e
    assert gw_m_ugok is not None and geom.grabentiefe_m is not None
    if geom.geometrie_quelle == "unvollstaendig" or not laenge_m or math.isnan(laenge_m):
        e.status = "kein_profil"
        e.melde("Geometrie oder Länge fehlt: nicht berechnet.")
        return e
    e.ampel = "gruen"
    for h in geom.hinweise:
        e.melde(h, "gelb" if geom.geometrie_quelle == "familie" else "info")
    if not schichten:
        raise ValueError("schichten ist leer")
    schichten = sorted(schichten)
    if schichten[-1][1] < stauer_m_ugok:
        ok, _uk, k = schichten[-1]
        schichten = schichten[:-1] + [(ok, stauer_m_ugok, k)]

    upl_hinweis = None
    if aquifer_ok_m_ugok is None:
        e.melde("Spannungszustand unbekannt: frei gerechnet, Auftrieb nicht geprüft.", "gelb")
    elif gw_m_ugok < aquifer_ok_m_ugok:
        e.situation = "gespannt"
        if aquifer_ok_m_ugok > geom.grabentiefe_m:
            upl = nachweis_auftrieb_upl(geom.grabentiefe_m, gw_m_ugok, aquifer_ok_m_ugok)
            e.upl_mu = upl.ausnutzungsgrad_mu
            if not upl.nachweis_erfuellt:
                upl_hinweis = upl.hinweis
    else:
        e.situation = "frei"

    ziel = geom.grabentiefe_m + sicherheitsabstand_m
    if ziel - gw_m_ugok < 0.2:
        e.melde("Wasserstand weniger als 0,20 m über dem Absenkziel: Ergebnis reagiert stark auf den Wasserstand.", "gelb")
    try:
        if geom.art == "brunnen":
            wirk = _brunnen(e, geom, laenge_m, gw_m_ugok, schichten, stauer_m_ugok, aquifer_ok_m_ugok, sicherheitsabstand_m)
        else:
            wirk = _rinne(e, geom, laenge_m, gw_m_ugok, schichten, stauer_m_ugok, aquifer_ok_m_ugok, sicherheitsabstand_m, stand)
    except ValueError as exc:
        e.melde(str(exc), "rot")
        if upl_hinweis:
            e.melde(upl_hinweis, "rot")
        return e
    if upl_hinweis:
        # Đích hạ (Sohle + 0,5 m) nằm dưới đáy hào ⇒ khi điểm lấy nước nằm TRONG tầng chứa và giữ được
        # đích, áp lực dưới lớp phủ đã được giải trừ; chỉ còn điều kiện: hạ nước chạy trước khi đào tới.
        im_gwl = aquifer_ok_m_ugok is not None and e.entnahmetiefe_m > aquifer_ok_m_ugok
        zu_flach = any(h.startswith(("Rinne zu flach", "Brunnen zu flach")) for h in e.hinweise)
        if im_gwl and not zu_flach:
            e.melde(f"{upl_hinweis} Die Entnahme im Grundwasserleiter senkt die Druckhöhe unter die Sohle: "
                    "Wasserhaltung vor Erreichen der Aushubtiefe in Betrieb nehmen.", "gelb")
        else:
            e.melde(upl_hinweis, "rot")

    wechsel = pruefe_schichtwechsel(schichten, e.entnahmetiefe_m)
    if wechsel.auffaellig:
        e.melde(wechsel.hinweis, "rot")
    if querschnitt and wirk is not None:
        try:
            laeufe = [wirk(1.0), wirk(KH_ZU_KV)]
        except ValueError as exc:
            e.melde(f"Querschnitt nicht berechnet: {exc}", "gelb")
        else:
            (e.q_2d_ls, *_), (e.q_2d_aniso_ls, *_) = laeufe
            if not all(konv and bilanz < BILANZ_GRENZE for _q, konv, bilanz in laeufe):
                e.melde("Querschnitt nicht sauber konvergiert: Werte nur als Anhalt.", "gelb")
            if e.q_2d_aniso_ls >= FAKTOR_ROT * e.q_ls:
                e.melde(
                    f"Querschnitt mit allen Schichten: {e.q_2d_aniso_ls:.1f} bis {e.q_2d_ls:.1f} l/s statt {e.q_ls:.1f} l/s.", "rot"
                )
    oben = max(gw_m_ugok, aquifer_ok_m_ugok or 0.0)
    if stauer_m_ugok > oben:
        t_m2s = k_aequivalent(schichten, oben, stauer_m_ugok) * (stauer_m_ugok - oben)
        e.reichweite_30d_m = hy.instationaer(ziel - gw_m_ugok, t_m2s, hy.ANNAHME_SPEICHERKOEFFIZIENT, 30.0)[2]
    e.q_je_m_ls = e.q_ls / laenge_m
    return e


def _rinne(e, geom, laenge, gw, schichten, stauer, aq_ok, sicher, stand):
    x = laenge if stand == "AP" else laenge + 2.0 * geom.grabentiefe_m / math.tan(math.radians(geom.boeschung_grad))
    n = 1 if geom.rinnenanordnung == "einzel" else 2
    tiefe = geom.rinnentiefe_m or geom.grabentiefe_m + sicher + 0.5
    e.kf_ms = hy.kf_der_rinnenschicht(schichten, tiefe)
    gespannt = aq_ok is not None and aq_ok > gw
    if gespannt and aq_ok >= tiefe:
        e.melde(f"Rinne ({tiefe:.2f} m) erreicht den Grundwasserleiter (ab {aq_ok:.2f} m) nicht: Entspannung mit Brunnen prüfen.", "rot")
    r = hy.berechne_sickerschlitz(
        laenge_m=x, aushubtiefe_m=geom.grabentiefe_m, gw_m_ugok=gw, kf_ms=e.kf_ms, stauer_m_ugok=stauer,
        n_rinnen=n, rinnenabstand_m=geom.rinnenabstand_m, randabstand_m=geom.randabstand_m,
        rinnentiefe_m=tiefe, sicherheitsabstand_m=sicher,
        aquifer_ok_m_ugok=aq_ok if gespannt and aq_ok < tiefe else None,
    )
    e.methode = f"Sickerschlitz nach Chapman, {n} Rinne{'n' if n == 2 else ''}"
    e.q_ls = e.q_halten_ls = r.q_ls
    e.q_sicher_ls, e.reichweite_m, e.absenkung_m = r.q_sicher_ls, r.reichweite_m, r.absenkung_rinne_m
    e.wasserstand_entnahme_m, e.wasserstand_mitte_m, e.entnahmetiefe_m = r.wasserstand_rinne_m_ugok, r.wasserstand_mitte_m_ugok, tiefe
    # Hydraulik cắt s ở đáy rãnh ⇒ câu của nó mang mực nước CẦN, không lấy lại từ s đã cắt.
    flach = [w for w in r.warnungen if w.startswith("Rinne zu flach")]
    auf_stauer = any(w.startswith("Absenkziel liegt am oder unter dem Stauer") for w in r.warnungen)
    for w in flach:
        e.melde(w, "rot")
    if not flach and not auf_stauer and not r.absenkziel_erreicht:
        e.melde(f"Rinne zu flach: Absenkziel {r.absenkziel_m_ugok:.2f} m am Kontrollpunkt nicht erreicht "
                f"(Wasserstand {min(r.wasserstand_mitte_m_ugok, r.wasserstand_rand_m_ugok):.2f} m u. GOK).", "rot")
    for w in r.warnungen:
        if not w.startswith(("Rinne zu flach", "Wasserstand weniger")):
            e.melde(w, "gelb" if w.startswith("Absenkziel liegt am oder unter dem Stauer") else "info")
    halb = 0.5 * geom.rinnenabstand_m if n == 2 and geom.rinnenabstand_m else max(geom.randabstand_m, 0.5)
    e.q_stirn_ls = hy.stirnzufluss_ls(r.absenkung_rinne_m, r.h_aquifer_m, e.kf_ms, halb)
    if e.q_stirn_ls > 0.5 * e.q_ls:
        e.melde(f"Kurzer Abschnitt: über die Stirnseiten bis {e.q_stirn_ls:.1f} l/s zusätzlich, wenn die Nachbarabschnitte nicht mitlaufen.")
    keq = k_aequivalent(schichten, gw, stauer)
    rand = max(1500.0 * r.absenkung_rinne_m * math.sqrt(keq), 3.0 * (stauer - gw))

    def zwei_d(aniso: float) -> tuple[float, bool, float]:
        # Rãnh sâu hơn Stauer: trong mặt cắt đặt rãnh ở đáy tầng chứa (hút cạn cả tầng).
        t2 = min(tiefe, stauer)
        q = loese_querschnitt(
            schichten=schichten, gw_m_ugok=gw, stauer_m_ugok=stauer, entnahmetiefe_m=t2,
            wasserstand_entnahme_m_ugok=min(r.wasserstand_rinne_m_ugok, t2), randabstand_m=rand,
            achsabstand_m=halb if n == 2 else 0.0, kh_zu_kv=aniso,
        )
        e.querschnitte.append((_variante(aniso), q))
        return x * q.q_ls, q.konvergiert, q.bilanzfehler

    return zwei_d if r.absenkung_rinne_m > 0.02 else None


def _brunnen(e, geom, laenge, gw, schichten, stauer, aq_ok, sicher):
    if geom.brunnenreihen_abstand_m is None:
        raise ValueError("Abstand der Brunnenreihen fehlt")
    i = geom.grabentiefe_m / math.tan(math.radians(geom.boeschung_grad))
    oben = laenge + 2.0 * i
    n = 2 * (max(1, int(oben / BRUNNENSCHRITT_M)) + 1)
    xy = hy.brunnen_in_zwei_reihen(oben, geom.brunnenreihen_abstand_m, n)
    # Như trong model: mép hố cách hàng giếng gần nhất BRUNNEN_RANDABSTAND_M; hào thứ hai (2S) đối xứng.
    x0 = -0.5 * geom.brunnenreihen_abstand_m + BRUNNEN_RANDABSTAND_M + i
    sohle = (x0, -0.5 * laenge, x0 + geom.sohlbreite_m, 0.5 * laenge)
    ziel = geom.grabentiefe_m + sicher
    e.kf_ms = hy.kf_der_rinnenschicht(schichten, ziel + 0.5)
    r = hy.waehle_brunnentiefe(
        stauer_m_ugok=stauer, brunnen_xy=xy, sohle=sohle, aushubtiefe_m=geom.grabentiefe_m, gw_m_ugok=gw,
        kf_ms=e.kf_ms, sicherheitsabstand_m=sicher,
        aquifer_ok_m_ugok=aq_ok if aq_ok is not None and aq_ok > gw else None,
    )
    if r is None:
        raise ValueError("Keine Brunnentiefe im Grundwasserleiter hält das Fassungsvermögen nach Sichardt ein")
    tiefe = gw + r.h_aquifer_m
    e.methode = "Brunnen in zwei Reihen (Forchheimer/Weyrauch)"
    e.q_ls, e.q_halten_ls, e.q_sicher_ls = r.q_absenken_ls, r.q_halten_ls, r.q_absenken_ls
    e.reichweite_m, e.absenkung_m, e.n_brunnen = r.reichweite_m, r.absenkung_m, n
    e.wasserstand_entnahme_m, e.wasserstand_mitte_m, e.entnahmetiefe_m = gw + r.absenkung_m, ziel, tiefe
    for w in r.warnungen:
        e.melde(w, "gelb")
    # Formel rechnet mit kf ở đích hạ + 0,5 m; giếng xuyên vào lớp thấm mạnh hơn hẳn ⇒ Q quá nhỏ.
    k_max, ok_max = e.kf_ms, math.nan
    for ok, uk, k in schichten:
        if uk > ziel + 0.5 + 1e-9 and ok < tiefe + WECHSEL_TIEFE_M - 1e-9 and k > k_max:
            k_max, ok_max = k, ok
    if k_max >= WECHSEL_FAKTOR * e.kf_ms:
        e.melde(
            f"Brunnen reichen ab {ok_max:.2f} m in eine {k_max / e.kf_ms:.0f}-mal durchlässigere Schicht "
            f"(kf {k_max:.1e} statt {e.kf_ms:.1e} m/s); die Brunnenformel rechnet mit dem kleineren Wert: Q zu klein.", "rot"
        )
    r0 = r.ersatzradius_m
    keq = k_aequivalent(schichten, gw, stauer)
    rw = hy.reichweite_weyrauch(stauer - gw, keq, hy.PUMPDAUER_D, hy.ANNAHME_SPEICHERKOEFFIZIENT)

    def zwei_d(aniso: float) -> tuple[float, bool, float]:
        # Giếng thay thế bán kính r0, mực nước = đích hạ ⇒ chặn dưới của Q thật.
        q = loese_querschnitt(
            schichten=schichten, gw_m_ugok=gw, stauer_m_ugok=stauer, entnahmetiefe_m=min(tiefe, stauer),
            wasserstand_entnahme_m_ugok=min(ziel, tiefe, stauer), randabstand_m=max(rw - r0, 5.0), breite_m=2.0 * r0,
            kh_zu_kv=aniso, achsensymmetrisch=True, feinheit_m=0.10,
        )
        e.querschnitte.append((_variante(aniso), q))
        return q.q_ls, q.konvergiert, q.bilanzfehler

    return zwei_d if r.absenkung_m > 0.02 else None
