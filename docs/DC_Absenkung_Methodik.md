# Phương pháp tính đang dùng — dựng lại từ hồ sơ

> Nguồn: 3 file PDF xuất từ DC-Absenkung + 4 workbook Excel trong
> `1_MONITORING_MANAGE/downloads/DC Absenkung/`. Đọc ngày 2026-08-07.
> Đây là **tài liệu quan sát**, không phải hướng dẫn của nhà sản xuất — mọi con số dưới đây
> là thứ đọc được trong hồ sơ thật, không phải suy diễn.

---

## 1. Quy trình hiện tại

```
GIS: tuyến chia thành đoạn (Sch, fid, fid_sub) + gán wh_profil + laenge
   ↓
Raster "Wasserstand DGM_neu" → zonal statistics từng đoạn
   → Min / Max / Diff / Mean / Median / Variance / Stdev / Majority
   → chọn tay ra "Rechenwert" (Wasserflurabstand dùng để tính)
   ↓
Phân loại: trocken | berechnen | kein Profil
   ↓  (chỉ đoạn "berechnen")
DC-Absenkung *.dba → PDF kết quả
   ↓
Ghi ngược vào Excel: Pumpmenge Q [l/s], Pumpmenge_1m [l/s], Reichweite,
                     Absenktrichter_Radius, Horizontaldrainage, Brunnen
```

Phần mềm: **DC-Absenkung**, DC-Software Doster & Christmann GmbH, München (bản quyền 1999–2025).
File dự án `.dba` (nhị phân, không đọc được bằng text).

