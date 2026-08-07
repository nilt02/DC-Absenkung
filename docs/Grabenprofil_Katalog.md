# Katalog kiểu mặt cắt hào (`wh_profil`)

> Đếm được **65 mã** khác nhau trên ~1 400 lượt gán, trong 4 workbook
> `Berechnung_Q_*.xlsx` / `Q_Berg_Neuberechnung_*.xlsx`. Hình học đọc từ 30 bản vẽ PDF
> trong `04_Grabenprofile/`. Đọc ngày 2026-08-07.

---

## 1. Cách giải mã tên

```
WH _ <n>S _ <Bauform> _ <số>m
 │     │        │         └── ⚠ NGHĨA KHÁC NHAU TUỲ HỌ — xem §2
 │     │        └── kiểu công trình (RG_OBW, KP_ALL, HDD_ANGL, …)
 │     └── số hệ thống cáp: 1S / 2S / 4S  → quyết định BỀ RỘNG và SỐ HÀO song song
 └── Wasserhaltung
```

## 2. 🔴 Bẫy: hậu tố số có hai nghĩa

| Họ | Hậu tố `_X,Xm` nghĩa là | Bằng chứng |
|---|---|---|
| `KP_ALL`, `KP_MSP` | **Grabentiefe** (chiều sâu hào) | Bản vẽ ghi thẳng `Grabentiefe 4,0 m` ngay cạnh nhãn `WH_1S_KP_ALL_4,0m` |
| `HDD_ANGL` | **Achsabstand** (khoảng cách trục hệ thống) | Bản vẽ ghi `Achsabstand bis 5,4 m` / `bis 4,8 m`; và trong `.dba` của `WH_2S_HDD_ANGL_5,0` các hào cách nhau đúng **5,00 m** |

Đọc nhầm `WH_2S_HDD_ANGL_5,4m` thành "hào sâu 5,4 m" là sai — hào đó sâu **1,80 m**,
còn 5,4 m là khoảng cách giữa hai trục hệ thống. Sai chiều sâu ⇒ sai độ hạ `s` ⇒ sai Q **và**
sai cả kết luận `trocken`/`berechnen`.

`RG_OBW`, `RG_MUF`, `RV_ANGL` **không có hậu tố số** — hình học lấy từ bản vẽ theo `Typ`.

## 3. Danh mục đầy đủ

### Họ RG — Regelgraben *(hào tuyến thông thường, chiếm đa số)*

| Mã | Lượt | Bản vẽ |
|---|---|---|
| `WH_2S_RG_OBW` | **468** | `RML_250715_…_RG_OBW_1S_2S.pdf` |
| `WH_1S_RG_OBW` | 131 | ↑ |
| `WH_4S_RG_OBW` | 38 | – |
| `WH_2S_RG_MUF` | 89 | `RML_250715_…_RG_MUF_1S_2S.pdf` |
| `WH_1S_RG_MUF` | 29 | ↑ |
| `WH_4S_RG_MUF` | 10 | – |
| `WH_2S_RG_OBW_Schubgrube` | 4 | `RML_…_RG_Schubgrube_2S.pdf` |

`OBW` = đoạn tuyến hở thông thường · `MUF` = Muffengrube (hố nối cáp, rộng hơn)

### Họ HDD_ANGL — đoạn tiếp cận khoan ngầm *(hậu tố = Achsabstand)*

| Mã | Lượt | | Mã | Lượt |
|---|---|---|---|---|
| `WH_2S_HDD_ANGL_4,8m` | 108 | | `WH_2S_HDD_ANGL_6,0m` | 10 |
| `WH_2S_HDD_ANGL_5,4m` | 93 | | `WH_1S_HDD_ANGL_5,4m` | 9 |
| `WH_1S_HDD_ANGL_4,8m` | 64 | | `WH_2S_HDD_ANGL_5,5m` | 9 |
| `WH_2S_HDD_ANGL_5,0m` | 14 | | `WH_2S_HDD_ANGL_7,0m` | 7 |
| `WH_2S_HDD_ANGL --> OFFEN` | 8 | | `WH_2S_HDD_ANGL_8,0m` | 6 |
| `WH_2S_HDD_ANGL` | 6 | | `WH_4S_HDD_ANGL` | 3 |

