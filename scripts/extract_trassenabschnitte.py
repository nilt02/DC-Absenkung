#!/usr/bin/env python
"""Bóc tách sổ Excel Berechnung_Q_*.xlsx → config/trassenabschnitte.parquet.

Giai đoạn B của docs/Datenerfassung_Plan.md (Paket 1 phần Excel + Paket 2 phần mã).

    python scripts/extract_trassenabschnitte.py            # dry-run
    python scripts/extract_trassenabschnitte.py --apply

Bốn workbook có tên cột KHÁC NHAU cho cùng một thứ (``Pumpmenge Q l/s`` ↔
``pumpmenge_gesamt_l/s``, ``Reichwert`` ↔ ``reichweite``), nên phải ánh xạ qua khoá
đã chuẩn hoá chứ không so chuỗi thô.

Xử lý bắt buộc — docs/Datenerfassung_Plan.md §4b.4:

* Cột số lẫn chuỗi trạng thái (``trocken``, ``kein profil``) → tách sang ``status``,
  KHÔNG ép thành số.
* 9 dòng tiêu đề lọt vào vùng dữ liệu → loại và đếm.
* ``Wasserflurabstand`` dạng lớp (``"> 5"``, ``"1 -3"``) → giữ text + parse von/bis.
* Ô ``Bohrung`` ghép nhiều hố (``"Bis 19/20/18"``) → danh sách station_id.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from dc_absenkung import manifest as mf  # noqa: E402
from dc_absenkung.constants import CONFIG_DIR, STATUS_TOKENS, source_dc_absenkung  # noqa: E402
from dc_absenkung.naming import normalize_bohrung, parse_wh_profil  # noqa: E402
from dc_absenkung.utils import use_utf8_stdout  # noqa: E402

use_utf8_stdout()

PARSER_VERSION = "0.1.0"
SOURCE_VERSION, SOURCE_STATUS = "Stand_2025-10-22", "entwurf"

WORKBOOKS = [
    "02_Exceltabelle_Berechnug_Bauwasserhaltung/Berechnung_Q_Berg.xlsx",
    "02_Exceltabelle_Berechnug_Bauwasserhaltung/Berechnung_Q_Fisher.xlsx",
    "02_Exceltabelle_Berechnug_Bauwasserhaltung/Q_Berg_Neuberechnung_10_25_gbm_sharepoint_kopie.xlsx",
]

#: khoá chuẩn hoá -> tên cột đầu ra
COLUMN_ALIASES: dict[str, str] = {
    "sch": "sch", "id": "sch",
    "fid": "fid", "fidsub": "fid_sub",
    "whprofil": "wh_profil",
    "laenge": "laenge_m", "laenge2": "laenge_2_m",
    "min": "wfa_min", "max": "wfa_max", "diff": "wfa_diff", "mean": "wfa_mean",
    "median": "wfa_median", "variance": "wfa_variance", "stdev": "wfa_stdev",
    "majority": "wfa_majority",
    "rechenwert": "rechenwert_m",
    "wasserflurabstand": "wfa_klasse",
    "mindesttiefewasserh": "mindesttiefe_m",
    "verwendetkfwert": "kf_verwendet_ms", "verwendeterkfwert": "kf_verwendet_ms",
    "kfwert": "kf_gemessen_ms",
    "trockenberechnen": "status", "doing": "status",
    "bohrung": "bohrung_raw",
    "pumpmengeqls": "q_ls", "pumpmengegesamtls": "q_ls",
    "pumpmenge1mls": "q_1m_ls",
    "reichwert": "reichweite_m", "reichweite": "reichweite_m",
    "absenktrichterradius": "absenktrichter_radius_m",
    "horizontaldrainage": "horizontaldrainage",
    "brunnen": "brunnen", "abstandbrunnnen": "brunnen_abstand",
    "abstandbrunnen": "brunnen_abstand",
    "berechneteabsenkung": "absenkung_m",
    "anmerkungen": "anmerkung", "bemerkung": "anmerkung", "kommentar": "anmerkung",
}

NUMERIC_COLS = [
    "laenge_m", "laenge_2_m", "wfa_min", "wfa_max", "wfa_diff", "wfa_mean",
    "wfa_median", "wfa_variance", "wfa_stdev", "wfa_majority", "rechenwert_m",
    "mindesttiefe_m", "kf_verwendet_ms", "kf_gemessen_ms", "q_ls", "q_1m_ls",
    "reichweite_m", "absenktrichter_radius_m", "absenkung_m",
]

_KLASSE = re.compile(r"^\s*(?:(?P<op>[<>])\s*(?P<one>[\d,.]+)|(?P<a>[\d,.]+)\s*[-–]\s*(?P<b>[\d,.]+))\s*$")


def _key(name: object) -> str:
    return re.sub(r"[^a-z0-9]", "", str(name).lower())


def _to_float(v: object) -> float | None:
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return None
    s = str(v).strip().replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return None


def parse_wfa_klasse(raw: object) -> tuple[float | None, float | None]:
    """``"> 5"`` → (5, None); ``"1 -3"`` → (1, 3). Không parse được → (None, None)."""
    m = _KLASSE.match(str(raw or ""))
    if not m:
        return None, None
    if m.group("op"):
        v = _to_float(m.group("one"))
        return (v, None) if m.group("op") == ">" else (None, v)
    return _to_float(m.group("a")), _to_float(m.group("b"))


def read_sheet(path: Path, sheet: str) -> pd.DataFrame | None:
    """Đọc một sheet nếu nó là bảng đoạn tuyến (có cột ``wh_profil``)."""
    raw = pd.read_excel(path, sheet_name=sheet, header=None)
    if raw.empty:
        return None
    hdr_row = None
    for i in range(min(4, len(raw))):
        if any(_key(v) == "whprofil" for v in raw.iloc[i]):
            hdr_row = i
            break
    if hdr_row is None:
        return None

    df = pd.read_excel(path, sheet_name=sheet, header=hdr_row)
    out = pd.DataFrame(index=df.index)
    seen: Counter[str] = Counter()
    for col in df.columns:
        dst = COLUMN_ALIASES.get(_key(col))
        if dst is None:
            continue
        seen[dst] += 1
        # Cột trùng tên (vd 2 lần absenktrichter_radius) -> giữ cái ĐẦU, cái sau
        # đổi hậu tố thay vì đè, để không mất số liệu một cách im lặng.
        if seen[dst] > 1:
            dst = f"{dst}_{seen[dst]}"
        out[dst] = df[col]
    if "wh_profil" not in out.columns:
        return None
    out["quelle_datei"] = path.name
    out["quelle_sheet"] = sheet
    return out


#: Cột định danh — LUÔN là chuỗi. ``fid`` phần lớn là số nhưng có giá trị như
#: ``"454_1"`` (đoạn bị tách làm đôi); ép sang số là mất thông tin phân đoạn, mà
#: để kiểu hỗn hợp thì parquet không ghi được.
ID_COLS = ["sch", "fid", "fid_sub"]


def _as_id(s: pd.Series) -> pd.Series:
    def one(v: object) -> object:
        if v is None or (isinstance(v, float) and pd.isna(v)):
            return pd.NA
        if isinstance(v, float) and v.is_integer():
            return str(int(v))
        return str(v).strip()

    return s.map(one).astype("string")


def normalize(df: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, int]]:
    stats: dict[str, int] = {}
    d = df.copy()
    for c in ID_COLS:
        if c in d.columns:
            d[c] = _as_id(d[c])

    # --- dòng tiêu đề lọt vào dữ liệu -------------------------------------
    parsed = d["wh_profil"].map(parse_wh_profil)
    is_hdr = parsed.map(lambda p: p.is_header_row)
    stats["dong_tieu_de_bi_loai"] = int(is_hdr.sum())
    d, parsed = d[~is_hdr].copy(), parsed[~is_hdr]

    d = d[d["wh_profil"].notna()].copy()
    parsed = parsed.loc[d.index]

    # --- giải mã mã mặt cắt -----------------------------------------------
    d["profil_n_systeme"] = parsed.map(lambda p: p.n_systeme)
    d["profil_bauform"] = parsed.map(lambda p: p.bauform)
    d["profil_suffix_wert"] = parsed.map(lambda p: p.suffix_value)
    d["profil_suffix_bedeutung"] = parsed.map(lambda p: p.suffix_means)
    d["profil_ist_schubgrube"] = parsed.map(lambda p: p.is_schubgrube)
    d["profil_ist_sonderbau"] = parsed.map(lambda p: p.is_sonderbau)
    d["profil_hinweis"] = parsed.map(lambda p: p.note)

    # --- tách trạng thái khỏi cột số --------------------------------------
    status = pd.Series(pd.NA, index=d.index, dtype="object")
    if "status" in d.columns:
        status = d["status"].map(lambda v: STATUS_TOKENS.get(str(v).strip().lower(), pd.NA))
    hits = 0
    for col in NUMERIC_COLS:
        if col not in d.columns:
            continue
        txt = d[col].map(lambda v: STATUS_TOKENS.get(str(v).strip().lower()))
        hits += int(txt.notna().sum())
        status = status.where(status.notna(), txt)
        d[col] = pd.to_numeric(
            d[col].map(lambda v: str(v).replace(",", ".") if isinstance(v, str) else v),
            errors="coerce",
        )
    d["status"] = status
    stats["chuoi_trang_thai_trong_cot_so"] = hits

    # --- Wasserflurabstand dạng lớp ---------------------------------------
    if "wfa_klasse" in d.columns:
        vb = d["wfa_klasse"].map(parse_wfa_klasse)
        d["wfa_von_m"] = vb.map(lambda t: t[0])
        d["wfa_bis_m"] = vb.map(lambda t: t[1])
        stats["wfa_klasse_parse_duoc"] = int(
            (d["wfa_von_m"].notna() | d["wfa_bis_m"].notna()).sum()
        )

    # --- bí danh hố khoan --------------------------------------------------
    # Chỉ các sheet của Fischer mới có cột Bohrung. Dòng KHÔNG có ô nào phải là
    # "không áp dụng" (pd.NA), không phải "ánh xạ thất bại" — nhập nhèm hai thứ này
    # làm 1 686/1 717 dòng hiện ra như lỗi trong khi thực tế chỉ có vài chục.
    if "bohrung_raw" in d.columns:
        has_raw = d["bohrung_raw"].notna() & (d["bohrung_raw"].astype(str).str.strip() != "")
        al = d.loc[has_raw, "bohrung_raw"].map(normalize_bohrung)
        d["bohrung_stations"] = [[] for _ in range(len(d))]
        d.loc[has_raw, "bohrung_stations"] = al.map(lambda a: a.stations)
        d["bohrung_unmapped"] = pd.array([pd.NA] * len(d), dtype="boolean")
        d.loc[has_raw, "bohrung_unmapped"] = al.map(lambda a: a.unmapped).astype("boolean")
        d["bohrung_hinweis"] = ""
        d.loc[has_raw, "bohrung_hinweis"] = al.map(lambda a: a.note)
        stats["bohrung_angegeben"] = int(has_raw.sum())
        stats["bohrung_unmapped"] = int((d["bohrung_unmapped"] == True).sum())  # noqa: E712
    else:
        d["bohrung_stations"] = [[] for _ in range(len(d))]
        d["bohrung_unmapped"] = pd.array([pd.NA] * len(d), dtype="boolean")
        d["bohrung_hinweis"] = ""

    return d.reset_index(drop=True), stats


def add_completeness(d: pd.DataFrame) -> pd.DataFrame:
    """Cờ tin cậy theo TỪNG chiều + mức tổng — docs/Datenerfassung_Plan.md §4b.1.

    Mức tổng = mức XẤU NHẤT trong ba chiều. Không lấy trung bình, không làm tròn lên.
    """
    n = len(d)
    has_raster = d["rechenwert_m"].notna() if "rechenwert_m" in d.columns else pd.Series(False, index=d.index)
    has_klasse = d["wfa_von_m"].notna() | d["wfa_bis_m"].notna() if "wfa_von_m" in d.columns else pd.Series(False, index=d.index)
    d["src_wasserstand"] = [
        "raster" if r else ("nachbarstation" if k else "annahme")
        for r, k in zip(has_raster.fillna(False), has_klasse.fillna(False))
    ]

    # Địa tầng: chưa ghép được gì ở giai đoạn này -> toàn bộ còn là giả định 20 m.
    d["src_schichtung"] = "annahme_20m"

    has_kf = d["kf_gemessen_ms"].notna() if "kf_gemessen_ms" in d.columns else pd.Series(False, index=d.index)
    has_kf_used = d["kf_verwendet_ms"].notna() if "kf_verwendet_ms" in d.columns else pd.Series(False, index=d.index)
    d["src_kf"] = [
        "feldversuch" if g else ("koernung" if u else "annahme_2e-4")
        for g, u in zip(has_kf.fillna(False), has_kf_used.fillna(False))
    ]
    d["dist_bohrung_m"] = pd.NA          # cần toạ độ đoạn tuyến -> giai đoạn C

    rank = {
        "src_wasserstand": {"raster": 1, "nachbarstation": 2, "annahme": 3},
        "src_schichtung": {"bohrung": 1, "interpoliert": 2, "annahme_20m": 3},
        "src_kf": {"feldversuch": 1, "koernung": 2, "annahme_2e-4": 3},
    }
    levels = pd.DataFrame({c: d[c].map(m) for c, m in rank.items()})
    d["completeness_level"] = levels.max(axis=1).astype("Int64")
    d["completeness_note"] = [
        "; ".join(
            f"{c}={d.at[i, c]}" for c in rank if rank[c][d.at[i, c]] == lvl
        )
        for i, lvl in zip(d.index, d["completeness_level"])
    ] if n else []
    return d


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--root", type=Path, default=None)
    args = ap.parse_args()

    root = args.root or source_dc_absenkung()
    paths = [root / w for w in WORKBOOKS]
    missing = [p for p in paths if not p.exists()]
    if missing:
        for p in missing:
            print(f"KHÔNG THẤY: {p}", file=sys.stderr)
        return 2

    entries = [
        mf.source_entry(p, source_version=SOURCE_VERSION, source_status=SOURCE_STATUS)
        for p in paths
    ]
    manifest_path = CONFIG_DIR / "manifest_trassen.json"
    if not args.force and mf.unchanged(manifest_path, entries, PARSER_VERSION):
        print("Nguồn và parser không đổi -> no-op. Dùng --force để bóc lại.")
        return 0

    print(f"CẢNH BÁO: nguồn là bản làm việc ({SOURCE_VERSION}) — không phải hồ sơ phát hành.\n")

    frames = []
    for p in paths:
        xl = pd.ExcelFile(p)
        for sheet in xl.sheet_names:
            part = read_sheet(p, sheet)
            if part is not None and len(part):
                frames.append(part)
                print(f"  {p.name:52s} / {sheet:28s} {len(part):5d} dòng")
    if not frames:
        print("Không sheet nào có cột wh_profil.", file=sys.stderr)
        return 1

    raw = pd.concat(frames, ignore_index=True)
    d, stats = normalize(raw)
    d = add_completeness(d)

    print(f"\nTổng: {len(d)} đoạn từ {len(frames)} sheet")
    for k, v in stats.items():
        print(f"  {k:34s} {v:6d}")

    print("\n  --- TRẠNG THÁI ---")
    for k, v in d["status"].value_counts(dropna=False).items():
        print(f"  {str(k):22s} {v:6d}")

    print("\n  --- MỨC TIN CẬY (mức tổng = xấu nhất trong 3 chiều) ---")
    for lvl, grp in d.groupby("completeness_level", dropna=False):
        laenge = grp["laenge_m"].sum() if "laenge_m" in grp else 0
        print(f"  mức {lvl}: {len(grp):5d} đoạn | tổng dài {laenge:9.1f} m")
    print("\n  nguồn Wasserstand:", d["src_wasserstand"].value_counts().to_dict())
    print("  nguồn kf         :", d["src_kf"].value_counts().to_dict())

    prof = d["wh_profil"].value_counts()
    print(f"\n  mã mặt cắt khác nhau: {len(prof)}")
    unklar = d[d["profil_hinweis"].astype(str).str.len() > 0]["wh_profil"].value_counts()
    if len(unklar):
        print(f"  mã chưa giải mã được: {len(unklar)} -> {list(unklar.index)[:6]}")

    if not args.apply:
        print("\nDRY-RUN — chưa ghi gì. Thêm --apply để ghi vào config/.")
        return 0

    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    out = d.copy()
    out["bohrung_stations"] = out["bohrung_stations"].map(
        lambda v: list(v) if isinstance(v, list) else []
    )
    # Sổ Excel trộn kiểu trong cùng một cột (``fid`` có "454_1", ``wfa_klasse`` có
    # "> 5"). Cột nào KHÔNG phải số/bool/list thì ép hết sang string — nếu không,
    # parquet chết ở cột đầu tiên gặp phải và ta lại vá từng cột một.
    for col in out.columns:
        if col == "bohrung_stations" or out[col].dtype != object:
            continue
        out[col] = out[col].map(lambda v: pd.NA if pd.isna(v) else str(v)).astype("string")
    out.to_parquet(CONFIG_DIR / "trassenabschnitte.parquet", index=False)

    # Bản nháp bảng bí danh — script chỉ SINH, người duyệt mới chốt (§4b.4).
    alias: dict[str, dict] = {}
    if "bohrung_raw" in d.columns:
        for raw_v, grp in d[d["bohrung_raw"].notna()].groupby("bohrung_raw"):
            r = grp.iloc[0]
            alias[str(raw_v)] = {
                "stations": list(r["bohrung_stations"]),
                "unmapped": bool(r["bohrung_unmapped"]),
                "note": str(r["bohrung_hinweis"] or ""),
                "n_abschnitte": int(len(grp)),
            }
    (CONFIG_DIR / "bohrung_alias.json").write_text(
        json.dumps(alias, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    mf.write(
        manifest_path,
        mf.build(
            entries,
            parser_version=PARSER_VERSION,
            outputs={"trassenabschnitte": len(out), "bohrung_alias": len(alias)},
            **{k: v for k, v in stats.items()},
        ),
    )
    print(f"\nĐã ghi trassenabschnitte.parquet ({len(out)}) + bohrung_alias.json ({len(alias)})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
