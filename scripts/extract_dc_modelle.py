#!/usr/bin/env python
"""Trích bộ ca chuẩn từ các model DC-Absenkung đã tính (chỉ ĐỌC nguồn).

Ghép model ``*.dba`` (đầu vào: hình học, GW, k, Stauer, giếng) với kết quả Q/R mà đội tính đã ghi
trong sổ Excel, rồi ghi:

* ``config/dc_referenzfaelle.parquet`` — mỗi dòng một ca đã tính, đủ đầu vào để tính lại;
* ``config/grabenprofil_modelle.json`` — hình học thật của từng ``wh_profil`` lấy từ model.

    python scripts/extract_dc_modelle.py            # dry-run
    python scripts/extract_dc_modelle.py --apply

Mặc định đọc trên M: (qua VPN mất 5–10 phút); ``--ft2``/``--ap`` trỏ tới bản chép cục bộ để nhanh hơn.

Quy tắc ghép FT2: số ``fid`` nằm trong tên file, GW lệch ≤ 0,01 m và chiều dài hố lệch < 0,06 m. Không
khớp thì bỏ và đếm, không đoán.
"""

from __future__ import annotations

import argparse
import collections
import json
import math
import re
import sys
from pathlib import Path
from typing import Any, Iterator

import numpy as np
import openpyxl
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from dc_absenkung.constants import CONFIG_DIR, source_dc_absenkung  # noqa: E402
from dc_absenkung.dba import DcModell, lese_dba  # noqa: E402
from dc_absenkung.naming import parse_wh_profil  # noqa: E402
from dc_absenkung.utils import use_utf8_stdout  # noqa: E402

use_utf8_stdout()

BASIS_M = Path("M:/e-325623_RML/15_Berechnung/02_Bauwasserhaltung")
FT2 = BASIS_M / "03_Berechnungen_Feintrassierung_Stufe_2" / "4_Berechnung_FT2"
AP = BASIS_M / "07_Bauwasserhaltung_Ausfuehrungsplanung" / "03_Bauwasserberechnung"
AP_TABELLE = "*_HE5_022_026_030_Berechnung_Wassermenge.xlsx"

GW_TOL_M = 0.011
LAENGE_TOL_M = 0.06

# Cột của từng sheet trong sổ FT2: chỉ số cột (0 = A) và số dòng tiêu đề.
_BERG = dict(fid=1, p=2, L=3, L2=4, gw=12, k=13, Q=16, R=18)
_NEU = dict(fid=1, p=3, L=4, L2=5, gw=13, Q=16, R=18)
_N = "Q_Berg_Neuberechnung_10_25_gbm_sharepoint_kopie.xlsx"
TABELLEN: list[tuple[str, str, int, dict[str, int]]] = [
    ("Berechnung_Q_Berg.xlsx", "3Q-ab 90 31.7.25", 2, _BERG),
    ("Berechnung_Q_Berg.xlsx", "4Q-ab 167 11.08.2025", 2, _BERG),
    ("Berechnung_Q_Berg.xlsx", "WH2S_KPALL_4,5_3.9.2025", 1, dict(fid=1, p=2, L=3, L2=4, gw=5, k=6, Q=7, R=9)),
    ("Berechnung_Q_Fisher.xlsx", "Fischer_1", 1, dict(fid=1, p=2, L=3, L2=4, gw=5, k=7, Q=11, R=13)),
    ("Berechnung_Q_Fisher.xlsx", "Fischer_2", 1, dict(fid=1, p=2, L=3, L2=4, gw=7, k=6, Q=11, R=13)),
    (_N, "Anpassungen_Berg_20251022", 2, _NEU),
    (_N, "Aenderungen_Berg_20251016", 2, _NEU),
    (_N, "Aenderungen_Fischer_20251021", 2, _NEU),
    (_N, "RV_Berg", 2, _NEU),
    (_N, "Schubgruben", 2, dict(fid=1, p=3, L=4, L2=5, gw=6, Q=9, R=11)),
]