Còn lại 1–2 lượt: `_10,0m` `_12,5m` `_15,0m` `_4,5m` `_6,5m` `_8,5m`,
`WH_4S_HDD_ANGL_5,5m` `_6,0m`, `WH_1S_HDD_ANGL_5,0m_Schubgrube`.

> `--> OFFEN` là ghi chú tay ("chuyển sang đào hở"), **không phải mã hình học** — phải bắt riêng.

### Họ KP — Kreuzungspunkt *(hậu tố = Grabentiefe)*

| Mã | Lượt | | Mã | Lượt |
|---|---|---|---|---|
| `WH_2S_KP_MSP_3m` | 54 | | `WH_2S_KP_MSP_3,5m` | 18 |
| `WH_2S_KP_ALL_2,5m` | 44 | | `WH_2S_KP_MSP_4m` | 18 |
| `WH_2S_KP_ALL_4m` | 43 | | `WH_2S_KP_ALL_4,5m` | 15 |
| `WH_2S_KP_ALL_3m` | 36 | | `WH_4S_KP_ALL_2,5m` | 14 |
| `WH_2S_KP_ALL_3,5m` | 17 | | `WH_1S_KP_ALL_3,5m` | 11 |

Còn lại 1–4 lượt: `WH_1S_KP_ALL_3,0m` `_3m` `_4,0m`, `WH_1S_KP_MSP_3,5m`,
`WH_2S_KP_MSP_2,5m` `_3,0m`, `WH_4S_KP_ALL_3,0m`, `WH_4S_KP_MSP_2,5m`, `WH_2S_MSP_3,0m`.

Chiều sâu thấy trên bản vẽ: **2,5 / 3,0 / 3,5 / 4,0 / 4,5 m**.

### Họ RV_ANGL — Rohrverlegung Angleichung *(phân theo Typ, không theo số)*

| Mã | Lượt |
|---|---|
| `WH_2S_RV_ANGL` | 14 |
| `WH_1S_RV_ANGL` | 12 |
| `WH_4S_RV_ANGL` | 10 |
| `WH_RV_ANGL_Typ1` | 8 |
| `WH_RV_ANGL_Typ2` / `Typ3` | 2 / 2 |
| `WH_4S_RV_ANGL_2,5m` | 2 |
| `WH_4S_RV_GRUBE` | 3 |
| `WH_1S_RV_ANGL_Schubgrube` | 1 |

Bản vẽ riêng cho `RV_ANGL_Typ1/2/3`, có hai bản (2025-09-05 Fischer và 2025-10-22 Berg) —
**kiểm xem hai bản có khác nhau không trước khi dùng**.

### Mã cũ / đặc biệt — cần chuẩn hoá hoặc xử lý riêng

| Mã | Lượt | Xử lý |
|---|---|---|
| `RGP_2S` | 19 | Tên cũ của `RG`? — hỏi lại |
| `WHKP_2S_3m` / `_4m` | 4 / 2 | Tên cũ của `WH_2S_KP_*`, thiếu dấu `_` |
| `WHP_2S_Muffe` | 6 | Tên cũ của `WH_2S_RG_MUF` |
| `WH_2S_Schubgrube` | 1 | – |
| `BETRIEBSGEBÄUDE` | 1 | Công trình riêng — `RML_HE5_Baugruben MOS_Betriebsgebäude.pdf` |
| `LÖSCHWASSERBECKEN` | 1 | Công trình riêng |
| `LWL Nebenachse` | 1 | Tuyến cáp quang phụ |
| `wh_profil` | 9 | **Dòng tiêu đề lọt vào dữ liệu** — lỗi, phải lọc |

