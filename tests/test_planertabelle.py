"""Bảng Planer theo BMK: đọc hai bố cục, tái lập Q của đội, cờ lỗi số liệu.

Bảng thử dựng tại chỗ theo bố cục thật (``20261117_RML_gbm_HE5_022_026_030_Berechnung_Wassermenge.xlsx``:
dòng tiêu đề 4, nhóm lớp ở dòng 3, cột kết quả gộp từ dòng 2; ``HE5_015_016_017``: dòng tiêu đề 3, không
có cột kết quả). Số của BMK lấy từ bảng thật và model DC tương ứng.
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

import openpyxl

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from dc_absenkung.dba import DcModell, Rinne, Schicht  # noqa: E402
from dc_absenkung.planertabelle import (  # noqa: E402
    lese_planertabelle,
    pruefe_kf_plausibel,
    pruefe_zeile,
    stauer_aus_schichten,
)
from dc_absenkung.stratigraphy import load_grabenprofil_katalog, load_grabenprofil_modelle  # noqa: E402

SCHICHT_KOPF = ["Geologie", "von [m u. GOK]", "bis [m u. GOK]", "kf [m/s] - Median", "kf [m/s] - Mittelwert",
                "10%-Percentile", "90%-Percentile"]
ERGEBNIS = ["Berechnung notwendig?", "Anmerkung zur Berechnung", "Drainagentiefe \n[m]", "Durchmesser \n[m]",
            "Entnahmemenge \nGesamt [l/s]", "Entnahmemenge \nje m [l/s]", "Reichweite [m]"]

# bmk, profil, Länge, Sohle, HGW5, MGW, Schichten (Geologie, von, bis, Median, Mittel, p10, p90), Ergebnis
FAELLE = [
    ("HE5-WHB-0302", "WH_2S_RG_OBW", 48.5, 1.8, 0.85, 1.43,
     [("Ton/Schluff", 0, 1, 1.1e-6, 9.4e-7, 2.0e-7, 4.0e-5), ("Sand (83 %)", 1, 2.5, 3.9e-5, 3.5e-5, 4.0e-6, 2.0e-4),
      ("Sand (95 %)", 2.5, 29, 1.2e-3, 1.3e-3, 4.0e-4, 2.2e-3)],
     ["ja", "Berechnete Wassermenge je Kabelgraben", 2.5, 0.1, 1.22, 0.0252, 14]),
    ("HE5-WHB-0264", "WH_2S_HDD_ANGL_5,4m", 63.8, 1.8, 2.57, 3.45,
     [("T/U 50 % / Sand 50 %", 0, 1, 3.5e-6, 3.0e-6, 2.8e-7, 4.8e-5), ("Sand (87 %)", 1, 13.5, 1.1e-3, 8.1e-4, 3.2e-4, 2.0e-3),
      ("Sand (100 %)", 13.5, 14, 8.8e-4, 8.8e-8, 3.0e-4, 1.5e-3)],
     ["nein", "Trocken:Wasserstand unter dem Absenkungsziel", "-", "-", "-", "-", "-"]),
    ("HE5-WHB-0188", "WH_2S_RG_OBW", 77.6, 1.8, 1.19, 1.9,
     [("Ton/Schluff (90 %)", 0, 2.5, 6e-7, 5.5e-7, 1e-7, 4e-6), ("Sand 75 %", 2.5, 8, 1e-3, 1.2e-3, 3e-4, 2e-3),
      ("Fels 85%", 8.5, 25, 1e-5, 9.9e-6, 1e-6, 5e-5)],
     [None] * 7),
]


def _baue_tabelle(pfad: Path, *, mit_ergebnis: bool) -> None:
    wb = openpyxl.Workbook()
    ws = wb.active
    kopf = ["bmk", "abschnitt", "sektion", "art", "wh_profil", "Länge", "Länge + Tiefe", "Sohlentiefe",
            "HGW5 [m u. GOK]", "MGW [m u. GOK]"]
    lage = len(kopf)
    kopf += SCHICHT_KOPF * 3
    versatz = 0 if mit_ergebnis else -1  # bố cục thứ hai: tiêu đề ở dòng 3
    oben, gruppe, zeile_kopf = 2 + versatz, 3 + versatz, 4 + versatz
    ws.cell(oben, 1, "Wasserhaltungsabschnitt")
    for i in range(3):
        ws.cell(gruppe, lage + 1 + 7 * i, f"Schicht {i + 1}")
    if mit_ergebnis:
        for j, t in enumerate(ERGEBNIS, len(kopf) + 1):
            ws.cell(oben, j, t)
    for j, t in enumerate(kopf, 1):
        ws.cell(zeile_kopf, j, t)
    for i, (bmk, prof, laenge, sohle, hgw5, mgw, schichten, erg) in enumerate(FAELLE, zeile_kopf + 1):
        werte = [bmk, "HE5", "HE5-026", "Kabelgraben", prof, laenge, laenge + 3.6, sohle, hgw5, mgw]
        for s in schichten:
            werte += list(s)
        werte += ["-"] * (len(kopf) - len(werte))
        if mit_ergebnis:
            werte += erg
        for j, v in enumerate(werte, 1):
            ws.cell(i, j, v)
    wb.save(pfad)


def _dc_modell_0302() -> DcModell:
    """Số của ``HE5-WHB-0302_OBW.dba`` (Ausführungsplanung): Stauer 50 m, rãnh 2,5 m ở tim hào."""
    return DcModell(
        version=1, gw_m_ugok=0.85, stauer_m_ugok=50.0, speicherkoeffizient=0.2, sicherheitsabstand_m=0.5,
        rinne=Rinne("einzel", 0.0, 2.5, 0.1, 0.0, 0.0, 0.0, 0.0, 48.5),
        schichten=[Schicht("T/U", 1.0, 9.4e-7), Schicht("S", 2.5, 3.5e-5), Schicht("S", 29.0, 1.3e-3)],
    )


class TestPlanertabelle(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = tempfile.TemporaryDirectory()
        cls.mit, cls.ohne = Path(cls.tmp.name) / "mit.xlsx", Path(cls.tmp.name) / "ohne.xlsx"
        _baue_tabelle(cls.mit, mit_ergebnis=True)
        _baue_tabelle(cls.ohne, mit_ergebnis=False)
        cls.kat, cls.prof = load_grabenprofil_katalog(), load_grabenprofil_modelle()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.tmp.cleanup()

    def test_lesen_beide_layouts(self) -> None:
        a, b = lese_planertabelle(self.mit), lese_planertabelle(self.ohne)
        self.assertEqual([z.bmk for z in a], [f[0] for f in FAELLE])
        self.assertEqual([z.bmk for z in b], [f[0] for f in FAELLE])
        z = a[0]
        self.assertEqual((z.laenge_m, z.sohlentiefe_m, z.hgw5_m_ugok, z.mgw_m_ugok), (48.5, 1.8, 0.85, 1.43))
        self.assertEqual((z.drainagentiefe_m, z.q_ls, z.reichweite_m), (2.5, 1.22, 14.0))
        self.assertEqual([(s.von_m, s.bis_m, s.kf_mittel) for s in z.schichten],
                         [(0, 1, 9.4e-7), (1, 2.5, 3.5e-5), (2.5, 29, 1.3e-3)])
        self.assertIsNone(a[1].q_ls)  # „-“
        self.assertIsNone(b[0].q_ls)  # không có cột kết quả

    def test_q_der_tabelle_mit_dc_modell(self) -> None:
        z = lese_planertabelle(self.mit)[0]
        r = pruefe_zeile(z, katalog=self.kat, modelle=self.prof, dc_modell=_dc_modell_0302(), querschnitt=False)
        self.assertEqual(r["stauer_quelle"], "DC-Modell")
        self.assertAlmostEqual(r["q_calc_ls"] / 1.22, 1.0, delta=0.08)
        self.assertAlmostEqual(r["r_calc_m"], 14.0, delta=1.0)
        self.assertEqual(r["rinnentiefe_erf_m"], 2.5)  # đội cũng chọn 2,5 m
        self.assertEqual(r["ampel"], "rot")
        self.assertIn("37-mal durchlässigere Schicht", r["warnungen"])
        self.assertGreater(r["q_kf90_ls"], r["q_calc_ls"])
        self.assertAlmostEqual(r["v_mgw_m3d"], r["q_mgw_ls"] * 86.4)

    def test_querschnitt_zeigt_den_fehlenden_zustrom(self) -> None:
        z = lese_planertabelle(self.mit)[0]
        r = pruefe_zeile(z, katalog=self.kat, modelle=self.prof, dc_modell=_dc_modell_0302())
        self.assertGreater(r["q_2d_aniso_ls"], 2.0 * r["q_calc_ls"])

    def test_details_liefern_kurven_ohne_zahlen_zu_aendern(self) -> None:
        """``details`` + ``querschnitte`` cho phép vẽ Querprofil mà không tính lại; số trong dòng kết quả không đổi."""
        z = lese_planertabelle(self.mit)[0]
        ohne = pruefe_zeile(z, katalog=self.kat, modelle=self.prof, dc_modell=_dc_modell_0302())
        d: dict = {}
        mit = pruefe_zeile(z, katalog=self.kat, modelle=self.prof, dc_modell=_dc_modell_0302(), details=d)
        for k in ("q_calc_ls", "q_2d_ls", "q_2d_aniso_ls", "r_calc_m", "ampel", "warnungen"):
            self.assertEqual(mit[k], ohne[k], k)
        self.assertEqual((d["stauer_m_ugok"], d["stauer_quelle"], d["rinnentiefe_m"]), (50.0, "DC-Modell", 2.5))
        self.assertEqual(d["geom"].rinnentiefe_m, 2.5)
        self.assertEqual(d["schichten"][-1][1], 29.0)
        qs = d["ergebnis"].querschnitte
        self.assertEqual([n for n, _q in qs], ["isotrop", "kh/kv = 10"])
        iso = qs[0][1]
        self.assertAlmostEqual(z.laenge_m * iso.q_ls, mit["q_2d_ls"], places=9)
        self.assertTrue((iso.x_m[1:] > iso.x_m[:-1]).all())
        self.assertTrue(((iso.wasserstand_m_ugok >= z.hgw5_m_ugok - 1e-6) & (iso.wasserstand_m_ugok <= 2.5 + 1e-6)).all())
        # Không chạy mặt cắt số ⇒ không có đường hạ.
        d2: dict = {}
        pruefe_zeile(z, katalog=self.kat, modelle=self.prof, dc_modell=_dc_modell_0302(), querschnitt=False, details=d2)
        self.assertEqual(d2["ergebnis"].querschnitte, [])

    def test_trocken_und_kf_tippfehler(self) -> None:
        z = lese_planertabelle(self.mit)[1]
        r = pruefe_zeile(z, katalog=self.kat, modelle=self.prof, querschnitt=False)
        self.assertEqual((r["status_berechnet"], r["q_calc_ls"]), ("trocken", 0.0))
        self.assertEqual(r["ampel"], "gelb")
        self.assertIn("Mittelwert 8.8e-08", r["warnungen"])
        self.assertEqual(len(pruefe_kf_plausibel(z)), 1)

    def test_luecke_im_untergrundmodell_wird_nicht_gerechnet(self) -> None:
        z = lese_planertabelle(self.mit)[2]
        r = pruefe_zeile(z, katalog=self.kat, modelle=self.prof, querschnitt=False)
        self.assertEqual((r["status_berechnet"], r["ampel"]), ("unbekannt", "grau"))
        self.assertIn("nicht lückenlos", r["warnungen"])

    def test_auftrieb_mit_und_ohne_entspannung(self) -> None:
        """HE5-WHB-0154: Ton 0–2,5 m über Sand, HGW5 1,15 m, Sohle 1,8 m ⇒ ohne Wasserhaltung μ > 1."""
        from dataclasses import replace

        from dc_absenkung.abschnitt import berechne_abschnitt
        from dc_absenkung.stratigraphy import resolve_graben_geometrie

        geom = resolve_graben_geometrie("WH_2S_RG_OBW", self.kat, None, self.prof, stand="AP")
        sch = [(0.0, 2.5, 5.3e-7), (2.5, 20.0, 1.4e-3)]

        def rechne(tiefe: float):
            return berechne_abschnitt(replace(geom, rinnentiefe_m=tiefe), laenge_m=197.4, gw_m_ugok=1.15,
                                      schichten=sch, stauer_m_ugok=20.0, aquifer_ok_m_ugok=2.5,
                                      querschnitt=False, stand="AP")

        im_sand = rechne(2.6)
        self.assertGreater(im_sand.upl_mu, 1.0)
        self.assertEqual(im_sand.ampel, "gelb")
        self.assertTrue(any("vor Erreichen der Aushubtiefe" in h for h in im_sand.hinweise))
        im_ton = rechne(2.4)
        self.assertEqual(im_ton.ampel, "rot")
        self.assertTrue(any(h.startswith("Auftrieb NICHT") for h in im_ton.hinweise))

    def test_stauer_regel(self) -> None:
        self.assertEqual(stauer_aus_schichten([(0, 1, 1e-6), (1, 10, 1e-3)])[:2], (20.0, "Annahme"))
        self.assertEqual(stauer_aus_schichten([(0, 1, 1e-6), (1, 29, 1e-3)])[0], 29.0)
        st, quelle, sch = stauer_aus_schichten([(0, 1, 5e-7), (1, 8, 1e-3), (8, 25, 3e-7)])
        self.assertEqual((st, quelle, len(sch)), (8, "Basisschicht des Untergrundmodells", 2))
        self.assertEqual(stauer_aus_schichten([(0, 5, 5e-7), (5, 9, 4e-7)])[1], "Annahme")


if __name__ == "__main__":
    unittest.main()
