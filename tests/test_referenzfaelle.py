"""Hồi quy trên bộ ca chuẩn ``config/dc_referenzfaelle.parquet`` (model DC-Absenkung + Q/R đội tính đã ghi).

Đầu vào lấy từ model; so Q với sổ. Tạo lại bộ ca: ``python scripts/extract_dc_modelle.py --apply``.
"""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from dc_absenkung.constants import CONFIG_DIR  # noqa: E402
from dc_absenkung.hydraulik import berechne_mehrbrunnenanlage, berechne_sickerschlitz  # noqa: E402

DATEI = CONFIG_DIR / "dc_referenzfaelle.parquet"


def nachrechnen(z) -> tuple[float, float]:
    """(Q, R) của một ca, chỉ từ đầu vào của model."""
    if z.art == "rinne":
        e = berechne_sickerschlitz(
            laenge_m=z.rinnenlaenge_m, aushubtiefe_m=z.aushubtiefe_m, gw_m_ugok=z.gw_m_ugok, kf_ms=z.kf_ms,
            stauer_m_ugok=z.stauer_m_ugok, n_rinnen=1 if z.rinnenanordnung == "einzel" else 2,
            randabstand_m=z.randabstand_m, rinnentiefe_m=z.rinnentiefe_m,
            sicherheitsabstand_m=z.sicherheitsabstand_m, dc_einschritt=z.n_graeben > 1,
        )
        return e.q_ls, e.reichweite_m
    e = berechne_mehrbrunnenanlage(
        brunnen_xy=json.loads(z.brunnen_xy), sohle=tuple(json.loads(z.sohle_xy)), brunnentiefe_m=z.brunnentiefe_m,
        aushubtiefe_m=z.aushubtiefe_m, gw_m_ugok=z.gw_m_ugok, kf_ms=z.kf_ms,
        speicherkoeffizient=z.speicherkoeffizient, sicherheitsabstand_m=z.sicherheitsabstand_m,
    )
    return e.q_absenken_ls, e.reichweite_m


#: Cùng các đại lượng này = cùng hình học; chỉ so các model trong cùng nhóm.
GLEICHE_GEOMETRIE = ["quelle", "aushubtiefe_m", "rinnenanordnung", "n_graeben", "randabstand_m", "rinnentiefe_m"]


def paare_wasserstand(d: pd.DataFrame) -> pd.DataFrame:
    """Các cặp model rãnh cùng hình học, kf lệch ≤ 5 %, mực nước khác nhau 0,02–0,30 m.

    ``err`` = tỉ lệ Q của DC-Absenkung / tỉ lệ Q của công thức − 1 (Q chia cho chiều dài và kf). ``s`` = mực nước cao hơn
    mức phải hạ bao nhiêu; ``s_min`` là số nhỏ hơn của cặp.
    """
    r = d[d.art == "rinne"].copy()
    r["s"] = (r.aushubtiefe_m + r.sicherheitsabstand_m - r.gw_m_ugok).round(6)
    r = r[(r.s > 0) & (r.q_dc_ls > 0)]
    r["q"] = [nachrechnen(z)[0] for z in r.itertuples()]
    r = r[np.isfinite(r.q) & (r.q > 0)]
    teile = []
    for _, g in r.groupby(GLEICHE_GEOMETRIE, dropna=False):
        i, j = np.triu_indices(len(g), 1)
        s, lk = g.s.to_numpy(), np.log10(g.kf_ms.to_numpy())
        verh = (g.q_dc_ls / g.q).to_numpy()  # chiều dài và kf triệt tiêu trong tỉ số DC / công thức của cùng một model
        ds = np.round(np.abs(s[i] - s[j]), 6)
        ok = (ds >= 0.02) & (ds <= 0.30) & (np.abs(lk[i] - lk[j]) < np.log10(1.05))
        i, j = i[ok], j[ok]
        m = g.modell.to_numpy()
        teile.append(pd.DataFrame({
            "s_min": np.minimum(s[i], s[j]), "delta_s": ds[ok], "err": verh[i] / verh[j] - 1.0,
            "anordnung": g.rinnenanordnung.to_numpy()[i], "modell_1": m[i], "modell_2": m[j],
        }))
    return pd.concat(teile, ignore_index=True)