## 4. Hình học đọc được từ bản vẽ

Giá trị chung cho họ `HDD_ANGL` (`RML_Grabenprofile Wasserhaltung_HDD_ANGL_1S_2S_Rev02.pdf`):

| Kích thước | Trị số |
|---|---|
| Böschung (mái dốc) | **45,00°** |
| Chiều sâu hào | 1,80 m |
| Lastfreier Streifen | 2,00 m |
| Horizontaldrainage | **DN 100** |
| Bề rộng khu vực thi công tối thiểu | 13,30 m (1S) / 14,50 m (2S) / 27,90 m (4S) |
| Các kích thước lặp lại | 0,30 · 0,70 · 1,35 · 1,40 · 1,50 m |

Từ file `.dba` `Sch_467_WH_2S_HDD_ANGL_5,0` (xem [DC_Absenkung_Methodik.md](DC_Absenkung_Methodik.md) §3.3):
bề rộng mỗi hào **4,30 m**, 6 hào song song, khoảng cách trục **5,00 m**, Böschung 45°.

Ghi chú lặp trên mọi bản vẽ:
> *"Tiefenlage der Entwässerungseinrichtungen (Horizontaldrainagen bzw. Brunnen) ist
> entsprechend … anzupassen"*

⇒ **chiều sâu rãnh thấm không cố định theo profil, mà chỉnh theo từng đoạn.** Nghĩa là
`wh_profil` cho hình học hào, **không** cho hình học hệ thoát nước. Đó là biến thiết kế.

## 5. Kết quả bóc tách tự động (giai đoạn B2 — đã chạy 2026-08-07)

`scripts/extract_grabenprofile.py --apply` → `config/grabenprofil_katalog.json`

**54 mã** bóc được từ 15/30 bản vẽ. Nguyên tắc: **chỉ nhận trị số CÓ NHÃN ngữ nghĩa.**
Số trần trên hình (`1.50`, `1.35`, `0.30`) là kích thước hình học — gán nghĩa cho chúng
theo khoảng cách sẽ ra catalog trông đầy đủ nhưng sai lặng lẽ, đúng bẫy tier C của parser
Ausbau. Những trường đó để `null` + `pruefhinweise`.

| Trường | Độ phủ | Nguồn |
|---|---|---|
| `boeschung_grad` | **54/54** | nhãn `45.00°` |
| `lastfreier_streifen_m` | 46/54 | nhãn `Lastfreier Streifen` |
| `entwaesserung` | 46/54 | nhãn `Horizontaldrainage DN100` / `Brunnen` |
| `arbeitsbreite_min_m` | 40/54 | nhãn `mind. XX.XX` |
| `grabentiefe_m` | 28/54 | nhãn `Grabentiefe X,X m` |
| `achsabstand_m` | 14/54 | nhãn `Achsabstand bis X,X m` |
| `sohlbreite_m`, `n_graeben`, `drainage_tiefe_m` | **0/54** | ❌ cần `.dwg` hoặc nhập tay |

### ✅ Tự kiểm xác nhận quy tắc hậu tố ở §2: **42/42 khớp, 0 lệch**

Với mọi mã có hậu tố số, parser đối chiếu trị số trong TÊN với nhãn đọc được trên HÌNH.
Toàn bộ 42 ca khớp tuyệt đối — tức `KP_* → Grabentiefe` và `HDD_ANGL → Achsabstand`
không còn là suy luận từ hai ví dụ, mà đã kiểm trên toàn bộ catalog.

Ba bẫy phải sửa mới đạt được con số đó, đều **không ném lỗi**, chỉ ra kết quả rỗng hoặc sai:

