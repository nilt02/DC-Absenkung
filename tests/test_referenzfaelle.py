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
