"""Unit tests cho kiểm tra an toàn địa kỹ thuật DIN/EC7 (dc_absenkung.geotechnik)."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from dc_absenkung.geotechnik import (
    nachweis_auftrieb_upl,
    nachweis_hydraulischer_grundbruch_hyd,
    pruefe_din4124_graben,
    pruefe_gespannt,
    pruefe_sichardt_eintrittsgradient,
)


class TestGeotechnik(unittest.TestCase):
    def test_paket5_gespannt_detection(self) -> None:
        g1 = pruefe_gespannt(wfa_m_ugok=1.20, aquifer_ok_m_ugok=4.50, deckschicht_vorhanden=True)
        self.assertEqual(g1.situation, "gespannt")
        self.assertAlmostEqual(g1.druckhoehe_ueber_aquifer_ok_m, 3.30, places=4)

        g2 = pruefe_gespannt(wfa_m_ugok=5.00, aquifer_ok_m_ugok=4.50, deckschicht_vorhanden=True)
        self.assertEqual(g2.situation, "frei")

    def test_auftrieb_upl_din1054(self) -> None:
        upl_fail = nachweis_auftrieb_upl(grabentiefe_m=3.0, wfa_m_ugok=1.2, aquifer_ok_m_ugok=4.5)
        self.assertTrue(upl_fail.anwendbar)
        self.assertFalse(upl_fail.nachweis_erfuellt)
        self.assertGreater(upl_fail.ausnutzungsgrad_mu, 1.0)
        self.assertGreater(upl_fail.erforderliche_entspannung_m, 0.70)

        upl_ok = nachweis_auftrieb_upl(grabentiefe_m=3.0, wfa_m_ugok=4.0, aquifer_ok_m_ugok=6.0)
        self.assertTrue(upl_ok.nachweis_erfuellt)
        self.assertLess(upl_ok.ausnutzungsgrad_mu, 1.0)
        self.assertEqual(upl_ok.erforderliche_entspannung_m, 0.0)

    def test_hyd_din1054(self) -> None:
        hyd_ok = nachweis_hydraulischer_grundbruch_hyd(i_vorhanden=0.30, unguenstiger_baugrund=False)
        self.assertTrue(hyd_ok.nachweis_erfuellt)

        hyd_fail = nachweis_hydraulischer_grundbruch_hyd(i_vorhanden=0.60, unguenstiger_baugrund=True)
        self.assertFalse(hyd_fail.nachweis_erfuellt)
        self.assertGreater(hyd_fail.ausnutzungsgrad_mu, 1.0)

    def test_sichardt_and_din4124(self) -> None:
        sp = pruefe_sichardt_eintrittsgradient(k_ms=2.0e-4, i_vorhanden=0.5)
        self.assertTrue(sp.erfuellt)

        d_ok = pruefe_din4124_graben(grabentiefe_m=3.0, boeschung_grad=45.0, lastfreier_streifen_m=2.0)
        self.assertTrue(d_ok.erfuellt)
        self.assertAlmostEqual(d_ok.mindest_absenkziel_m_ugok, 3.50, places=4)

        d_fail = pruefe_din4124_graben(grabentiefe_m=3.0, boeschung_grad=75.0, lastfreier_streifen_m=0.4)
        self.assertFalse(d_fail.erfuellt)
        self.assertEqual(len(d_fail.warnungen), 2)


if __name__ == "__main__":
    unittest.main()
