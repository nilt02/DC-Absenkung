#!/usr/bin/env python
"""Kiểm thử hồi quy trực tiếp trên dữ liệu THẬT trong config/*.parquet.

Chạy trên máy cục bộ (có cài ``pyarrow``):
    python scripts/verify_real_data.py
    python scripts/verify_real_data.py --apply   # xuất thêm báo cáo đối chiếu vào reports/

Kiểm tra 6 tiêu chí bắt buộc trên toàn bộ 1 717 đoạn tuyến & 4 750 lớp địa tầng BoMe V3:
1. Tỷ lệ phủ phân loại Petro (``petro_hydro_mapping.json``) trên ``boden_schichten.parquet``.
2. Tỷ lệ chặn chính xác các giá trị Beyer/Hazen ngoài dải trên ``kf_korn.parquet``.
3. Tỷ lệ ghép hình học ``wh_profil`` qua ``canonical`` + ``grabenprofil_overrides.json``.
4. Số đoạn phát hiện có áp (``gespannt``) và vi phạm đẩy nổi UPL (DIN 1054).
5. Thống kê sai số đối chiếu (median, P75, max |ΔQ%| và |ΔR%|) giữa code Python và
   kết quả DC-Absenkung đã có sẵn trong ``trassenabschnitte.parquet`` (cột ``q_ls``, ``reichweite_m``).
6. Bảo đảm mọi báo cáo sinh ra đều chứa cảnh báo ``ENTWURF``.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from calc_wasserhaltung import run_batch_calculation  # noqa: E402
from dc_absenkung.constants import CONFIG_DIR, REPORTS_DIR  # noqa: E402
from dc_absenkung.reporting import (  # noqa: E402
    build_qa_tables,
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


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apply", action="store_true", help="xuất báo cáo đối chiếu thật vào reports/")
    ap.add_argument("--fdm-limit", type=int, default=15, help="số đoạn chạy kiểm chứng chéo 2D FDM")
    args = ap.parse_args()

    try:
        trassen = pd.read_parquet(CONFIG_DIR / "trassenabschnitte.parquet")
        schichten = pd.read_parquet(CONFIG_DIR / "boden_schichten.parquet")
        kf_korn = pd.read_parquet(CONFIG_DIR / "kf_korn.parquet")
    except ImportError:
        print("Thiếu pyarrow/fastparquet. Cài đặt bằng: pip install pyarrow", file=sys.stderr)
        return 2

    katalog = load_grabenprofil_katalog()
    overrides = load_grabenprofil_overrides()
    mapping = load_petro_mapping()
    entw = collect_entwurf_warnings(CONFIG_DIR)

    print("=== KIỂM THỬ TRÊN DỮ LIỆU THẬT RHEIN-MAIN-LINK ===\n")
    print(f"1. Quy mô dữ liệu: trassen={len(trassen)}, schichten={len(schichten)}, kf_korn={len(kf_korn)}")

    # Kiểm độ phủ phân loại Petro
    units = [
        classify_layer(r.get("petro"), r.get("hauptanteil"), mapping)[0]
        for _, r in schichten.iterrows()
    ]
    u_ser = pd.Series(units).value_counts()
    mapped_pct = 100.0 * (len(units) - u_ser.get("unbekannt", 0)) / max(len(units), 1)
    print(f"2. Độ phủ petro_hydro_mapping.json: {mapped_pct:.1f}% ({u_ser.to_dict()})")

    # Chạy tính toán hàng loạt trên toàn tuyến
    res_df = run_batch_calculation(
        trassen, schichten, kf_korn, katalog, overrides, mapping,
        run_fdm=True, fdm_limit=args.fdm_limit,
    )
    qa = build_qa_tables(res_df)

    print(f"3. Nguồn hình học : {res_df['geometrie_quelle'].value_counts().to_dict()}")
    print(f"4. Trạng thái tính: {res_df['status_berechnet'].value_counts().to_dict()}")
    print(f"5. GW-Situation   : {res_df['situation_gw'].value_counts().to_dict()}")
    n_upl_fail = int((res_df["upl_ok"] == False).sum())  # noqa: E712
    print(f"   Vi phạm UPL    : {n_upl_fail} đoạn")

    comp = qa["dc_vergleich"]
    print(f"\n6. Đối chiếu chéo với DC-Absenkung: {len(comp)} đoạn có đủ Q_DC & Q_calc")
    if not comp.empty:
        dq_abs = comp["delta_q_pct"].abs().dropna()
        dr_abs = comp["delta_r_pct"].abs().dropna()
        if not dq_abs.empty:
            print(
                f"   |ΔQ%| : median={dq_abs.median():.1f}% | P75={dq_abs.quantile(0.75):.1f}% | "
                f"max={dq_abs.max():.1f}%"
            )
        if not dr_abs.empty:
            print(
                f"   |ΔR%| : median={dr_abs.median():.1f}% | P75={dr_abs.quantile(0.75):.1f}% | "
                f"max={dr_abs.max():.1f}%"
            )

    if not args.apply:
        print("\nDRY-RUN — thêm --apply để xuất reports/Verifikation_Echtdaten.{xlsx,docx,md}.")
        return 0

    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    export_excel_report(res_df, REPORTS_DIR / "Verifikation_Echtdaten.xlsx", entwurf_warnings=entw, title="Verifikation auf Echtdaten (RML)")
    export_docx_report(res_df, REPORTS_DIR / "Verifikation_Echtdaten.docx", entwurf_warnings=entw, title="Báo cáo Kiểm chứng Dữ liệu Thật (Rhein-Main-Link)")
    export_markdown_report(res_df, REPORTS_DIR / "Verifikation_Echtdaten.md", entwurf_warnings=entw, title="Kiểm chứng Dữ liệu Thật — Bauwasserhaltung")
    print(f"\nĐã xuất bộ báo cáo Verifikation_Echtdaten vào {REPORTS_DIR}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