def _zahl(v: Any) -> float | None:
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return float(v)
    try:
        return float(str(v).replace(",", "."))
    except ValueError:
        return None


def _ergebniszeilen(ordner: Path) -> Iterator[dict[str, Any]]:
    """Dòng có cả Q và R trong sổ FT2."""
    for datei, blatt, kopf, sp in TABELLEN:
        ws = openpyxl.load_workbook(ordner / datei, data_only=True, read_only=True)[blatt]
        for nr, z in enumerate(ws.iter_rows(values_only=True), 1):
            if nr <= kopf:
                continue
            w = {k: (z[i] if i < len(z) else None) for k, i in sp.items()}
            q, r = _zahl(w["Q"]), _zahl(w["R"])
            if not q or not r or not w["p"]:
                continue
            yield dict(
                tabelle=f"{datei} | {blatt} | Z{nr}", fid=str(w["fid"]), wh_profil=str(w["p"]).strip(),
                laenge_m=_zahl(w["L"]), laenge2_m=_zahl(w["L2"]), gw=_zahl(w["gw"]), q=q, r=r,
            )


def _sohle(m: DcModell) -> tuple[float, float, float, float]:
    """Hình chữ nhật đáy của hố nằm ngoài cùng bên trái (mái lùi vào mọi phía)."""
    g = min(m.baugruben, key=lambda b: min(p[0] for p in b.punkte))
    xs, ys = [p[0] for p in g.punkte], [p[1] for p in g.punkte]
    i = g.tiefe_m / math.tan(math.radians(g.boeschung_grad)) if g.boeschung_grad < 89.9 else 0.0
    return min(xs) + i, min(ys) + i, max(xs) - i, max(ys) - i


def _modellspalten(m: DcModell) -> dict[str, Any]:
    """Đầu vào của model, dạng phẳng."""
    g = m.baugruben[0]
    x0, y0, x1, y1 = _sohle(m)
    tiefe = m.rinne.tiefe_m if m.rinne else m.brunnen[0].tiefe_m
    ok = 0.0
    lagen = []
    for s in m.schichten:
        lagen.append((ok, s.unterkante_m, s.k_ms))
        ok = s.unterkante_m
    k = next((kk for _o, u, kk in lagen if tiefe <= u + 1e-9), lagen[-1][2])
    d: dict[str, Any] = dict(
        art=m.art, gw_m_ugok=m.gw_m_ugok, stauer_m_ugok=m.stauer_m_ugok,
        speicherkoeffizient=m.speicherkoeffizient, sicherheitsabstand_m=m.sicherheitsabstand_m,
        kf_ms=k, schichten=json.dumps([[round(o, 3), round(u, 3), kk] for o, u, kk in lagen]),
        n_graeben=len(m.baugruben), aushubtiefe_m=g.tiefe_m, boeschung_grad=g.boeschung_grad,
        breite_oben_m=g.breite_oben_m, laenge_oben_m=g.laenge_oben_m, sohlbreite_m=x1 - x0,
        rinnenanordnung=None, rinnentiefe_m=np.nan, rinnenabstand_m=np.nan, rinnenlaenge_m=np.nan,
        randabstand_m=np.nan, brunnentiefe_m=np.nan, brunnendurchmesser_m=np.nan, n_brunnen=0,
        sohle_xy=None, brunnen_xy=None,
    )
    if m.rinne:
        r = m.rinne
        d.update(
            rinnenanordnung=r.anordnung, rinnentiefe_m=r.tiefe_m, rinnenabstand_m=r.abstand_m or np.nan,
            rinnenlaenge_m=r.laenge_m, randabstand_m=0.5 * (x1 - x0) if r.anordnung == "einzel" else x0 - r.x1,
        )
    else:
        b = m.brunnen
        d.update(
            brunnentiefe_m=b[0].tiefe_m, brunnendurchmesser_m=b[0].durchmesser_mm / 1000.0, n_brunnen=len(b),
            sohle_xy=json.dumps([round(v, 3) for v in (x0, y0, x1, y1)]),
            brunnen_xy=json.dumps([[round(w.x, 2), round(w.y, 2)] for w in b]),
        )
    return d