1. **Nhãn viết hai tầng** — `Grabentiefe` ở dòng trên, `2,5 m` ở dòng dưới (lệch 31 px,
   cao chữ 28 px). Regex trên từng dòng riêng lẻ khớp **0/54**.
2. **Cửa sổ ghép dòng phải theo hình học, không theo chỉ số** — trên bản vẽ khổ A0 có cả
   chục dòng không liên quan nằm xen giữa nhãn và trị số của nó (`Achsabstand` cách trị số
   31 px nhưng cách 10 dòng trong danh sách đã sắp).
3. **bbox của khối đã ghép phải giữ nguyên vị trí NHÃN** — nới xuống theo phần ghép làm tâm
   khối trôi sang hàng dưới. Đây là bước làm số "khớp" nhảy từ 25/43 lên 42/42; trước khi
   sửa, việc nới cửa sổ chỉ làm **tăng số ca LỆCH từ 6 lên 18**.

### Chuẩn hoá cách viết số — thu hồi 5,2 km

Sổ Excel ghi `WH_2S_KP_ALL_4m`, bản vẽ ghi `WH_2S_KP_ALL_4,0m`: **cùng một mặt cắt**.
So chuỗi thô báo "không có bản vẽ" cho 5,2 km hào thực tế đã có hình. Đã thêm dạng chuẩn
(`ProfilCode.canonical`), ghép qua đó: **29 197 m → 23 976 m** chưa có hình học.

### Còn thiếu hình học — 34 mã, 353 đoạn, 23 976 m

| Mã | Đoạn | Dài | Vì sao |
|---|---|---|---|
| `WH_4S_RG_OBW` | 42 | **8 079 m** | bản vẽ RG_OBW chỉ vẽ 1S và 2S |
| `RGP_2S` | 19 | **5 008 m** | mã cũ, chưa biết tương ứng mã nào |
| `WH_2S_RG_MUF` + `1S` + `4S` | 161 | 4 810 m | bản vẽ MUF **không nhúng mã** vào text |
| `WH_2S_RV_ANGL` + `1S` | 38 | 1 326 m | bản vẽ RV_ANGL không nhúng mã |
| `WH_2S_HDD_ANGL_7,0m` / `_8,0m` | 17 | 1 223 m | chưa thấy bản vẽ |

**16 bản vẽ không nhúng mã vào text** (MUF ×4, RV_ANGL ×6, RG_MUF, RG_Schubgrube,
Betriebsgebäude, 2 file chỉ có số hiệu, 2 Arbeitsexemplar). Nhận ra họ qua **tên file**
được, nhưng ánh xạ tên file → mã cụ thể thì **phải người xác nhận**, không đoán.

## 6. Việc còn lại

- [ ] Ánh xạ 16 bản vẽ không nhúng mã → mã cụ thể (**cần người xác nhận**) — mở khoá ~6,1 km
- [ ] `WH_4S_RG_OBW` 8 079 m: xin bản vẽ 4S, hoặc xác nhận dùng chung hình 2S
- [ ] 4 mã cũ (`RGP_2S`, `WHKP_2S_3m/4m`, `WHP_2S_Muffe`) — **hỏi người tính**, đừng tự ánh xạ
- [ ] `sohlbreite_m` / `n_graeben` / `drainage_tiefe_m`: xuất bảng toạ độ từ
      `Rev02_RML_Grabenprofile zur Dimensionierung der GW-Haltung_4 und 3 System.dwg` (cần AutoCAD)
- [ ] Bản vẽ có `Rev02`/`Rev03` — chốt bản nào hiện hành. *(Parser tạm lấy bản mới nhất theo
      tên file và **lấp trường thiếu từ bản cũ**, ghi nguồn vào `_uebernommen` — 10 mã đang
      dùng cơ chế này.)*
- [ ] `WH_3S_*` xuất hiện trên bản vẽ Fischer nhưng **không có trong sổ Excel** — hệ 3 mạch
      có thật hay là bản vẽ dự phòng?
