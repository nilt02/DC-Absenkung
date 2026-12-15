"""Mặt cắt thấm dừng 2D nhiều lớp có mặt thoáng — kiểm những gì công thức kín không thấy.

Thể tích hữu hạn trên lưới chữ nhật không đều, đất không bão hoà coi như gần không thấm
(``k_r`` giảm tuyến tính trong ``EPS_M`` trên mặt thoáng), mặt thấm rỉ ở thành rãnh/giếng tự tìm.

* Phẳng (``achsensymmetrisch=False``): nửa mặt cắt qua hào, x = 0 là trục đối xứng, Q tính cho CẢ HAI phía.
* Đối xứng trục: một giếng (hoặc giếng thay thế) ở r = 0, Q tính cho toàn vòng.

Kiểm bằng nghiệm chính xác: Dupuit–Charny cho đê và cho giếng hoàn chỉnh (``tests/test_querschnitt.py``).
Giới hạn: dòng dừng, mực nước ở khoảng cách ``randabstand`` giữ nguyên, Q tỉ lệ gần nghịch với khoảng cách đó.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Sequence

import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.linalg import spsolve

from .hydraulik import kf_der_rinnenschicht

EPS_M = 0.03
KR_MIN = 1e-4

#: Ngưỡng cờ: lớp trong phạm vi ``WECHSEL_TIEFE_M`` dưới đáy rãnh thấm gấp ≥ ``WECHSEL_FAKTOR`` lớp chứa rãnh.
WECHSEL_FAKTOR = 5.0
WECHSEL_TIEFE_M = 1.0

Schichten = Sequence[tuple[float, float, float]]


@dataclass
class QuerschnittErgebnis:
    """``q_ls``: l/s mỗi mét hào (phẳng) hoặc l/s mỗi giếng (đối xứng trục)."""

    q_ls: float
    wasserstand_achse_m_ugok: float
    x_m: np.ndarray
    wasserstand_m_ugok: np.ndarray
    randabstand_m: float
    iterationen: int
    konvergiert: bool
    bilanzfehler: float


@dataclass
class Schichtwechsel:
    auffaellig: bool
    k_rinne_ms: float
    k_darunter_ms: float
    tiefe_wechsel_m_ugok: float
    faktor: float
    hinweis: str


def pruefe_schichtwechsel(schichten: Schichten, rinnentiefe_m: float) -> Schichtwechsel:
    """Có lớp thấm mạnh hơn hẳn ngay dưới đáy rãnh không? DC-Absenkung không tính lớp đó."""
    k0 = kf_der_rinnenschicht(schichten, rinnentiefe_m)
    k_max, ok_max = k0, math.nan
    for ok, uk, k in sorted(schichten):
        if uk > rinnentiefe_m + 1e-9 and ok <= rinnentiefe_m + WECHSEL_TIEFE_M + 1e-9 and k > k_max:
            k_max, ok_max = float(k), float(ok)
    f = k_max / k0
    auff = f >= WECHSEL_FAKTOR
    text = (
        f"Ab {ok_max:.2f} m u. GOK folgt eine {f:.0f}-mal durchlässigere Schicht (kf {k_max:.1e} statt {k0:.1e} m/s) "
        f"dicht unter der Rinne ({rinnentiefe_m:.2f} m). DC-Absenkung rechnet nur mit der Schicht der Rinne: Q zu klein."
        if auff else ""
    )
    return Schichtwechsel(auff, k0, k_max, ok_max, f, text)


def k_aequivalent(schichten: Schichten, von_m: float, bis_m: float) -> float:
    """kf ngang trung bình theo bề dày trong khoảng ``von``–``bis`` (m u. GOK)."""
    summe = dicke = 0.0
    for ok, uk, k in schichten:
        d = min(uk, bis_m) - max(ok, von_m)
        if d > 0:
            summe += k * d
            dicke += d
    if dicke <= 0:
        raise ValueError("schichten decken den Bereich nicht ab")
    return summe / dicke


def _gitter(punkte: list[tuple[float, bool]], h0: float, wachstum: float, hmax: float) -> np.ndarray:
    """Cạnh lưới đi qua mọi điểm; ô nhỏ ``h0`` ở điểm đánh dấu True rồi lớn dần tới ``hmax``."""

    def wachsend(laenge: float) -> list[float]:
        o: list[float] = []
        h = h0
        while laenge - sum(o) > h * 1.5:
            o.append(h)
            h = min(h * wachstum, hmax)
        return o + [laenge - sum(o)]

    kanten = [punkte[0][0]]
    for (a, fa), (b, fb) in zip(punkte[:-1], punkte[1:]):
        l = b - a
        if l <= 1e-9:
            continue
        if fa and fb:
            halb = wachsend(l / 2)
            d = halb + halb[::-1]
        elif fa:
            d = wachsend(l)
        elif fb:
            d = wachsend(l)[::-1]
        else:
            n = max(1, math.ceil(l / hmax))
            d = [l / n] * n
        kanten.extend(a + np.cumsum(d))
        kanten[-1] = b
    return np.array(kanten)


def loese_querschnitt(
    *,
    schichten: Schichten,
    gw_m_ugok: float,
    stauer_m_ugok: float,
    entnahmetiefe_m: float,
    wasserstand_entnahme_m_ugok: float,
    randabstand_m: float,
    achsabstand_m: float = 0.0,
    breite_m: float = 0.10,
    kh_zu_kv: float = 1.0,
    achsensymmetrisch: bool = False,
    feinheit_m: float = 0.05,
    max_iter: int = 200,
) -> QuerschnittErgebnis:
    """Giải mặt cắt quanh rãnh hoặc giếng.

    Args:
        schichten: (nóc, đáy, kf ngang) m u. GOK, liền nhau từ mặt đất tới ít nhất Stauer.
        entnahmetiefe_m: đáy rãnh / đáy giếng.
        wasserstand_entnahme_m_ugok: mực nước giữ trong rãnh / giếng.
        randabstand_m: khoảng cách từ rãnh (mép giếng) tới biên mực nước không đổi.
        achsabstand_m: từ trục đối xứng tới rãnh; 0 = một rãnh ở tim hoặc giếng.
        breite_m: bề rộng rãnh hoặc đường kính giếng.
    """
    if not gw_m_ugok < wasserstand_entnahme_m_ugok <= entnahmetiefe_m + 1e-9:
        raise ValueError("Es muss gelten: GW < Wasserstand der Entnahme ≤ Entnahmetiefe")
    if entnahmetiefe_m > stauer_m_ugok + 1e-9:
        raise ValueError("Entnahme liegt unter dem Stauer")
    if achsensymmetrisch and achsabstand_m > 0:
        raise ValueError("achsensymmetrisch nur für eine Entnahme auf der Achse")

    h_rand = stauer_m_ugok - gw_m_ugok
    h_innen = stauer_m_ugok - wasserstand_entnahme_m_ugok
    z_sohle = max(0.0, stauer_m_ugok - entnahmetiefe_m)
    xa = achsabstand_m
    xb = xa + (breite_m if xa > 0 else 0.5 * breite_m)
    x_pkt = ([(0.0, False), (xa, True)] if xa > 0 else [(0.0, True)]) + [(xb, True), (xb + randabstand_m, False)]
    xe = _gitter(x_pkt, min(feinheit_m, xb - xa), 1.25, max(1.5, randabstand_m / 40))

    z_oben = h_rand + 0.3
    z_pkt = {0.0: False, z_oben: False, round(z_sohle, 9): True, round(h_rand, 9): True}
    for _ok, uk, _k in schichten:
        z = round(stauer_m_ugok - uk, 9)
        if 1e-6 < z < z_oben:
            z_pkt[z] = z_pkt.get(z, False) or abs(z - z_sohle) < 3.0
    z_liste = sorted(z_pkt.items())
    ze = _gitter(z_liste, feinheit_m, 1.25, 1.2)

    xc, zc = 0.5 * (xe[1:] + xe[:-1]), 0.5 * (ze[1:] + ze[:-1])
    dx, dz = np.diff(xe), np.diff(ze)
    nx, nz = len(xc), len(zc)
    tiefe = stauer_m_ugok - zc
    k_zelle = np.empty(nz)
    k_zelle.fill(np.nan)
    for ok, uk, k in schichten:
        k_zelle[(tiefe >= ok - 1e-9) & (tiefe <= uk + 1e-9)] = k
    # Trên mặt đất (lớp mao dẫn 0,3 m khi GW sát mặt) dùng k lớp trên cùng.
    k_zelle[tiefe < min(s[0] for s in schichten)] = min(schichten)[2]
    if np.isnan(k_zelle).any():
        raise ValueError("schichten haben Lücken oder enden über dem Stauer")

    if achsensymmetrisch:
        flaeche_x = 2 * math.pi * xe[1:-1, None] * dz[None, :]
        flaeche_z = math.pi * (xe[1:] ** 2 - xe[:-1] ** 2)
        rand_x = 2 * math.pi * xe[-1] * dz
    else:
        flaeche_x = np.broadcast_to(dz[None, :], (nx - 1, nz))
        flaeche_z = dx
        rand_x = dz

    z2 = np.broadcast_to(zc, (nx, nz))
    offen = (xc[:, None] > xa) & (xc[:, None] < xb) & (zc[None, :] > z_sohle)
    aktiv = ~offen
    nr = np.arange(nx * nz).reshape(nx, nz)
    kx = np.broadcast_to(k_zelle, (nx, nz))
    kz = kx / kh_zu_kv

    # Mặt tiếp xúc đất – rãnh: (ô đất, độ dẫn bão hoà, cao độ mặt).
    i_w, j_w, c_w, z_w = [], [], [], []
    for di in (1, -1):
        innen = np.zeros_like(offen)
        if di == 1:
            innen[1:] = offen[:-1]
        else:
            innen[:-1] = offen[1:]
        for i, j in zip(*np.where(innen & aktiv)):
            a = dz[j] * (2 * math.pi * xe[i if di == 1 else i + 1] if achsensymmetrisch else 1.0)
            i_w.append(i), j_w.append(j), c_w.append(kx[i, j] * a / (0.5 * dx[i])), z_w.append(zc[j])
    unter = np.zeros_like(offen)
    unter[:, :-1] = offen[:, 1:]
    for i, j in zip(*np.where(unter & aktiv)):
        i_w.append(i), j_w.append(j), c_w.append(kz[i, j] * flaeche_z[i] / (0.5 * dz[j])), z_w.append(ze[j + 1])
    i_w, j_w, c_w, z_w = np.array(i_w), np.array(j_w), np.array(c_w), np.array(z_w)
    nass = z_w <= h_innen + 1e-9
    sickert = np.ones(len(z_w), bool)
    zeile_w = nr[i_w, j_w]

    unten = zc <= h_rand
    c_rand = np.where(unten, k_zelle * rand_x / (0.5 * dx[-1]), 0.0)

    h = np.full((nx, nz), h_rand)
    kr = np.ones((nx, nz))
    q_alt, konv, it = 0.0, False, 0
    q_innen = q_aussen = 0.0
    for it in range(1, max_iter + 1):
        neu = np.clip(1.0 + (h - z2) / EPS_M, KR_MIN, 1.0)
        # Giảm dần hệ số trộn: mặt thoáng nhảy qua lại giữa hai ô khi độ hạ lớn.
        w = 0.5 if it <= 30 else 0.5 * 30.0 / it
        kr = neu if it == 1 else (1.0 - w) * kr + w * neu
        kxr, kzr = kx * kr, kz * kr
        cx = flaeche_x * 2.0 / (dx[:-1, None] / kxr[:-1] + dx[1:, None] / kxr[1:]) * (aktiv[:-1] & aktiv[1:])
        cz = flaeche_z[:, None] * 2.0 / (dz[None, :-1] / kzr[:, :-1] + dz[None, 1:] / kzr[:, 1:])
        cz = cz * (aktiv[:, :-1] & aktiv[:, 1:])
        a = np.concatenate([nr[:-1].ravel(), nr[:, :-1].ravel()])
        b = np.concatenate([nr[1:].ravel(), nr[:, 1:].ravel()])
        c = np.concatenate([cx.ravel(), cz.ravel()])
        diag = np.zeros(nx * nz)
        np.add.at(diag, a, c)
        np.add.at(diag, b, c)
        rhs = np.zeros(nx * nz)
        diag[nr[-1]] += c_rand
        rhs[nr[-1]] += c_rand * h_rand
        wirkt = nass | sickert
        ziel = np.where(nass, h_innen, z_w)
        np.add.at(diag, zeile_w, np.where(wirkt, c_w, 0.0))
        np.add.at(rhs, zeile_w, np.where(wirkt, c_w * ziel, 0.0))
        diag[~aktiv.ravel()] = 1.0
        rhs[~aktiv.ravel()] = h_innen
        m = coo_matrix(
            (np.concatenate([-c, -c, diag]), (np.concatenate([a, b, nr.ravel()]), np.concatenate([b, a, nr.ravel()]))),
            shape=(nx * nz, nx * nz),
        ).tocsc()
        h_neu = spsolve(m, rhs).reshape(nx, nz)
        sickert = h_neu[i_w, j_w] > z_w
        dh = float(np.abs(h_neu - h)[aktiv].max())
        h = h_neu
        q_aussen = float((c_rand * (h_rand - h[-1])).sum())
        q_innen = float((np.where(wirkt, c_w * (h[i_w, j_w] - ziel), 0.0)).sum())
        if it > 15 and dh < 5e-3 and abs(q_aussen - q_alt) < 1e-4 * max(q_aussen, 1e-12):
            konv = True
            break
        q_alt = q_aussen

    spiegel = np.full(nx, np.nan)
    for i in range(nx):
        gesaettigt = np.where((h[i] >= zc) & aktiv[i])[0]
        if len(gesaettigt):
            spiegel[i] = stauer_m_ugok - h[i, gesaettigt[-1]]
    faktor = 1.0 if achsensymmetrisch else 2.0
    return QuerschnittErgebnis(
        q_ls=faktor * q_aussen * 1000.0,
        wasserstand_achse_m_ugok=float(spiegel[0]) if xa > 0 else wasserstand_entnahme_m_ugok,
        x_m=xc,
        wasserstand_m_ugok=spiegel,
        randabstand_m=randabstand_m,
        iterationen=it,
        konvergiert=konv,
        bilanzfehler=abs(q_innen - q_aussen) / max(q_aussen, 1e-12),
    )
