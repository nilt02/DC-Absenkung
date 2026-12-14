#!/usr/bin/env python
"""Tính toán thoát nước hố móng (Bauwasserhaltung) hàng loạt + xuất báo cáo QA & đối chiếu.

Giai đoạn E của repo DC-Absenkung (sau Giai đoạn A, B, B2 và D).

    # Chạy dry-run trên dữ liệu thật config/*.parquet (mặc định KHÔNG ghi file)
    python scripts/calc_wasserhaltung.py

    # Chạy thật và xuất Excel (.xlsx) + Word (.docx) + Markdown (.md) vào reports/
    python scripts/calc_wasserhaltung.py --apply

    # Chỉ lọc các đoạn hào sâu ~3 m (2,5 m – 3,5 m) và chạy kèm kiểm chứng 2D FDM
    python scripts/calc_wasserhaltung.py --apply --tiefe-min 2.5 --tiefe-max 3.5 --fdm

    # Chạy bộ dữ liệu mẫu kiểm chứng (Sch_467 + hào cáp 3 m + trường hợp gespannt)
    python scripts/calc_wasserhaltung.py --demo --fdm --apply
"""

from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from dc_absenkung.constants import CONFIG_DIR, REPORTS_DIR  # noqa: E402
from dc_absenkung.geotechnik import (  # noqa: E402
    nachweis_auftrieb_upl,
    nachweis_hydraulischer_grundbruch_hyd,
    pruefe_din4124_graben,
    pruefe_gespannt,
    pruefe_sichardt_eintrittsgradient,
)
from dc_absenkung.hydraulik import (  # noqa: E402
    berechne_brunnen_herth_arndts,
    berechne_horizontaldrainage_chapman,
    klassifiziere_abschnitt,
    loese_2d_querschnitt_fdm,
)
from dc_absenkung.reporting import (  # noqa: E402
    build_qa_tables,
    collect_entwurf_warnings,
    export_docx_report,
    export_excel_report,
    export_markdown_report,
)
from dc_absenkung.stratigraphy import (  # noqa: E402
    build_baugrund_modell,
    load_grabenprofil_katalog,
    load_grabenprofil_overrides,
    load_petro_mapping,
    resolve_graben_geometrie,
)
from dc_absenkung.utils import use_utf8_stdout  # noqa: E402

use_utf8_stdout()