def sammle_ft2(ordner: Path, buecher: Path) -> tuple[list[dict[str, Any]], dict[str, DcModell], dict[str, int]]:
    modelle: dict[str, DcModell] = {}
    zaehler: collections.Counter[str] = collections.Counter()
    for f in sorted(ordner.rglob("*.dba")):
        try:
            m = lese_dba(f)
        except (ValueError, OSError) as exc:
            print(f"  NICHT LESBAR {f.name}: {exc}", file=sys.stderr)
            zaehler["nicht lesbar"] += 1
            continue
        if m.art != "leer":
            modelle[f.relative_to(ordner).as_posix()] = m
    index: dict[str, list[str]] = collections.defaultdict(list)
    for name in modelle:
        for nr in set(re.findall(r"\d+", Path(name).name)):
            index[nr].append(name)

    faelle = []
    for z in _ergebniszeilen(buecher):
        if z["gw"] is None:
            zaehler["Wasserstand fehlt in Tabelle"] += 1
            continue
        treffer = set()
        for nr in set(re.findall(r"\d+", z["fid"])):
            for name in index.get(nr, []):
                m = modelle[name]
                lang = m.baugruben[0].laenge_oben_m
                if abs(m.gw_m_ugok - z["gw"]) <= GW_TOL_M and any(
                    v is not None and abs(lang - v) < LAENGE_TOL_M for v in (z["laenge_m"], z["laenge2_m"])
                ):
                    treffer.add(name)
        if not treffer:
            zaehler["kein passendes Modell"] += 1
            continue
        name = min(treffer)
        faelle.append(dict(
            quelle="FT2", modell=name, tabelle=z["tabelle"], fid=z["fid"], wh_profil=z["wh_profil"],
            q_dc_ls=z["q"], r_dc_m=z["r"], **_modellspalten(modelle[name]),
        ))
    return faelle, modelle, dict(zaehler)


def sammle_ap(ordner: Path) -> list[dict[str, Any]]:
    """Ausführungsplanung HE5-022/026/030: mỗi BMK một model nhiều lớp. KHÔNG dùng để suy công thức."""
    tabellen = [f for f in ordner.rglob(AP_TABELLE) if not f.name.startswith("~$")]
    if not tabellen:
        return []
    ws = openpyxl.load_workbook(max(tabellen, key=lambda f: f.name), data_only=True).worksheets[0]
    zeilen = list(ws.iter_rows(values_only=True))
    kopf = next(i for i, z in enumerate(zeilen) if "bmk" in z)
    oben = [str(c).replace("\n", " ") if c else "" for c in zeilen[kopf - 2]]
    i_bmk, i_prof = zeilen[kopf].index("bmk"), zeilen[kopf].index("wh_profil")
    i_q = next(i for i, t in enumerate(oben) if t.startswith("Entnahmemenge") and "Gesamt" in t)
    i_r = next(i for i, t in enumerate(oben) if t.startswith("Reichweite"))
    erg = {z[i_bmk]: z for z in zeilen[kopf + 1:] if z[i_bmk] and _zahl(z[i_q])}
    faelle = []
    for f in sorted(ordner.rglob("HE5-WHB-*.dba")):
        z = erg.get(f.name[:12])
        if z is None:
            continue
        faelle.append(dict(
            quelle="AP", modell=f.name, tabelle=max(tabellen, key=lambda t: t.name).name, fid=f.name[:12],
            wh_profil=z[i_prof], q_dc_ls=_zahl(z[i_q]), r_dc_m=_zahl(z[i_r]), **_modellspalten(lese_dba(f)),
        ))
    return faelle


