# DC-Absenkung

Repo chuyên **tính toán thoát nước hố móng / hào đặt ống** (Bauwasserhaltung) cho dự án
Rhein-Main-Link (Amprion, BBPlG Vorhaben 82, đoạn HE5/HE6).

Nằm trong [`external_repos/`](../) của [`1_MONITORING_MANAGE`](../../) — **git repo riêng**,
giống `RML_Prologs_Data`. Tách vì đây là bài toán khác hẳn: monitoring quản lý **giếng quan trắc
đang vận hành**, còn repo này lo **thi công** — đầu vào là địa tầng + kf + mực nước, đầu ra là
lưu lượng bơm, bán kính ảnh hưởng, hồ sơ xin phép.

Khác 5 repo còn lại trong `external_repos/`: **repo này do mình viết**, không phải repo ngoài
clone về, và **không được nạp qua `importlib`** — nó chạy độc lập bằng script CLI, không phải
một tab của app desktop. Nguồn dữ liệu tra thẳng sang repo cha bằng
`constants.monitoring_root()` (tự leo cây thư mục tìm marker, nên đổi chỗ repo không làm chết script).

> **Trạng thái: THU THẬP DỮ LIỆU — giai đoạn A + B đã xong (2026-08-07).**
> Chưa viết code tính toán thuỷ lực; việc đó quyết sau giai đoạn E.
> Kế hoạch: [`docs/Datenerfassung_Plan.md`](docs/Datenerfassung_Plan.md)

## Chạy

```powershell
# Bóc tách địa tầng + kf từ BoMe Anhang 6  (dry-run mặc định)
python scripts/extract_boden_parameters.py
python scripts/extract_boden_parameters.py --apply

# Bóc tách sổ đoạn tuyến từ Berechnung_Q_*.xlsx
python scripts/extract_trassenabschnitte.py --apply

# Nguồn nằm chỗ khác thì đặt biến môi trường:
$env:RML_MONITORING_ROOT = "D:\...\1_MONITORING_MANAGE"
```

Cả hai **idempotent**: chạy lại khi nguồn và `parser_version` không đổi là no-op
(`--force` để ép bóc lại). Dữ liệu ra nằm ở `config/`, được git theo dõi.

## Tài liệu

| File | Nội dung |
|---|---|
| [docs/Datenerfassung_Plan.md](docs/Datenerfassung_Plan.md) | **Kế hoạch thu thập số liệu — cần duyệt trước khi code** |
| [docs/DC_Absenkung_Methodik.md](docs/DC_Absenkung_Methodik.md) | Phương pháp tính đang dùng, dựng lại từ file xuất của DC-Absenkung |
| [docs/Grabenprofil_Katalog.md](docs/Grabenprofil_Katalog.md) | 65 kiểu mặt cắt hào + cách giải mã tên |

## Bối cảnh

Việc tính toán **đã có sẵn quy trình** — không phải làm từ đầu:

```
GIS (tuyến chia đoạn, fid)  →  Excel Berechnung_Q_*.xlsx (sổ đăng ký)
                                    ↓  mỗi đoạn "berechnen"
                            DC-Absenkung (phần mềm thương mại)
                                    ↓
                            PDF kết quả  →  ghi Q, R ngược lại Excel
```

Repo này **không thay thế DC-Absenkung**. Việc cần làm là dựng **tầng dữ liệu đầu vào**
đủ tin cậy để nạp vào đó — hiện tại các giả định `Tiefe Stauer = 20,00 m` và
`k = 2,0·10⁻⁴ m/s` đang được áp **đồng loạt cho mọi đoạn**, trong khi kho khoan
có 3 381 lớp địa tầng thật và kf đo được trải từ 2,5·10⁻⁸ đến 3,1·10⁻³ m/s.

## Cấu trúc

```
DC-Absenkung/
├── docs/         # Tài liệu (xem bảng trên)
├── config/       # Dữ liệu đã bóc tách (parquet/json) — ĐƯỢC git theo dõi
├── scripts/      # Script bóc tách, chạy ngoài GUI
├── src/          # Thư viện tính toán (chưa có)
├── data_raw/     # Nguồn thô: xlsx, pdf, dba, dwg — GITIGNORED
└── reports/      # Kết quả sinh ra — GITIGNORED
```

## Nguồn dữ liệu

| Nguồn | Vị trí | Ghi chú |
|---|---|---|
| Hồ sơ tính toán hiện có | `../../downloads/DC Absenkung/` | 62 file: Excel, Grabenprofile, `.dba`, PDF kết quả |
| Địa tầng + kf phòng thí nghiệm | `../../downloads/BoMe_Anhang_6_Datenbankauszug_V2.xlsx` | 1 099 hố khoan, 3 381 lớp, **bản nháp V2** |
| kf hiện trường | `../../config/Hydro_parameters/hydro_tests_index.parquet` | 520 trạm |
| Mực nước quan trắc | `RML_Prologs_Data/2_Validated/` | 258 trạm |
| Sổ trạm + toạ độ | `../../config/station_mapping.xlsx` | 4 950 hố |

## Quy ước kế thừa từ `1_MONITORING_MANAGE`

- **Mực nước: không bao giờ tính `gok − Ws`.** Dùng `POK − Ws` → m NN. Xem
  [Hoehenbezug_POK_GOK.md](../../docs/Hoehenbezug_POK_GOK.md).
- Script bóc tách: **dry-run mặc định**, `--apply` mới ghi, idempotent theo sha256.
- Mâu thuẫn giữa hai nguồn: **giữ bên thắng + ghi `conflicts`**, không lấy trung bình.
- Nhật ký tiếng Việt, append-only.
