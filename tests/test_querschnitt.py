"""Mặt cắt số so với nghiệm chính xác và với tính đối xứng/đơn điệu vật lý."""

from __future__ import annotations

import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from dc_absenkung.querschnitt import (  # noqa: E402
    k_aequivalent,
    loese_querschnitt,
    pruefe_schichtwechsel,
)


class TestQuerschnitt(unittest.TestCase):
    def test_charny_damm(self) -> None:
        """Rãnh hoàn chỉnh (tới Stauer): q = k·(H² − h²)/L cho cả hai phía, chính xác kể cả mặt thấm rỉ."""
        for h1, h2, l, tol in ((10.0, 7.0, 50.0, 0.01), (10.0, 5.0, 20.0, 0.02), (10.0, 2.0, 10.0, 0.03)):
            e = loese_querschnitt(
                schichten=[(0.0, 12.0, 1e-4)], gw_m_ugok=12.0 - h1, stauer_m_ugok=12.0,
                entnahmetiefe_m=12.0, wasserstand_entnahme_m_ugok=12.0 - h2, randabstand_m=l,
            )
            exakt = 1e-4 * (h1**2 - h2**2) / l * 1000.0
            self.assertTrue(e.konvergiert)
            self.assertLess(e.bilanzfehler, 1e-3)
            self.assertAlmostEqual(e.q_ls / exakt, 1.0, delta=tol)

    def test_brunnen_vollkommen(self) -> None:
        """Giếng hoàn chỉnh: Q = π·k·(H² − h²)/ln(R/r)."""
        e = loese_querschnitt(
            schichten=[(0.0, 10.0, 2e-4)], gw_m_ugok=1.0, stauer_m_ugok=10.0, entnahmetiefe_m=10.0,
            wasserstand_entnahme_m_ugok=4.0, randabstand_m=100.0, breite_m=0.6, achsensymmetrisch=True,
        )
        exakt = math.pi * 2e-4 * (9.0**2 - 6.0**2) / math.log(100.3 / 0.3) * 1000.0
        self.assertAlmostEqual(e.q_ls / exakt, 1.0, delta=0.02)

    def test_durchlaessige_schicht_unter_der_rinne(self) -> None:
        """Lớp thấm mạnh dưới rãnh phải làm Q tăng nhiều lần — chính điều DC-Absenkung bỏ qua."""
        arg = dict(gw_m_ugok=0.89, stauer_m_ugok=29.0, entnahmetiefe_m=2.5,
                   wasserstand_entnahme_m_ugok=2.34, randabstand_m=84.0)
        homogen = loese_querschnitt(schichten=[(0.0, 29.0, 3.8e-5)], **arg)
        wirklich = loese_querschnitt(schichten=[(0.0, 1.0, 1e-6), (1.0, 2.5, 3.8e-5), (2.5, 29.0, 1.3e-3)], **arg)
        self.assertGreater(wirklich.q_ls, 5.0 * homogen.q_ls)

    def test_schichtwechsel_fahne(self) -> None:
        s = [(0.0, 1.0, 1e-6), (1.0, 2.5, 3.8e-5), (2.5, 29.0, 1.3e-3)]
        self.assertTrue(pruefe_schichtwechsel(s, 2.5).auffaellig)
        self.assertFalse(pruefe_schichtwechsel(s, 2.6).auffaellig)  # rãnh đã nằm trong lớp thấm mạnh
        self.assertFalse(pruefe_schichtwechsel([(0.0, 5.0, 2e-5), (5.0, 20.0, 1e-3)], 2.5).auffaellig)

    def test_luecke_wird_gemeldet(self) -> None:
        with self.assertRaises(ValueError):
            loese_querschnitt(schichten=[(0.0, 2.0, 1e-4), (3.0, 10.0, 1e-4)], gw_m_ugok=1.0, stauer_m_ugok=10.0,
                              entnahmetiefe_m=3.0, wasserstand_entnahme_m_ugok=2.5, randabstand_m=30.0)

    def test_k_aequivalent(self) -> None:
        self.assertAlmostEqual(k_aequivalent([(0, 2, 1e-4), (2, 4, 3e-4)], 1, 4), (1e-4 + 2 * 3e-4) / 3)


if __name__ == "__main__":
    unittest.main()
