"""Mỗi test khoá một lỗi im lặng đã tìm thấy khi đánh giá ngày 14.12.2026 (đỏ ở bản af3a346)."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from calc_wasserhaltung import run_batch_calculation  # noqa: E402
from dc_absenkung.stratigraphy import (  # noqa: E402
    build_baugrund_modell,
    load_grabenprofil_katalog,
    load_grabenprofil_overrides,
    load_petro_mapping,
    resolve_graben_geometrie,
    select_kf_for_stations,
)


def _trasse(**kw) -> pd.DataFrame:
    z = dict(fid="1", sch="", wh_profil="WH_2S_RG_OBW", laenge_m=100.0, rechenwert_m=1.0, kf_gemessen_ms=np.nan,
             kf_verwendet_ms=2e-4, q_ls=np.nan, reichweite_m=np.nan, bohrung_stations=[], src_wasserstand="raster")
    return pd.DataFrame([{**z, **kw}])


class TestStilleFehler(unittest.TestCase):
    def setUp(self) -> None:
        self.kat, self.ovr, self.petro = load_grabenprofil_katalog(), load_grabenprofil_overrides(), load_petro_mapping()

    def _rechne(self, **kw) -> pd.Series:
        return run_batch_calculation(_trasse(**kw), None, None, self.kat, self.ovr, self.petro).iloc[0]

    def test_laborversuch_am_ton_ist_kein_kf_des_grundwasserleiters(self) -> None:
        """P09-Bis-BK-0004: 1,2e-10 (mẫu sét, phòng TN) được dùng thay 1,5e-4 ⇒ Q ≈ 0 mà không cảnh báo."""
        korn = pd.DataFrame([
            dict(station_id="S", probename="Ton", u=np.nan, d10_mm=np.nan, kf_beyer=np.nan, kf_hazen=np.nan,
                 kf_durchlaessigkeitsversuch=1.2e-10),
            dict(station_id="S", probename="Sand", u=3.0, d10_mm=0.12, kf_beyer=1.5e-4, kf_hazen=np.nan,
                 kf_durchlaessigkeitsversuch=np.nan),
        ])
        kf, quelle, _, warn = select_kf_for_stations(["S"], korn)
        self.assertAlmostEqual(kf, 1.5e-4)
        self.assertEqual(quelle, "koernung")
        self.assertTrue(any("Laborversuch" in w for w in warn))

    def test_unbekannter_spannungszustand_bleibt_unbekannt(self) -> None:
        """Không có hố khoan thì không được ghi "frei" như một kết quả đã kiểm."""
        z = self._rechne()
        self.assertEqual(z["situation_gw"], "unbekannt")
        self.assertIn("Spannungszustand", z["warnungen"])

    def test_rg_obw_geometrie_nach_modell(self) -> None:
        """RG_OBW sâu 1,80 m, đáy 2,20 m (136 model + bản vẽ); trước đây dùng 3,00 m ⇒ Q gấp đôi."""
        g = resolve_graben_geometrie("WH_2S_RG_OBW", self.kat, self.ovr)
        self.assertAlmostEqual(g.grabentiefe_m, 1.80)
        self.assertAlmostEqual(g.sohlbreite_m, 2.20)

    def test_hdd_angl_miete_ist_nicht_sohle(self) -> None:
        """4,30 m là bề rộng MIỆNG; đáy 0,70 m."""
        g = resolve_graben_geometrie("WH_2S_HDD_ANGL_5,0m", self.kat, self.ovr)
        self.assertAlmostEqual(g.sohlbreite_m, 0.70)

    def test_kp_all_wird_mit_brunnen_entwaessert(self) -> None:
        """KP_ALL: Spülfilter/Brunnen hai hàng, không phải rãnh thấm ngang."""
        z = self._rechne(wh_profil="WH_2S_KP_ALL_3,0m", rechenwert_m=1.5, laenge_m=45.0)
        self.assertIn("Brunnen", z["methode_calc"])

    def test_bohrung_ohne_grundwasserleiter_liefert_keinen_stauer(self) -> None:
        """Hố không gặp tầng chứa: đáy hố khoan không phải Stauer đã chứng minh."""
        s = pd.DataFrame([dict(station_id="S", ok_m_ugok=0.0, uk_m_ugok=6.0, petro="T(u2)", hauptanteil="Ton")])
        m = build_baugrund_modell(["S"], s, None, self.petro)
        self.assertNotEqual(m.src_schichtung, "bohrung")
        self.assertIsNone(m.aquifer_ok_m_ugok)

    def test_lueckenhafte_probenliste_ist_kein_bohrprofil(self) -> None:
        """Bảng mẫu bắt đầu ở 3 m và trống 4–8 m không phải cột địa tầng."""
        s = pd.DataFrame([
            dict(station_id="S", ok_m_ugok=3.0, uk_m_ugok=4.0, petro="mS", hauptanteil="Sand"),
            dict(station_id="S", ok_m_ugok=8.0, uk_m_ugok=12.0, petro="T(u2)", hauptanteil="Ton"),
        ])
        m = build_baugrund_modell(["S"], s, None, self.petro)
        self.assertEqual(m.src_schichtung, "interpoliert")

    def test_q_gegen_dc_absenkung(self) -> None:
        """Sch_467: 20,70 l/s trong PDF, chỉ từ GW, k, chiều dài và tên profil (bản cũ: phải nhờ ΔL Dachler).

        Thấp hơn PDF 4 %: lõi lặp mực nước tim tới hội tụ, còn DC chỉ lặp một vòng khi model có nhiều hào.
        """
        z = self._rechne(wh_profil="WH_2S_HDD_ANGL_5,0m", laenge_m=119.56, rechenwert_m=1.0)
        self.assertAlmostEqual(z["q_calc_ls"] / 20.70, 1.0, delta=0.05)
        self.assertGreater(z["q_sicher_ls"], 20.70)


if __name__ == "__main__":
    unittest.main()
