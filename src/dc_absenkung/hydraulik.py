"""Lõi tính toán thuỷ lực hạ mực nước ngầm (Bauwasserhaltung) theo tiêu chuẩn Đức.

Cài đặt minh bạch các phương pháp ghi trong hồ sơ DC-Absenkung
(``docs/DC_Absenkung_Methodik.md`` §2–§3):

1. **Bán kính ảnh hưởng ``R``:**
   * ``R = 1500 · s · √k`` cho rãnh thấm / hào dài (``REICHWEITE_C_SICKERSCHLITZ = 1500``).
   * ``R = 3000 · s · √k`` cho giếng khoan / hố đối xứng trục (``REICHWEITE_C_BRUNNEN = 3000``).
2. **Hai rãnh thấm ngang song song (Horizontaldrainage / Sickerschlitz):**
   * **Herth/Arndts (1994) & Chapman (1956)** có xét xâm nhập không hoàn toàn
     (*unvollkommener Sickerschlitz*) qua chiều dài phụ trội Dachler ``ΔL`` và tính mực
     nước tại các **Maßgebende Punkte** (mép hào & tim giữa hai rãnh).
3. **Hệ thống giếng khoan / giếng kim (Brunnen / Großbrunnen):**
   * **Herth/Arndts (1994)** cho cả hai chế độ **frei** (không áp) và **gespannt** (có áp),
     kiểm tra công suất hút tối đa 1 giếng theo **Sichardt** và tính cộng dồn (Superposition).
4. **Kiểm chứng chéo bằng Sai phân hữu hạn 2D (FDM Laplace):**
   * Giải trực tiếp phương trình thấm dừng 2D nhiều lớp trên mặt cắt ngang hào bằng
     ``scipy.sparse``, xuất lưu lượng ``Q_2D`` và gradient thấm thoát lớn nhất ``i_max``.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Sequence

import numpy as np
from scipy.sparse import lil_matrix
from scipy.sparse.linalg import spsolve

from .constants import (
    ANNAHME_TIEFE_STAUER_M,
    REICHWEITE_C_BRUNNEN,
    REICHWEITE_C_SICKERSCHLITZ,
)
from .geotechnik import DIN4124_GW_SICHERHEITSABSTAND_M


@dataclass
class MassgebenderPunkt:
    name: str
    abstand_vom_schlitz_m: float
    wasserstand_m_ugok: float
    absenkung_m: float
    abstand_unter_sohle_m: float
    nachweis_erfuellt: bool


@dataclass
class SickerschlitzErgebnis:
    methode: str
    q_gesamt_m3s: float
    q_gesamt_ls: float
    q_1m_ls: float
    reichweite_m: float
    absenkung_am_schlitz_m: float
    absenkung_mitte_m: float
    wasserstand_mitte_m_ugok: float
    wasserstand_rand_m_ugok: float
    h_aquifer_m: float
    zusatzlaenge_dl_m: float
    chapman_faktor: float
    t_d_eff_m: float
    massgebende_punkte: list[MassgebenderPunkt] = field(default_factory=list)
    absenkziel_erfuellt: bool = True
    warnungen: list[str] = field(default_factory=list)


@dataclass
class BrunnenErgebnis:
    situation: str
    q_gesamt_m3s: float
    q_gesamt_ls: float
    q_1m_ls: float
    reichweite_m: float
    ersatzradius_r0_m: float
    absenkung_s_m: float
    h_aquifer_m: float
    anzahl_brunnen_min: int
    q_je_brunnen_ls: float
    q_max_je_brunnen_sichardt_ls: float
    brunnenabstand_m: float
    warnungen: list[str] = field(default_factory=list)


@dataclass
class Fdm2DErgebnis:
    q_gesamt_ls: float
    q_1m_ls: float
    wasserstand_mitte_m_ugok: float
    wasserstand_rand_m_ugok: float
    max_exit_gradient_sohle: float
    x_m: np.ndarray
    z_oberflaeche_m_ugok: np.ndarray
    nx: int
    nz: int


def klassifiziere_abschnitt(
    rechenwert_m: float | None,
    grabentiefe_m: float | None,
    *,
    sicherheitsabstand_m: float = DIN4124_GW_SICHERHEITSABSTAND_M,
) -> tuple[str, str]:
    if grabentiefe_m is None or math.isnan(grabentiefe_m):
        return "kein_profil", "Thiếu chiều sâu hào (grabentiefe_m)."
    if rechenwert_m is None or math.isnan(rechenwert_m):
        return "unbekannt", "Thiếu Wasserflurabstand (rechenwert_m)."
    schwelle = grabentiefe_m + sicherheitsabstand_m
    if rechenwert_m >= schwelle:
        return (
            "trocken",
            f"WFA {rechenwert_m:.2f} m ≥ đáy hào {grabentiefe_m:.2f} m + {sicherheitsabstand_m:.2f} m.",
        )
    return (
        "berechnen",
        f"WFA {rechenwert_m:.2f} m < ngưỡng {schwelle:.2f} m -> cần hạ nước tối thiểu "
        f"{schwelle - rechenwert_m:.2f} m.",
    )


def berechne_reichweite(
    absenkung_s_m: float,
    kf_ms: float,
    *,
    modus: str = "sickerschlitz",
    r_min_m: float = 5.0,
) -> float:
    if absenkung_s_m <= 0 or kf_ms <= 0:
        return 0.0
    c = REICHWEITE_C_BRUNNEN if modus.lower() == "brunnen" else REICHWEITE_C_SICKERSCHLITZ
    return max(r_min_m, float(c) * absenkung_s_m * math.sqrt(kf_ms))


def berechne_horizontaldrainage_chapman(
    *,
    laenge_m: float,
    abstand_schlitze_m: float,
    grabentiefe_m: float,
    wfa_m_ugok: float,
    kf_ms: float,
    tiefe_stauer_m_ugok: float = ANNAHME_TIEFE_STAUER_M,
    drainage_tiefe_m: float | None = None,
    drainage_breite_m: float = 0.10,
    drainage_abstand_zum_rand_m: float = 0.70,
    zweiseitig: bool = True,
    sicherheitsabstand_m: float = DIN4124_GW_SICHERHEITSABSTAND_M,
    h_eff_override_m: float | None = None,
) -> SickerschlitzErgebnis:
    warnungen: list[str] = []
    if laenge_m <= 0:
        raise ValueError("laenge_m phải > 0")
    if kf_ms <= 0:
        raise ValueError("kf_ms phải > 0")
    if abstand_schlitze_m <= 0:
        raise ValueError("abstand_schlitze_m phải > 0")

    if drainage_tiefe_m is None:
        drainage_tiefe_m = grabentiefe_m + max(0.80, sicherheitsabstand_m + 0.30)

    if tiefe_stauer_m_ugok <= wfa_m_ugok:
        raise ValueError(
            f"tiefe_stauer_m_ugok ({tiefe_stauer_m_ugok:.2f} m) phải lớn hơn wfa_m_ugok ({wfa_m_ugok:.2f} m)."
        )

    H_nat = tiefe_stauer_m_ugok - wfa_m_ugok
    H = float(h_eff_override_m) if (h_eff_override_m is not None and h_eff_override_m > 0) else H_nat

    s_schlitz = max(0.0, drainage_tiefe_m - wfa_m_ugok)
    if s_schlitz <= 0.0:
        return SickerschlitzErgebnis(
            methode="Chapman / Herth-Arndts (trocken)",
            q_gesamt_m3s=0.0,
            q_gesamt_ls=0.0,
            q_1m_ls=0.0,
            reichweite_m=0.0,
            absenkung_am_schlitz_m=0.0,
            absenkung_mitte_m=0.0,
            wasserstand_mitte_m_ugok=wfa_m_ugok,
            wasserstand_rand_m_ugok=wfa_m_ugok,
            h_aquifer_m=H,
            zusatzlaenge_dl_m=0.0,
            chapman_faktor=1.0,
            t_d_eff_m=H,
            absenkziel_erfuellt=(wfa_m_ugok >= grabentiefe_m + sicherheitsabstand_m),
            warnungen=["Mực nước ngầm tự nhiên đã thấp hơn đáy rãnh thấm (Q = 0)."],
        )

    if s_schlitz >= H:
        s_schlitz = H
        warnungen.append("Đáy rãnh thấm chạm hoặc vượt Tiefe Stauer -> tính như rãnh hoàn toàn (vollkommen).")

    h0 = max(0.0, H - s_schlitz)
    vollkommen = h0 <= 0.05

    s_eff = s_schlitz
    a = 0.5 * abstand_schlitze_m
    if vollkommen or h_eff_override_m is not None:
        dl = 0.0
    else:
        b_eff = max(drainage_breite_m, 0.05)
        dl = (H / math.pi) * math.log(max(2.0 * H / (math.pi * b_eff), 1.05))

    R = berechne_reichweite(s_eff, kf_ms, modus="sickerschlitz")
    dh_mitte = 0.0
    for _ in range(4):
        ratio_dl = dl / (R + dl) if (R + dl) > 0 else 0.0
        geo_factor = math.tanh(a / max(0.5 * H, 1.0)) if zweiseitig else 1.0
        dh_mitte = min(0.45 * s_schlitz, 0.50 * s_schlitz * ratio_dl * max(geo_factor, 0.75))
        s_mitte = max(0.0, s_schlitz - dh_mitte)
        s_eff = 0.5 * (s_schlitz + s_mitte)
        R = berechne_reichweite(s_eff, kf_ms, modus="sickerschlitz")

    f_chap = 0.73 + 0.27 * (s_schlitz / H)
    side_factor = 1.0 if zweiseitig else 0.5
    q_m3s = side_factor * f_chap * kf_ms * laenge_m * (H**2 - h0**2) / max(R + dl, 1e-6)
    q_ls = q_m3s * 1000.0
    q_1m_ls = q_ls / laenge_m

    d_rand = min(drainage_abstand_zum_rand_m, a)
    frac_rand = (
        math.log(1.0 + d_rand / max(drainage_breite_m, 0.05))
        / math.log(1.0 + a / max(drainage_breite_m, 0.05))
        if a > 0
        else 0.0
    )
    dh_rand = dh_mitte * frac_rand
    z_rand_ugok = drainage_tiefe_m - dh_rand
    z_mitte_ugok = drainage_tiefe_m - dh_mitte

    punkte = [
        MassgebenderPunkt(
            name="Rand Baugrube (mép hào gần rãnh thấm)",
            abstand_vom_schlitz_m=d_rand,
            wasserstand_m_ugok=z_rand_ugok,
            absenkung_m=z_rand_ugok - wfa_m_ugok,
            abstand_unter_sohle_m=z_rand_ugok - grabentiefe_m,
            nachweis_erfuellt=(z_rand_ugok >= grabentiefe_m + sicherheitsabstand_m - 1e-6),
        ),
        MassgebenderPunkt(
            name="Mitte Baugrube (tim giữa hai rãnh thấm)",
            abstand_vom_schlitz_m=a,
            wasserstand_m_ugok=z_mitte_ugok,
            absenkung_m=z_mitte_ugok - wfa_m_ugok,
            abstand_unter_sohle_m=z_mitte_ugok - grabentiefe_m,
            nachweis_erfuellt=(z_mitte_ugok >= grabentiefe_m + sicherheitsabstand_m - 1e-6),
        ),
    ]

    ziel_ok = all(pt.nachweis_erfuellt for pt in punkte)
    if not ziel_ok:
        warnungen.append(
            f"⚠ Mực nước tại tim hào ({z_mitte_ugok:.2f} m u.GOK) chưa đạt ngưỡng an toàn "
            f"{grabentiefe_m + sicherheitsabstand_m:.2f} m u.GOK -> cần hạ sâu rãnh thấm hoặc thêm hàng giữa."
        )

    t_d_eff = H * (R / (R + dl)) if (R + dl) > 0 else H

    return SickerschlitzErgebnis(
        methode="Herth/Arndts (1994) + Chapman (1956) + Dachler ΔL",
        q_gesamt_m3s=q_m3s,
        q_gesamt_ls=q_ls,
        q_1m_ls=q_1m_ls,
        reichweite_m=R,
        absenkung_am_schlitz_m=s_schlitz,
        absenkung_mitte_m=z_mitte_ugok - wfa_m_ugok,
        wasserstand_mitte_m_ugok=z_mitte_ugok,
        wasserstand_rand_m_ugok=z_rand_ugok,
        h_aquifer_m=H,
        zusatzlaenge_dl_m=dl,
        chapman_faktor=f_chap,
        t_d_eff_m=t_d_eff,
        massgebende_punkte=punkte,
        absenkziel_erfuellt=ziel_ok,
        warnungen=warnungen,
    )


def berechne_brunnen_herth_arndts(
    *,
    laenge_m: float,
    breite_m: float,
    grabentiefe_m: float,
    wfa_m_ugok: float,
    kf_ms: float,
    tiefe_stauer_m_ugok: float = ANNAHME_TIEFE_STAUER_M,
    situation: str = "frei",
    aquifer_maechtigkeit_m: float | None = None,
    sicherheitsabstand_m: float = DIN4124_GW_SICHERHEITSABSTAND_M,
    brunnenradius_rw_m: float = 0.15,
    filterlaenge_m: float = 4.0,
) -> BrunnenErgebnis:
    warnungen: list[str] = []
    if laenge_m <= 0 or breite_m <= 0 or kf_ms <= 0:
        raise ValueError("laenge_m, breite_m, kf_ms phải > 0")

    ziel_m_ugok = grabentiefe_m + sicherheitsabstand_m
    s = max(0.0, ziel_m_ugok - wfa_m_ugok)
    H = max(0.1, tiefe_stauer_m_ugok - wfa_m_ugok)

    if s <= 0.0:
        return BrunnenErgebnis(
            situation=situation,
            q_gesamt_m3s=0.0,
            q_gesamt_ls=0.0,
            q_1m_ls=0.0,
            reichweite_m=0.0,
            ersatzradius_r0_m=math.sqrt(laenge_m * breite_m / math.pi),
            absenkung_s_m=0.0,
            h_aquifer_m=H,
            anzahl_brunnen_min=0,
            q_je_brunnen_ls=0.0,
            q_max_je_brunnen_sichardt_ls=0.0,
            brunnenabstand_m=0.0,
            warnungen=["Đoạn khô (trocken), không cần bơm."],
        )

    if s >= H:
        s = H * 0.95
        warnungen.append("Độ hạ yêu cầu chạm gần đáy Stauer -> giới hạn h = 0,05·H.")

    h = H - s
    r0 = math.sqrt(laenge_m * breite_m / math.pi)
    R = berechne_reichweite(s, kf_ms, modus="brunnen")
    ln_term = math.log((r0 + R) / r0)

    if situation == "gespannt":
        M = float(aquifer_maechtigkeit_m) if aquifer_maechtigkeit_m else H
        q_m3s = 2.0 * math.pi * kf_ms * M * s / ln_term
    else:
        q_m3s = math.pi * kf_ms * (H**2 - h**2) / ln_term

    q_ls = q_m3s * 1000.0
    q_1m_ls = q_ls / laenge_m

    h_f_eff = min(filterlaenge_m, max(h, 1.0))
    q_max_1_m3s = 2.0 * math.pi * brunnenradius_rw_m * h_f_eff * (math.sqrt(kf_ms) / 15.0)
    q_max_1_ls = q_max_1_m3s * 1000.0

    n_min = max(2, int(math.ceil(q_ls / max(q_max_1_ls, 1e-6))))
    umfang = 2.0 * (laenge_m + breite_m)
    abstand = umfang / n_min
    if abstand > 25.0:
        n_min = max(n_min, int(math.ceil(umfang / 25.0)))
        abstand = umfang / n_min
        warnungen.append("Tăng số giếng để bước giếng ≤ 25 m nhằm đảm bảo độ hạ đồng đều dọc tuyến.")

    return BrunnenErgebnis(
        situation=situation,
        q_gesamt_m3s=q_m3s,
        q_gesamt_ls=q_ls,
        q_1m_ls=q_1m_ls,
        reichweite_m=R,
        ersatzradius_r0_m=r0,
        absenkung_s_m=s,
        h_aquifer_m=H,
        anzahl_brunnen_min=n_min,
        q_je_brunnen_ls=q_ls / n_min,
        q_max_je_brunnen_sichardt_ls=q_max_1_ls,
        brunnenabstand_m=abstand,
        warnungen=warnungen,
    )


def berechne_superposition_brunnenreihe(
    well_coords_xy: Sequence[tuple[float, float]],
    q_wells_m3s: Sequence[float],
    eval_points_xy: Sequence[tuple[float, float]],
    *,
    H_m: float,
    kf_ms: float,
    reichweite_m: float,
    situation: str = "frei",
    aquifer_maechtigkeit_m: float | None = None,
    r_min_m: float = 0.15,
) -> np.ndarray:
    out = np.zeros(len(eval_points_xy), dtype=float)
    M = float(aquifer_maechtigkeit_m or H_m)
    for idx, (px, py) in enumerate(eval_points_xy):
        if situation == "gespannt":
            s_sum = 0.0
            for (wx, wy), qi in zip(well_coords_xy, q_wells_m3s):
                r = max(r_min_m, math.hypot(px - wx, py - wy))
                if r < reichweite_m:
                    s_sum += (qi / (2.0 * math.pi * kf_ms * M)) * math.log(reichweite_m / r)
            out[idx] = min(s_sum, H_m)
        else:
            dh2_sum = 0.0
            for (wx, wy), qi in zip(well_coords_xy, q_wells_m3s):
                r = max(r_min_m, math.hypot(px - wx, py - wy))
                if r < reichweite_m:
                    dh2_sum += (qi / (math.pi * kf_ms)) * math.log(reichweite_m / r)
            h_val = math.sqrt(max(0.0, H_m**2 - dh2_sum))
            out[idx] = H_m - h_val
    return out


def loese_2d_querschnitt_fdm(
    *,
    laenge_m: float,
    abstand_schlitze_m: float,
    grabentiefe_m: float,
    drainage_tiefe_m: float,
    wfa_m_ugok: float,
    tiefe_stauer_m_ugok: float,
    kf_ms: float,
    reichweite_m: float,
    drainage_abstand_zum_rand_m: float = 0.70,
    kf_schichten: Sequence[tuple[float, float, float]] | None = None,
    dx_m: float = 0.50,
    dz_m: float = 0.50,
) -> Fdm2DErgebnis:
    a = 0.5 * abstand_schlitze_m
    H = max(0.5, tiefe_stauer_m_ugok - wfa_m_ugok)
    h_drain = max(0.0, tiefe_stauer_m_ugok - drainage_tiefe_m)
    R = max(5.0, reichweite_m)

    x_max = a + R
    nx = max(25, min(220, int(round(x_max / dx_m)) + 1))
    nz = max(12, min(100, int(round(H / dz_m)) + 1))
    x = np.linspace(0.0, x_max, nx)
    z = np.linspace(0.0, H, nz)
    dx = x[1] - x[0]
    dz = z[1] - z[0]

    kz_arr = np.full(nz, float(kf_ms), dtype=float)
    if kf_schichten:
        for iz, z_above_stauer in enumerate(z):
            depth_ugok = tiefe_stauer_m_ugok - z_above_stauer
            for ok_u, uk_u, k_lay in kf_schichten:
                if ok_u <= depth_ugok <= uk_u and k_lay > 0:
                    kz_arr[iz] = float(k_lay)
                    break

    ix_drain = int(np.argmin(np.abs(x - a)))
    iz_drain = int(np.argmin(np.abs(z - h_drain)))

    n_tot = nx * nz
    A_mat = lil_matrix((n_tot, n_tot), dtype=float)
    rhs = np.zeros(n_tot, dtype=float)

    def idx(ix: int, iz: int) -> int:
        return ix * nz + iz

    for ix in range(nx):
        for iz in range(nz):
            p = idx(ix, iz)
            if ix == nx - 1:
                A_mat[p, p] = 1.0
                rhs[p] = H
                continue
            if ix == ix_drain and iz >= iz_drain:
                A_mat[p, p] = 1.0
                rhs[p] = h_drain
                continue

            diag = 0.0
            k_here = kz_arr[iz]
            for step in (-1, 1):
                jx = ix + step
                if 0 <= jx < nx:
                    c = k_here / (dx * dx)
                    A_mat[p, idx(jx, iz)] = c
                    diag -= c
            for step in (-1, 1):
                jz = iz + step
                if 0 <= jz < nz:
                    k_nb = kz_arr[jz]
                    k_int = (2.0 * k_here * k_nb) / (k_here + k_nb)
                    c = k_int / (dz * dz)
                    A_mat[p, idx(ix, jz)] = c
                    diag -= c
            A_mat[p, p] = diag

    h_field = spsolve(A_mat.tocsr(), rhs).reshape((nx, nz))

    dh_dx_right = (h_field[-1, :] - h_field[-2, :]) / dx
    q_one_side_1m = float(np.trapz(kz_arr * dh_dx_right, z))
    q_1m_ls = 2.0 * q_one_side_1m * 1000.0
    q_gesamt_ls = q_1m_ls * laenge_m

    z_surf_ugok = tiefe_stauer_m_ugok - h_field[:, -1]
    ix_rand = int(np.argmin(np.abs(x - max(0.0, a - drainage_abstand_zum_rand_m))))
    z_mitte_ugok = float(z_surf_ugok[0])
    z_rand_ugok = float(z_surf_ugok[ix_rand])

    z_sohle_above_stauer = max(0.0, tiefe_stauer_m_ugok - grabentiefe_m)
    iz_sohle = int(np.argmin(np.abs(z - z_sohle_above_stauer)))
    iz_lo = max(0, iz_sohle - 1)
    iz_hi = min(nz - 1, iz_sohle + 1)
    if iz_hi > iz_lo and ix_rand >= 1:
        i_up_arr = (h_field[: ix_rand + 1, iz_lo] - h_field[: ix_rand + 1, iz_hi]) / (
            (iz_hi - iz_lo) * dz
        )
        max_i = float(max(0.0, np.max(i_up_arr)))
    else:
        max_i = 0.0

    return Fdm2DErgebnis(
        q_gesamt_ls=q_gesamt_ls,
        q_1m_ls=q_1m_ls,
        wasserstand_mitte_m_ugok=z_mitte_ugok,
        wasserstand_rand_m_ugok=z_rand_ugok,
        max_exit_gradient_sohle=max_i,
        x_m=x,
        z_oberflaeche_m_ugok=z_surf_ugok,
        nx=nx,
        nz=nz,
    )
