#!/usr/bin/env python
"""Kiểm bảng Planer theo BMK (Ausführungsplanung, ``*_Berechnung_Wassermenge.xlsx``) — chỉ ĐỌC bảng.

Mỗi BMK một dòng: Q như DC-Absenkung ở HGW5 (kf Mittelwert như các model của đội), Q với kf 90 %, Q và
lượng bơm mỗi ngày ở MGW, chiều sâu rãnh cần thiết, mặt cắt số nhiều lớp, đèn. Có cột kết quả của đội
thì so và ghi độ lệch. Báo cáo tiếng Đức (Excel + Markdown) vào ``reports/Planertabelle/<ngày>_<bảng>/``.

    python scripts/pruefe_planertabelle.py <bang.xlsx> [--modelle <thư mục .dba>] [--ohne-querschnitt]

``--modelle``: thư mục (đệ quy) chứa model DC-Absenkung ``HE5-WHB-0262_….dba`` của chính các BMK đó ⇒ lấy
Stauer (bảng không có) và chiều sâu rãnh từ model, và báo khi model được dựng với số khác bảng.
Không có model: Stauer = nóc lớp đáy ít thấm, nếu không thì giả định max(20 m, đáy mô hình) và ghi rõ.
"""

from __future__ import annotations

import argparse
import re
import sys
import time
from datetime import date
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from dc_absenkung.constants import REPORTS_DIR  # noqa: E402
from dc_absenkung.dba import DcModell, lese_dba  # noqa: E402
from dc_absenkung.planertabelle import lese_planertabelle, pruefe_zeile  # noqa: E402
from dc_absenkung.reporting import export_excel_report, export_markdown_report  # noqa: E402
from dc_absenkung.stratigraphy import load_grabenprofil_katalog, load_grabenprofil_modelle  # noqa: E402
from dc_absenkung.utils import use_utf8_stdout  # noqa: E402

use_utf8_stdout()

_BMK = re.compile(r"^(HE\d+-WHB-\d{4})", re.IGNORECASE)

VERFAHREN_AP = [
    "Ausführungsplanung: eine Rinne in der Achse jedes Kabelgrabens, Kontrollpunkt an der Sohlenecke, "
    "Rinnenlänge = Abschnittslänge; Mengen je Kabelgraben wie in der Planertabelle.",
    "kf je Schicht = Mittelwert des Kf-Modells, wie in den DC-Modellen der Sektionen HE5_022_026_030 (15 von 15); "
    "„Q mit kf 90 %“ als obere Abschätzung.",
    "Stauer: aus dem DC-Modell des BMK, sonst Oberkante einer gering durchlässigen Basisschicht (kf ≤ 1·10⁻⁶ m/s), "
    "sonst Annahme max(20 m, Unterkante des Untergrundmodells).",
    "Drainagentiefe erforderlich: kleinste Tiefe in 0,1-m-Schritten ab 2,4 m, bei der das Absenkziel "
    "(Sohle + 0,5 m) an der Sohlenecke gehalten wird.",
    "Fördermenge bei MGW: Q bei mittlerem Grundwasserstand je Tag; mit der Bauzeit des Abschnitts zu multiplizieren.",
]


def lade_modelle(ordner: Path | None) -> dict[str, tuple[Path, DcModell]]:
    """BMK → (file, model); nhiều file cho một BMK ⇒ lấy file sửa sau cùng."""
    if ordner is None:
        return {}
    out: dict[str, tuple[Path, DcModell]] = {}
    for f in sorted(ordner.rglob("*.dba"), key=lambda p: p.stat().st_mtime):
        m = _BMK.match(f.name)
        if m:
            out[m.group(1).upper()] = (f, lese_dba(f))
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("tabelle", type=Path, help="Planertabelle *_Berechnung_Wassermenge.xlsx")
    ap.add_argument("--blatt", default=None, help="Tabellenblatt (Standard: erstes)")
    ap.add_argument("--modelle", type=Path, default=None, help="Ordner mit DC-Absenkung-Modellen der BMK")
    ap.add_argument("--ohne-querschnitt", action="store_true", help="ohne numerischen Querschnitt (schneller)")
    ap.add_argument("--out", type=Path, default=None, help="Ausgabeordner")
    args = ap.parse_args()

    t0 = time.time()
    zeilen = lese_planertabelle(args.tabelle, args.blatt)
    modelle_dba = lade_modelle(args.modelle)
    katalog, profile = load_grabenprofil_katalog(), load_grabenprofil_modelle()
    print(f"{args.tabelle.name}: {len(zeilen)} BMK, {len(modelle_dba)} DC-Modelle")

    erg = []
    for z in zeilen:
        f, m = modelle_dba.get(z.bmk.upper(), (None, None))
        r = pruefe_zeile(z, katalog=katalog, modelle=profile, dc_modell=m, querschnitt=not args.ohne_querschnitt)
        r["modell"] = f.name if f else ""
        erg.append(r)
    df = pd.DataFrame(erg)

    stamm = args.tabelle.stem
    out = args.out or REPORTS_DIR / "Planertabelle" / f"{date.today():%Y-%m-%d}_{stamm}"
    titel = f"Bauwasserhaltung – Prüfung der Planertabelle {args.tabelle.name}"
    xlsx = export_excel_report(df, out / f"Pruefung_{stamm}.xlsx", entwurf_warnings=[], verfahren=VERFAHREN_AP, title=titel)
    md = export_markdown_report(df, out / f"Pruefung_{stamm}.md", entwurf_warnings=[], verfahren=VERFAHREN_AP, title=titel)

    v = df[df.get("delta_q_pct", pd.Series(dtype=float)).notna()] if "delta_q_pct" in df else df.iloc[:0]
    print(f"berechnet {int((df.status_berechnet == 'berechnen').sum())}, trocken {int((df.status_berechnet == 'trocken').sum())}, "
          f"rot {int((df.ampel == 'rot').sum())}, gelb {int((df.ampel == 'gelb').sum())}")
    if not v.empty:
        a = v.delta_q_pct.abs()
        print(f"Vergleich mit der Tabelle ({len(v)} BMK): |Abweichung| Median {a.median():.1f} %, max {a.max():.1f} %")
    print(f"{xlsx}\n{md}\n({time.time() - t0:.0f} s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
