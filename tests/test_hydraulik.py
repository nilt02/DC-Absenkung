"""Lõi thuỷ lực: các tính chất cơ bản và bốn PDF DC-Absenkung."""

from __future__ import annotations

import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from dc_absenkung.hydraulik import (  # noqa: E402
    FAKTOR_ABSENKPHASE,
    berechne_mehrbrunnenanlage,
    berechne_reichweite,
    berechne_sickerschlitz,
    brunnen_in_zwei_reihen,
    instationaer,
    kf_der_rinnenschicht,
    klassifiziere_abschnitt,
    stirnzufluss_ls,
    wirklaenge,
)


class TestSickerschlitz(unittest.TestCase):
    def test_pdf_dc_absenkung(self) -> None:
        """Bốn PDF in từ DC-Absenkung (đầu vào đọc từ chính PDF/model): Q và mực nước tim lệch ≤ 2 %."""
        faelle = [
            # (tên, x, sâu hào, GW, k, Stauer, số rãnh, đáy rãnh, nhiều hào?, Q PDF, R PDF, tim PDF)
            ("Sch_467", 123.16, 1.8, 1.00, 2e-4, 20.0, 2, 3.0, True, 20.70, 37, 2.56),
            ("Sch_469", 60.39, 1.8, 1.00, 2e-4, 20.0, 2, 2.8, True, 9.86, 36, 2.40),
            ("fid_462", 430.31, 1.8, 1.00, 2e-4, 20.0, 2, 2.8, False, 69.33, 36, 2.31),
        ]
        for name, x, t, gw, k, st, n, tr, mehr, q, r, mitte in faelle:
            with self.subTest(name):
                e = berechne_sickerschlitz(laenge_m=x, aushubtiefe_m=t, gw_m_ugok=gw, kf_ms=k, stauer_m_ugok=st,
                                           n_rinnen=n, rinnentiefe_m=tr, dc_einschritt=mehr)
                self.assertAlmostEqual(e.q_ls / q, 1.0, delta=0.02)
                self.assertAlmostEqual(e.reichweite_m, r, delta=1.0)
                self.assertAlmostEqual(e.wasserstand_mitte_m_ugok, mitte, delta=0.05)

    def test_eine_rinne_he5_whb_0303(self) -> None:
        """Ausführungsplanung: một rãnh ở tim hào, khống chế ở góc đáy; PDF: Q 2,30, R 13, rãnh 2,34 m."""
        e = berechne_sickerschlitz(laenge_m=91.9, aushubtiefe_m=1.8, gw_m_ugok=0.89, kf_ms=3.8e-5, stauer_m_ugok=50.0,
                                   n_rinnen=1, randabstand_m=0.35, rinnentiefe_m=2.5)
        self.assertAlmostEqual(e.wasserstand_rinne_m_ugok, 2.34, delta=0.01)
        self.assertAlmostEqual(e.reichweite_m, 13, delta=1.0)
        self.assertAlmostEqual(e.q_ls / 2.30, 1.0, delta=0.08)  # 15 BMK: trung vị 4 %, DC thấp hơn có hệ thống
        self.assertTrue(e.absenkziel_erreicht)

    def test_wirklaenge_ist_mindestens_3h(self) -> None:
        self.assertEqual(wirklaenge(1.0, 2e-4, 19.0), 57.0)
        self.assertAlmostEqual(wirklaenge(3.0, 1e-2, 5.0), 1500 * 3.0 * 0.1)

    def test_q_fast_unabhaengig_vom_stauer(self) -> None:
        """Khi 3H > R: Q ≈ 0,5·k·s·x ⇒ đổi Stauer 20 → 40 m chỉ đổi Q vài phần trăm."""
        a = berechne_sickerschlitz(laenge_m=100, aushubtiefe_m=1.8, gw_m_ugok=1.0, kf_ms=2e-4, stauer_m_ugok=20)
        b = berechne_sickerschlitz(laenge_m=100, aushubtiefe_m=1.8, gw_m_ugok=1.0, kf_ms=2e-4, stauer_m_ugok=40)
        self.assertAlmostEqual(a.q_ls / b.q_ls, 1.0, delta=0.05)

    def test_sichere_seite_und_trocken(self) -> None:
        e = berechne_sickerschlitz(laenge_m=100, aushubtiefe_m=1.8, gw_m_ugok=1.0, kf_ms=2e-4, rinnenabstand_m=13.75,
                                   randabstand_m=2.9)
        self.assertGreater(e.q_sicher_ls, e.q_ls)
        self.assertGreaterEqual(e.wasserstand_rand_m_ugok, e.absenkziel_m_ugok - 1e-3)
        t = berechne_sickerschlitz(laenge_m=100, aushubtiefe_m=1.8, gw_m_ugok=2.5, kf_ms=2e-4)
        self.assertEqual(t.q_ls, 0.0)

    def test_rinne_zu_flach_wird_gemeldet(self) -> None:
        e = berechne_sickerschlitz(laenge_m=100, aushubtiefe_m=1.8, gw_m_ugok=0.2, kf_ms=2e-4, rinnentiefe_m=2.4)
        self.assertTrue(any("Rinne zu flach" in w for w in e.warnungen))
        self.assertFalse(e.absenkziel_erreicht)

    def test_gespannt_stetig(self) -> None:
        """Nóc tầng chứa đúng bằng GW thì có áp và không áp trùng nhau."""
        kw = dict(laenge_m=100, aushubtiefe_m=1.8, gw_m_ugok=1.0, kf_ms=2e-4, stauer_m_ugok=20)
        self.assertAlmostEqual(berechne_sickerschlitz(**kw).q_ls,
                               berechne_sickerschlitz(**kw, aquifer_ok_m_ugok=1.0 + 1e-9).q_ls, places=6)