Đường dẫn gốc trong hồ sơ:
`M:\e-325623_RML\15_Berechnung\02_Bauwasserhaltung\03_Berechnungen_Feintrassierung_Stufe_2\4_Berechnung_FT2\01_Berechnung_DC_Absenkung_Files_HE5_Fischer\`

## 2. Cơ sở lý thuyết

| Hạng mục | Phương pháp ghi trong PDF |
|---|---|
| Bài toán hạ nước ngầm | **Herth/Arndts 1994** |
| Sickerschlitz / Horizontalbrunnen | **Verfahren nach Chapman** |
| Bán kính ảnh hưởng | **R = 1500 · s · √k** |

> ⚠️ **`R = 1500·s·√k`, KHÔNG phải Sichardt 3000·s·√k.** Hệ số 1500 là biến thể dùng cho
> **rãnh thấm / dòng chảy tuyến tính** (hào dài), 3000 dùng cho **giếng đơn đối xứng trục**.
> Hào ống là bài toán tuyến ⇒ 1500 mới đúng. Bản kế hoạch đầu tiên của tôi ghi 3000 — sai,
> đã sửa. Ai viết code kiểm tra chéo phải dùng 1500 thì mới khớp hồ sơ.

Kiểm chứng trên `Sch_467`: s ≈ 2,87 − 1,00 = 1,87 m; k = 2,0·10⁻⁴
→ R = 1500 · 1,87 · √(2·10⁻⁴) = 1500 · 1,87 · 0,01414 ≈ **39,7 m**; hồ sơ ghi **37 m**.
Cùng cỡ, chênh do `s` thực tế mà chương trình dùng khác chút — công thức đúng là 1500.

## 3. Bộ tham số đầu vào của DC-Absenkung

Đây chính là **danh mục dữ liệu cần thu thập**, đọc từ trang 1 của mọi PDF kết quả.

### 3.1 Baugrund

| Tham số | Đơn vị | `Sch_467` | `fid_462` | `Sch_1_33` |
|---|---|---|---|---|
| Tiefe Grundwasser | m u. GOK | 1,00 | 1,00 | 1,90 |
| **Tiefe Stauer** | m u. GOK | **20,00** | **20,00** | **20,00** |
| Wasserstand H (= Stauer − GW) | m | 19,00 | 19,00 | 18,10 |
| **Speicherkoeffizient p** | – | **0,20** | **0,20** | **0,20** |
| Grundwasser-Situation | – | Freier GW-Spiegel | Freier GW-Spiegel | Freier GW-Spiegel |

> 🔴 **`Tiefe Stauer = 20,00 m` và `p = 0,20` giống hệt nhau ở cả ba hồ sơ.** Đây là
> **giá trị mặc định áp đồng loạt**, không phải số đo của từng đoạn tuyến. Cũng vậy,
> `Freier Grundwasserspiegel` được giả định ở mọi hồ sơ đã xem — chưa thấy trường hợp
> `gespannt` nào. Đây là **chỗ dữ liệu của mình cải thiện được nhiều nhất** (xem §6).

### 3.2 Schichtdaten (từng lớp)

| Trường | Đơn vị | Giá trị thấy |
|---|---|---|
| Schichthöhe h | m | 20,00 (một lớp duy nhất) |
| **Durchlässigkeit k** | m/s | 2,00·10⁻⁴ / 2,10·10⁻⁴ |
| Durchlässigkeit k gest. *(gestört)* | m/s | 2,00·10⁻⁴ (hoặc trống) |
| Porenanteil n | – | trống |
| Wichte | kN/m³ | trống |
| Schichttyp | – | `durchlässig` |

> 🔴 **Mô hình đất nền hiện tại là MỘT LỚP ĐỒNG NHẤT dày 20 m.** Chương trình hỗ trợ
> nhiều lớp (`durchlässig` / `undurchlässig`), nhưng hồ sơ đang chỉ khai một lớp.
> Đối chiếu Excel: cột `verwendeter Kf-Wert = 0,0002` trong khi `Kf-Wert` đo được ở đoạn đó
> là `1,7·10⁻⁵` — tức **dùng kf cao hơn thực đo một bậc**, có chủ ý để thiên về an toàn
> (Q tính ra lớn hơn ⇒ bơm dư còn hơn thiếu). Cần giữ nguyên tinh thần này, nhưng
> **ghi rõ đâu là số đo, đâu là số chọn**.

### 3.3 Baugrube — hình học hố đào

Khai bằng **đa giác**, mỗi hố một khối:

| Trường | Ý nghĩa |
|---|---|
| Nr. | số thứ tự hố |
| Tiefe [m] | chiều sâu đào |
| X, Y [m] | toạ độ các đỉnh đa giác (hệ cục bộ) |
| Böschung [°] | độ dốc mái, luôn thấy **45°** |

Ví dụ `Sch_467_WH_2S_HDD_ANGL_5,0` — **6 hào song song**:

```
Hào 1: X = 0,00 … 4,30    Y = 0,00 … 123,16   Tiefe 1,80 m
Hào 2: X = 5,00 … 9,30    (cùng Y, cùng Tiefe)
Hào 3: X = 10,00 … 14,30
Hào 4: X = 15,00 … 19,30
Hào 5: X = 20,00 … 24,30
Hào 6: X = 25,00 … 29,30
```

⇒ bề rộng mỗi hào **4,30 m**, **khoảng cách trục 5,00 m** — khớp đúng hậu tố `5,0` trong tên
profil, và chiều dài 123,16 m = chiều dài đoạn tuyến.

### 3.4 Entwässerung — Horizontalbrunnen (Sickerschlitze)

| Trường | `Sch_467` |
|---|---|
| von x, y → bis x, y | (−0,70; 0,00) → (−0,70; 123,16) và (30,00; 0,00) → (30,00; 123,16) |
| Tiefe | 3,00 m |
| Breite | 0,10 m |

⇒ **hai rãnh thấm chạy dọc hai bên nhóm hào**, đặt ngoài mép 0,70 m, sâu 3,00 m.
Khớp với ghi chú trên bản vẽ mặt cắt: *"Horizontaldrainage DN100"*, và
*"Tiefenlage der Entwässerungseinrichtungen (Horizontaldrainagen bzw. Brunnen) ist
entsprechend … anzupassen"* — tức chiều sâu rãnh **thay đổi theo từng đoạn**, không cố định.

### 3.5 Đầu ra

| Kết quả | `Sch_467` | `fid_462` | `Sch_1_33` |
|---|---|---|---|
| **Erforderliche Pumpmenge Q** | 20,70 l/s | **69,33 l/s** | 1,73 l/s |
| **Reichweite** | 37 m | 36 m | 13 m |
| Wasserstand am Rand des Sickerschlitzes h | 0,00 m | – | – |
| max. Wasserhöhe zwischen den Sickerschlitzen t_d | 10,93 m | – | – |

Kèm bảng **Maßgebende Punkte**: mỗi hào 4 góc + điểm "Mitte", mỗi điểm một trị số
`Wasserstand unter GOK`. Đây là thứ chứng minh mực nước đã hạ **dưới đáy đào** ở mọi điểm
(hào sâu 1,80 m, mực nước hạ xuống 2,56–2,87 m u. GOK ⇒ dư 0,76–1,07 m).

Cộng 2 trang đồ hoạ: bình đồ đường đẳng trị hạ nước + mặt cắt ngang.

## 4. Sổ đăng ký Excel

Bốn workbook, cấu trúc thống nhất. Cột chuẩn:

| Cột | Ý nghĩa |
|---|---|
| `Sch` | số hiệu đoạn (Schnitt) |
| `fid`, `fid_sub` | khoá đối tượng GIS — **khoá nối duy nhất về bản đồ** |
| `wh_profil` | mã kiểu mặt cắt (xem [Grabenprofil_Katalog.md](Grabenprofil_Katalog.md)) |
| `laenge`, `laenge_2` | chiều dài đoạn [m]; `laenge_2` = chiều dài kể cả phần mở rộng |
| `Min./Max./Diff./Mean/Median/Variance/Stdev/Majority` | zonal stats của Wasserflurabstand |
| `Rechenwert` | **trị số chọn để tính** (chọn tay từ các thống kê trên) |
| `Mindesttiefe Wasserh` | chiều sâu hạ nước tối thiểu yêu cầu |
| `verwendeter Kf-Wert` / `Kf-Wert` | kf dùng để tính / kf đo được |
| `Bohrung` | hố khoan lấy kf — **tên viết tắt**, xem §5 |
| `trocken/berechnen` | trạng thái: `trocken` \| `berechnen` \| `kein Profil` |
| `Pumpmenge Q l/s`, `Pumpmenge_1m_l/s` | lưu lượng tổng đoạn / trên 1 m dài |
| `Reichwert`, `Absenktrichter_Radius` | bán kính ảnh hưởng / bán kính phễu hạ |
| `Horizontaldrainage`, `Brunnen` | biện pháp chọn |
| `berechnete Absenkung` | độ hạ tính được |

Phân bố trạng thái đếm được: **trocken 74 · berechnen 54 · kein Profil 5**
(chỉ trên các sheet có cột này — phần lớn sheet còn trống cột trạng thái).

### Độ nhạy — bảng `Prüfungsvergleich_251016.xlsx`

So bản tính cũ ↔ mới sau khi cập nhật mực nước:

| fid | Wasserstand cũ → mới | Q cũ → mới [l/s] | R cũ → mới [m] |
|---|---|---|---|
| 128 | 1,07 → 1,04 | 33,25 → 34,07 | 34 → 35 |
| 130 | 1,00 → 1,06 | 85,56 → 81,72 | 36 → 35 |
| 132 | 1,20 → 1,14 | 68,54 → 72,16 | 31 → 32 |
| **131** | **0,40 → 1,13** | **7,04 → 4,93** | **151 → 136** |

⇒ Lệch mực nước **3 cm** đổi Q khoảng **2–3 %**; lệch **0,7 m** đổi Q **30 %** và R **10 %**.
Nghĩa là **`Rechenwert` là tham số nhạy nhất của cả bài toán** — mọi công sức cải thiện
dữ liệu nên đổ vào đây trước, không phải vào kf.

## 5. Tên hố khoan không khớp sổ trạm

Cột `Bohrung` dùng dạng viết tắt, **21 giá trị khác nhau**:

```
Epp 05 · Epp 03 · Wib 137 · Wib 0018 · Wib 27 · Wib 139 · Wib 29 · Wib 28/29
Hoc 71 · Hoc 182 · Hoc 214 · Hoc-KRB-01 · Hoc 33/ Hoc 38/ Hoc 37
Bis 19/20/18 · Bis 21 · Bis 22 · Bis 27 · Gin 09 · Gin 10 · Rue 37 · keine Info
```

Sổ trạm dùng `P09-Epp-BK-0005`. Ba việc phải xử lý:
1. **Chuẩn hoá**: `Epp 05` → `P09-Epp-BK-0005` (đệm 0 cho đủ 4 chữ số).
2. **Ô nhiều hố**: `Bis 19/20/18`, `Hoc 33/ Hoc 38/ Hoc 37` — một đoạn tham chiếu nhiều hố.
   Phải tách thành danh sách, không parse thành một chuỗi.
3. **Dạng lạ**: `Hoc-KRB-01` (KRB ≠ BK) và `keine Info` — không ép, để `null` + cờ.

Chưa có `Gin`/`Rue` trong ví dụ mình đã xem của sổ trạm — cần đối chiếu, đừng giả định.

## 6. Ba chỗ dữ liệu của mình cải thiện được

| Giả định hiện tại | Dữ liệu mình có | Cải thiện |
|---|---|---|
| `Tiefe Stauer = 20,00 m` cho **mọi** đoạn | **3 381 lớp địa tầng / 904 hố** (BoMe Anhang 6) | Xác định đáy tầng chứa thật theo từng đoạn |
| **Một lớp** đồng nhất k = 2·10⁻⁴ | kf hiện trường 520 trạm + kf hạt 485 hố | Mô hình nhiều lớp `durchlässig`/`undurchlässig` |
| `Freier Grundwasserspiegel` mặc định | Địa tầng + mực nước 258 trạm logger | Nhận diện đoạn **gespannt** (nguy cơ Auftrieb/Grundbruch) |

Cải thiện thứ ba quan trọng nhất về mặt an toàn: nếu thực tế có tầng phủ sét mà nước
**có áp** bên dưới, thì bài toán không còn là bơm hạ nước mà là **chống đẩy nổi đáy hào** —
sai lệch về bản chất, không phải sai lệch về con số.

## 7. Điều chưa biết — phải hỏi người đang tính

1. `Rechenwert` chọn theo quy tắc nào? (Mean? Median? Min bảo thủ?) — quan sát thấy khi thì
   gần Mean, khi thì gần Median, có đoạn ghi thẳng `trocken`.
2. Ngưỡng `trocken` là bao nhiêu? Thấy `Rechenwert 3,07 → trocken` nhưng `2,95 → berechnen`
   ở hai profil khác nhau ⇒ ngưỡng phụ thuộc chiều sâu hào, chưa rõ công thức.
3. `Tiefe Stauer = 20 m` là giả định tạm hay có căn cứ địa chất?
4. `p = 0,20` (Speicherkoeffizient) lấy từ đâu?
5. Có đoạn nào tính ở chế độ `gespannt` chưa?
6. `laenge` vs `laenge_2` — khi nào dùng cái nào?
7. Có bản `.dba` mẫu nào kèm file text/XML xuất được không? (nếu có thì sinh input tự động được)

## 8. Công thức giải mã (12/2026) và trả lời §7

> Từ 1 021 model `.dba` (958 FT2 + 63 AP/Konverter, đọc bằng `src/dc_absenkung/dba.py`) ghép với Q/R trong sổ;
> số kiểm chứng ở [Verifikation_und_Quellen.md](Verifikation_und_Quellen.md). Công thức đầy đủ: ở đó §1.

- **Sickerschlitz**: `Q = [0,73 + 0,27·s/H]·k·x·(H² − (H − s)²)/L` với `L = max(1500·s·√k, 3H)`, `H = Stauer − GW`.
  Ở §2 trên, R = 1500·s·√k là đúng, nhưng chiều dài tác dụng trong Q không bao giờ nhỏ hơn 3H. `Sch_467`: R = 37 m tính với s
  trong rãnh sau một bước lặp từ đáy rãnh 3,00 m.
- `k` là kf của **lớp chứa rãnh**; các lớp khác trong model chỉ để hiển thị. Đây là gốc của phát hiện "lớp thấm mạnh dưới rãnh".
- **Brunnen**: Forchheimer với `H = đáy giếng − GW` (không phải Stauer), R theo Weyrauch (t = 30 d, p = 0,20), x_i tới điểm bất lợi
  nhất trên đáy hố; sổ ghi **Q Absenkphase = 1,375 × Q Halten**. (Đánh giá 14.12 thấy công thức cũ của repo cao hơn sổ ~8 × — đã giải: DC dùng H = đáy giếng − GW chứ
  không phải 18,5 m, x_i theo vị trí giếng thật trong model, và sổ ghi Absenkphase; nay tái lập 0,3 %.)

Trả lời các câu hỏi ở §7:

1. `Rechenwert`: nay là HGW5 do RML giao theo BMK (bảng Planer); FT2 vẫn là số chọn tay từ raster.
2. Ngưỡng `trocken`: GW ≥ đáy hào + 0,50 m (đích hạ), không phụ thuộc profil nào khác ngoài chiều sâu hào.
3. `Tiefe Stauer`: FT2 = 20 m giả định; model AP dùng 20–50 m, không ghi trong bảng Planer. Với L = 3H, Q phụ thuộc Stauer.
4. `p = 0,20`: dùng trong R của giếng (Weyrauch).
5. Chưa thấy model nào chạy chế độ `gespannt`.
6. FT2 dùng `laenge_2 = L + 2 × chiều sâu` làm chiều dài rãnh; AP dùng L.
7. `.dba` là file OLE đọc được (`dba.lese_dba`): GW, Stauer, p, khoảng an toàn, hố (đa giác, mái), rãnh (bố trí, khoảng cách,
   chiều sâu, bề rộng), giếng (toạ độ, Ø, chiều sâu), lớp (đáy lớp, k).
