"""Kiểm tra địa kỹ thuật & rào an toàn theo tiêu chuẩn Đức (Paket 5).

Tiêu chuẩn áp dụng:
* **DIN EN 1997-1 / DIN 1054 (Bảng A 2.1):**
  - Trạng thái giới hạn **UPL** (*Auftrieb* — đẩy nổi đáy hào khi gặp tầng có áp ``gespannt``)
  - Trạng thái giới hạn **HYD** (*Hydraulischer Grundbruch* — phá hoại do áp lực thấm)
* **DIN 4124:** Hình học hào đào lộ thiên, mái dốc ``Böschung``, dải không tải
  ``Lastfreier Streifen`` và khoảng an toàn hạ mực nước ngầm tối thiểu ``0,50 m`` dưới đáy hào.
* **Sichardt:** Gradient thoát nước tới hạn tại thành lọc / mái dốc
  ``i_max = 1 / (15 * sqrt(k))``.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

GAMMA_W = 10.0

# UPL (Auftrieb) — DIN 1054:2021-04 Tab. A 2.1
GAMMA_G_DST_UPL = 1.05
GAMMA_G_STB_UPL = 0.95

# HYD (Hydraulischer Grundbruch) — BS-T (tạm thời khi thi công)
GAMMA_H_BST_GUENSTIG = 1.35
GAMMA_H_BST_UNGUENSTIG = 1.80
GAMMA_G_STB_HYD = 0.95

# DIN 4124
DIN4124_UNVERBAUT_MAX_TIEFE_M = 1.25
DIN4124_LASTFREIER_STREIFEN_MIN_M = 0.60
DIN4124_GW_SICHERHEITSABSTAND_M = 0.50


@dataclass
class GespanntPruefung:
    situation: str
    druckhoehe_ueber_aquifer_ok_m: float = 0.0
    hinweis: str = ""


@dataclass
class AuftriebNachweis:
    anwendbar: bool
    nachweis_erfuellt: bool
    ausnutzungsgrad_mu: float
    g_stb_k_kn_m2: float
    v_dst_k_kn_m2: float
    g_stb_d_kn_m2: float
    v_dst_d_kn_m2: float
    restmaechtigkeit_deckschicht_m: float
    druckhoehe_hw_m: float
    erforderliche_entspannung_m: float
    hinweis: str = ""


@dataclass
class HydNachweis:
    nachweis_erfuellt: bool
    ausnutzungsgrad_mu: float
    i_vorhanden: float
    i_krit: float
    s_dst_d_kn_m3: float
    g_strich_stb_d_kn_m3: float
    gamma_h: float
    hinweis: str = ""


@dataclass
class SichardtPruefung:
    erfuellt: bool
    i_vorhanden: float
    i_max_sichardt: float
    v_vorhanden_ms: float
    v_max_sichardt_ms: float
    hinweis: str = ""


@dataclass
class Din4124Pruefung:
    erfuellt: bool
    warnungen: list[str] = field(default_factory=list)
    mindest_absenkziel_m_ugok: float = 0.0


def pruefe_gespannt(
    wfa_m_ugok: float | None,
    aquifer_ok_m_ugok: float | None,
    deckschicht_vorhanden: bool,
) -> GespanntPruefung:
    if wfa_m_ugok is None or aquifer_ok_m_ugok is None:
        return GespanntPruefung(
            situation="unbekannt",
            hinweis="Thiếu Wasserflurabstand hoặc độ sâu nóc tầng chứa để kiểm tra gespannt.",
        )
    if deckschicht_vorhanden and wfa_m_ugok < aquifer_ok_m_ugok:
        druck = float(aquifer_ok_m_ugok - wfa_m_ugok)
        return GespanntPruefung(
            situation="gespannt",
            druckhoehe_ueber_aquifer_ok_m=druck,
            hinweis=(
                f"⚠ PHÁT HIỆN NƯỚC CÓ ÁP (gespannt): mực nước ({wfa_m_ugok:.2f} m u.GOK) "
                f"cao hơn nóc tầng chứa ({aquifer_ok_m_ugok:.2f} m u.GOK) một cột áp {druck:.2f} m "
                "-> BẮT BUỘC kiểm tra đẩy nổi UPL (DIN 1054) và giảm áp đáy hào!"
            ),
        )
    return GespanntPruefung(
        situation="frei",
        druckhoehe_ueber_aquifer_ok_m=0.0,
        hinweis="Freier Grundwasserspiegel (mực nước nằm trong tầng chứa không áp).",
    )


def nachweis_auftrieb_upl(
    grabentiefe_m: float,
    wfa_m_ugok: float,
    aquifer_ok_m_ugok: float,
    *,
    gamma_boden_kn_m3: float = 19.0,
    gamma_w_kn_m3: float = GAMMA_W,
    gamma_g_dst: float = GAMMA_G_DST_UPL,
    gamma_g_stb: float = GAMMA_G_STB_UPL,
) -> AuftriebNachweis:
    t_s = aquifer_ok_m_ugok - grabentiefe_m
    h_w = aquifer_ok_m_ugok - wfa_m_ugok

    if h_w <= 0:
        return AuftriebNachweis(
            anwendbar=False,
            nachweis_erfuellt=True,
            ausnutzungsgrad_mu=0.0,
            g_stb_k_kn_m2=max(0.0, gamma_boden_kn_m3 * max(t_s, 0.0)),
            v_dst_k_kn_m2=0.0,
            g_stb_d_kn_m2=gamma_g_stb * max(0.0, gamma_boden_kn_m3 * max(t_s, 0.0)),
            v_dst_d_kn_m2=0.0,
            restmaechtigkeit_deckschicht_m=t_s,
            druckhoehe_hw_m=h_w,
            erforderliche_entspannung_m=0.0,
            hinweis="Mực nước thấp hơn nóc tầng chứa -> không có áp lực đẩy nổi dưới lớp phủ.",
        )

    if t_s <= 0:
        return AuftriebNachweis(
            anwendbar=True,
            nachweis_erfuellt=False,
            ausnutzungsgrad_mu=float("inf"),
            g_stb_k_kn_m2=0.0,
            v_dst_k_kn_m2=gamma_w_kn_m3 * h_w,
            g_stb_d_kn_m2=0.0,
            v_dst_d_kn_m2=gamma_g_dst * gamma_w_kn_m3 * h_w,
            restmaechtigkeit_deckschicht_m=t_s,
            druckhoehe_hw_m=h_w,
            erforderliche_entspannung_m=h_w + DIN4124_GW_SICHERHEITSABSTAND_M,
            hinweis=(
                "🔴 Đáy hào đã xuyên qua lớp phủ vào tầng chứa có áp -> "
                "cần hạ áp (Entspannungsbrunnen) xuống tối thiểu 0,50 m dưới đáy hào!"
            ),
        )

    g_stb_k = gamma_boden_kn_m3 * t_s
    v_dst_k = gamma_w_kn_m3 * h_w
    g_stb_d = gamma_g_stb * g_stb_k
    v_dst_d = gamma_g_dst * v_dst_k
    mu = v_dst_d / g_stb_d if g_stb_d > 0 else float("inf")
    ok = mu <= 1.0

    h_w_zul = g_stb_d / (gamma_g_dst * gamma_w_kn_m3)
    erf_entsp = max(0.0, h_w - h_w_zul)

    hinweis = (
        f"UPL đạt (μ = {mu:.2f} ≤ 1,00)."
        if ok
        else (
            f"🔴 KHÔNG ĐẠT UPL (μ = {mu:.2f} > 1,00)! Lớp phủ còn lại {t_s:.2f} m chịu cột áp "
            f"{h_w:.2f} m -> cần giếng giảm áp (Entspannungsbrunnen) hạ áp tối thiểu {erf_entsp:.2f} m."
        )
    )
    return AuftriebNachweis(
        anwendbar=True,
        nachweis_erfuellt=ok,
        ausnutzungsgrad_mu=mu,
        g_stb_k_kn_m2=g_stb_k,
        v_dst_k_kn_m2=v_dst_k,
        g_stb_d_kn_m2=g_stb_d,
        v_dst_d_kn_m2=v_dst_d,
        restmaechtigkeit_deckschicht_m=t_s,
        druckhoehe_hw_m=h_w,
        erforderliche_entspannung_m=erf_entsp,
        hinweis=hinweis,
    )


def nachweis_hydraulischer_grundbruch_hyd(
    i_vorhanden: float,
    *,
    gamma_strich_kn_m3: float = 10.0,
    gamma_w_kn_m3: float = GAMMA_W,
    unguenstiger_baugrund: bool = False,
) -> HydNachweis:
    gamma_h = GAMMA_H_BST_UNGUENSTIG if unguenstiger_baugrund else GAMMA_H_BST_GUENSTIG
    i_val = max(0.0, float(i_vorhanden))
    i_krit = gamma_strich_kn_m3 / gamma_w_kn_m3
    s_dst_d = gamma_h * gamma_w_kn_m3 * i_val
    g_stb_d = GAMMA_G_STB_HYD * gamma_strich_kn_m3
    mu = s_dst_d / g_stb_d if g_stb_d > 0 else float("inf")
    ok = mu <= 1.0
    hinweis = (
        f"HYD đạt (i={i_val:.3f}, i_krit={i_krit:.2f}, μ={mu:.2f} ≤ 1,00)."
        if ok
        else f"🔴 KHÔNG ĐẠT HYD (i={i_val:.3f}, μ={mu:.2f} > 1,00, γ_H={gamma_h:.2f}) -> nguy cơ xói ngầm/sôi cát đáy hào!"
    )
    return HydNachweis(
        nachweis_erfuellt=ok,
        ausnutzungsgrad_mu=mu,
        i_vorhanden=i_val,
        i_krit=i_krit,
        s_dst_d_kn_m3=s_dst_d,
        g_strich_stb_d_kn_m3=g_stb_d,
        gamma_h=gamma_h,
        hinweis=hinweis,
    )


def pruefe_sichardt_eintrittsgradient(k_ms: float, i_vorhanden: float) -> SichardtPruefung:
    if k_ms <= 0:
        raise ValueError("k_ms phải > 0")
    i_max = 1.0 / (15.0 * math.sqrt(k_ms))
    v_max = math.sqrt(k_ms) / 15.0
    v_vorh = k_ms * max(0.0, i_vorhanden)
    ok = i_vorhanden <= i_max
    hinweis = (
        f"Đạt Sichardt (i={i_vorhanden:.3f} ≤ i_max={i_max:.2f})."
        if ok
        else f"⚠ Vượt gradient Sichardt (i={i_vorhanden:.3f} > i_max={i_max:.2f}) -> cần bổ sung tầng lọc / giảm bước giếng."
    )
    return SichardtPruefung(
        erfuellt=ok,
        i_vorhanden=i_vorhanden,
        i_max_sichardt=i_max,
        v_vorhanden_ms=v_vorh,
        v_max_sichardt_ms=v_max,
        hinweis=hinweis,
    )


def pruefe_din4124_graben(
    grabentiefe_m: float,
    boeschung_grad: float,
    lastfreier_streifen_m: float | None = None,
    *,
    bodenart: str = "nichtbindig",
) -> Din4124Pruefung:
    warnungen: list[str] = []
    max_winkel_map = {
        "nichtbindig": 45.0,
        "weich_bindig": 45.0,
        "steif_bindig": 60.0,
        "fels": 80.0,
    }
    max_winkel = max_winkel_map.get(bodenart, 45.0)

    if grabentiefe_m > DIN4124_UNVERBAUT_MAX_TIEFE_M and boeschung_grad > max_winkel + 1e-6:
        warnungen.append(
            f"DIN 4124: hào sâu {grabentiefe_m:.2f} m > 1,25 m có mái dốc {boeschung_grad:.1f}° "
            f"vượt giới hạn {max_winkel:.0f}° ({bodenart}) -> bắt buộc chống vách (Verbau) hoặc hạ mái."
        )

    if lastfreier_streifen_m is not None and lastfreier_streifen_m < DIN4124_LASTFREIER_STREIFEN_MIN_M:
        warnungen.append(
            f"DIN 4124: dải không tải (Lastfreier Streifen) = {lastfreier_streifen_m:.2f} m "
            f"< 0,60 m tối thiểu."
        )

    absenkziel = grabentiefe_m + DIN4124_GW_SICHERHEITSABSTAND_M
    return Din4124Pruefung(
        erfuellt=len(warnungen) == 0,
        warnungen=warnungen,
        mindest_absenkziel_m_ugok=absenkziel,
    )