class TestBrunnen(unittest.TestCase):
    def test_konverter_ried(self) -> None:
        """Konverter SH-9-2 Ried, Trafostand: DC 8,77 l/s giữ / 12,06 l/s hạ, R 180 m (Sichardt) và 7,11 / 293 m (Weyrauch)."""
        xy = brunnen_in_zwei_reihen(45.5, 0.0, 2)  # chỉ để có định dạng; dưới đây dùng toạ độ thật
        self.assertEqual(len(xy), 2)
        rand = [(-1.0 + 47.5 * i / 9, -1.0) for i in range(10)] + [(-1.0 + 47.5 * i / 9, 25.5) for i in range(10)]
        sohle = (1.73, 1.73, 43.77, 22.77)
        for r, q in ((None, 7.11), (3000 * 1.6 * math.sqrt(1.4e-3), 8.77)):
            e = berechne_mehrbrunnenanlage(brunnen_xy=rand, sohle=sohle, brunnentiefe_m=4.0, aushubtiefe_m=3.0,
                                           gw_m_ugok=1.9, kf_ms=1.4e-3, reichweite_m=r)
            self.assertAlmostEqual(e.q_halten_ls / q, 1.0, delta=0.15)
            self.assertAlmostEqual(e.q_absenken_ls / e.q_halten_ls, FAKTOR_ABSENKPHASE)

    def test_brunnen_zu_flach(self) -> None:
        with self.assertRaises(ValueError):
            berechne_mehrbrunnenanlage(brunnen_xy=[(0, 0), (10, 0)], sohle=(1, 1, 9, 9), brunnentiefe_m=3.0,
                                       aushubtiefe_m=2.8, gw_m_ugok=1.0, kf_ms=2e-4)


class TestHilfsfunktionen(unittest.TestCase):
    def test_reichweite(self) -> None:
        self.assertAlmostEqual(berechne_reichweite(1.0, 1e-4), 15.0)
        self.assertAlmostEqual(berechne_reichweite(1.0, 1e-4, modus="brunnen"), 30.0)

    def test_klassifizierung(self) -> None:
        self.assertEqual(klassifiziere_abschnitt(2.4, 1.8)[0], "trocken")
        self.assertEqual(klassifiziere_abschnitt(2.2, 1.8)[0], "berechnen")
        self.assertEqual(klassifiziere_abschnitt(None, 1.8)[0], "unbekannt")

    def test_rinnenschicht(self) -> None:
        s = [(0.0, 1.0, 1e-6), (1.0, 2.5, 3.8e-5), (2.5, 29.0, 1.3e-3)]
        self.assertEqual(kf_der_rinnenschicht(s, 2.5), 3.8e-5)  # đúng ranh giới ⇒ lớp trên, như DC
        self.assertEqual(kf_der_rinnenschicht(s, 2.6), 1.3e-3)

    def test_instationaer(self) -> None:
        q1, v1, r1 = instationaer(2.0, 3.8e-3, 0.2, 1.0)
        q30, v30, r30 = instationaer(2.0, 3.8e-3, 0.2, 30.0)
        self.assertAlmostEqual(q1 / q30, math.sqrt(30), places=6)
        self.assertGreater(r30, r1)
        self.assertGreater(v30, v1)

    def test_stirnzufluss_positiv(self) -> None:
        self.assertGreater(stirnzufluss_ls(1.0, 19.0, 2e-4, 7.0), 0.0)


if __name__ == "__main__":
    unittest.main()
