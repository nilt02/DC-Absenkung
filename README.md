# DC-Absenkung

Repo kiểm tra tính toán **thoát nước hố móng / hào cáp** (Bauwasserhaltung) cho Rhein-Main-Link
(Amprion, BBPlG Vorhaben 82, đoạn HE5/HE6).

Nằm trong [`external_repos/`](../) của [`1_MONITORING_MANAGE`](../../) nhưng là **git repo riêng**, chạy độc
lập bằng script CLI (không phải tab của app desktop, không nạp qua `importlib`). Nguồn dữ liệu của repo cha
tìm qua `constants.monitoring_root()`.

## Vai trò

Repo **không thay DC-Absenkung** (phần mềm thương mại của DC-Software, đội tính vẫn dùng). Nó là **máy kiểm
tra trước/sau** cho đội tính:

1. **Tái lập Q của DC-Absenkung** từ cùng đầu vào: 347 model rãnh và 231 model giếng FT2, trung vị lệch 0,6 % / 0,3 %
   (`tests/test_referenzfaelle.py`, số đầy đủ ở [docs/Verifikation_und_Quellen.md](docs/Verifikation_und_Quellen.md)).
2. **Chặn những ca DC không thấy được**: lớp thấm mạnh ngay dưới rãnh, tầng chứa sâu dưới đáy giếng, nước có áp
   (UPL), đoạn ngắn hở hai đầu, mực nước sát đích hạ. Mỗi đoạn có một đèn (rot / gelb / grün) và câu giải thích.
3. **Kiểm bảng Planer theo BMK** (Ausführungsplanung): một dòng mỗi BMK, Q ở HGW5 (kf Mittelwert và 90 %),
   Q và lượng bơm mỗi ngày ở MGW, chiều sâu rãnh cần thiết, so với cột kết quả của đội.

Báo cáo xuất (Excel, Word, Markdown) **bằng tiếng Đức**.

## Chạy

```powershell
pip install -r requirements.txt          # pyarrow để đọc config/*.parquet, olefile để đọc .dba

# Bảng Planer theo BMK (Ausführungsplanung) — chỉ đọc bảng và model
python scripts/pruefe_planertabelle.py "M:\...\03_Bauwasserberechnung\20261117_RML_gbm_HE5_022_026_030_Berechnung_Wassermenge.xlsx" `
    --modelle "M:\...\03_Bauwasserberechnung\01_Trasse\03_Sektionen\HE5_022_026_030"
#   → reports/Planertabelle/<ngày>_<bảng>/Pruefung_<bảng>.xlsx + .md   (--ohne-querschnitt: nhanh hơn)

# Danh sách FT2 (Feintrassierung Stufe 2, config/trassenabschnitte.parquet)
python scripts/calc_wasserhaltung.py --demo --querschnitt --apply      # bộ mẫu, không cần parquet
python scripts/calc_wasserhaltung.py --tiefe-min 2.5 --tiefe-max 3.5 --querschnitt --apply
python scripts/verify_real_data.py [--querschnitt] [--apply]           # thống kê trên dữ liệu thật
python scripts/qa_report.py [--apply]                                  # tầng dữ liệu đầu vào

# Bộ ca chuẩn từ model DC + sổ (đọc M:, 5–10 phút qua VPN; --ft2/--ap/--buecher trỏ bản chép cục bộ)
python scripts/extract_dc_modelle.py --apply

# Bóc tách nguồn (dry-run mặc định, --apply ghi config/, idempotent theo sha256)
python scripts/extract_boden_parameters.py --apply
python scripts/extract_trassenabschnitte.py --apply

# Kiểm thử (55 test, ~2 s)
python -m unittest discover -s tests
```

## Cấu trúc

```
src/dc_absenkung/
├── hydraulik.py      # công thức DC: Sickerschlitz (Chapman), Mehrbrunnenanlage (Forchheimer/Weyrauch), có áp, Q(t)
├── querschnitt.py    # mặt cắt số 2D: mặt thoáng, nhiều lớp, dị hướng, phẳng/đối xứng trục
├── abschnitt.py      # MỘT đoạn: công thức + mặt cắt + đèn; dùng chung cho FT2 và bảng Planer
├── planertabelle.py  # đọc bảng Planer theo BMK, tính lại, so với kết quả của đội
├── dba.py            # đọc model DC-Absenkung (.dba, OLE)
├── stratigraphy.py   # địa tầng, kf, Stauer, hình học hào (manuell > modell > familie > katalog)
├── geotechnik.py     # UPL, HYD (DIN 1054), DIN 4124
└── reporting.py      # bảng chung → Excel / Word / Markdown tiếng Đức
config/               # dữ liệu đã bóc tách + dc_referenzfaelle.parquet + grabenprofil_modelle.json (git theo dõi)
scripts/  tests/  docs/
data_raw/  reports/   # GITIGNORED
```

## Tài liệu

| File | Nội dung |
|---|---|
| [docs/Verifikation_und_Quellen.md](docs/Verifikation_und_Quellen.md) | Mọi phép kiểm chứng, cả kết quả xấu; giới hạn; điểm còn mở; nguồn |
| [docs/Berechnung_Plan.md](docs/Berechnung_Plan.md) | Kiến trúc tính, quy tắc đèn, các quyết định |
| [docs/Offene_Punkte.md](docs/Offene_Punkte.md) | Vấn đề còn mở, chờ quyết định, lỗi dữ liệu bảng Planer |
| [docs/DC_Absenkung_Methodik.md](docs/DC_Absenkung_Methodik.md) | Phương pháp DC-Absenkung: quan sát 08/2026 + công thức giải mã 12/2026 (§8) |
| [docs/Grabenprofil_Katalog.md](docs/Grabenprofil_Katalog.md) | Mã mặt cắt hào và cách giải mã tên |
| [docs/Datenerfassung_Plan.md](docs/Datenerfassung_Plan.md) | Kế hoạch thu thập số liệu (giai đoạn A–B) |

Đánh giá dẫn tới bản này: `1_MONITORING_MANAGE/docs/DANH_GIA_DC_ABSENKUNG_2026-12-14.md`.

## Quy ước kế thừa từ `1_MONITORING_MANAGE`

- Mực nước: không bao giờ tự tính `gok − Ws`; dùng giá trị đã giao (HGW5/MGW m u. GOK) hoặc POK − Ws.
- Script bóc tách: dry-run mặc định, `--apply` mới ghi. Nguồn trên M: và layer của planer: **chỉ đọc**.
- Mâu thuẫn giữa hai nguồn: giữ bên thắng, ghi lại, không lấy trung bình.
- kf Körnung và kf hiện trường không gộp; kf phòng thí nghiệm của mẫu dính không dùng làm kf tầng chứa.
