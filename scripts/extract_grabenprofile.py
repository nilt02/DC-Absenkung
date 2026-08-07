#!/usr/bin/env python
"""Bóc tách bản vẽ mặt cắt hào → config/grabenprofil_katalog.json.

Giai đoạn B2 của docs/Datenerfassung_Plan.md (Paket 2 phần hình học).

    python scripts/extract_grabenprofile.py            # dry-run
    python scripts/extract_grabenprofile.py --apply

Nguyên tắc: **chỉ lấy trị số CÓ NHÃN.**

Bản vẽ đầy số trần (``1.50``, ``1.35``, ``0.30``) là kích thước hình học mà muốn
gán đúng nghĩa thì phải đọc được hình, không phải đọc chữ. Gán bừa theo khoảng
cách sẽ ra một catalog trông đầy đủ nhưng sai lặng lẽ — đúng cái bẫy đã trả giá ở
parser Ausbau tier C bên 1_MONITORING_MANAGE. Ở đây chỉ nhận trị số đi kèm nhãn
ngữ nghĩa (``Grabentiefe 4,0 m``, ``Achsabstand bis 5,4 m``, ``45.00°``); phần còn
lại để ``null`` kèm ``pruefhinweise`` để người có AutoCAD điền từ file .dwg.

Tự kiểm: với họ ``KP_*`` thì hậu tố trong TÊN phải khớp nhãn ``Grabentiefe`` đọc
được trên hình. Lệch là bộ ghép nhãn↔panel sai, không phải bản vẽ sai.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

try:
    import fitz  # PyMuPDF
except ImportError:  # pragma: no cover
    print("Cần PyMuPDF:  pip install pymupdf", file=sys.stderr)
    raise

from dc_absenkung import manifest as mf  # noqa: E402
from dc_absenkung.constants import CONFIG_DIR, source_dc_absenkung  # noqa: E402
from dc_absenkung.naming import parse_wh_profil  # noqa: E402
from dc_absenkung.utils import use_utf8_stdout  # noqa: E402

use_utf8_stdout()

PARSER_VERSION = "0.1.0"
SOURCE_VERSION, SOURCE_STATUS = "Stand_2025-10-22", "entwurf"

#: Mã mặt cắt là MỘT từ trong PDF (``WH_1S_KP_ALL_4,0m``).
RE_CODE = re.compile(r"^WH_\d[Ss]_[A-Za-zÄÖÜäöü_]+(?:_\d+[,.]\d+m)?$")

#: Nhãn ngữ nghĩa -> (tên trường, regex bắt trị số). Chỉ những thứ này mới được nhận.
LABELS: dict[str, tuple[str, re.Pattern[str]]] = {
    "grabentiefe_m": ("Grabentiefe", re.compile(r"Grabentiefe\s*(\d+[,.]\d+)\s*m")),
    "achsabstand_m": ("Achsabstand", re.compile(r"Achsabstand\s*(?:bis\s*)?(\d+[,.]\d+)\s*m")),
    "boeschung_grad": ("Böschung", re.compile(r"(\d+[,.]\d+)\s*°")),
    "lastfreier_streifen_m": ("Lastfreier Streifen", re.compile(r"Lastfreier\s+Streifen\s*(\d+[,.]\d+)")),
    "arbeitsbreite_min_m": ("mind.", re.compile(r"mind\.\s*(\d+[,.]\d+)")),
}
RE_DRAINAGE = re.compile(r"(Horizontaldrainage|Brunnen)\s*(DN\s?\d+)?", re.IGNORECASE)

#: Bán kính gán nhãn → panel, tính theo bề rộng/cao ô lưới. Nhãn xa hơn thì bỏ,
#: thà thiếu còn hơn gán nhầm sang panel bên cạnh.
ROW_BAND_FRAC = 0.60

#: Bước lưới giả định khi trang chỉ có một hàng/cột mã (px, hệ toạ độ PDF).
#: Bản vẽ khổ A0 ~2760 px rộng; 320 px đủ phủ một panel, không trùm sang panel kế.
DEFAULT_GRID = 320.0


def _f(s: str) -> float:
    return float(s.replace(",", "."))


def page_lines(page) -> list[tuple[float, float, float, float, str]]:
    """Dựng lại dòng từ words: ``(x0, y0, x1, y1, text)``.

    Nhãn và trị số nằm ở hai ``word`` riêng (``"Grabentiefe"`` / ``"2,5"`` / ``"m"``),
    nên phải ghép theo dòng trước khi regex — không thì không nhãn nào khớp.
    """
    rot = page.rotation_matrix
    rows: dict[int, list[tuple[float, float, float, float, str]]] = defaultdict(list)
    for x0, y0, x1, y1, word, *_ in page.get_text("words"):
        # get_text("words") trả toạ độ hệ CHƯA xoay -> phải nhân rotation_matrix,
        # nếu không thì bản vẽ /Rotate 90 sẽ ghép dòng theo trục sai.
        p0, p1 = fitz.Point(x0, y0) * rot, fitz.Point(x1, y1) * rot
        ax0, ay0 = min(p0.x, p1.x), min(p0.y, p1.y)
        ax1, ay1 = max(p0.x, p1.x), max(p0.y, p1.y)
        rows[round(ay0 / 4)].append((ax0, ay0, ax1, ay1, word))

    lines = []
    for key in sorted(rows):
        items = sorted(rows[key], key=lambda r: r[0])
        lines.append(
            (
                min(i[0] for i in items),
                min(i[1] for i in items),
                max(i[2] for i in items),
                max(i[3] for i in items),
                " ".join(i[4] for i in items),
            )
        )
    return lines


def stacked(lines, *, max_gap_factor: float = 2.2):
    """Ghép mỗi dòng với 1–2 dòng NGAY DƯỚI nó nếu chồng nhau theo trục x.

    Bản vẽ viết nhãn thành hai tầng — ``Grabentiefe`` ở dòng trên, ``2,5 m`` ở
    dòng dưới (lệch 31 px, cao chữ 28 px); ``Achsabstand`` / ``bis 5,4 m`` y hệt.
    Regex trên từng dòng riêng lẻ sẽ không khớp nhãn nào, và catalog ra rỗng mà
    không có lỗi nào được ném.
    """
    out = list(lines)
    for x0, y0, x1, y1, text in lines:
        h = max(y1 - y0, 1.0)
        # Quét theo HÌNH HỌC, không theo chỉ số dòng: trên bản vẽ khổ lớn có cả
        # chục dòng không liên quan nằm xen giữa nhãn và trị số của nó, nên cửa sổ
        # "3 dòng kế tiếp" bỏ sót sạch (Achsabstand cách trị số 31 px nhưng cách
        # 10 dòng trong danh sách đã sắp).
        below = [
            ln for ln in lines
            if 0 < ln[1] - y0 <= h * max_gap_factor
            and min(x1, ln[2]) - max(x0, ln[0]) > 0
        ]
        if not below:
            continue
        below.sort(key=lambda ln: (ln[1], ln[0]))
        merged = text
        for _bx0, _by0, _bx1, _by1, btext in below[:3]:
            merged = f"{merged} {btext}"
            # bbox giữ nguyên của dòng NHÃN, không nới xuống theo phần đã ghép:
            # ta gán nhãn về panel theo vị trí của NHÃN, nên tâm bbox phải nằm trên
            # nhãn. Nới xuống làm tâm trôi sang hàng dưới và gán sai hàng.
            out.append((x0, y0, x1, y1, merged))
    return out


def find_anchors(lines) -> list[tuple[str, float, float]]:
    """Các mã mặt cắt + toạ độ tâm nhãn."""
    out = []
    for x0, y0, x1, y1, text in lines:
        for tok in text.split():
            if RE_CODE.match(tok):
                out.append((tok, (x0 + x1) / 2, (y0 + y1) / 2))
    return out


def grid_spacing(anchors) -> tuple[float, float]:
    """Bề rộng/cao ô lưới, suy từ khoảng cách giữa các mã liền kề."""
    xs = sorted({round(a[1]) for a in anchors})
    ys = sorted({round(a[2]) for a in anchors})
    # Trang chỉ có MỘT hàng mã (các bản HDD lẻ) thì không suy được bước lưới.
    # Để 1e9 nghĩa là "nhận mọi nhãn trên trang" -> gán bừa. Dùng hạn tuyệt đối.
    dx = min((b - a for a, b in zip(xs, xs[1:])), default=DEFAULT_GRID)
    dy = min((b - a for a, b in zip(ys, ys[1:])), default=DEFAULT_GRID)
    return dx, dy


def harvest(pdf: Path) -> tuple[dict[str, dict], list[str]]:
    """Trả ``(catalog_phần_của_file_này, mã_không_tìm_thấy)``."""
    doc = fitz.open(pdf)
    found: dict[str, dict] = {}
    for pno, page in enumerate(doc, start=1):
        lines = page_lines(page)
        anchors = find_anchors(lines)
        if not anchors:
            continue
        dx, dy = grid_spacing(anchors)
        # Nhãn viết hai tầng -> phải dò trên bản đã ghép dòng, không phải bản thô.
        cand = stacked(lines)

        for code, cx, cy in anchors:
            rec: dict = {
                "quelle_datei": pdf.name,
                "quelle_ordner": pdf.parent.name,
                "quelle_seite": pno,
                "anchor_xy": [round(cx, 1), round(cy, 1)],
            }
            for field, (_lab, rx) in LABELS.items():
                best: tuple[float, float] | None = None
                for x0, y0, x1, y1, text in cand:
                    m = rx.search(text)
                    if not m:
                        continue
                    lx, ly = (x0 + x1) / 2, (y0 + y1) / 2
                    # Cùng HÀNG là điều kiện cứng: nhãn "Grabentiefe" nằm lề trái
                    # và áp cho cả hàng (1S lẫn 2S), nên không lọc theo x.
                    if abs(ly - cy) > dy * ROW_BAND_FRAC:
                        continue
                    d = abs(lx - cx)
                    if best is None or d < best[1]:
                        best = (_f(m.group(1)), d)
                if best is not None:
                    rec[field] = best[0]

            for x0, y0, x1, y1, text in lines:
                if abs((y0 + y1) / 2 - cy) > dy * ROW_BAND_FRAC:
                    continue
                m = RE_DRAINAGE.search(text)
                if m:
                    rec["entwaesserung"] = " ".join(p for p in m.groups() if p)
                    break
            found[code] = rec
    return found, []


def enrich(code: str, rec: dict) -> dict:
    """Bổ sung trường suy từ TÊN + kiểm chéo tên ↔ nhãn trên hình."""
    p = parse_wh_profil(code)
    rec = {
        "canonical": p.canonical,
        "n_systeme": p.n_systeme,
        "bauform": p.bauform,
        "suffix_wert": p.suffix_value,
        "suffix_bedeutung": p.suffix_means,
        "ist_schubgrube": p.is_schubgrube,
        **rec,
    }

    hinweise: list[str] = []
    # Tự kiểm: hậu tố trong tên phải khớp nhãn đọc được trên hình.
    if p.suffix_means and p.suffix_value is not None:
        gemessen = rec.get(p.suffix_means)
        if gemessen is None:
            hinweise.append(f"không thấy nhãn '{p.suffix_means}' trên hình để đối chiếu")
        elif abs(gemessen - p.suffix_value) > 0.01:
            hinweise.append(
                f"LỆCH: tên nói {p.suffix_means}={p.suffix_value}, hình ghi {gemessen}"
            )

    # Trị số KHÔNG có nhãn ngữ nghĩa -> không đoán, ghi rõ là còn thiếu.
    for f in ("sohlbreite_m", "n_graeben", "drainage_tiefe_m"):
        rec.setdefault(f, None)
    hinweise.append("sohlbreite_m / n_graeben / drainage_tiefe_m: cần .dwg hoặc nhập tay")
    if "grabentiefe_m" not in rec and p.suffix_means != "grabentiefe_m":
        hinweise.append("grabentiefe_m chưa có — bản vẽ không ghi nhãn")

    rec["pruefhinweise"] = hinweise
    return rec


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--root", type=Path, default=None)
    args = ap.parse_args()

    root = (args.root or source_dc_absenkung()) / "04_Grabenprofile"
    if not root.exists():
        print(f"KHÔNG THẤY: {root}", file=sys.stderr)
        return 2
    pdfs = sorted(root.rglob("*.pdf"))
    if not pdfs:
        print("Không có PDF nào.", file=sys.stderr)
        return 1

    entries = [
        mf.source_entry(p, source_version=SOURCE_VERSION, source_status=SOURCE_STATUS)
        for p in pdfs
    ]
    manifest_path = CONFIG_DIR / "manifest_grabenprofile.json"
    if not args.force and mf.unchanged(manifest_path, entries, PARSER_VERSION):
        print("Nguồn và parser không đổi -> no-op. Dùng --force để bóc lại.")
        return 0

    print(f"CẢNH BÁO: nguồn là bản làm việc ({SOURCE_VERSION}).\n")

    katalog: dict[str, dict] = {}
    ohne_code: list[dict] = []
    for pdf in pdfs:
        found, _ = harvest(pdf)
        if found:
            for code, rec in found.items():
                alt = katalog.get(code)
                if alt is None:
                    katalog[code] = rec
                    continue
                # Cùng một mã ở nhiều bản Rev -> bản MỚI NHẤT (tên file lớn hơn)
                # làm chuẩn, nhưng LẤP trường mà bản mới không ghi nhãn bằng bản cũ
                # và ghi rõ lấy từ đâu. Bỏ hẳn bản cũ là mất dữ liệu có thật.
                neu, alt_rec = (rec, alt) if rec["quelle_datei"] > alt["quelle_datei"] else (alt, rec)
                for field in LABELS:
                    if neu.get(field) is None and alt_rec.get(field) is not None:
                        neu[field] = alt_rec[field]
                        neu.setdefault("_uebernommen", {})[field] = alt_rec["quelle_datei"]
                katalog[code] = neu
            print(f"  {pdf.name[:60]:60s} {len(found):3d} mã")
        else:
            ohne_code.append({"datei": pdf.name, "ordner": pdf.parent.name})

    katalog = {c: enrich(c, r) for c, r in sorted(katalog.items())}

    print(f"\nMã bóc được từ bản vẽ: {len(katalog)}")
    print(f"Bản vẽ KHÔNG có mã trong text: {len(ohne_code)}")
    for o in ohne_code:
        print(f"    {o['datei'][:70]}")

    # --- tự kiểm tên ↔ hình ---------------------------------------------
    lech = [c for c, r in katalog.items() if any("LỆCH" in h for h in r["pruefhinweise"])]
    kein = [c for c, r in katalog.items() if any("không thấy nhãn" in h for h in r["pruefhinweise"])]
    geprueft = sum(
        1 for r in katalog.values()
        if r.get("suffix_bedeutung") and r.get(r["suffix_bedeutung"]) is not None
    )
    print("\n  --- TỰ KIỂM: hậu tố trong TÊN ↔ nhãn trên HÌNH ---")
    print(f"  đối chiếu được : {geprueft}")
    print(f"  KHỚP           : {geprueft - len(lech)}")
    print(f"  LỆCH           : {len(lech)} {lech[:5]}")
    print(f"  không có nhãn để đối chiếu: {len(kein)}")

    have = {k: sum(1 for r in katalog.values() if r.get(k) is not None)
            for k in ("grabentiefe_m", "achsabstand_m", "boeschung_grad",
                      "lastfreier_streifen_m", "arbeitsbreite_min_m", "entwaesserung")}
    print("\n  --- ĐỘ PHỦ TRƯỜNG (chỉ trị số CÓ NHÃN) ---")
    for k, v in have.items():
        print(f"  {k:24s} {v:3d}/{len(katalog)}")

    # --- đối chiếu với mã dùng thật trong sổ đoạn -------------------------
    tp = CONFIG_DIR / "trassenabschnitte.parquet"
    if tp.exists():
        import pandas as pd

        t = pd.read_parquet(tp)
        # Ghép qua dạng CHUẨN, không qua chuỗi thô: sổ viết "_4m", bản vẽ "_4,0m".
        kanon = {r["canonical"] for r in katalog.values()} | set(katalog)
        t = t.assign(_kanon=t["wh_profil"].dropna().map(lambda v: parse_wh_profil(v).canonical))
        used = {str(x) for x in t["wh_profil"].dropna().unique()}
        fehlt_kanon = sorted({k for k in t["_kanon"].dropna().unique() if k not in kanon})
        print("\n  --- ĐỐI CHIẾU VỚI SỔ ĐOẠN (ghép qua dạng chuẩn) ---")
        print(f"  mã dùng thật (chuỗi thô)  : {len(used)}")
        print(f"  dạng chuẩn khác nhau      : {t['_kanon'].nunique()}")
        print(f"  có bản vẽ                 : {t['_kanon'].nunique() - len(fehlt_kanon)}")
        print(f"  KHÔNG có bản vẽ           : {len(fehlt_kanon)}")
        miss = t[t["_kanon"].isin(fehlt_kanon)]
        print(f"    -> {len(miss)} đoạn, tổng dài {miss['laenge_m'].sum():.0f} m chưa có hình học")
        top = miss.groupby("_kanon")["laenge_m"].agg(["count", "sum"]).sort_values("sum", ascending=False)
        for code, row in top.head(10).iterrows():
            print(f"       {code:34s} {int(row['count']):4d} đoạn {row['sum']:9.0f} m")

    if not args.apply:
        print("\nDRY-RUN — chưa ghi gì. Thêm --apply để ghi vào config/.")
        return 0

    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    payload = {
        "_hinweis": (
            "Chỉ trị số CÓ NHÃN ngữ nghĩa mới được bóc tự động. Trường null cần "
            "đọc từ .dwg hoặc nhập tay — xem pruefhinweise từng mã."
        ),
        "_quelle_status": SOURCE_STATUS,
        "profile": katalog,
        "zeichnungen_ohne_code": ohne_code,
    }
    (CONFIG_DIR / "grabenprofil_katalog.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    mf.write(
        manifest_path,
        mf.build(
            entries,
            parser_version=PARSER_VERSION,
            outputs={"profile": len(katalog), "zeichnungen_ohne_code": len(ohne_code)},
        ),
    )
    print(f"\nĐã ghi grabenprofil_katalog.json ({len(katalog)} mã)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
