#!/usr/bin/env python
"""Kiểm định tầng dữ liệu đầu vào (không tính Q).

    python scripts/qa_report.py            # chỉ in
    python scripts/qa_report.py --apply    # ghi reports/QA_Datenlage.xlsx

In: cảnh báo ``entwurf``, catalogue/override hình học, alias lỗ khoan, trạng thái ``petro_hydro_mapping``,
nguồn hình học theo profil (số đoạn + km) và cờ hiệu lực của kf Körnung.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from dc_absenkung.constants import CONFIG_DIR, REPORTS_DIR  # noqa: E402
from dc_absenkung.reporting import collect_entwurf_warnings  # noqa: E402
from dc_absenkung.stratigraphy import (  # noqa: E402
    load_grabenprofil_katalog,
    load_grabenprofil_overrides,
    load_petro_mapping,
    resolve_graben_geometrie,
)
from dc_absenkung.utils import use_utf8_stdout  # noqa: E402

use_utf8_stdout()

VERFAHREN = ("beyer", "hazen", "seiler", "seelheim", "usbr")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apply", action="store_true", help="reports/QA_Datenlage.xlsx schreiben")
    args = ap.parse_args()

    for w in collect_entwurf_warnings(CONFIG_DIR):
        print(f"ENTWURF: {w}")
    katalog, overrides, pm = load_grabenprofil_katalog(), load_grabenprofil_overrides(), load_petro_mapping()
    alias_path = CONFIG_DIR / "bohrung_alias.json"
    aliases = json.loads(alias_path.read_text(encoding="utf-8")) if alias_path.exists() else {}
    print(f"Grabenprofil-Katalog: {len(katalog.get('profile', {}))} Profile, {len(overrides.get('overrides', {}))} manuell")
    print(f"Bohrungs-Aliase: {len(aliases)}, davon nicht zugeordnet {sum(1 for v in aliases.values() if v.get('unmapped'))}")
    print(f"petro_hydro_mapping: geprüft = {pm.get('_geprueft', False)}")

    try:
        df = pd.read_parquet(CONFIG_DIR / "trassenabschnitte.parquet")
        kdf = pd.read_parquet(CONFIG_DIR / "kf_korn.parquet")
    except ImportError:
        print("pyarrow fehlt: pip install pyarrow", file=sys.stderr)
        return 2

    geo = [resolve_graben_geometrie(v, katalog, overrides) for v in df.wh_profil]
    df["Profil"] = [g.canonical or str(v) for g, v in zip(geo, df.wh_profil)]
    df["Geometrie aus"] = [g.geometrie_quelle for g in geo]
    geometrie = (
        df.groupby(["Profil", "Geometrie aus"], dropna=False)
        .agg(Abschnitte=("laenge_m", "size"), Laenge=("laenge_m", "sum")).reset_index()
        .assign(Laenge=lambda d: (d.Laenge / 1000).round(2)).rename(columns={"Laenge": "Länge [km]"})
        .sort_values("Länge [km]", ascending=False)
    )
    print("\nGeometrie aus:")
    print(geometrie.groupby("Geometrie aus")[["Abschnitte", "Länge [km]"]].sum().to_string())

    zeilen = []
    for m in VERFAHREN:
        col, flg = f"kf_{m}", f"{m}_gueltig"
        if col in kdf and flg in kdf:
            n = int(kdf[col].notna().sum())
            ok, aus = int((kdf[flg] == True).sum()), int((kdf[flg] == False).sum())  # noqa: E712
            zeilen.append({"Verfahren": m, "Werte": n, "gültig": ok, "außerhalb des Gültigkeitsbereichs": aus,
                           "ungeprüft": n - ok - aus})
    kf = pd.DataFrame(zeilen)
    print("\nkf aus Körnung:")
    print(kf.to_string(index=False))

    if not args.apply:
        print("\nNichts geschrieben (--apply schreibt reports/QA_Datenlage.xlsx).")
        return 0
    out = REPORTS_DIR / "QA_Datenlage.xlsx"
    out.parent.mkdir(parents=True, exist_ok=True)
    with pd.ExcelWriter(out, engine="openpyxl") as xw:
        geometrie.to_excel(xw, sheet_name="Geometrie", index=False)
        kf.to_excel(xw, sheet_name="kf Körnung", index=False)
    print(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
