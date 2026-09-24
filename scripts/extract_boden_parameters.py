#!/usr/bin/env python
"""Bóc tách BoMe Anhang 6 (Datenbankauszug) → config/boden_*.parquet.

Giai đoạn A của docs/Datenerfassung_Plan.md (Paket 3 + Paket 4).

    python scripts/extract_boden_parameters.py            # dry-run (mặc định)
    python scripts/extract_boden_parameters.py --apply    # ghi thật
    python scripts/extract_boden_parameters.py --apply --force   # bỏ qua no-op

Ba bẫy của nguồn, xử lý ngay tại đây — xem docs/Datenerfassung_Plan.md §3 Paket 3:

* ``Endteufe`` là **cao độ m NN**, không phải chiều sâu (GOK − Endteufe ≥ 0 ở 785/785 hố).
  Xuất ra tên ``bome_endteufe_m_nn``, và tính thêm ``bome_bohrtiefe_m`` cho rõ nghĩa.
* ``Schicht_OK``/``Schicht_UK`` là **chiều sâu dưới GOK** — ngược hệ quy chiếu với
  ``Endteufe`` trong CÙNG một sheet. Xuất cả hai dạng: ``*_m_ugok`` và ``*_m_nn``.
* Sentinel ``-999`` ở ``Probenanfang``/``Probenende``.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from dc_absenkung import manifest as mf  # noqa: E402
from dc_absenkung.constants import CONFIG_DIR, SENTINEL_NUMERIC, source_bome  # noqa: E402
from dc_absenkung.kf import flags_fuer_dataframe  # noqa: E402
from dc_absenkung.naming import station_key  # noqa: E402
from dc_absenkung.utils import use_utf8_stdout  # noqa: E402

use_utf8_stdout()

PARSER_VERSION = "0.2.0"

SHEET_HAUPT = "Datenbank_Boden_Fels"
SHEET_KL = "Abfrage_Körnungslinie_GTB_konfo"

#: Cột nhận diện/ngữ cảnh — mọi cột SAU ``kurz`` là kết quả thí nghiệm.
CTX_LAST = "kurz"

#: Cột do script tự thêm, không phải dữ liệu nguồn.
HELPER_COLS = {"station_id", "station_key", "gok", "endteufe", "Kreuzungsname", "versuch"}

#: Cột ngữ cảnh mẫu mà V3 dời ra SAU ``kurz`` (V2 đặt trước). Không loại thì chúng
#: lọt vào ``boden_ergebnisse`` thành "thông số" dạng text.
CTX_AFTER_KURZ = {"Ansprache Labor", "Bodengruppe DIN 18196 nach Laborversuch"}

#: Deckblatt của V2 lẫn V3 đều KHÔNG ghi Revision/Freigabe -> vẫn là bản nháp.
#: Số phiên bản đọc từ tên file (``_source_version``).
SOURCE_STATUS = "entwurf"


def _source_version(path: Path) -> str:
    m = re.search(r"_(V\d+)\.xlsx$", path.name)
    return f"{m.group(1) if m else path.stem}_draft"


def _normalize_schema(df: pd.DataFrame) -> pd.DataFrame:
    """Đưa header V3 về tên cột mà các hàm build_* dùng (V2).

    V3 (2026-09-24) đổi schema sheet ``Datenbank_Boden_Fels``, không báo trước:

    * ``Kreuzungsname`` → ``Bau-ID`` (cùng trị số ở 98,9 % hố khoan V2∩V3).
    * ``versuch`` bị BỎ. Ở V2 nó = ``Probename + "-" + kurz`` khi có kết quả và
      TRỐNG (12 424 dòng) khi chưa có — V3 thay chỗ trống đó bằng cột tường minh
      ``Ergebnis vorhanden`` (Ja/Nein; ``Nein`` = đã giao làm, CHƯA có số, 9 051
      dòng toàn trống trị số). Dựng lại ``versuch`` cho MỌI dòng + giữ cờ
      ``ergebnis_vorhanden`` ⇒ muốn tập V2 thì lọc ``ergebnis_vorhanden == True``.
    * ``Ansprache Labor``/``Bodengruppe DIN 18196`` dời ra sau ``kurz``.
    * thêm 2 cột ``Unnamed`` rỗng ở cuối — phải loại, nếu không bị coi là thí nghiệm.
    """
    d = df.loc[:, [c for c in df.columns if not str(c).startswith("Unnamed")]].copy()
    if "Kreuzungsname" not in d.columns and "Bau-ID" in d.columns:
        d["Kreuzungsname"] = d["Bau-ID"]
    if "versuch" not in d.columns:
        ok = d["Probename"].notna() & d["kurz"].notna()
        d["versuch"] = (d["Probename"].astype(str) + "-" + d["kurz"].astype(str)).where(ok)
    return d


# ---------------------------------------------------------------------------
# Tiện ích
# ---------------------------------------------------------------------------


def _num(s: pd.Series) -> pd.Series:
    """Ép sang số, đổi sentinel thành NaN.

    Nguồn trộn hai kiểu thập phân: phần lớn cột là float thật, nhưng
    ``Korngröße mm`` lại là CHUỖI dấu phẩy kiểu Đức (``"31,5"``). ``to_numeric``
    thẳng sẽ trả NaN cho toàn cột và bảng đầu ra rỗng mà không báo lỗi.
    """
    if s.dtype == object:
        s = s.astype(str).str.strip().str.replace(",", ".", regex=False)
    out = pd.to_numeric(s, errors="coerce")
    return out.mask(out.isin(SENTINEL_NUMERIC))


def _sentinel_mask(df: pd.DataFrame, cols: list[str]) -> pd.Series:
    m = pd.Series(False, index=df.index)
    for c in cols:
        if c in df.columns:
            m |= pd.to_numeric(df[c], errors="coerce").isin(SENTINEL_NUMERIC)
    return m


def _first(s: pd.Series):
    nn = s.dropna()
    return nn.iloc[0] if len(nn) else np.nan


# ---------------------------------------------------------------------------
# Đọc nguồn
# ---------------------------------------------------------------------------


def read_haupt(path: Path) -> tuple[pd.DataFrame, dict[str, str], dict[str, str]]:
    """Trả ``(df, gruppe_je_spalte, langname_je_spalte)``.

    Sheet có 3 dòng tiêu đề: dòng 0 = mã nhóm thí nghiệm (KGV, KFB, SVD…),
    dòng 1 = tên kèm đơn vị, dòng 2 = tên dùng làm header.
    """
    head = pd.read_excel(path, sheet_name=SHEET_HAUPT, header=None, nrows=3)
    df = pd.read_excel(path, sheet_name=SHEET_HAUPT, header=2)

    gruppe = head.iloc[0].ffill()          # mã nhóm trải ngang, phải ffill
    langname = head.iloc[1]
    g_map, l_map = {}, {}
    for i, col in enumerate(df.columns):
        if i < len(gruppe):
            g = gruppe.iloc[i]
            g_map[col] = "" if pd.isna(g) else str(g).strip()
        if i < len(langname):
            v = langname.iloc[i]
            l_map[col] = str(col) if pd.isna(v) else str(v).strip()
    return df, g_map, l_map


# ---------------------------------------------------------------------------
# Các bảng đầu ra
# ---------------------------------------------------------------------------


def build_index(df: pd.DataFrame) -> pd.DataFrame:
    """1 dòng / hố khoan."""
    d = df.copy()
    d["gok"] = _num(d["GOK"])
    d["endteufe"] = _num(d["Endteufe"])
    g = d.groupby("station_id", as_index=False).agg(
        projekt=("Projekt", _first),
        segment=("Segment", _first),
        kreuzungsname=("Kreuzungsname", _first),
        kreuzungsname_trivial=("Kreuzungsname_Trivial", _first),
        bome_gok_m_nn=("gok", _first),
        bome_endteufe_m_nn=("endteufe", _first),
        n_proben=("Probename", pd.Series.nunique),
        n_zeilen=("Projekt", "size"),
    )
    # Chiều sâu khoan = GOK − Endteufe. Chỉ giữ khi không âm; âm nghĩa là một trong
    # hai trị số sai hệ quy chiếu -> để NaN + cờ, không "sửa" bằng abs().
    tiefe = g["bome_gok_m_nn"] - g["bome_endteufe_m_nn"]
    g["bome_bohrtiefe_m"] = tiefe.where(tiefe >= 0)
    g["bezug_verdacht"] = tiefe.notna() & (tiefe < 0)
    g["station_key"] = g["station_id"].map(station_key)
    return g


def build_schichten(df: pd.DataFrame) -> pd.DataFrame:
    """Địa tầng — mỗi lớp một dòng, đã loại trùng theo (hố, OK, UK)."""
    cols = {
        "Schicht-Nr": "schicht_nr",
        "Petro (Feld)": "petro",
        "Hauptanteil (Feld)": "hauptanteil",
        "Genese (Feld)": "genese",
        "Stratigraphie (Feld)": "stratigraphie",
        "Farbe (Feld)": "farbe",
        "Zusatz (Feld)": "zusatz",
        "Kalkgehalt (Feld)": "kalkgehalt",
        "Bohrgut (Feld)": "bohrgut",
        "Bohrvorgang (Feld)": "bohrvorgang",
        "Bodengruppe (Feld)": "bodengruppe_feld",
        "Verwitterungsgrad (Feld)": "verwitterungsgrad",
        "erg. Bemerkungen (Feld)": "bemerkung_feld",
    }
    d = df[df["Schicht_OK"].notna() & df["Schicht_UK"].notna()].copy()
    out = pd.DataFrame({"station_id": d["station_id"]})
    out["ok_m_ugok"] = _num(d["Schicht_OK"])
    out["uk_m_ugok"] = _num(d["Schicht_UK"])
    for src, dst in cols.items():
        out[dst] = d[src] if src in d.columns else pd.NA
    gok = _num(d["GOK"])
    out["ok_m_nn"] = gok - out["ok_m_ugok"]
    out["uk_m_nn"] = gok - out["uk_m_ugok"]
    out["maechtigkeit_m"] = out["uk_m_ugok"] - out["ok_m_ugok"]

    out = out.drop_duplicates(subset=["station_id", "ok_m_ugok", "uk_m_ugok"])
    return out.sort_values(["station_id", "ok_m_ugok"]).reset_index(drop=True)


def build_proben(
    df: pd.DataFrame, g_map: dict[str, str], l_map: dict[str, str]
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Trả ``(proben, versuche, ergebnisse_long)`` — ba mức, đừng gộp.

    mẫu (Probename) → thí nghiệm (versuch) → trị số từng tham số.

    Dạng long tránh bảng 136 cột rỗng ~90 %; ``parameter`` giữ tên gốc tiếng Đức
    kèm đơn vị để không mất thông tin khi tra ngược về báo cáo.
    """
    cols = list(df.columns)
    i_cut = cols.index(CTX_LAST) + 1
    # ``station_id`` là cột phụ do script thêm vào, nằm cuối -> phải loại khỏi lát
    # cắt "mọi cột sau kurz", nếu không nó bị coi là một thí nghiệm.
    test_cols = [c for c in cols[i_cut:] if c not in HELPER_COLS | CTX_AFTER_KURZ]

    ctx = pd.DataFrame(
        {
            "station_id": df["station_id"],
            "probename": df["Probename"],
            "schicht_nr": df["Schicht-Nr"],
            "labor": df["Labor"],
            "versuch": df["versuch"],
            "kurz": df["kurz"],
            "ansprache_labor": df.get("Ansprache Labor"),
            "bodengruppe_din18196": df.get("Bodengruppe DIN 18196 nach Laborversuch"),
            "bemerkung": df.get("Bemerkungen"),
        }
    )
    ctx["probenanfang_m"] = _num(df["Probenanfang"])
    ctx["probenende_m"] = _num(df["Probenende"])
    ctx["sentinel_flag"] = _sentinel_mask(df, ["Probenanfang", "Probenende"])

    # Một MẪU (Probename) chịu nhiều thí nghiệm -> (Probename, kurz) gần như là
    # khoá của cả sheet (chỉ 4 dòng trùng). Bảng "proben" phải ở mức MẪU, còn mức
    # thí nghiệm nằm ở ``boden_ergebnisse``; dedup theo cặp sẽ ra 26 888 dòng,
    # tức là chép lại nguyên sheet dưới một cái tên sai.
    # ``ergebnis_vorhanden`` (từ V3): False = đã giao làm nhưng CHƯA có số. Giữ các
    # thí nghiệm đó trong ``versuche`` — chúng là danh sách "còn nợ", không phải rác.
    if "Ergebnis vorhanden" in df.columns:
        ev = df["Ergebnis vorhanden"].astype("string").str.strip().str.lower()
        ctx["ergebnis_vorhanden"] = pd.array(ev.map({"ja": True, "nein": False}), dtype="boolean")
    else:
        ctx["ergebnis_vorhanden"] = pd.array([pd.NA] * len(ctx), dtype="boolean")

    proben = (
        ctx.drop(columns=["versuch", "kurz", "ergebnis_vorhanden"])
        .sort_values(["probename"])
        .drop_duplicates(subset=["probename"])
        .reset_index(drop=True)
    )
    versuche = (
        ctx[["station_id", "probename", "versuch", "kurz", "labor", "ansprache_labor",
             "bodengruppe_din18196", "bemerkung", "ergebnis_vorhanden"]]
        .dropna(subset=["versuch"])
        # một versuch có thể vừa dòng Ja vừa dòng Nein -> giữ Ja
        .sort_values("ergebnis_vorhanden", ascending=False, na_position="last", kind="stable")
        .drop_duplicates(subset=["versuch"])
        .reset_index(drop=True)
    )

    long = df[test_cols].copy()
    long.insert(0, "kurz", df["kurz"])
    long.insert(0, "probename", df["Probename"])
    long.insert(0, "station_id", df["station_id"])
    long = long.melt(
        id_vars=["station_id", "probename", "kurz"],
        var_name="parameter",
        value_name="wert_raw",
    ).dropna(subset=["wert_raw"])
    long["wert"] = pd.to_numeric(long["wert_raw"], errors="coerce")
    long["ist_text"] = long["wert"].isna()
    long["wert_text"] = long["wert_raw"].where(long["ist_text"]).astype("string")
    long["versuchsgruppe"] = long["parameter"].map(g_map).fillna("")
    long["parameter_lang"] = long["parameter"].map(l_map).fillna(long["parameter"])
    long = long.drop(columns=["wert_raw"])
    return proben, versuche, long.reset_index(drop=True)


