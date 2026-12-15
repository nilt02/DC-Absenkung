"""Báo cáo tiếng Đức (Excel, Word, Markdown) từ bảng kết quả của ``abschnitt``/``calc_wasserhaltung``.

Ba định dạng dựng từ CÙNG một bộ bảng (``berichtstabellen``), để không bao giờ lệch nhau.
Nguồn ``entwurf`` ⇒ dòng cảnh báo ở đầu mọi file (``docs/Datenerfassung_Plan.md`` §4b.3).
"""

from __future__ import annotations

import json
import math
import re
from datetime import date
from pathlib import Path
from typing import Any

import pandas as pd

from .constants import CONFIG_DIR, CRS_PROJEKT, HOEHENBEZUG

#: (cột, nhãn tiếng Đức, số chữ số thập phân hoặc None).
SPALTEN: list[tuple[str, str, int | None]] = [
    ("bmk", "BMK", None),
    ("fid", "fid", None),
    ("sch", "Schacht", None),
    ("wh_profil", "Profil", None),
    ("laenge_m", "Länge [m]", 1),
    ("grabentiefe_m", "Aushubtiefe [m]", 2),
    ("geometrie_quelle", "Geometrie aus", None),
    ("szenario", "Wasserstand", None),
    ("rechenwert_m", "GW [m u. GOK]", 2),
    ("status_berechnet", "Status", None),
    ("situation_gw", "Spannungszustand", None),
    ("stauer_m_ugok", "Stauer [m u. GOK]", 1),
    ("stauer_quelle", "Stauer aus", None),
    ("kf_ms", "kf Entnahmeschicht [m/s]", None),
    ("methode_calc", "Verfahren", None),
    ("q_dc_ls", "Q DC-Absenkung [l/s]", 2),
    ("q_calc_ls", "Q nachgerechnet [l/s]", 2),
    ("delta_q_pct", "Abweichung [%]", 0),
    ("q_halten_ls", "Q Halten [l/s]", 2),
    ("q_sicher_ls", "Q sichere Seite [l/s]", 2),
    ("q_kf90_ls", "Q mit kf 90 % [l/s]", 2),
    ("q_2d_ls", "Q Querschnitt kv = kh [l/s]", 1),
    ("q_2d_aniso_ls", "Q Querschnitt kv = kh/10 [l/s]", 1),
    ("q_stirn_ls", "+ Stirnseiten bis [l/s]", 1),
    ("r_dc_m", "R DC-Absenkung [m]", 0),
    ("r_calc_m", "R nachgerechnet [m]", 0),
    ("reichweite_30d_m", "10-cm-Linie nach 30 d [m]", 0),
    ("z_entnahme_ugok", "Wasserstand Entnahme [m u. GOK]", 2),
    ("z_mitte_ugok", "Wasserstand Kontrollpunkt [m u. GOK]", 2),
    ("entnahmetiefe_m", "Rinnen-/Brunnensohle [m u. GOK]", 2),
    ("rinnentiefe_tabelle_m", "Drainagentiefe Tabelle [m]", 2),
    ("rinnentiefe_erf_m", "Drainagentiefe erforderlich [m]", 2),
    ("n_brunnen", "Brunnen", 0),
    ("upl_mu", "Auftrieb μ", 2),
    ("mgw_m_ugok", "MGW [m u. GOK]", 2),
    ("q_mgw_ls", "Q bei MGW [l/s]", 2),
    ("v_mgw_m3d", "Fördermenge bei MGW [m³/d]", 0),
    ("completeness_level", "Datenstufe", 0),
    ("ampel", "Ampel", None),
    ("warnungen", "Hinweise", None),
]

AMPEL_TEXT = {"rot": "rot", "gelb": "gelb", "gruen": "grün", "grau": "nicht berechnet"}

METHODIK = [
    "Q wird wie in DC-Absenkung gerechnet (Sickerschlitz nach Chapman, UFC 3-220-05 Abb. 4-3 c; "
    "Brunnen nach Forchheimer mit Reichweite nach Weyrauch). Nachgerechnet an 347 Sickerschlitz- und "
    "231 Brunnenmodellen der Feintrassierung Stufe 2: Median der Abweichung 0,6 % bzw. 0,3 %.",
    "„Q sichere Seite“: Anstieg zwischen zwei Rinnen mit C1·C2 = 1,3 statt 0,745.",
    "„Q Querschnitt“: numerischer Schnitt mit allen Schichten und freier Oberfläche, Rand bei max(R, 3H). "
    "DC-Absenkung rechnet nur mit der Schicht, in der die Rinne liegt, und bei Brunnen nur bis zur Brunnensohle.",
    "Ampel rot: Ergebnis von DC-Absenkung voraussichtlich deutlich zu klein oder Nachweis nicht erbracht; "
    "gelb: Eingangsdaten unsicher; grün: keine Auffälligkeit.",
]

