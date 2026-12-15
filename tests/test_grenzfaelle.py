"""Ca biên tìm được khi review 15.12.2026 (Gemini 4 Neon, đã tái hiện từng ca trước khi sửa)."""

from __future__ import annotations

import math
import sys
import unittest
from dataclasses import replace
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from dc_absenkung.abschnitt import berechne_abschnitt  # noqa: E402
from dc_absenkung.planertabelle import PlanerSchicht, PlanerZeile, _zahl, pruefe_zeile  # noqa: E402
from dc_absenkung.reporting import berichtstabellen  # noqa: E402
from dc_absenkung.stratigraphy import (  # noqa: E402
    load_grabenprofil_katalog,
    load_grabenprofil_modelle,
    resolve_graben_geometrie,
)


class TestGrenzfaelle(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.kat, cls.prof = load_grabenprofil_katalog(), load_grabenprofil_modelle()

    def geom(self, profil: str, stand: str = "FT2", **aendern):
        g = resolve_graben_geometrie(profil, self.kat, None, self.prof, stand=stand)
        return replace(g, **aendern) if aendern else g

    def test_rinne_unter_dem_stauer_bricht_nicht_ab(self) -> None:
        e = berechne_abschnitt(self.geom("WH_2S_RG_OBW", "AP", rinnentiefe_m=2.4), laenge_m=50, gw_m_ugok=1.0,
                               schichten=[(0, 2.2, 1e-4)], stauer_m_ugok=2.2, aquifer_ok_m_ugok=0.0, stand="AP")
        self.assertEqual(e.status, "berechnen")
        self.assertFalse(math.isnan(e.q_2d_ls))

    def test_brunnentiefe_gerundet_nicht_unter_den_stauer(self) -> None:
        e = berechne_abschnitt(self.geom("WH_2S_KP_ALL_3,0m"), laenge_m=30, gw_m_ugok=1.0,
                               schichten=[(0, 3.956, 1e-4)], stauer_m_ugok=3.956, aquifer_ok_m_ugok=0.0)
        self.assertLessEqual(e.entnahmetiefe_m, 3.956 + 1e-9)

    def test_brunnen_in_durchlaessigere_schicht_ist_rot(self) -> None:
        e = berechne_abschnitt(self.geom("WH_2S_KP_ALL_2,5m"), laenge_m=30, gw_m_ugok=1.0,
                               schichten=[(0, 4, 1e-5), (4, 20, 1e-3)], stauer_m_ugok=20, aquifer_ok_m_ugok=4.0,
                               querschnitt=False)
        self.assertEqual(e.ampel, "rot")
        self.assertTrue(any("100-mal durchlässigere Schicht" in h for h in e.hinweise))

    def test_rinne_zu_flach_nennt_den_noetigen_wasserstand(self) -> None:
        e = berechne_abschnitt(self.geom("WH_2S_RG_OBW", rinnentiefe_m=2.4), laenge_m=50, gw_m_ugok=0.2,
                               schichten=[(0, 20, 1e-4)], stauer_m_ugok=20, aquifer_ok_m_ugok=0.0, querschnitt=False)
        text = next(h for h in e.hinweise if h.startswith("Rinne zu flach"))
        noetig = float(text.split("Rinne ")[2].split(" m")[0])
        self.assertGreater(noetig, 2.4)

    def test_unvollstaendige_geometrie_ist_kein_profil(self) -> None:
        e = berechne_abschnitt(self.geom("WH_2S_RV_ANGL"), laenge_m=10, gw_m_ugok=1.0,
                               schichten=[(0, 20, 1e-4)], stauer_m_ugok=20)
        self.assertEqual((e.status, e.ampel), ("kein_profil", "grau"))

    def test_nan_wird_nicht_als_zahl_gelesen(self) -> None:
        for v in ("nan", "NaN", "inf", float("nan"), float("inf")):
            self.assertIsNone(_zahl(v))
        e = berechne_abschnitt(self.geom("WH_2S_RG_OBW"), laenge_m=50, gw_m_ugok=1.0, schichten=[(0, 20, 1e-4)],
                               stauer_m_ugok=20, aquifer_ok_m_ugok=math.nan, querschnitt=False)
        self.assertTrue(any(h.startswith("Spannungszustand unbekannt") for h in e.hinweise))

    def test_tabelle_null_aber_nachgerechnet_wasser(self) -> None:
        z = PlanerZeile(bmk="HE5-WHB-9999", excel_zeile=5, wh_profil="WH_2S_RG_OBW", laenge_m=50, sohlentiefe_m=1.8,
                        hgw5_m_ugok=1.0, schichten=[PlanerSchicht("Sand", 0, 20, kf_mittel=1e-4)], q_ls=0.0)
        r = pruefe_zeile(z, katalog=self.kat, modelle=self.prof, querschnitt=False)
        self.assertGreater(r["q_calc_ls"], 0)
        self.assertEqual(r["ampel"], "gelb")
        self.assertTrue(math.isnan(r["delta_q_pct"]))
        tab = berichtstabellen(pd.DataFrame([r]))  # trước: KeyError 'delta_q_pct'
        self.assertIn("Vergleich DC", tab)


if __name__ == "__main__":
    unittest.main()
