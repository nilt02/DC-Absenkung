"""Unit & regression tests cho module thuỷ lực (dc_absenkung.hydraulik)."""

from __future__ import annotations

import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from dc_absenkung.constants import REICHWEITE_C_BRUNNEN, REICHWEITE_C_SICKERSCHLITZ
from dc_absenkung.hydraulik import (
    berechne_brunnen_herth_arndts,
    berechne_horizontaldrainage_chapman,
    berechne_reichweite,
    berechne_superposition_brunnenreihe,
    klassifiziere_abschnitt,
    loese_2d_querschnitt_fdm,
)


class TestHydraulik(unittest.TestCase):
    def test_reichweite_1500_vs_3000(self) -> None:
        s, k = 2.0, 2.0e-4
        r_schlitz = berechne_reichweite(s, k, modus="sickerschlitz")
        r_brunnen = berechne_reichweite(s, k, modus="brunnen")
        self.assertAlmostEqual(r_schlitz, REICHWEITE_C_SICKERSCHLITZ * s * math.sqrt(k), places=4)
        self.assertAlmostEqual(r_brunnen, REICHWEITE_C_BRUNNEN * s * math.sqrt(k), places=4)
        self.assertAlmostEqual(r_brunnen / r_schlitz, 2.0, places=4)

    def test_benchmark_sch_467(self) -> None:
        """Đối chiếu hồ sơ thật Sch_467 (DC_Absenkung_Methodik.md §3)."""
        res = berechne_horizontaldrainage_chapman(
            laenge_m=123.16,
            abstand_schlitze_m=30.70,
            grabentiefe_m=1.80,
            wfa_m_ugok=1.00,
            kf_ms=2.0e-4,
            tiefe_stauer_m_ugok=20.00,
            drainage_tiefe_m=3.00,
            drainage_breite_m=0.10,
            drainage_abstand_zum_rand_m=0.70,
        )
        self.assertAlmostEqual(res.q_gesamt_ls, 20.70, delta=2.5)
        self.assertAlmostEqual(res.reichweite_m, 37.0, delta=4.0)
        self.assertAlmostEqual(res.wasserstand_mitte_m_ugok, 2.56, delta=0.15)
        self.assertAlmostEqual(res.wasserstand_rand_m_ugok, 2.87, delta=0.15)
        self.assertTrue(res.absenkziel_erfuellt)
        self.assertEqual(len(res.massgebende_punkte), 2)

    def test_drawdown_sensitivity_positive(self) -> None:
        r_low = berechne_horizontaldrainage_chapman(
            laenge_m=100.0, abstand_schlitze_m=10.0, grabentiefe_m=3.0,
            wfa_m_ugok=1.50, kf_ms=2.0e-4, drainage_tiefe_m=3.80,
        )
        r_high = berechne_horizontaldrainage_chapman(
            laenge_m=100.0, abstand_schlitze_m=10.0, grabentiefe_m=3.0,
            wfa_m_ugok=1.00, kf_ms=2.0e-4, drainage_tiefe_m=3.80,
        )
        self.assertGreater(r_high.q_gesamt_ls, r_low.q_gesamt_ls)
        self.assertGreater(r_high.reichweite_m, r_low.reichweite_m)

    def test_klassifiziere_abschnitt_din4124(self) -> None:
        st1, _ = klassifiziere_abschnitt(3.60, 3.00)
        st2, _ = klassifiziere_abschnitt(3.40, 3.00)
        st3, _ = klassifiziere_abschnitt(2.00, None)
        self.assertEqual(st1, "trocken")
        self.assertEqual(st2, "berechnen")
        self.assertEqual(st3, "kein_profil")

    def test_brunnen_frei_and_gespannt(self) -> None:
        b_frei = berechne_brunnen_herth_arndts(
            laenge_m=100.0, breite_m=6.0, grabentiefe_m=3.0,
            wfa_m_ugok=1.2, kf_ms=2.0e-4, tiefe_stauer_m_ugok=15.0,
            situation="frei",
        )
        b_gesp = berechne_brunnen_herth_arndts(
            laenge_m=100.0, breite_m=6.0, grabentiefe_m=3.0,
            wfa_m_ugok=1.2, kf_ms=2.0e-4, tiefe_stauer_m_ugok=15.0,
            situation="gespannt", aquifer_maechtigkeit_m=10.0,
        )
        self.assertGreater(b_frei.q_gesamt_ls, 0.0)
        self.assertGreater(b_gesp.q_gesamt_ls, 0.0)
        self.assertGreaterEqual(b_frei.anzahl_brunnen_min, 2)
        self.assertLessEqual(b_frei.brunnenabstand_m, 25.0)

        s_arr = berechne_superposition_brunnenreihe(
            [(0.0, 0.0), (10.0, 0.0)],
            [0.005, 0.005],
            [(5.0, 0.0), (500.0, 0.0)],
            H_m=15.0,
            kf_ms=2.0e-4,
            reichweite_m=80.0,
            situation="frei",
        )
        self.assertGreater(s_arr[0], 0.0)
        self.assertEqual(s_arr[1], 0.0)

    def test_fdm_2d_querschnitt_multilayer(self) -> None:
        fdm = loese_2d_querschnitt_fdm(
            laenge_m=123.16,
            abstand_schlitze_m=30.70,
            grabentiefe_m=1.80,
            drainage_tiefe_m=3.00,
            wfa_m_ugok=1.00,
            tiefe_stauer_m_ugok=20.00,
            kf_ms=2.0e-4,
            reichweite_m=37.0,
            dx_m=0.5,
            dz_m=0.5,
        )
        self.assertGreater(fdm.q_gesamt_ls, 15.0)
        self.assertAlmostEqual(fdm.wasserstand_mitte_m_ugok, 2.56, delta=0.25)
        self.assertGreaterEqual(fdm.max_exit_gradient_sohle, 0.0)


if __name__ == "__main__":
    unittest.main()
