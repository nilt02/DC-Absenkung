#!/usr/bin/env python
"""Tính hạ nước ngầm cho danh sách đoạn tuyến FT2 (``config/trassenabschnitte.parquet``) + báo cáo tiếng Đức.

    python scripts/calc_wasserhaltung.py                      # dry-run, in tóm tắt
    python scripts/calc_wasserhaltung.py --apply              # ghi Excel/Word/Markdown vào reports/
    python scripts/calc_wasserhaltung.py --querschnitt        # thêm mặt cắt số (chậm hơn, ~0,5 s mỗi đoạn)
    python scripts/calc_wasserhaltung.py --demo --apply       # bộ ví dụ HƯ CẤU để thử báo cáo

Danh sách FT2 là đầu vào cũ (10/2025). Quy trình hiện hành theo BMK dùng
``scripts/pruefe_planertabelle.py``; hai script gọi cùng ``dc_absenkung.abschnitt``.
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

from dc_absenkung.abschnitt import berechne_abschnitt  # noqa: E402
from dc_absenkung.constants import CONFIG_DIR, REPORTS_DIR  # noqa: E402
from dc_absenkung.geotechnik import pruefe_din4124_graben  # noqa: E402
from dc_absenkung.reporting import (  # noqa: E402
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
    """Bộ ví dụ: Sch_467 thật (PDF DC-Absenkung) + năm đoạn HƯ CẤU (trạm ``P09-DEMO-*``)."""
    trassen = pd.DataFrame([
        {
            "fid": "467",
            "sch": "Sch_467",
            "wh_profil": "WH_2S_HDD_ANGL_5,0m",
            "laenge_m": 119.56,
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
    querschnitt: bool = False,
    strict_korn: bool = True,
    sicherheitsabstand_m: float = 0.50,
    use_verwendet_kf_when_missing: bool = True,
) -> pd.DataFrame:
    """Một dòng kết quả cho mỗi đoạn; mọi phép tính nằm trong ``dc_absenkung.abschnitt``."""
    records: list[dict[str, Any]] = []
    for _, row in trassen_df.iterrows():
        def zahl(spalte: str) -> float:
            v = row.get(spalte)
            return float(v) if v is not None and not pd.isna(v) else math.nan

        laenge, gw, q_dc, r_dc = zahl("laenge_m"), zahl("rechenwert_m"), zahl("q_ls"), zahl("reichweite_m")
        kf_gem, kf_verw = zahl("kf_gemessen_ms"), zahl("kf_verwendet_ms")
        wh_raw = "" if pd.isna(row.get("wh_profil")) else str(row.get("wh_profil"))
        geom = resolve_graben_geometrie(wh_raw, katalog, overrides)
        baugrund = build_baugrund_modell(
            _as_station_list(row.get("bohrung_stations")), schichten_df, kf_korn_df, petro_mapping,
            feld_kf_ms=None if math.isnan(kf_gem) else kf_gem, strict_korn=strict_korn,
        )
        kf, src_kf = baugrund.kf_rechenwert_ms, baugrund.src_kf
        if src_kf == "annahme_2e-4" and use_verwendet_kf_when_missing and kf_verw > 0:
            kf = kf_verw
        src_wfa = str(row.get("src_wasserstand") or ("annahme" if math.isnan(gw) else "raster"))
        lvl, lvl_note = _compute_completeness(src_wfa, baugrund.src_schichtung, src_kf)

        e = berechne_abschnitt(
            geom, laenge_m=laenge, gw_m_ugok=None if math.isnan(gw) else gw,
            schichten=[(0.0, baugrund.tiefe_stauer_m_ugok, kf)], stauer_m_ugok=baugrund.tiefe_stauer_m_ugok,
            aquifer_ok_m_ugok=baugrund.aquifer_ok_m_ugok if baugrund.src_schichtung == "bohrung" else None,
            sicherheitsabstand_m=sicherheitsabstand_m, querschnitt=querschnitt,
        )
        for w in baugrund.kf_warnungen:
            e.melde(w)
        din_ok = None
        if geom.grabentiefe_m is not None:
            din = pruefe_din4124_graben(geom.grabentiefe_m, geom.boeschung_grad, geom.lastfreier_streifen_m)
            din_ok = din.erfuellt
            for w in din.warnungen:
                e.melde(w, "gelb")

        def abw(a: float, b: float) -> float:
            return (a - b) / b * 100.0 if not (math.isnan(a) or math.isnan(b)) and b > 0 else math.nan

        records.append({
            "fid": "" if pd.isna(row.get("fid")) else str(row.get("fid")),
            "sch": "" if pd.isna(row.get("sch")) else str(row.get("sch")),
            "wh_profil": wh_raw, "wh_profil_canonical": geom.canonical, "laenge_m": laenge,
            "grabentiefe_m": geom.grabentiefe_m, "sohlbreite_m": geom.sohlbreite_m,
            "geometrie_quelle": geom.geometrie_quelle, "rechenwert_m": gw, "status_berechnet": e.status,
            "situation_gw": e.situation, "tiefe_stauer_m": baugrund.tiefe_stauer_m_ugok, "kf_ms": kf,
            "kf_methode": baugrund.kf_methode, "src_wasserstand": src_wfa, "src_schichtung": baugrund.src_schichtung,
            "src_kf": src_kf, "completeness_level": lvl, "completeness_note": lvl_note, "methode_calc": e.methode,
            "q_calc_ls": e.q_ls, "q_halten_ls": e.q_halten_ls, "q_sicher_ls": e.q_sicher_ls, "q_1m_ls": e.q_je_m_ls,
            "q_dc_ls": q_dc, "delta_q_pct": abw(e.q_ls, q_dc), "r_calc_m": e.reichweite_m, "r_dc_m": r_dc,
            "delta_r_pct": abw(e.reichweite_m, r_dc), "z_entnahme_ugok": e.wasserstand_entnahme_m,
            "z_mitte_ugok": e.wasserstand_mitte_m, "entnahmetiefe_m": e.entnahmetiefe_m, "n_brunnen": e.n_brunnen,
            "q_2d_ls": e.q_2d_ls, "q_2d_aniso_ls": e.q_2d_aniso_ls, "q_stirn_ls": e.q_stirn_ls,
            "reichweite_30d_m": e.reichweite_30d_m, "upl_mu": e.upl_mu,
            "upl_ok": None if math.isnan(e.upl_mu) else bool(e.upl_mu <= 1.0), "din4124_ok": din_ok,
            "ampel": e.ampel, "warnungen": " | ".join(e.hinweise),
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
    ap.add_argument("--querschnitt", action="store_true", help="thêm mặt cắt số (Q với mọi lớp, hai dị hướng)")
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
        print("--demo: Sch_467 + năm đoạn hư cấu.")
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
        querschnitt=args.querschnitt,
    )

    if args.tiefe_min is not None:
        res_df = res_df[res_df["grabentiefe_m"].fillna(-1) >= args.tiefe_min].copy()
    if args.tiefe_max is not None:
        res_df = res_df[res_df["grabentiefe_m"].fillna(999) <= args.tiefe_max].copy()

    print(f"\n=== {len(res_df)} Abschnitte ===")
    print("Status :", res_df["status_berechnet"].value_counts(dropna=False).to_dict())
    print("Ampel  :", res_df["ampel"].value_counts(dropna=False).to_dict())
    print(f"Summe Q: {res_df['q_calc_ls'].fillna(0).sum():.1f} l/s")
    v = res_df[res_df["q_dc_ls"].notna() & res_df["q_calc_ls"].notna()]
    if not v.empty:
        print(f"Vergleich mit DC-Absenkung ({len(v)}): |ΔQ| Median {v['delta_q_pct'].abs().median():.1f} %, "
              f"Summe {v['q_calc_ls'].sum():.1f} / {v['q_dc_ls'].sum():.1f} l/s")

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