def build_demo_dataset() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Tạo bộ dữ liệu mẫu gồm hồ sơ chuẩn Sch_467, hào cáp sâu 3 m và ca gespannt."""
    trassen = pd.DataFrame([
        {
            "fid": "467",
            "sch": "Sch_467",
            "wh_profil": "WH_2S_HDD_ANGL_5,0m",
            "laenge_m": 123.16,
            "rechenwert_m": 1.00,
            "kf_gemessen_ms": np.nan,
            "kf_verwendet_ms": 2.0e-4,
            "q_ls": 20.70,
            "reichweite_m": 37.0,
            "bohrung_stations": [],
            "src_wasserstand": "raster",
        },
        {
            "fid": "301",
            "sch": "Sch_301_3m_KP",
            "wh_profil": "WH_2S_KP_ALL_3m",
            "laenge_m": 85.0,
            "rechenwert_m": 1.50,
            "kf_gemessen_ms": 1.8e-4,
            "kf_verwendet_ms": 2.0e-4,
            "q_ls": np.nan,
            "reichweite_m": np.nan,
            "bohrung_stations": ["P09-DEMO-BK-0001"],
            "src_wasserstand": "raster",
        },
        {
            "fid": "302",
            "sch": "Sch_302_3m_RG",
            "wh_profil": "WH_2S_RG_OBW",
            "laenge_m": 240.0,
            "rechenwert_m": 1.80,
            "kf_gemessen_ms": np.nan,
            "kf_verwendet_ms": np.nan,
            "q_ls": np.nan,
            "reichweite_m": np.nan,
            "bohrung_stations": ["P09-DEMO-BK-0002"],
            "src_wasserstand": "raster",
        },
        {
            "fid": "303",
            "sch": "Sch_303_3m_Trocken",
            "wh_profil": "WH_2S_KP_MSP_3,0m",
            "laenge_m": 150.0,
            "rechenwert_m": 3.80,
            "kf_gemessen_ms": 1.5e-4,
            "kf_verwendet_ms": np.nan,
            "q_ls": np.nan,
            "reichweite_m": np.nan,
            "bohrung_stations": ["P09-DEMO-BK-0001"],
            "src_wasserstand": "raster",
        },
        {
            "fid": "304",
            "sch": "Sch_304_3m_Gespannt",
            "wh_profil": "WH_2S_KP_ALL_3,0m",
            "laenge_m": 95.0,
            "rechenwert_m": 1.20,
            "kf_gemessen_ms": 2.5e-4,
            "kf_verwendet_ms": np.nan,
            "q_ls": np.nan,
            "reichweite_m": np.nan,
            "bohrung_stations": ["P09-DEMO-BK-0003"],
            "src_wasserstand": "raster",
        },
        {
            "fid": "305",
            "sch": "Sch_305_4S_Brunnen",
            "wh_profil": "WH_4S_KP_ALL_3,0m",
            "laenge_m": 110.0,
            "rechenwert_m": 1.40,
            "kf_gemessen_ms": np.nan,
            "kf_verwendet_ms": 2.0e-4,
            "q_ls": np.nan,
            "reichweite_m": np.nan,
            "bohrung_stations": [],
            "src_wasserstand": "annahme",
        },
    ])

    schichten = pd.DataFrame([
        {"station_id": "P09-DEMO-BK-0001", "ok_m_ugok": 0.0, "uk_m_ugok": 12.0, "petro": "mS-gS(g2)", "hauptanteil": "Sand"},
        {"station_id": "P09-DEMO-BK-0001", "ok_m_ugok": 12.0, "uk_m_ugok": 18.0, "petro": "T(u2)", "hauptanteil": "Ton"},
        {"station_id": "P09-DEMO-BK-0002", "ok_m_ugok": 0.0, "uk_m_ugok": 15.0, "petro": "fS(u2)", "hauptanteil": "Feinsand"},
        {"station_id": "P09-DEMO-BK-0003", "ok_m_ugok": 0.0, "uk_m_ugok": 4.5, "petro": "T(u,s)", "hauptanteil": "Ton"},
        {"station_id": "P09-DEMO-BK-0003", "ok_m_ugok": 4.5, "uk_m_ugok": 14.0, "petro": "G(s,g)", "hauptanteil": "Kies"},
        {"station_id": "P09-DEMO-BK-0003", "ok_m_ugok": 14.0, "uk_m_ugok": 20.0, "petro": "^mt", "hauptanteil": "Tonmergelstein"},
    ])

    kf_korn = pd.DataFrame([
        {"station_id": "P09-DEMO-BK-0002", "probename": "DEMO-P1", "u": 3.2, "d10_mm": 0.18, "kf_beyer": 1.6e-4, "kf_hazen": 2.1e-4, "kf_durchlaessigkeitsversuch": np.nan},
        {"station_id": "P09-DEMO-BK-0002", "probename": "DEMO-P2", "u": 28.0, "d10_mm": 0.02, "kf_beyer": 4.0e-6, "kf_hazen": np.nan, "kf_durchlaessigkeitsversuch": np.nan},
    ])
    return trassen, schichten, kf_korn


def _compute_completeness(src_wfa: str, src_sch: str, src_kf: str) -> tuple[int, str]:
    rank = {
        "src_wasserstand": {"raster": 1, "nachbarstation": 2, "annahme": 3},
        "src_schichtung": {"bohrung": 1, "interpoliert": 2, "annahme_20m": 3},
        "src_kf": {"feldversuch": 1, "koernung": 2, "annahme_2e-4": 3},
    }
    vals = {
        "src_wasserstand": src_wfa if src_wfa in rank["src_wasserstand"] else "annahme",
        "src_schichtung": src_sch if src_sch in rank["src_schichtung"] else "annahme_20m",
        "src_kf": src_kf if src_kf in rank["src_kf"] else "annahme_2e-4",
    }
    lvl = max(rank[k][v] for k, v in vals.items())
    note = "; ".join(f"{k}={v}" for k, v in vals.items() if rank[k][v] == lvl)
    return lvl, note


def _as_station_list(v: Any) -> list[str]:
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return []
    if isinstance(v, (list, tuple, np.ndarray)):
        return [str(x) for x in v if x and not pd.isna(x)]
    if isinstance(v, str):
        s = v.strip()
        if not s or s == "[]":
            return []
        return [p.strip() for p in s.split(";") if p.strip()]
    return []


def run_batch_calculation(
    trassen_df: pd.DataFrame,
    schichten_df: pd.DataFrame | None,
    kf_korn_df: pd.DataFrame | None,
    katalog: dict[str, Any],
    overrides: dict[str, Any],
    petro_mapping: dict[str, Any],
    *,
    run_fdm: bool = False,
    fdm_limit: int = 20,
    strict_korn: bool = True,
    sicherheitsabstand_m: float = 0.50,
    use_verwendet_kf_when_missing: bool = True,
) -> pd.DataFrame:
    """Chạy tính toán thuỷ lực + địa kỹ thuật DIN/EC7 cho từng đoạn tuyến."""
    records: list[dict[str, Any]] = []
    fdm_count = 0

    for _, row in trassen_df.iterrows():
        fid = "" if pd.isna(row.get("fid")) else str(row.get("fid"))
        sch = "" if pd.isna(row.get("sch")) else str(row.get("sch"))
        wh_raw = "" if pd.isna(row.get("wh_profil")) else str(row.get("wh_profil"))
        laenge = float(row["laenge_m"]) if not pd.isna(row.get("laenge_m")) else np.nan
        rechenwert = float(row["rechenwert_m"]) if not pd.isna(row.get("rechenwert_m")) else np.nan
        q_dc = float(row["q_ls"]) if not pd.isna(row.get("q_ls")) else np.nan
        r_dc = float(row["reichweite_m"]) if not pd.isna(row.get("reichweite_m")) else np.nan
        kf_gem = float(row["kf_gemessen_ms"]) if not pd.isna(row.get("kf_gemessen_ms")) else None
        kf_verw = float(row["kf_verwendet_ms"]) if not pd.isna(row.get("kf_verwendet_ms")) else None

        stations = _as_station_list(row.get("bohrung_stations"))
        geom = resolve_graben_geometrie(wh_raw, katalog, overrides)
        baugrund = build_baugrund_modell(
            stations,
            schichten_df,
            kf_korn_df,
            petro_mapping,
            feld_kf_ms=kf_gem,
            strict_korn=strict_korn,
        )

        kf_calc = baugrund.kf_rechenwert_ms
        src_kf = baugrund.src_kf
        if src_kf == "annahme_2e-4" and use_verwendet_kf_when_missing and kf_verw and kf_verw > 0:
            kf_calc = kf_verw

        src_wfa = str(row.get("src_wasserstand") or ("raster" if not math.isnan(rechenwert) else "annahme"))
        lvl, lvl_note = _compute_completeness(src_wfa, baugrund.src_schichtung, src_kf)

        warnungen: list[str] = list(baugrund.kf_warnungen)
        if geom.geometrie_quelle == "manuell_ueberschrieben":
            warnungen.append("Hình học đang dùng giá trị tạm (manuell_ueberschrieben) — kiểm lại từ .dwg")
        if geom.geometrie_quelle == "unvollstaendig":
            warnungen.extend(geom.hinweise)

        status_calc, _ = klassifiziere_abschnitt(
            None if math.isnan(rechenwert) else rechenwert,
            geom.grabentiefe_m,
            sicherheitsabstand_m=sicherheitsabstand_m,
        )

        din_ok: bool | None = None
        if geom.grabentiefe_m is not None:
            din = pruefe_din4124_graben(
                geom.grabentiefe_m, geom.boeschung_grad, geom.lastfreier_streifen_m
            )
            din_ok = din.erfuellt
            warnungen.extend(din.warnungen)

        gesp = pruefe_gespannt(
            None if math.isnan(rechenwert) else rechenwert,
            baugrund.aquifer_ok_m_ugok,
            baugrund.deckschicht_vorhanden,
        )
        situation_gw = gesp.situation if gesp.situation != "unbekannt" else "frei"
        if gesp.situation == "gespannt":
            warnungen.append(gesp.hinweis)

        upl_mu = np.nan
        upl_ok: bool | None = None
        upl_entsp = np.nan
        if (
            gesp.situation == "gespannt"
            and geom.grabentiefe_m is not None
            and baugrund.aquifer_ok_m_ugok is not None
            and not math.isnan(rechenwert)
        ):
            upl = nachweis_auftrieb_upl(
                geom.grabentiefe_m, rechenwert, baugrund.aquifer_ok_m_ugok
            )
            upl_mu = upl.ausnutzungsgrad_mu
            upl_ok = upl.nachweis_erfuellt
            upl_entsp = upl.erforderliche_entspannung_m
            if not upl.nachweis_erfuellt:
                warnungen.append(upl.hinweis)

        q_calc_ls = np.nan
        q_1m_ls = np.nan
        r_calc_m = np.nan
        z_mitte_ugok = np.nan
        z_rand_ugok = np.nan
        methode_calc = ""
        n_brunnen = np.nan
        q_fdm_ls = np.nan
        hyd_mu = np.nan
        hyd_ok: bool | None = None
        sichardt_ok: bool | None = None

        can_calc = (
            status_calc == "berechnen"
            and geom.grabentiefe_m is not None
            and geom.abstand_sickerschlitze_m is not None
            and not math.isnan(laenge)
            and laenge > 0
            and not math.isnan(rechenwert)
        )

        if status_calc == "trocken":
            q_calc_ls = 0.0
            q_1m_ls = 0.0
            r_calc_m = 0.0
            methode_calc = "trocken"
        elif can_calc:
            use_brunnen = (
                "brunnen" in geom.entwaesserung.lower()
                or situation_gw == "gespannt"
            )
            if use_brunnen:
                aq_thick = (
                    (baugrund.tiefe_stauer_m_ugok - baugrund.aquifer_ok_m_ugok)
                    if baugrund.aquifer_ok_m_ugok is not None
                    else None
                )
                br = berechne_brunnen_herth_arndts(
                    laenge_m=laenge,
                    breite_m=geom.gesamtbreite_sohle_m or 3.0,
                    grabentiefe_m=geom.grabentiefe_m,  # type: ignore[arg-type]
                    wfa_m_ugok=rechenwert,
                    kf_ms=kf_calc,
                    tiefe_stauer_m_ugok=baugrund.tiefe_stauer_m_ugok,
                    situation=situation_gw,
                    aquifer_maechtigkeit_m=aq_thick,
                    sicherheitsabstand_m=sicherheitsabstand_m,
                )
                q_calc_ls = br.q_gesamt_ls
                q_1m_ls = br.q_1m_ls
                r_calc_m = br.reichweite_m
                n_brunnen = float(br.anzahl_brunnen_min)
                methode_calc = f"Brunnen Herth/Arndts ({situation_gw})"
                warnungen.extend(br.warnungen)
            else:
                res = berechne_horizontaldrainage_chapman(
                    laenge_m=laenge,
                    abstand_schlitze_m=geom.abstand_sickerschlitze_m,  # type: ignore[arg-type]
                    grabentiefe_m=geom.grabentiefe_m,  # type: ignore[arg-type]
                    wfa_m_ugok=rechenwert,
                    kf_ms=kf_calc,
                    tiefe_stauer_m_ugok=baugrund.tiefe_stauer_m_ugok,
                    drainage_tiefe_m=geom.drainage_tiefe_m,
                    drainage_breite_m=geom.drainage_breite_m,
                    drainage_abstand_zum_rand_m=geom.drainage_abstand_m,
                    sicherheitsabstand_m=sicherheitsabstand_m,
                )
                q_calc_ls = res.q_gesamt_ls
                q_1m_ls = res.q_1m_ls
                r_calc_m = res.reichweite_m
                z_mitte_ugok = res.wasserstand_mitte_m_ugok
                z_rand_ugok = res.wasserstand_rand_m_ugok
                methode_calc = res.methode
                warnungen.extend(res.warnungen)

                i_est = res.absenkung_am_schlitz_m / max(res.reichweite_m, 1.0)
                sp = pruefe_sichardt_eintrittsgradient(kf_calc, i_est)
                sichardt_ok = sp.erfuellt
                if not sp.erfuellt:
                    warnungen.append(sp.hinweis)

                if run_fdm and fdm_count < fdm_limit:
                    fdm_count += 1
                    drain_t = geom.drainage_tiefe_m or (geom.grabentiefe_m + 0.80)  # type: ignore[operator]
                    lay_tuples = [
                        (s.ok_m_ugok, s.uk_m_ugok, s.kf_ms)
                        for s in baugrund.schichten
                        if s.kf_ms is not None and s.kf_ms > 0
                    ]
                    fdm = loese_2d_querschnitt_fdm(
                        laenge_m=laenge,
                        abstand_schlitze_m=geom.abstand_sickerschlitze_m,  # type: ignore[arg-type]
                        grabentiefe_m=geom.grabentiefe_m,  # type: ignore[arg-type]
                        drainage_tiefe_m=drain_t,
                        wfa_m_ugok=rechenwert,
                        tiefe_stauer_m_ugok=baugrund.tiefe_stauer_m_ugok,
                        kf_ms=kf_calc,
                        reichweite_m=max(res.reichweite_m, 10.0),
                        drainage_abstand_zum_rand_m=geom.drainage_abstand_m,
                        kf_schichten=lay_tuples if lay_tuples else None,
                    )
                    q_fdm_ls = fdm.q_gesamt_ls
                    hyd = nachweis_hydraulischer_grundbruch_hyd(fdm.max_exit_gradient_sohle)
                    hyd_mu = hyd.ausnutzungsgrad_mu
                    hyd_ok = hyd.nachweis_erfuellt
                    if not hyd.nachweis_erfuellt:
                        warnungen.append(hyd.hinweis)

        delta_q_pct = (
            ((q_calc_ls - q_dc) / q_dc * 100.0)
            if (not math.isnan(q_calc_ls) and not math.isnan(q_dc) and q_dc > 0)
            else np.nan
        )
        delta_r_pct = (
            ((r_calc_m - r_dc) / r_dc * 100.0)
            if (not math.isnan(r_calc_m) and not math.isnan(r_dc) and r_dc > 0)
            else np.nan
        )

        records.append({
            "fid": fid,
            "sch": sch,
            "wh_profil": wh_raw,
            "wh_profil_canonical": geom.canonical,
            "laenge_m": laenge,
            "grabentiefe_m": geom.grabentiefe_m,
            "sohlbreite_m": geom.sohlbreite_m,
            "abstand_schlitze_m": geom.abstand_sickerschlitze_m,
            "geometrie_quelle": geom.geometrie_quelle,
            "rechenwert_m": rechenwert,
            "status_berechnet": status_calc,
            "situation_gw": situation_gw,
            "tiefe_stauer_m": baugrund.tiefe_stauer_m_ugok,
            "kf_ms": kf_calc,
            "kf_methode": baugrund.kf_methode,
            "src_wasserstand": src_wfa,
            "src_schichtung": baugrund.src_schichtung,
            "src_kf": src_kf,
            "completeness_level": lvl,
            "completeness_note": lvl_note,
            "methode_calc": methode_calc,
            "q_calc_ls": q_calc_ls,
            "q_1m_ls": q_1m_ls,
            "q_dc_ls": q_dc,
            "delta_q_pct": delta_q_pct,
            "r_calc_m": r_calc_m,
            "r_dc_m": r_dc,
            "delta_r_pct": delta_r_pct,
            "z_mitte_ugok": z_mitte_ugok,
            "z_rand_ugok": z_rand_ugok,
            "n_brunnen_min": n_brunnen,
            "q_fdm_2d_ls": q_fdm_ls,
            "upl_mu": upl_mu,
            "upl_ok": upl_ok,
            "upl_entspannung_m": upl_entsp,
            "hyd_mu": hyd_mu,
            "hyd_ok": hyd_ok,
            "sichardt_ok": sichardt_ok,
            "din4124_ok": din_ok,
            "warnungen": " | ".join(dict.fromkeys(warnungen)),
        })

    return pd.DataFrame(records)


def _read_parquet_safe(path: Path) -> pd.DataFrame | None:
    if not path.exists():
        return None
    try:
        return pd.read_parquet(path)
    except ImportError as exc:
        raise RuntimeError(
            f"Cần cài 'pyarrow' hoặc 'fastparquet' để đọc {path.name}: pip install pyarrow"
        ) from exc


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--apply", action="store_true", help="ghi báo cáo ra reports/ (mặc định dry-run)")
    ap.add_argument("--demo", action="store_true", help="chạy bộ dữ liệu mẫu kiểm chứng (không cần parquet)")
    ap.add_argument("--fdm", action="store_true", help="chạy kèm kiểm chứng chéo 2D FDM Laplace + HYD")
    ap.add_argument("--fdm-limit", type=int, default=20, help="số đoạn tối đa chạy 2D FDM (mặc định 20)")
    ap.add_argument("--tiefe-min", type=float, default=None, help="lọc chiều sâu hào tối thiểu [m]")
    ap.add_argument("--tiefe-max", type=float, default=None, help="lọc chiều sâu hào tối đa [m]")
    ap.add_argument("--profil-filter", type=str, default=None, help="lọc chuỗi con trong wh_profil (vd KP_ALL_3)")
    ap.add_argument(
        "--formats",
        nargs="+",
        choices=("xlsx", "docx", "md"),
        default=["xlsx", "docx", "md"],
        help="định dạng báo cáo cần xuất (mặc định: xlsx docx md)",
    )
    ap.add_argument("--out-prefix", type=str, default="Wasserhaltung_Berechnung_QA", help="tiền tố tên file xuất")
    ap.add_argument("--out-dir", type=Path, default=None, help="thư mục xuất (mặc định reports/)")
    args = ap.parse_args()

    entw = collect_entwurf_warnings(CONFIG_DIR)
    if entw:
        print("⚠ CẢNH BÁO NGUỒN DỮ LIỆU BẢN NHÁP (ENTWURF):")
        for w in entw:
            print(f"  - {w}")
        print()

    katalog = load_grabenprofil_katalog()
    overrides = load_grabenprofil_overrides()
    petro_mapping = load_petro_mapping()

    if args.demo:
        print("Chế độ --demo: chạy bộ kiểm chứng mẫu (Sch_467 + hào cáp 3 m + gespannt)...")
        trassen_df, schichten_df, kf_korn_df = build_demo_dataset()
    else:
        tp = CONFIG_DIR / "trassenabschnitte.parquet"
        if not tp.exists():
            print(f"KHÔNG THẤY: {tp}. Chạy extract_trassenabschnitte.py --apply trước hoặc dùng --demo.", file=sys.stderr)
            return 2
        trassen_df = _read_parquet_safe(tp)
        schichten_df = _read_parquet_safe(CONFIG_DIR / "boden_schichten.parquet")
        kf_korn_df = _read_parquet_safe(CONFIG_DIR / "kf_korn.parquet")
        assert trassen_df is not None

    if args.profil_filter:
        mask = trassen_df["wh_profil"].astype(str).str.contains(args.profil_filter, case=False, na=False)
        trassen_df = trassen_df[mask].copy()
        print(f"Lọc theo wh_profil chứa '{args.profil_filter}': còn {len(trassen_df)} đoạn.")

    res_df = run_batch_calculation(
        trassen_df,
        schichten_df,
        kf_korn_df,
        katalog,
        overrides,
        petro_mapping,
        run_fdm=args.fdm,
        fdm_limit=args.fdm_limit,
    )

    if args.tiefe_min is not None:
        res_df = res_df[res_df["grabentiefe_m"].fillna(-1) >= args.tiefe_min].copy()
    if args.tiefe_max is not None:
        res_df = res_df[res_df["grabentiefe_m"].fillna(999) <= args.tiefe_max].copy()

    qa = build_qa_tables(res_df)
    print(f"\n=== KẾT QUẢ TÍNH TOÁN ({len(res_df)} đoạn) ===")
    print("Trạng thái :", res_df["status_berechnet"].value_counts(dropna=False).to_dict())
    print("GW-Situation:", res_df["situation_gw"].value_counts(dropna=False).to_dict())
    print("Mức tin cậy:", res_df["completeness_level"].value_counts(dropna=False).to_dict())
    print(f"Tổng Q     : {res_df['q_calc_ls'].fillna(0).sum():.2f} l/s")

    if not qa["dc_vergleich"].empty:
        print("\n--- ĐỐI CHIẾU DC-ABSENKUNG ---")
        for _, r in qa["dc_vergleich"].head(10).iterrows():
            print(
                f"  fid={r['fid']:6s} {str(r['wh_profil']):22s} "
                f"Q_DC={r['q_dc_ls']:6.2f} | Q_calc={r['q_calc_ls']:6.2f} l/s ({r['delta_q_pct']:+5.1f}%) | "
                f"R_DC={r['r_dc_m']:5.1f} | R_calc={r['r_calc_m']:5.1f} m"
            )

    if not args.apply:
        print("\nDRY-RUN — chưa ghi file. Thêm --apply để xuất báo cáo ra reports/.")
        return 0

    out_dir = args.out_dir or REPORTS_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    if "xlsx" in args.formats:
        written.append(export_excel_report(res_df, out_dir / f"{args.out_prefix}.xlsx", entwurf_warnings=entw))
    if "docx" in args.formats:
        written.append(export_docx_report(res_df, out_dir / f"{args.out_prefix}.docx", entwurf_warnings=entw))
    if "md" in args.formats:
        written.append(export_markdown_report(res_df, out_dir / f"{args.out_prefix}.md", entwurf_warnings=entw))

    print("\nĐã xuất các file báo cáo:")
    for p in written:
        print(f"  -> {p}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