@unittest.skipUnless(DATEI.exists(), "config/dc_referenzfaelle.parquet fehlt")
class TestWasserstandsVerhaeltnis(unittest.TestCase):
    """Chỉ đổi mực nước thì công thức có cho cùng TỈ LỆ Q như DC-Absenkung không?

    Căn cứ cho đường Q(h) trong tab Wasserhaltung của app desktop, thay phép thử ``.dba`` bằng tay.
    Đo 22.12.2026: s ≥ 0,25 m lệch ≤ 5 % (≥ 97 % số cặp); 0,20–0,25 m lệch ≤ 6,4 %; dưới 0,20 m tới 15 % và hơn.
    Hạn chế: gần như mọi cặp là kiểu hai rãnh; kiểu một rãnh (``einzel``) chỉ có một cặp, s = 0,02 m, lệch 50 %.
    """

    @classmethod
    def setUpClass(cls) -> None:
        cls.p = paare_wasserstand(pd.read_parquet(DATEI))

    def _klasse(self, von: float, bis: float) -> pd.Series:
        return self.p[(self.p.s_min >= von) & (self.p.s_min < bis)].err.abs()

    def test_genug_paare(self) -> None:
        self.assertGreaterEqual(len(self._klasse(0.2, 0.3)), 400)
        self.assertGreaterEqual(len(self._klasse(0.2, np.inf)), 3000)

    def test_ab_20_cm(self) -> None:
        for von, bis, grenze in ((0.2, 0.25, 0.08), (0.25, 0.3, 0.05), (0.3, 0.5, 0.05), (0.5, 1.0, 0.05), (1.0, np.inf, 0.05)):
            e = self._klasse(von, bis)
            self.assertGreaterEqual(len(e), 100, f"s {von}–{bis} m")
            self.assertGreaterEqual((e <= grenze).mean(), 0.95, f"s {von}–{bis} m")

    def test_kein_systematischer_fehler(self) -> None:
        self.assertLessEqual(abs(self.p[self.p.s_min >= 0.2].err.median()), 0.02)

    def test_unter_20_cm_bleibt_grenzfall(self) -> None:
        """Vì sao app không nêu phần trăm khi mực nước cách mức phải hạ < 0,20 m."""
        anteil = (self._klasse(0.1, 0.2) <= 0.05).mean()
        self.assertLess(anteil, 0.80, "Công thức đã tốt hơn dưới 0,20 m: xem lại GRENZFALL_M = 0.20 trong app desktop "
                                      "(src/integrations/wasserhaltung_modell.py).")

    def test_einzelrinne_ohne_beleg(self) -> None:
        einzel = self.p[self.p.anordnung == "einzel"]
        self.assertFalse((einzel.s_min >= 0.2).any(), "Nay đã có cặp kiểu một rãnh từ s ≥ 0,20 m: kiểm riêng và bỏ dòng Hạn chế.")


@unittest.skipUnless(DATEI.exists(), "config/dc_referenzfaelle.parquet fehlt")
class TestReferenzfaelle(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        d = pd.read_parquet(DATEI)
        # Ca giếng có nhiều hố trong một model (2 trong 231) không thuộc phạm vi của hàm.
        d = d[~((d.art == "brunnen") & (d.n_graeben > 1))]
        d = d[d.aushubtiefe_m + d.sicherheitsabstand_m > d.gw_m_ugok + 0.05].copy()
        qr = [nachrechnen(z) for z in d.itertuples()]
        d["q"], d["r"] = [q for q, _ in qr], [r for _, r in qr]
        d["fehler"] = d.q / d.q_dc_ls - 1.0
        cls.d = d

    def _pruefe(self, teil: pd.DataFrame, median: float, p90: float) -> None:
        f = teil.fehler.abs()
        self.assertLessEqual(f.median(), median, f"Median {f.median():.3f}")
        self.assertLessEqual(f.quantile(0.9), p90, f"p90 {f.quantile(0.9):.3f}")

    def test_sickerschlitz_ft2(self) -> None:
        t = self.d[(self.d.quelle == "FT2") & (self.d.art == "rinne")]
        self.assertGreater(len(t), 300)
        self._pruefe(t, 0.02, 0.10)
        self.assertGreater((abs(t.r - t.r_dc_m) <= 1.0).mean(), 0.80)

    def test_brunnen_ft2(self) -> None:
        t = self.d[self.d.art == "brunnen"]
        self.assertGreater(len(t), 200)
        self._pruefe(t, 0.01, 0.03)
        self.assertGreater((abs(t.r - t.r_dc_m) <= 1.0).mean(), 0.95)

    def test_ausfuehrungsplanung_mehrschichtig(self) -> None:
        """15 BMK, KHÔNG dùng để suy công thức."""
        t = self.d[self.d.quelle == "AP"]
        self.assertGreaterEqual(len(t), 13)
        self._pruefe(t, 0.08, 0.20)

    def test_kein_trend_mit_der_absenkung(self) -> None:
        """Repo cũ: +45 % khi s nhỏ, −36 % khi s lớn. Trung vị từng nhóm s phải nằm trong ±5 %.

        Dưới 0,20 m DC tính cao hơn tới 30 % (R in ra 5 m) mà chưa rõ vì sao; các đoạn đó bị đèn vàng
        ("Wasserstand weniger als 0,20 m über dem Absenkziel") nên được tách khỏi phép thử xu thế.
        """
        t = self.d[(self.d.quelle == "FT2") & (self.d.art == "rinne")].copy()
        t["s"] = t.aushubtiefe_m + t.sicherheitsabstand_m - t.gw_m_ugok
        t = t[t.s >= 0.20]
        for _, g in t.groupby(pd.qcut(t.s, 5), observed=True):
            self.assertLess(abs(np.median(g.fehler)), 0.05)

    def test_summe(self) -> None:
        for art in ("rinne", "brunnen"):
            t = self.d[self.d.art == art]
            self.assertAlmostEqual(t.q.sum() / t.q_dc_ls.sum(), 1.0, delta=0.03)


if __name__ == "__main__":
    unittest.main()