GRENZEN = [
    "Stationär; Grundwasserneubildung und Nachbarabschnitte nicht berücksichtigt.",
    "Querschnitt mit isotropen bzw. 10-fach anisotropen Schichten; Ersatzbrunnen mit dem mittleren Abstand "
    "zum ungünstigsten Punkt (untere Schranke).",
    "Schichten und kf so gut wie die Eingangstabelle; Werte mit Datenstufe 3 beruhen auf Annahmen.",
]


def collect_entwurf_warnings(config_dir: Path | None = None) -> list[str]:
    """Nguồn chưa phát hành trong ``manifest_*.json`` và ``petro_hydro_mapping.json``."""
    cdir = config_dir or CONFIG_DIR
    out: list[str] = []
    for mf in sorted(cdir.glob("manifest*.json")):
        try:
            data = json.loads(mf.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        for s in data.get("sources", []):
            if s.get("source_status") == "entwurf":
                out.append(f"{mf.name}: Quelle „{s.get('file')}“ ist ein Entwurf ({s.get('source_version')}).")
                break
    pm = cdir / "petro_hydro_mapping.json"
    if pm.exists():
        try:
            if not json.loads(pm.read_text(encoding="utf-8")).get("_geprueft", False):
                out.append("petro_hydro_mapping.json: Zuordnung Petrographie/Durchlässigkeit nicht freigegeben.")
        except (OSError, json.JSONDecodeError):
            pass
    return out


def _dezimal(text: str) -> str:
    """Dấu thập phân kiểu Đức trong câu chữ (số trong ô Excel giữ dạng số)."""
    return re.sub(r"(?<=\d)\.(?=\d)", ",", text)


def _deutsch(df: pd.DataFrame) -> pd.DataFrame:
    spalten = [(c, n, d) for c, n, d in SPALTEN if c in df.columns and df[c].notna().any()]
    out = df[[c for c, _, _ in spalten]].copy()
    for c, _n, d in spalten:
        if d is not None and pd.api.types.is_numeric_dtype(out[c]):
            out[c] = out[c].round(d)
    if "ampel" in out:
        out["ampel"] = out["ampel"].map(AMPEL_TEXT).fillna(out["ampel"])
    if "warnungen" in out:
        out["warnungen"] = out["warnungen"].fillna("").map(_dezimal)
    return out.rename(columns={c: n for c, n, _ in spalten})


def berichtstabellen(df: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """Bảng chung cho mọi định dạng: Übersicht, Ergebnis, Hinweise, Datenstufen, Vergleich DC."""
    d = df.copy()
    zeilen = [
        ("Abschnitte", len(d)),
        ("davon berechnet", int((d["status_berechnet"] == "berechnen").sum())),
        ("davon trocken", int((d["status_berechnet"] == "trocken").sum())),
        ("ohne Wasserstand oder Profil", int(d["status_berechnet"].isin(["unbekannt", "kein_profil"]).sum())),
        ("Ampel rot", int((d["ampel"] == "rot").sum())),
        ("Ampel gelb", int((d["ampel"] == "gelb").sum())),
        ("Summe Q nachgerechnet [l/s]", round(float(d["q_calc_ls"].fillna(0).sum()), 1)),
    ]
    if "q_2d_ls" in d and d["q_2d_ls"].notna().any():
        zeilen.append(("Summe Q Querschnitt kv = kh/10 [l/s]", round(float(d["q_2d_aniso_ls"].fillna(0).sum()), 1)))
    uebersicht = pd.DataFrame([(k, _dezimal(str(v))) for k, v in zeilen], columns=["Kennzahl", "Wert"])
    tabellen = {"Übersicht": uebersicht, "Ergebnis": _deutsch(d)}

    schluessel = next((c for c in ("bmk", "fid", "sch") if c in d and d[c].astype(str).str.len().gt(0).any()), None)
    hin = []
    for _, z in d.iterrows():
        for h in str(z.get("warnungen") or "").split(" | "):
            if h:
                hin.append({"Abschnitt": z.get(schluessel, ""), "Wasserstand": z.get("szenario", ""),
                            "Ampel": AMPEL_TEXT.get(z["ampel"], z["ampel"]), "Hinweis": _dezimal(h)})
    tabellen["Hinweise"] = pd.DataFrame(hin, columns=["Abschnitt", "Wasserstand", "Ampel", "Hinweis"])
    if "completeness_level" in d:
        tabellen["Datenstufen"] = (
            d.groupby(["wh_profil", "completeness_level"], dropna=False)
            .agg(Abschnitte=("laenge_m", "size"), Laenge_m=("laenge_m", "sum")).reset_index()
            .rename(columns={"wh_profil": "Profil", "completeness_level": "Datenstufe", "Laenge_m": "Länge [m]"})
            .sort_values("Länge [m]", ascending=False)
        )
    v = d[d["q_dc_ls"].notna() & d["q_calc_ls"].notna()] if "q_dc_ls" in d else d.iloc[:0]
    if not v.empty:
        if "delta_q_pct" in v:
            v = v.sort_values("delta_q_pct", key=lambda s: s.abs(), ascending=False)
        tabellen["Vergleich DC"] = _deutsch(v)
    return tabellen


def _kopf(entwurf: list[str], titel: str) -> list[str]:
    zeilen = [titel, f"Stand {date.today():%d.%m.%Y} · Lage {CRS_PROJEKT} · Höhen {HOEHENBEZUG}"]
    zeilen += [f"ENTWURF: {w}" for w in entwurf]
    return zeilen


def export_excel_report(
    df: pd.DataFrame, out_path: Path, *, entwurf_warnings: list[str] | None = None, verfahren: list[str] | None = None,
    title: str = "Bauwasserhaltung – Nachrechnung und Prüfung",
) -> Path:
    """Một sheet mỗi bảng; ô đèn tô màu, tiêu đề cố định, lọc tự động."""
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    entw = entwurf_warnings if entwurf_warnings is not None else collect_entwurf_warnings()
    tab = berichtstabellen(df)
    farbe = {"rot": "F8D7DA", "gelb": "FFF2CC", "grün": "D1E7DD"}
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with pd.ExcelWriter(out_path, engine="openpyxl") as xw:
        for name, t in tab.items():
            start = len(_kopf(entw, title)) + 1 if name == "Übersicht" else 0
            t.to_excel(xw, sheet_name=name, index=False, startrow=start)
            ws = xw.sheets[name]
            if name == "Übersicht":
                for i, z in enumerate(_kopf(entw, title), 1):
                    ws.cell(i, 1, z).font = Font(bold=i == 1 or z.startswith("ENTWURF"), size=13 if i == 1 else 10,
                                                 color="842029" if z.startswith("ENTWURF") else "1F3A52")
                r = start + len(t) + 3
                for block, texte in (("Verfahren", METHODIK + (verfahren or [])), ("Grenzen", GRENZEN)):
                    ws.cell(r, 1, block).font = Font(bold=True)
                    for txt in texte:
                        r += 1
                        ws.cell(r, 1, txt).alignment = Alignment(wrap_text=False)
                    r += 2
            kopfzeile = start + 1
            for c in ws[kopfzeile]:
                c.font = Font(bold=True, color="FFFFFF")
                c.fill = PatternFill("solid", fgColor="1F3A52")
                c.alignment = Alignment(wrap_text=True, vertical="top")
            if name != "Übersicht":
                ws.freeze_panes = ws.cell(kopfzeile + 1, 2)
                ws.auto_filter.ref = ws.dimensions
            for j, spalte in enumerate(t.columns, 1):
                breite = max([len(str(spalte))] + [len(str(v)) for v in t[spalte].head(200)])
                ws.column_dimensions[get_column_letter(j)].width = min(max(10, breite + 2), 90 if spalte == "Hinweis" else 45)
                if spalte == "Ampel":
                    for i in range(kopfzeile + 1, kopfzeile + 1 + len(t)):
                        f = farbe.get(str(ws.cell(i, j).value))
                        if f:
                            ws.cell(i, j).fill = PatternFill("solid", fgColor=f)
    return out_path


def _md(t: pd.DataFrame) -> str:
    """Bảng Markdown, không cần gói ``tabulate``."""
    def zelle(v: Any) -> str:
        if v is None or (isinstance(v, float) and math.isnan(v)):
            return ""
        return str(v).replace("|", "/").replace("\n", " ")

    zeilen = ["| " + " | ".join(map(str, t.columns)) + " |", "|" + "---|" * len(t.columns)]
    zeilen += ["| " + " | ".join(zelle(v) for v in z) + " |" for z in t.itertuples(index=False)]
    return "\n".join(zeilen)


def export_markdown_report(
    df: pd.DataFrame, out_path: Path, *, entwurf_warnings: list[str] | None = None, verfahren: list[str] | None = None,
    title: str = "Bauwasserhaltung – Nachrechnung und Prüfung", max_zeilen: int = 40,
) -> Path:
    entw = entwurf_warnings if entwurf_warnings is not None else collect_entwurf_warnings()
    tab = berichtstabellen(df)
    kopf = _kopf(entw, title)
    teile = [f"# {kopf[0]}", "", kopf[1], ""]
    teile += [f"> **{z}**" for z in kopf[2:]] + ([""] if kopf[2:] else [])
    teile += ["## Übersicht", "", _md(tab["Übersicht"]), ""]
    teile += ["## Verfahren", ""] + [f"- {t}" for t in METHODIK + (verfahren or [])] + [""]
    rot = df[df["ampel"] == "rot"]
    if not rot.empty:
        teile += [f"## Ampel rot ({len(rot)})", "", _md(_deutsch(rot).head(max_zeilen)), ""]
    if "Vergleich DC" in tab:
        teile += ["## Vergleich mit DC-Absenkung", "", _md(tab["Vergleich DC"].head(max_zeilen)), ""]
    teile += ["## Grenzen", ""] + [f"- {t}" for t in GRENZEN] + [""]
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(teile), encoding="utf-8")
    return out_path


def export_docx_report(
    df: pd.DataFrame, out_path: Path, *, entwurf_warnings: list[str] | None = None, verfahren: list[str] | None = None,
    title: str = "Bauwasserhaltung – Nachrechnung und Prüfung", max_zeilen: int = 40,
) -> Path:
    from docx import Document
    from docx.shared import Pt, RGBColor

    entw = entwurf_warnings if entwurf_warnings is not None else collect_entwurf_warnings()
    tab = berichtstabellen(df)
    doc = Document()
    doc.styles["Normal"].font.size = Pt(9)
    kopf = _kopf(entw, title)
    doc.add_heading(kopf[0], 0)
    doc.add_paragraph(kopf[1])
    for z in kopf[2:]:
        lauf = doc.add_paragraph().add_run(z)
        lauf.bold, lauf.font.color.rgb = True, RGBColor(0x84, 0x20, 0x29)

    def tabelle(t: pd.DataFrame) -> None:
        w = doc.add_table(rows=1, cols=len(t.columns))
        w.style = "Light Grid Accent 1"
        for c, n in zip(w.rows[0].cells, t.columns):
            c.text = str(n)
        for _, z in t.iterrows():
            zellen = w.add_row().cells
            for c, v in zip(zellen, z):
                c.text = "" if v is None or (isinstance(v, float) and math.isnan(v)) else str(v)

    doc.add_heading("Übersicht", 1)
    tabelle(tab["Übersicht"])
    doc.add_heading("Verfahren", 1)
    for t in METHODIK + (verfahren or []):
        doc.add_paragraph(t, style="List Bullet")
    rot = df[df["ampel"] == "rot"]
    if not rot.empty:
        doc.add_heading(f"Ampel rot ({len(rot)})", 1)
        kurz = [n for c, n, _ in SPALTEN if c in ("bmk", "fid", "wh_profil", "rechenwert_m", "q_dc_ls", "q_calc_ls",
                                                  "q_2d_aniso_ls", "q_2d_ls", "warnungen")]
        t = _deutsch(rot)
        tabelle(t[[c for c in kurz if c in t.columns]].head(max_zeilen))
    if "Vergleich DC" in tab:
        doc.add_heading("Vergleich mit DC-Absenkung", 1)
        v = tab["Vergleich DC"]
        tabelle(v[[c for c in v.columns if c != "Hinweise"]].head(max_zeilen))
    doc.add_heading("Grenzen", 1)
    for t in GRENZEN:
        doc.add_paragraph(t, style="List Bullet")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(out_path)
    return out_path