def build_kf(df: pd.DataFrame) -> pd.DataFrame:
    """kf từ đường cong hạt — KÈM CỜ HIỆU LỰC (yêu cầu bắt buộc, §4.4 Paket 4)."""
    src = {
        "kf_beyer": "kf-Wert nach Beyer, m/s",
        "kf_hazen": "kf-Wert nach Hazen, m/s",
        "kf_seiler": "kf-Wert nach Seiler, m/s",
        "kf_seelheim": "kf-Wert nach Seelheim, m/s",
        "kf_usbr": "kf-Wert nach USBR, m/s",
        "kf_durchlaessigkeitsversuch": "kf-Wert aus Durchlässigkeitsversuch, m/s",
    }
    out = pd.DataFrame(
        {
            "station_id": df["station_id"],
            "probename": df["Probename"],
            "kurz": df["kurz"],
        }
    )
    out["probenanfang_m"] = _num(df["Probenanfang"])
    out["probenende_m"] = _num(df["Probenende"])
    out["u"] = _num(df["Ungleichförmigkeitsgrad"])
    out["d10_mm"] = _num(df["Korndurchmesser D10, mm"])
    out["d60_mm"] = _num(df.get("Korndurchmesser D60, mm", pd.Series(index=df.index)))
    for dst, s in src.items():
        out[dst] = _num(df[s]) if s in df.columns else np.nan

    kf_cols = list(src)
    out = out[out[kf_cols].notna().any(axis=1)].reset_index(drop=True)
    out = flags_fuer_dataframe(out)

    # kf từ thí nghiệm thấm là SỐ ĐO, không phải công thức thực nghiệm -> luôn hợp lệ
    if "kf_durchlaessigkeitsversuch" in out.columns:
        out["durchlaessigkeitsversuch_gueltig"] = pd.array(
            out["kf_durchlaessigkeitsversuch"].notna().map({True: True, False: pd.NA}),
            dtype="boolean",
        )
    return out


