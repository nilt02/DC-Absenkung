#!/usr/bin/env python
"""Kiểm định chất lượng tầng dữ liệu đầu vào (QA Audit — Giai đoạn E).

    python scripts/qa_report.py            # dry-run
    python scripts/qa_report.py --apply    # ghi reports/QA_Datenlage.xlsx + .md
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from dc_absenkung.constants import CONFIG_DIR, REPORTS_DIR  # noqa: E402
from dc_absenkung.naming import parse_wh_profil  # noqa: E402
from dc_absenkung.reporting import (  # noqa: E402
    build_qa_tables,
    collect_entwurf_warnings,
    export_excel_report,
    export_markdown_report,
)
from dc_absenkung.stratigraphy import (  # noqa: E402
    load_grabenprofil_katalog,
    load_grabenprofil_overrides,
    load_petro_mapping,
    resolve_graben_geometrie,
)
from dc_absenkung.utils import use_utf8_stdout  # noqa: E402

use_utf8_stdout()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apply", action="store_true", help="ghi báo cáo ra reports/")
    args = ap.parse_args()

    entw = collect_entwurf_warnings(CONFIG_DIR)
    print("=== KIỂM ĐỊNH CHẤT LƯỢNG DỮ LIỆU (QA AUDIT) ===\n")
    if entw:
        print("⚠ CẢNH BÁO ENTWURF:")
        for w in entw:
            print(f"  - {w}")
        print()

    katalog = load_grabenprofil_katalog()
    overrides = load_grabenprofil_overrides()
    pm = load_petro_mapping()
    alias_path = CONFIG_DIR / "bohrung_alias.json"
    aliases = json.loads(alias_path.read_text(encoding="utf-8")) if alias_path.exists() else {}

    n_unmapped_alias = sum(1 for v in aliases.values() if v.get("unmapped"))
    print(
        f"Grabenprofil Katalog   : {len(katalog.get('profile', {}))} mã từ PDF | "
        f"{len(overrides.get('overrides', {}))} mã có overrides tạm thời"
    )
    print(f"Bohrung Alias          : {len(aliases)} giá trị | {n_unmapped_alias} unmapped")
    print(
        f"Petro Hydro Mapping    : _geprueft = {pm.get('_geprueft', False)} "
        f"({len(pm.get('hauptanteil_regeln', {}))} Hauptanteil, "
        f"{len(pm.get('petro_prefix_regeln', []))} Petro regex)"
    )

    tp = CONFIG_DIR / "trassenabschnitte.parquet"
    if not tp.exists():
        print(f"\nKHÔNG THẤY {tp}.")
        return 2

    try:
        df = pd.read_parquet(tp)
    except ImportError:
        print("\nThiếu pyarrow/fastparquet — cài 'pip install pyarrow' để đọc trassenabschnitte.parquet.", file=sys.stderr)
        return 2

    df["wh_profil_canonical"] = df["wh_profil"].map(lambda v: parse_wh_profil(v).canonical)
    df["geometrie_quelle"] = df["wh_profil"].map(
        lambda v: resolve_graben_geometrie(v, katalog, overrides).geometrie_quelle
    )
    if "status_berechnet" not in df.columns:
        df["status_berechnet"] = df.get("status", pd.NA)
    if "situation_gw" not in df.columns:
        df["situation_gw"] = "unbekannt"
    if "q_calc_ls" not in df.columns:
        df["q_calc_ls"] = df.get("q_ls", pd.NA)

    qa = build_qa_tables(df)
    print("\n--- PHÂN BỐ NGUỒN HÌNH HỌC ---")
    print(df["geometrie_quelle"].value_counts(dropna=False).to_string())

    print("\n--- TỔNG HỢP COMPLETENESS LEVEL ---")
    print(qa["summary_lvl"].to_string(index=False))

    kf_path = CONFIG_DIR / "kf_korn.parquet"
    if kf_path.exists():
        kdf = pd.read_parquet(kf_path)
        print("\n--- KIỂM ĐỊNH CỜ HIỆU LỰC kf_korn ---")
        for m in ("beyer", "hazen"):
            col, flg = f"kf_{m}", f"{m}_gueltig"
            if col in kdf.columns and flg in kdf.columns:
                tot = int(kdf[col].notna().sum())
                bad = int((kdf[flg] == False).sum())  # noqa: E712
                ok = int((kdf[flg] == True).sum())    # noqa: E712
                print(f"  {m:8s}: {tot:4d} giá trị | đạt {ok:4d} | ⚠ NGOÀI DẢI {bad:4d} | chưa kiểm {tot-ok-bad:4d}")

    if not args.apply:
        print("\nDRY-RUN — chưa ghi gì. Thêm --apply để xuất reports/QA_Datenlage.xlsx + .md.")
        return 0

    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    p_xlsx = export_excel_report(df, REPORTS_DIR / "QA_Datenlage.xlsx", entwurf_warnings=entw, title="QA-Audit Datenlage Bauwasserhaltung")
    p_md = export_markdown_report(df, REPORTS_DIR / "QA_Datenlage.md", entwurf_warnings=entw, title="QA-Audit Datenlage Bauwasserhaltung")
    print(f"\nĐã xuất:\n  -> {p_xlsx}\n  -> {p_md}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