def profilgeometrie(faelle: pd.DataFrame) -> dict[str, Any]:
    """Hình học thường gặp nhất của mỗi profil; ghi kèm số model và các giá trị khác."""
    felder = ("aushubtiefe_m", "boeschung_grad", "breite_oben_m", "sohlbreite_m", "n_graeben",
              "rinnenanordnung", "rinnenabstand_m", "randabstand_m", "rinnentiefe_m", "brunnentiefe_m")
    out = {}
    d = faelle[faelle.quelle == "FT2"].drop_duplicates("modell").copy()
    d["canonical"] = [parse_wh_profil(p).canonical for p in d.wh_profil]
    for profil, g in d.groupby("canonical"):
        eintrag: dict[str, Any] = {"n_modelle": int(len(g)), "art": g.art.mode()[0], "andere_werte": {}}
        for f in felder:
            w = g[f].dropna()
            if w.empty:
                continue
            w = w.round(2) if f != "rinnenanordnung" else w
            zahl = w.value_counts()
            eintrag[f] = zahl.index[0]
            if len(zahl) > 1:
                eintrag["andere_werte"][f] = {str(k): int(v) for k, v in zahl.iloc[1:5].items()}
        br = g[g.art == "brunnen"]
        if not br.empty:
            reihen, schritt = [], []
            for t in br.brunnen_xy:
                xy = np.array(json.loads(t))
                reihen.append(round(float(np.ptp(xy[:, 0])), 2))
                schritt.append(float(np.ptp(xy[:, 1])) / max(1, math.ceil(len(xy) / 2) - 1))
            eintrag["brunnenreihen_abstand_m"] = pd.Series(reihen).mode()[0]
            eintrag["brunnenabstand_m"] = round(float(np.median(schritt)), 2)
        out[profil] = json.loads(json.dumps(eintrag, default=lambda v: v.item()))
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ft2", type=Path, default=FT2, help="thư mục model Feintrassierung Stufe 2")
    ap.add_argument("--ap", type=Path, default=AP, help="thư mục Ausführungsplanung")
    ap.add_argument("--buecher", type=Path, default=None, help="thư mục sổ Excel FT2")
    ap.add_argument("--apply", action="store_true", help="ghi vào config/")
    args = ap.parse_args()
    buecher = args.buecher or source_dc_absenkung() / "02_Exceltabelle_Berechnug_Bauwasserhaltung"

    ft2, modelle, zaehler = sammle_ft2(args.ft2, buecher)
    d = pd.DataFrame(ft2 + sammle_ap(args.ap))
    print(f"FT2-Modelle: {len(modelle)} | nicht zugeordnet: {zaehler}")
    print(d.groupby(["quelle", "art"]).size().to_string())
    prof = profilgeometrie(d)
    a = d[(d.quelle == "AP") & (d.art == "rinne")]
    ap_profil = {} if a.empty else {
        "_hinweis": "Ausführungsplanung: eine Rinne in der Achse jedes Kabelgrabens, Länge = Abschnittslänge",
        "n_modelle": int(len(a)), "rinnenanordnung": str(a.rinnenanordnung.mode()[0]),
        "rinnentiefe_m": float(a.rinnentiefe_m.mode()[0]),
    }
    for p, e in prof.items():
        print(f"  {p:24s} n={e['n_modelle']:3d} {e['art']:7s} T={e['aushubtiefe_m']} oben={e['breite_oben_m']} "
              f"Sohle={e['sohlbreite_m']} Gräben={e['n_graeben']} Rinnen-/Reihenabstand="
              f"{e.get('rinnenabstand_m', e.get('brunnenreihen_abstand_m'))} {e['andere_werte'] or ''}")
    if not args.apply:
        print("\nDRY-RUN, nichts geschrieben.")
        return 0
    d.to_parquet(CONFIG_DIR / "dc_referenzfaelle.parquet", index=False)
    (CONFIG_DIR / "grabenprofil_modelle.json").write_text(
        json.dumps({
            "_quelle": "DC-Absenkung-Modelle Feintrassierung Stufe 2 (scripts/extract_dc_modelle.py)",
            "_hinweis": "Häufigster Wert je Profil; abweichende Werte mit Anzahl unter andere_werte.",
            "profile": prof,
            "ausfuehrungsplanung": ap_profil,
        }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n",
    )
    print("\nGeschrieben: config/dc_referenzfaelle.parquet, config/grabenprofil_modelle.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