def build_koernungslinien(path: Path) -> pd.DataFrame:
    d = pd.read_excel(path, sheet_name=SHEET_KL, header=2)
    ren = {
        "BGU-ID": "station_id",
        "Probename": "probename",
        "Korngröße mm": "korngroesse_mm",
        "Durchgang %": "durchgang_pct",
        "versuch": "versuch",
    }
    d = d.rename(columns={k: v for k, v in ren.items() if k in d.columns})
    keep = [c for c in ["station_id", "probename", "versuch", "korngroesse_mm", "durchgang_pct"] if c in d.columns]
    d = d[keep].dropna(subset=["korngroesse_mm", "durchgang_pct"])
    d["station_id"] = d["station_id"].astype(str).str.strip()
    d["korngroesse_mm"] = _num(d["korngroesse_mm"])
    d["durchgang_pct"] = _num(d["durchgang_pct"])
    return d.dropna(subset=["korngroesse_mm"]).sort_values(
        ["probename", "korngroesse_mm"]
    ).reset_index(drop=True)


# ---------------------------------------------------------------------------
# Chạy
# ---------------------------------------------------------------------------


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apply", action="store_true", help="ghi thật (mặc định là dry-run)")
    ap.add_argument("--force", action="store_true", help="bóc lại kể cả khi nguồn không đổi")
    ap.add_argument("--source", type=Path, default=None, help="đường dẫn XLSX khác")
    args = ap.parse_args()

    path = args.source or source_bome()
    if not path.exists():
        print(f"KHÔNG THẤY NGUỒN: {path}", file=sys.stderr)
        print("Đặt RML_MONITORING_ROOT hoặc dùng --source.", file=sys.stderr)
        return 2

    src_entry = mf.source_entry(
        path,
        source_version=_source_version(path),
        source_status=SOURCE_STATUS,
        sheets_used=[SHEET_HAUPT, SHEET_KL],
    )
    manifest_path = CONFIG_DIR / "manifest_boden.json"
    if not args.force and mf.unchanged(manifest_path, [src_entry], PARSER_VERSION):
        print("Nguồn và parser không đổi -> no-op. Dùng --force để bóc lại.")
        return 0

    if SOURCE_STATUS == "entwurf":
        print(f"CẢNH BÁO: nguồn là bản NHÁP ({_source_version(path)}) — kết quả không dùng cho hồ sơ chính thức.\n")

    print(f"Đọc {path.name} ...")
    df, g_map, l_map = read_haupt(path)
    df = _normalize_schema(df)
    n_in = len(df)
    df["station_id"] = df["BGU-ID"].astype(str).str.strip()
    df = df[df["station_id"].str.match(r"^P\d{2}-", na=False)]
    n_drop_id = n_in - len(df)
    n_dup = int(df.duplicated().sum())
    df = df.drop_duplicates()

    tables = {
        "boden_index": build_index(df),
        "boden_schichten": build_schichten(df),
        "kf_korn": build_kf(df),
        "koernungslinien": build_koernungslinien(path),
    }
    proben, versuche, ergebnisse = build_proben(df, g_map, l_map)
    tables["boden_proben"] = proben
    tables["boden_versuche"] = versuche
    tables["boden_ergebnisse"] = ergebnisse

    print(f"\nDòng vào: {n_in}  | loại BGU-ID lạ: {n_drop_id}  | loại trùng khít: {n_dup}\n")
    for name, t in tables.items():
        print(f"  {name:22s} {len(t):7d} dòng x {t.shape[1]:3d} cột")

    idx = tables["boden_index"]
    kf = tables["kf_korn"]
    print(f"\n  hố khoan               {idx['station_id'].nunique():7d}")
    print(f"  có GOK                 {idx['bome_gok_m_nn'].notna().sum():7d}")
    print(f"  có Bohrtiefe           {idx['bome_bohrtiefe_m'].notna().sum():7d}")
    if idx["bezug_verdacht"].any():
        print(f"  ⚠ nghi sai hệ quy chiếu {int(idx['bezug_verdacht'].sum()):6d}")
    print(f"  lớp địa tầng           {len(tables['boden_schichten']):7d}")
    print(f"  mẫu có sentinel -999   {int(proben['sentinel_flag'].sum()):7d}")

    print("\n  --- CỜ HIỆU LỰC kf (yêu cầu bắt buộc) ---")
    for m in ("beyer", "hazen", "seiler", "seelheim", "usbr"):
        col, flag = f"kf_{m}", f"{m}_gueltig"
        if col not in kf.columns:
            continue
        n = int(kf[col].notna().sum())
        ok = int((kf[flag] == True).sum())      # noqa: E712 — boolean dtype
        bad = int((kf[flag] == False).sum())    # noqa: E712
        unk = n - ok - bad
        mark = " ⚠" if bad else ""
        print(f"  {m:10s} {n:4d} giá trị | trong dải {ok:4d} | NGOÀI DẢI {bad:4d}{mark} | chưa kiểm {unk:4d}")

    if not args.apply:
        print("\nDRY-RUN — chưa ghi gì. Thêm --apply để ghi vào config/.")
        return 0

    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    for name, t in tables.items():
        t.to_parquet(CONFIG_DIR / f"{name}.parquet", index=False)
    mf.write(
        manifest_path,
        mf.build(
            [src_entry],
            parser_version=PARSER_VERSION,
            outputs={k: len(v) for k, v in tables.items()},
            hinweis="Endteufe của nguồn là cao độ m NN, không phải chiều sâu.",
        ),
    )
    print(f"\nĐã ghi {len(tables)} bảng + manifest vào {CONFIG_DIR}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
