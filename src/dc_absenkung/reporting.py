"""Xuất báo cáo tính toán & QA dưới dạng Excel (.xlsx), Word (.docx) và Markdown (.md).

Quy ước bắt buộc từ ``docs/Datenerfassung_Plan.md``:
* §4b.1: Xuất bảng chéo ``completeness_level × wh_profil`` và danh sách đoạn mức 3
  sắp theo chiều dài giảm dần.
* §4b.3: Mọi báo cáo sinh ra từ nguồn có ``source_status == "entwurf"`` PHẢI in
  dòng cảnh báo nổi bật ngay đầu báo cáo.
* §3 Paket 4: Mọi giá trị kf ngoài dải áp dụng hoặc giả định phải hiển thị kèm
  cảnh báo nhìn thấy được trong cột ``Warnung``.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd

from .constants import CONFIG_DIR, CRS_PROJEKT, HOEHENBEZUG


def collect_entwurf_warnings(config_dir: Path | None = None) -> list[str]:
    """Quét ``manifest_*.json`` và ``petro_hydro_mapping.json`` tìm nguồn chưa phát hành."""
    cdir = config_dir or CONFIG_DIR
    warnings: list[str] = []
    if cdir.exists():
        for mf_path in sorted(cdir.glob("manifest*.json")):
            try:
                data = json.loads(mf_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            for s in data.get("sources", []):
                if s.get("source_status") == "entwurf":
                    warnings.append(
                        f"{mf_path.name}: nguồn '{s.get('file')}' đang ở trạng thái ENTWURF "
                        f"({s.get('source_version')})"
                    )
                    break
        pm = cdir / "petro_hydro_mapping.json"
        if pm.exists():
            try:
                pdata = json.loads(pm.read_text(encoding="utf-8"))
                if not pdata.get("_geprueft", False):
                    warnings.append(
                        "petro_hydro_mapping.json: bản nháp CHƯA ĐƯỢC CHUYÊN GIA DUYỆT (_geprueft=false)"
                    )
            except (OSError, json.JSONDecodeError):
                pass
    return warnings


def build_qa_tables(df: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """Tạo các bảng tổng hợp QA theo §4b.1."""
    d = df.copy()
    if "laenge_m" not in d.columns:
        d["laenge_m"] = 0.0
    d["laenge_m"] = pd.to_numeric(d["laenge_m"], errors="coerce").fillna(0.0)

    lvl_col = "completeness_level" if "completeness_level" in d.columns else None
    if lvl_col:
        summary_lvl = (
            d.groupby(lvl_col, dropna=False)
            .agg(anzahl=("laenge_m", "size"), laenge_gesamt_m=("laenge_m", "sum"))
            .reset_index()
            .sort_values(lvl_col)
        )
    else:
        summary_lvl = pd.DataFrame(columns=["completeness_level", "anzahl", "laenge_gesamt_m"])

    if lvl_col and "wh_profil_canonical" in d.columns:
        pcol = "wh_profil_canonical"
    elif lvl_col and "wh_profil" in d.columns:
        pcol = "wh_profil"
    else:
        pcol = None

    if lvl_col and pcol:
        qa_matrix = (
            d.groupby([pcol, lvl_col], dropna=False)
            .agg(anzahl=("laenge_m", "size"), laenge_m=("laenge_m", "sum"))
            .reset_index()
            .sort_values(["laenge_m", pcol], ascending=[False, True])
        )
    else:
        qa_matrix = pd.DataFrame(columns=["wh_profil", "completeness_level", "anzahl", "laenge_m"])

    if lvl_col:
        cols_keep = [
            c for c in [
                "fid", "sch", "wh_profil", "wh_profil_canonical", "laenge_m",
                "status_berechnet", "src_wasserstand", "src_schichtung", "src_kf",
                "geometrie_quelle", "completeness_level", "completeness_note", "warnungen",
            ]
            if c in d.columns
        ]
        lvl3 = (
            d[d[lvl_col] == 3][cols_keep]
            .sort_values("laenge_m", ascending=False)
            .reset_index(drop=True)
        )
    else:
        lvl3 = pd.DataFrame()

    if "q_dc_ls" in d.columns and "q_calc_ls" in d.columns:
        comp = d[d["q_dc_ls"].notna() & d["q_calc_ls"].notna()].copy()
        comp_cols = [
            c for c in [
                "fid", "sch", "wh_profil", "laenge_m", "grabentiefe_m", "rechenwert_m",
                "kf_ms", "tiefe_stauer_m", "q_dc_ls", "q_calc_ls", "delta_q_pct",
                "r_dc_m", "r_calc_m", "delta_r_pct", "z_mitte_ugok", "warnungen",
            ]
            if c in comp.columns
        ]
        dc_vergleich = comp[comp_cols].reset_index(drop=True)
    else:
        dc_vergleich = pd.DataFrame()

    return {
        "summary_lvl": summary_lvl,
        "qa_matrix": qa_matrix,
        "lvl3_prio": lvl3,
        "dc_vergleich": dc_vergleich,
    }


def export_excel_report(
    df: pd.DataFrame,
    out_path: Path,
    *,
    entwurf_warnings: list[str] | None = None,
    title: str = "Bauwasserhaltung — Berechnung & QA-Bericht (Rhein-Main-Link)",
) -> Path:
    """Xuất workbook Excel chuyên nghiệp gồm 5 sheet kèm công thức, tô màu ngưỡng & biểu đồ."""
    from openpyxl import Workbook
    from openpyxl.chart import BarChart, Reference
    from openpyxl.formatting.rule import CellIsRule
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    qa = build_qa_tables(df)
    entw = entwurf_warnings if entwurf_warnings is not None else collect_entwurf_warnings()

    wb = Workbook()

    c_header = "1F3A52"
    c_sub = "D9E3EC"
    c_zebra = "F4F7FA"
    c_warn_bg = "FFF2CC"
    c_warn_fg = "7F4F00"
    c_red_bg = "F8D7DA"
    c_red_fg = "842029"
    c_green_bg = "D1E7DD"
    c_green_fg = "0F5132"
    c_border = "C5CFD9"

    thin = Side(border_style="thin", color=c_border)
    border_all = Border(left=thin, right=thin, top=thin, bottom=thin)
    font_title = Font(name="Calibri", size=14, bold=True, color=c_header)
    font_hdr = Font(name="Calibri", size=10, bold=True, color="FFFFFF")
    font_sub = Font(name="Calibri", size=10, bold=True, color=c_header)
    font_body = Font(name="Calibri", size=10, color="1E293B")
    font_warn = Font(name="Calibri", size=10, bold=True, color=c_warn_fg)
    fill_hdr = PatternFill("solid", fgColor=c_header)
    fill_sub = PatternFill("solid", fgColor=c_sub)
    fill_zebra = PatternFill("solid", fgColor=c_zebra)
    fill_warn = PatternFill("solid", fgColor=c_warn_bg)
    fill_red = PatternFill("solid", fgColor=c_red_bg)
    fill_green = PatternFill("solid", fgColor=c_green_bg)

    def _style_table(ws, df_in: pd.DataFrame, start_row: int = 1) -> int:
        if df_in.empty:
            ws.cell(start_row, 1, "Không có bản ghi phù hợp.").font = font_body
            return start_row + 1
        cols = list(df_in.columns)
        for ci, col_name in enumerate(cols, start=1):
            cell = ws.cell(start_row, ci, col_name)
            cell.font = font_hdr
            cell.fill = fill_hdr
            cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            cell.border = border_all
        ws.row_dimensions[start_row].height = 24

        for ri, row in enumerate(df_in.itertuples(index=False), start=start_row + 1):
            is_alt = (ri - start_row) % 2 == 0
            for ci, val in enumerate(row, start=1):
                col_name = cols[ci - 1]
                if pd.isna(val):
                    v_clean = None
                elif isinstance(val, (list, tuple)):
                    v_clean = "; ".join(str(x) for x in val)
                else:
                    v_clean = val
                cell = ws.cell(ri, ci, v_clean)
                cell.font = font_body
                cell.border = border_all
                if is_alt:
                    cell.fill = fill_zebra
                if isinstance(v_clean, float):
                    if "kf" in col_name:
                        cell.number_format = "0.00E+00"
                    elif "pct" in col_name:
                        cell.number_format = "0.0"
                    elif "laenge" in col_name or "reichweite" in col_name or "r_" in col_name:
                        cell.number_format = "#,##0.0"
                    else:
                        cell.number_format = "0.00"
                    cell.alignment = Alignment(horizontal="right", vertical="center")
                elif isinstance(v_clean, int):
                    cell.number_format = "#,##0"
                    cell.alignment = Alignment(horizontal="right", vertical="center")
                else:
                    cell.alignment = Alignment(horizontal="left", vertical="center", wrap_text=False)

        for ci, col_name in enumerate(cols, start=1):
            max_len = max(
                [len(str(col_name))]
                + [
                    len(str(ws.cell(r, ci).value or ""))
                    for r in range(start_row + 1, min(start_row + 60, start_row + 1 + len(df_in)))
                ]
            )
            ws.column_dimensions[get_column_letter(ci)].width = min(max(max_len + 3, 10), 42)
        ws.freeze_panes = ws.cell(start_row + 1, 1)
        ws.auto_filter.ref = f"A{start_row}:{get_column_letter(len(cols))}{start_row + len(df_in)}"
        return start_row + len(df_in)

    # Sheet 1: Uebersicht
    ws0 = wb.active
    ws0.title = "Uebersicht"
    ws0.cell(1, 1, title).font = font_title
    ws0.cell(
        2, 1,
        f"Tạo lúc: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')} | "
        f"CRS: {CRS_PROJEKT} | Hệ cao độ: {HOEHENBEZUG}",
    ).font = font_body

    cur_row = 4
    if entw:
        ws0.cell(cur_row, 1, "⚠ CẢNH BÁO DỮ LIỆU BẢN NHÁP (ENTWURF) — KHÔNG DÙNG CHO HỒ SƠ PHÁT HÀNH CHÍNH THỨC").font = font_warn
        ws0.cell(cur_row, 1).fill = fill_warn
        ws0.merge_cells(start_row=cur_row, start_column=1, end_row=cur_row, end_column=6)
        cur_row += 1
        for w in entw:
            c = ws0.cell(cur_row, 1, f"• {w}")
            c.font = font_warn
            c.fill = fill_warn
            ws0.merge_cells(start_row=cur_row, start_column=1, end_row=cur_row, end_column=6)
            cur_row += 1
        cur_row += 1

    n_tot = len(df)
    l_tot = float(pd.to_numeric(df.get("laenge_m", pd.Series(dtype=float)), errors="coerce").fillna(0.0).sum())
    n_ber = int((df.get("status_berechnet", pd.Series(dtype=str)) == "berechnen").sum())
    n_tr = int((df.get("status_berechnet", pd.Series(dtype=str)) == "trocken").sum())
    n_gesp = int((df.get("situation_gw", pd.Series(dtype=str)) == "gespannt").sum())
    n_upl_fail = int((df.get("upl_ok", pd.Series(dtype=object)) == False).sum())  # noqa: E712
    q_sum = float(pd.to_numeric(df.get("q_calc_ls", pd.Series(dtype=float)), errors="coerce").fillna(0.0).sum())

    ws0.cell(cur_row, 1, "CHỈ SỐ TỔNG QUAN DỰ ÁN").font = font_sub
    ws0.cell(cur_row, 1).fill = fill_sub
    ws0.merge_cells(start_row=cur_row, start_column=1, end_row=cur_row, end_column=3)
    cur_row += 1

    kpis = [
        ("Tổng số đoạn tuyến", n_tot, "đoạn"),
        ("Tổng chiều dài tuyến", round(l_tot, 1), "m"),
        ("Số đoạn cần tính tháo khô (berechnen)", n_ber, "đoạn"),
        ("Số đoạn khô (trocken)", n_tr, "đoạn"),
        ("Số đoạn phát hiện nước CÓ ÁP (gespannt)", n_gesp, "đoạn"),
        ("Số đoạn KHÔNG ĐẠT đẩy nổi UPL (DIN 1054)", n_upl_fail, "đoạn"),
        ("Tổng lưu lượng Q tính toán (tổng các đoạn)", round(q_sum, 2), "l/s"),
    ]
    for label, val, unit in kpis:
        ws0.cell(cur_row, 1, label).font = font_body
        c_val = ws0.cell(cur_row, 2, val)
        c_val.font = Font(name="Calibri", size=10, bold=True, color=c_header)
        c_val.alignment = Alignment(horizontal="right")
        ws0.cell(cur_row, 3, unit).font = font_body
        for ci in (1, 2, 3):
            ws0.cell(cur_row, ci).border = border_all
        if "KHÔNG ĐẠT" in label and val > 0:
            c_val.fill = fill_red
            c_val.font = Font(name="Calibri", size=10, bold=True, color=c_red_fg)
        cur_row += 1

    cur_row += 1
    ws0.cell(cur_row, 1, "PHÂN BỐ MỨC TIN CẬY DỮ LIỆU (completeness_level)").font = font_sub
    ws0.cell(cur_row, 1).fill = fill_sub
    ws0.merge_cells(start_row=cur_row, start_column=1, end_row=cur_row, end_column=3)
    cur_row += 1

    lvl_start = cur_row
    lvl_df = qa["summary_lvl"]
    lvl_end = _style_table(ws0, lvl_df, start_row=lvl_start)
    if not lvl_df.empty:
        tot_r = lvl_end + 1
        ws0.cell(tot_r, 1, "Tổng cộng").font = font_sub
        ws0.cell(tot_r, 2, f"=SUM(B{lvl_start+1}:B{lvl_end})").font = font_sub
        ws0.cell(tot_r, 3, f"=SUM(C{lvl_start+1}:C{lvl_end})").font = font_sub
        ws0.cell(tot_r, 3).number_format = "#,##0.0"
        for ci in (1, 2, 3):
            ws0.cell(tot_r, ci).fill = fill_sub
            ws0.cell(tot_r, ci).border = border_all

        chart = BarChart()
        chart.title = "Tổng chiều dài theo mức tin cậy dữ liệu [m]"
        chart.y_axis.title = "Chiều dài [m]"
        chart.x_axis.title = "completeness_level"
        data_ref = Reference(ws0, min_col=3, min_row=lvl_start, max_row=lvl_end)
        cats_ref = Reference(ws0, min_col=1, min_row=lvl_start + 1, max_row=lvl_end)
        chart.add_data(data_ref, titles_from_data=True)
        chart.set_categories(cats_ref)
        chart.legend = None
        chart.width = 14
        chart.height = 8
        ws0.add_chart(chart, f"E{max(5, lvl_start - 4)}")

    ws0.column_dimensions["A"].width = 44
    ws0.column_dimensions["B"].width = 16
    ws0.column_dimensions["C"].width = 18

    # Sheet 2: Berechnung_Ergebnisse
    ws1 = wb.create_sheet("Berechnung_Ergebnisse")
    end_r1 = _style_table(ws1, df, start_row=1)
    cols1 = list(df.columns)
    if "completeness_level" in cols1 and end_r1 > 1:
        col_l = get_column_letter(cols1.index("completeness_level") + 1)
        rng = f"{col_l}2:{col_l}{end_r1}"
        ws1.conditional_formatting.add(rng, CellIsRule(operator="equal", formula=["3"], fill=fill_red, font=Font(color=c_red_fg, bold=True)))
        ws1.conditional_formatting.add(rng, CellIsRule(operator="equal", formula=["2"], fill=fill_warn, font=Font(color=c_warn_fg, bold=True)))
        ws1.conditional_formatting.add(rng, CellIsRule(operator="equal", formula=["1"], fill=fill_green, font=Font(color=c_green_fg, bold=True)))
    if "upl_mu" in cols1 and end_r1 > 1:
        col_u = get_column_letter(cols1.index("upl_mu") + 1)
        rng_u = f"{col_u}2:{col_u}{end_r1}"
        ws1.conditional_formatting.add(rng_u, CellIsRule(operator="greaterThan", formula=["1"], fill=fill_red, font=Font(color=c_red_fg, bold=True)))

    # Sheet 3: DC_Vergleich
    ws2 = wb.create_sheet("DC_Vergleich")
    comp_df = qa["dc_vergleich"]
    end_r2 = _style_table(ws2, comp_df, start_row=1)
    if not comp_df.empty and {"q_dc_ls", "q_calc_ls", "delta_q_pct"}.issubset(comp_df.columns):
        c_qdc = get_column_letter(list(comp_df.columns).index("q_dc_ls") + 1)
        c_qca = get_column_letter(list(comp_df.columns).index("q_calc_ls") + 1)
        c_dq = get_column_letter(list(comp_df.columns).index("delta_q_pct") + 1)
        for r in range(2, end_r2 + 1):
            cell = ws2[f"{c_dq}{r}"]
            cell.value = f"=IF({c_qdc}{r}>0, ({c_qca}{r}-{c_qdc}{r})/{c_qdc}{r}*100, 0)"
            cell.number_format = "+0.0;-0.0;0.0"

    # Sheet 4: QA_Matrix_Profil
    ws3 = wb.create_sheet("QA_Matrix_Profil")
    _style_table(ws3, qa["qa_matrix"], start_row=1)

    # Sheet 5: QA_Prioritaet_Stufe3
    ws4 = wb.create_sheet("QA_Prioritaet_Stufe3")
    _style_table(ws4, qa["lvl3_prio"], start_row=1)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(out_path)
    return out_path


def export_docx_report(
    df: pd.DataFrame,
    out_path: Path,
    *,
    entwurf_warnings: list[str] | None = None,
    title: str = "Báo cáo Tính toán Thoát nước Hố móng & Kiểm định QA (Bauwasserhaltung)",
) -> Path:
    """Xuất báo cáo kỹ thuật định dạng Word (.docx) theo chuẩn hồ sơ Đức."""
    from docx import Document
    from docx.enum.table import WD_TABLE_ALIGNMENT
    from docx.oxml import parse_xml
    from docx.oxml.ns import nsdecls
    from docx.shared import Inches, Pt, RGBColor

    qa = build_qa_tables(df)
    entw = entwurf_warnings if entwurf_warnings is not None else collect_entwurf_warnings()

    doc = Document()
    for sec in doc.sections:
        sec.top_margin = Inches(0.8)
        sec.bottom_margin = Inches(0.8)
        sec.left_margin = Inches(0.75)
        sec.right_margin = Inches(0.75)

    style_normal = doc.styles["Normal"]
    style_normal.font.name = "Calibri"
    style_normal.font.size = Pt(10)

    def _shade_cell(cell, hex_color: str) -> None:
        shading = parse_xml(f'<w:shd {nsdecls("w")} w:fill="{hex_color}"/>')
        cell._tc.get_or_add_tcPr().append(shading)

    def _add_styled_table(headers: list[str], rows: list[list[Any]]) -> None:
        tbl = doc.add_table(rows=1, cols=len(headers))
        tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
        tbl.style = "Table Grid"
        hdr_cells = tbl.rows[0].cells
        for i, h in enumerate(headers):
            hdr_cells[i].text = str(h)
            _shade_cell(hdr_cells[i], "1F3A52")
            for p in hdr_cells[i].paragraphs:
                for run in p.runs:
                    run.bold = True
                    run.font.size = Pt(9)
                    run.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
        for idx, r in enumerate(rows):
            rc = tbl.add_row().cells
            for i, val in enumerate(r):
                rc[i].text = "-" if pd.isna(val) else str(val)
                if idx % 2 == 1:
                    _shade_cell(rc[i], "F4F7FA")
                for p in rc[i].paragraphs:
                    for run in p.runs:
                        run.font.size = Pt(8.5)

    h0 = doc.add_heading(title, level=0)
    h0.runs[0].font.color.rgb = RGBColor(0x1F, 0x3A, 0x52)

    meta = doc.add_paragraph(
        f"Dự án: Rhein-Main-Link (Amprion, BBPlG Vorhaben 82, HE5/HE6) | "
        f"CRS: {CRS_PROJEKT} | Hệ cao độ: {HOEHENBEZUG} | "
        f"Ngày lập: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}"
    )
    meta.runs[0].font.size = Pt(9)
    meta.runs[0].font.color.rgb = RGBColor(0x55, 0x65, 0x75)

    if entw:
        wtbl = doc.add_table(rows=1, cols=1)
        wtbl.style = "Table Grid"
        c0 = wtbl.rows[0].cells[0]
        _shade_cell(c0, "FFF2CC")
        p0 = c0.paragraphs[0]
        r0 = p0.add_run("⚠ CẢNH BÁO NGUỒN DỮ LIỆU BẢN NHÁP (ENTWURF)\n")
        r0.bold = True
        r0.font.color.rgb = RGBColor(0x7F, 0x4F, 0x00)
        for w in entw:
            rw = p0.add_run(f"• {w}\n")
            rw.font.size = Pt(9)
            rw.font.color.rgb = RGBColor(0x7F, 0x4F, 0x00)
        doc.add_paragraph()

    doc.add_heading("1. Cơ sở tiêu chuẩn Đức & Phương pháp tính toán", level=1)
    bullets = [
        "Thuỷ lực hạ mực nước ngầm: Herth/Arndts (1994) & Chapman (1956) + hiệu chỉnh xâm nhập không hoàn toàn Dachler ΔL cho hai rãnh thấm ngang song song (Horizontaldrainage DN100).",
        "Bán kính ảnh hưởng: R = 1500 · s · √k cho rãnh thấm/hào dài (khớp hồ sơ DC-Absenkung) và R = 3000 · s · √k cho hệ giếng khoan (Brunnen).",
        "An toàn địa kỹ thuật: DIN EN 1997-1 / DIN 1054 (Bảng A 2.1, BS-T) cho trạng thái giới hạn đẩy nổi UPL (γ_G,dst = 1,05; γ_G,stb = 0,95) và phá hoại thuỷ lực HYD (γ_H = 1,35–1,80).",
        "Đào hào lộ thiên: DIN 4124 (mái dốc ≤ 45° cho đất rời/dính mềm khi sâu > 1,25 m; dải không tải ≥ 0,60 m; mực nước hạ thấp ≥ 0,50 m dưới đáy hào).",
        "Nguyên tắc QA dữ liệu: giữ nguyên 3 cờ tin cậy độc lập (src_wasserstand, src_schichtung, src_kf), completeness_level = max(...); không trộn kf hiện trường với kf hạt; chặn Beyer/Hazen ngoài dải áp dụng.",
    ]
    for b in bullets:
        doc.add_paragraph(b, style="List Bullet")

    doc.add_heading("2. Tổng hợp kết quả tính toán", level=1)
    n_tot = len(df)
    l_tot = float(pd.to_numeric(df.get("laenge_m", pd.Series(dtype=float)), errors="coerce").fillna(0.0).sum())
    n_ber = int((df.get("status_berechnet", pd.Series(dtype=str)) == "berechnen").sum())
    n_tr = int((df.get("status_berechnet", pd.Series(dtype=str)) == "trocken").sum())
    n_gesp = int((df.get("situation_gw", pd.Series(dtype=str)) == "gespannt").sum())
    n_upl_fail = int((df.get("upl_ok", pd.Series(dtype=object)) == False).sum())  # noqa: E712
    q_sum = float(pd.to_numeric(df.get("q_calc_ls", pd.Series(dtype=float)), errors="coerce").fillna(0.0).sum())

    _add_styled_table(
        ["Hạng mục", "Giá trị", "Ghi chú"],
        [
            ["Tổng số đoạn tuyến", f"{n_tot}", f"Tổng chiều dài {l_tot:,.1f} m"],
            ["Đoạn cần tháo khô (berechnen)", f"{n_ber}", f"Đoạn khô (trocken): {n_tr}"],
            ["Tổng lưu lượng bơm Q (tổng các đoạn)", f"{q_sum:,.2f} l/s", "Chưa cộng hệ số dự phòng bơm"],
            ["Đoạn phát hiện có áp (gespannt)", f"{n_gesp}", f"Đoạn không đạt UPL (μ > 1,0): {n_upl_fail}"],
        ],
    )
    doc.add_paragraph()

    doc.add_heading("3. Đối chiếu chéo với kết quả DC-Absenkung hiện có", level=1)
    comp = qa["dc_vergleich"]
    if comp.empty:
        doc.add_paragraph("Không có đoạn nào có sẵn cột q_ls từ DC-Absenkung để đối chiếu trong tập chạy này.")
    else:
        rows_c = []
        for _, r in comp.head(25).iterrows():
            rows_c.append([
                r.get("fid", ""),
                r.get("wh_profil", ""),
                f"{r.get('laenge_m', 0):.1f}",
                f"{r.get('q_dc_ls', 0):.2f}",
                f"{r.get('q_calc_ls', 0):.2f}",
                f"{r.get('delta_q_pct', 0):+.1f}%" if not pd.isna(r.get("delta_q_pct")) else "-",
                f"{r.get('r_dc_m', 0):.1f}" if not pd.isna(r.get("r_dc_m")) else "-",
                f"{r.get('r_calc_m', 0):.1f}" if not pd.isna(r.get("r_calc_m")) else "-",
            ])
        _add_styled_table(
            ["fid", "wh_profil", "L [m]", "Q DC [l/s]", "Q Calc [l/s]", "ΔQ [%]", "R DC [m]", "R Calc [m]"],
            rows_c,
        )
    doc.add_paragraph()

    doc.add_heading("4. Báo cáo kiểm định chất lượng dữ liệu (QA)", level=1)
    qm = qa["qa_matrix"]
    if not qm.empty:
        doc.add_paragraph("Bảng chéo completeness_level × wh_profil (top 20 theo chiều dài):")
        pcol = qm.columns[0]
        rows_m = [
            [r[pcol], int(r["completeness_level"]), int(r["anzahl"]), f"{r['laenge_m']:,.1f}"]
            for _, r in qm.head(20).iterrows()
        ]
        _add_styled_table(["wh_profil", "Mức tin cậy", "Số đoạn", "Tổng dài [m]"], rows_m)
        doc.add_paragraph()

    lvl3 = qa["lvl3_prio"]
    if not lvl3.empty:
        doc.add_heading("4.1 Danh sách đoạn mức 3 ưu tiên bổ sung dữ liệu (sắp theo chiều dài giảm dần)", level=2)
        rows_3 = [
            [
                r.get("fid", ""),
                r.get("wh_profil", ""),
                f"{r.get('laenge_m', 0):,.1f}",
                r.get("src_wasserstand", ""),
                r.get("src_schichtung", ""),
                r.get("src_kf", ""),
                r.get("geometrie_quelle", ""),
            ]
            for _, r in lvl3.head(20).iterrows()
        ]
        _add_styled_table(
            ["fid", "wh_profil", "L [m]", "src_WFA", "src_Schicht", "src_kf", "Nguồn hình học"],
            rows_3,
        )

    doc.add_heading("5. Cảnh báo an toàn địa kỹ thuật (gespannt / UPL / HYD / DIN 4124)", level=1)
    alerts = df[
        (df.get("situation_gw", pd.Series(dtype=str)) == "gespannt")
        | (df.get("upl_ok", pd.Series(dtype=object)) == False)  # noqa: E712
        | (df.get("hyd_ok", pd.Series(dtype=object)) == False)  # noqa: E712
        | (df.get("din4124_ok", pd.Series(dtype=object)) == False)  # noqa: E712
    ]
    if alerts.empty:
        doc.add_paragraph("Không ghi nhận vi phạm UPL, HYD hay DIN 4124 trong tập đoạn đã tính.")
    else:
        rows_a = [
            [
                r.get("fid", ""),
                r.get("wh_profil", ""),
                r.get("situation_gw", ""),
                f"{r.get('upl_mu', 0):.2f}" if not pd.isna(r.get("upl_mu")) else "-",
                f"{r.get('hyd_mu', 0):.2f}" if not pd.isna(r.get("hyd_mu")) else "-",
                str(r.get("warnungen", ""))[:180],
            ]
            for _, r in alerts.head(25).iterrows()
        ]
        _add_styled_table(
            ["fid", "wh_profil", "GW-Situation", "μ_UPL", "μ_HYD", "Cảnh báo"],
            rows_a,
        )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(out_path)
    return out_path


def export_markdown_report(
    df: pd.DataFrame,
    out_path: Path,
    *,
    entwurf_warnings: list[str] | None = None,
    title: str = "Báo cáo Tính toán Bauwasserhaltung & Kiểm định QA",
) -> Path:
    """Xuất báo cáo Markdown tóm gọn để xem nhanh trên Git / IDE."""
    qa = build_qa_tables(df)
    entw = entwurf_warnings if entwurf_warnings is not None else collect_entwurf_warnings()

    lines: list[str] = [
        f"# {title}",
        "",
        f"> Ngày tạo: `{datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}` · "
        f"CRS: `{CRS_PROJEKT}` · Hệ cao độ: `{HOEHENBEZUG}`",
        "",
    ]

    if entw:
        lines.append("> ⚠ **CẢNH BÁO ENTWURF — Dữ liệu đầu vào là bản nháp, không dùng trực tiếp cho hồ sơ phát hành:**")
        for w in entw:
            lines.append(f"> - {w}")
        lines.append("")

    n_tot = len(df)
    l_tot = float(pd.to_numeric(df.get("laenge_m", pd.Series(dtype=float)), errors="coerce").fillna(0.0).sum())
    n_ber = int((df.get("status_berechnet", pd.Series(dtype=str)) == "berechnen").sum())
    n_tr = int((df.get("status_berechnet", pd.Series(dtype=str)) == "trocken").sum())
    n_gesp = int((df.get("situation_gw", pd.Series(dtype=str)) == "gespannt").sum())
    q_sum = float(pd.to_numeric(df.get("q_calc_ls", pd.Series(dtype=float)), errors="coerce").fillna(0.0).sum())

    lines += [
        "## 1. Tổng quan",
        "",
        "| Chỉ tiêu | Giá trị |",
        "| :--- | ---: |",
        f"| Tổng số đoạn | {n_tot} |",
        f"| Tổng chiều dài | {l_tot:,.1f} m |",
        f"| Đoạn cần tính (`berechnen`) | {n_ber} |",
        f"| Đoạn khô (`trocken`) | {n_tr} |",
        f"| Đoạn phát hiện có áp (`gespannt`) | {n_gesp} |",
        f"| Tổng lưu lượng Q tính toán | {q_sum:,.2f} l/s |",
        "",
    ]

    comp = qa["dc_vergleich"]
    if not comp.empty:
        lines += [
            "## 2. Đối chiếu với kết quả DC-Absenkung",
            "",
            "| fid | wh_profil | L [m] | Q DC [l/s] | Q Calc [l/s] | ΔQ [%] | R DC [m] | R Calc [m] |",
            "| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: |",
        ]
        for _, r in comp.head(25).iterrows():
            dq = f"{r['delta_q_pct']:+.1f}%" if not pd.isna(r.get("delta_q_pct")) else "-"
            rdc = f"{r['r_dc_m']:.1f}" if not pd.isna(r.get("r_dc_m")) else "-"
            rca = f"{r['r_calc_m']:.1f}" if not pd.isna(r.get("r_calc_m")) else "-"
            lines.append(
                f"| {r.get('fid','')} | `{r.get('wh_profil','')}` | {r.get('laenge_m',0):.1f} | "
                f"{r.get('q_dc_ls',0):.2f} | {r.get('q_calc_ls',0):.2f} | {dq} | {rdc} | {rca} |"
            )
        lines.append("")

    qm = qa["qa_matrix"]
    if not qm.empty:
        pcol = qm.columns[0]
        lines += [
            "## 3. Ma trận QA: `completeness_level × wh_profil` (Top 20 theo chiều dài)",
            "",
            "| wh_profil | completeness_level | Số đoạn | Tổng dài [m] |",
            "| :--- | :---: | ---: | ---: |",
        ]
        for _, r in qm.head(20).iterrows():
            lines.append(
                f"| `{r[pcol]}` | {int(r['completeness_level'])} | {int(r['anzahl'])} | {r['laenge_m']:,.1f} |"
            )
        lines.append("")

    lvl3 = qa["lvl3_prio"]
    if not lvl3.empty:
        lines += [
            "## 4. Top 15 đoạn mức 3 dài nhất (ưu tiên bổ sung dữ liệu)",
            "",
            "| fid | wh_profil | L [m] | src_WFA | src_Schicht | src_kf | Nguồn hình học |",
            "| :--- | :--- | ---: | :--- | :--- | :--- | :--- |",
        ]
        for _, r in lvl3.head(15).iterrows():
            lines.append(
                f"| {r.get('fid','')} | `{r.get('wh_profil','')}` | {r.get('laenge_m',0):,.1f} | "
                f"`{r.get('src_wasserstand','')}` | `{r.get('src_schichtung','')}` | "
                f"`{r.get('src_kf','')}` | `{r.get('geometrie_quelle','')}` |"
            )
        lines.append("")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(lines), encoding="utf-8")
    return out_path
