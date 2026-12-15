#!/usr/bin/env python
"""Kiểm hồi quy trên dữ liệu THẬT trong ``config/*.parquet`` (danh sách FT2 + BoMe).

    python scripts/verify_real_data.py                 # chỉ in số
    python scripts/verify_real_data.py --querschnitt   # thêm mặt cắt số (chậm hơn)
    python scripts/verify_real_data.py --apply         # xuất reports/Verifikation_Echtdaten.{xlsx,docx,md}

In: quy mô dữ liệu, độ phủ ``petro_hydro_mapping.json``, nguồn hình học, trạng thái, áp lực, UPL, đèn,
và độ lệch với Q/R mà sổ FT2 đã ghi (``trassenabschnitte.parquet``: ``q_ls``, ``reichweite_m``).
Độ lệch ở đây gồm cả đầu vào khác nhau (kf, Stauer từ lỗ khoan ≠ model) — phép thử công thức với đúng
đầu vào của model nằm ở ``tests/test_referenzfaelle.py``.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from calc_wasserhaltung import run_batch_calculation  # noqa: E402
from dc_absenkung.constants import CONFIG_DIR, REPORTS_DIR  # noqa: E402
from dc_absenkung.reporting import (  # noqa: E402
    collect_entwurf_warnings,
    export_docx_report,
    export_excel_report,
    export_markdown_report,
)
from dc_absenkung.stratigraphy import (  # noqa: E402
    classify_layer,
    load_grabenprofil_katalog,
    load_grabenprofil_overrides,
    load_petro_mapping,
)
from dc_absenkung.utils import use_utf8_stdout  # noqa: E402

use_utf8_stdout()


def _verteilung(s: pd.Series) -> str:
    return ", ".join(f"{k}: {v}" for k, v in s.value_counts(dropna=False).items())


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apply", action="store_true", help="Berichte nach reports/ schreiben")
    ap.add_argument("--querschnitt", action="store_true", help="mit numerischem Querschnitt")
    args = ap.parse_args()

    try:
        trassen = pd.read_parquet(CONFIG_DIR / "trassenabschnitte.parquet")
        schichten = pd.read_parquet(CONFIG_DIR / "boden_schichten.parquet")
        kf_korn = pd.read_parquet(CONFIG_DIR / "kf_korn.parquet")
    except ImportError:
        print("pyarrow fehlt: pip install pyarrow", file=sys.stderr)
        return 2

    mapping = load_petro_mapping()
    entw = collect_entwurf_warnings(CONFIG_DIR)
    print(f"Abschnitte {len(trassen)}, Schichten {len(schichten)}, Körnungsproben {len(kf_korn)}")
    einheiten = pd.Series([classify_layer(r.petro, r.hauptanteil, mapping)[0] for r in schichten.itertuples()])
    print(f"Petro-Zuordnung: {100 * (einheiten != 'unbekannt').mean():.1f} % zugeordnet ({_verteilung(einheiten)})")

    df = run_batch_calculation(
        trassen, schichten, kf_korn, load_grabenprofil_katalog(), load_grabenprofil_overrides(), mapping,
        querschnitt=args.querschnitt,
    )
    print(f"Geometrie aus   : {_verteilung(df.geometrie_quelle)}")
    print(f"Status          : {_verteilung(df.status_berechnet)}")
    print(f"Spannungszustand: {_verteilung(df.situation_gw)}")
    print(f"Auftrieb nicht nachgewiesen: {int((df.upl_ok == False).sum())}")  # noqa: E712
    print(f"Ampel           : {_verteilung(df.ampel)}")

    v = df[df.q_dc_ls.notna() & df.q_calc_ls.notna() & (df.q_dc_ls > 0)]
    print(f"\nVergleich mit den FT2-Büchern: {len(v)} Abschnitte mit Q")
    for spalte, name in (("delta_q_pct", "Q"), ("delta_r_pct", "R")):
        a = v[spalte].abs().dropna()
        if not a.empty:
            print(f"  |Δ{name}|: Median {a.median():.1f} %, p90 {a.quantile(0.9):.1f} %, max {a.max():.0f} %")
    if not v.empty:
        print(f"  Summe Q: nachgerechnet {v.q_calc_ls.sum():.0f} l/s, Bücher {v.q_dc_ls.sum():.0f} l/s")

    if not args.apply:
        print("\nNichts geschrieben (--apply schreibt reports/Verifikation_Echtdaten.*).")
        return 0
    titel = "Bauwasserhaltung – Verifikation auf Echtdaten (Feintrassierung Stufe 2)"
    for exporter, endung in ((export_excel_report, "xlsx"), (export_docx_report, "docx"), (export_markdown_report, "md")):
        p = exporter(df, REPORTS_DIR / f"Verifikation_Echtdaten.{endung}", entwurf_warnings=entw, title=titel)
        print(p)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
