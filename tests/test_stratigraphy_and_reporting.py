"""Unit & integration tests cho địa tầng, bẫy hậu tố, cờ kf và xuất báo cáo Excel/DOCX/MD."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
import openpyxl
import pandas as pd
from docx import Document

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from calc_wasserhaltung import build_demo_dataset, run_batch_calculation
from dc_absenkung.constants import ANNAHME_TIEFE_STAUER_M
from dc_absenkung.reporting import (
    collect_entwurf_warnings,
    export_docx_report,
    export_excel_report,
    export_markdown_report,
)
from dc_absenkung.stratigraphy import (
    build_baugrund_modell,
    load_grabenprofil_katalog,
    load_grabenprofil_overrides,
    load_petro_mapping,
    resolve_graben_geometrie,
    select_kf_for_stations,
)


class TestStratigraphyAndReporting(unittest.TestCase):
    def setUp(self) -> None:
        self.katalog = load_grabenprofil_katalog()
        self.overrides = load_grabenprofil_overrides()
        self.mapping = load_petro_mapping()

    def test_suffix_trap_hdd_vs_kp(self) -> None:
        g_hdd = resolve_graben_geometrie("WH_2S_HDD_ANGL_5,4m", self.katalog, self.overrides)
        self.assertEqual(g_hdd.canonical, "WH_2S_HDD_ANGL_5,4m")
        self.assertAlmostEqual(g_hdd.achsabstand_m or 0.0, 5.4, places=2)
        self.assertAlmostEqual(g_hdd.grabentiefe_m or 0.0, 1.80, places=2)

        g_kp = resolve_graben_geometrie("WH_2S_KP_ALL_3m", self.katalog, self.overrides)
        self.assertEqual(g_kp.canonical, "WH_2S_KP_ALL_3,0m")
        self.assertAlmostEqual(g_kp.grabentiefe_m or 0.0, 3.0, places=2)

    def test_kf_strict_blocks_out_of_range_beyer(self) -> None:
        kf_df = pd.DataFrame([
            {"station_id": "S1", "probename": "P_BAD", "u": 28.0, "d10_mm": 0.02, "kf_beyer": 5e-6, "kf_hazen": np.nan, "kf_durchlaessigkeitsversuch": np.nan},
        ])
        kf_val, src, _, warns = select_kf_for_stations(["S1"], kf_df, strict_korn=True)
        self.assertEqual(src, "annahme_2e-4")
        self.assertTrue(any("Gültigkeitsbereich" in w for w in warns))

        kf_f, src_f, _, _ = select_kf_for_stations(["S1"], kf_df, feld_kf_ms=1.2e-4, strict_korn=True)
        self.assertEqual(src_f, "feldversuch")
        self.assertAlmostEqual(kf_f, 1.2e-4)

    def test_stauer_and_deckschicht_detection(self) -> None:
        _, schichten, kf_korn = build_demo_dataset()
        m1 = build_baugrund_modell(["P09-DEMO-BK-0001"], schichten, kf_korn, self.mapping)
        self.assertEqual(m1.src_schichtung, "bohrung")
        self.assertAlmostEqual(m1.tiefe_stauer_m_ugok, 12.0)
        self.assertFalse(m1.deckschicht_vorhanden)

        m2 = build_baugrund_modell(["P09-DEMO-BK-0002"], schichten, kf_korn, self.mapping)
        self.assertEqual(m2.src_schichtung, "annahme_20m")
        self.assertGreaterEqual(m2.tiefe_stauer_m_ugok, ANNAHME_TIEFE_STAUER_M)

        m3 = build_baugrund_modell(["P09-DEMO-BK-0003"], schichten, kf_korn, self.mapping)
        self.assertTrue(m3.deckschicht_vorhanden)
        self.assertAlmostEqual(m3.aquifer_ok_m_ugok or 0.0, 4.5)
        self.assertAlmostEqual(m3.tiefe_stauer_m_ugok, 14.0)

    def test_end_to_end_batch_and_exports(self) -> None:
        trassen, schichten, kf_korn = build_demo_dataset()
        res_df = run_batch_calculation(
            trassen, schichten, kf_korn, self.katalog, self.overrides, self.mapping,
            querschnitt=True,
        )
        self.assertEqual(len(res_df), 6)
        r304 = res_df[res_df["fid"] == "304"].iloc[0]
        self.assertEqual(r304["situation_gw"], "gespannt")
        self.assertFalse(r304["upl_ok"])

        r303 = res_df[res_df["fid"] == "303"].iloc[0]
        self.assertEqual(r303["status_berechnet"], "trocken")
        self.assertEqual(r303["q_calc_ls"], 0.0)

        entw = collect_entwurf_warnings()
        self.assertTrue(len(entw) > 0)

        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            p_xlsx = export_excel_report(res_df, td_p / "out.xlsx", entwurf_warnings=entw)
            p_docx = export_docx_report(res_df, td_p / "out.docx", entwurf_warnings=entw)
            p_md = export_markdown_report(res_df, td_p / "out.md", entwurf_warnings=entw)

            self.assertTrue(p_xlsx.exists() and p_xlsx.stat().st_size > 5000)
            self.assertTrue(p_docx.exists() and p_docx.stat().st_size > 5000)
            self.assertTrue(p_md.exists() and "ENTWURF" in p_md.read_text(encoding="utf-8"))

            wb = openpyxl.load_workbook(p_xlsx)
            self.assertEqual(
                wb.sheetnames,
                ["Übersicht", "Ergebnis", "Hinweise", "Datenstufen", "Vergleich DC"],
            )
            doc = Document(p_docx)
            self.assertGreaterEqual(len(doc.tables), 3)
            text = " ".join(p.text for p in doc.paragraphs)
            self.assertIn("Verfahren", text)
            self.assertNotRegex(text + p_md.read_text(encoding="utf-8"), "[ăơưđạảấầẩậắằặẹẻếềệịọỏốồổộớờởợụủứừửựỳỵỷ]")


if __name__ == "__main__":
    unittest.main()
