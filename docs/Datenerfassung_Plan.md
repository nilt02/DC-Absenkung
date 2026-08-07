# Kế hoạch thu thập số liệu — Bauwasserhaltung

> **Trạng thái: CHỜ DUYỆT.** Chưa viết dòng code nào. Duyệt xong mới bắt đầu Paket 1.
> Viết 2026-08-07, sau khi rà `downloads/DC Absenkung/` (62 file) và `BoMe_Anhang_6_Datenbankauszug_V2.xlsx`.
> Bản trước: [`1_MONITORING_MANAGE/docs/Wasserhaltung_Planung.md`](../../../docs/Wasserhaltung_Planung.md) — đã lỗi thời ở 3 điểm, xem §7.

---

## 1. Điều làm thay đổi toàn bộ kế hoạch

Bản kế hoạch đầu tiên viết dưới giả định "chưa có gì, phải xây từ đầu". **Sai.**
Quy trình tính toán đã tồn tại và đang chạy:

- Phần mềm **DC-Absenkung** (DC-Software, München) — thương mại, đã có bản quyền
- Phương pháp **Herth/Arndts 1994** + **Chapman** cho rãnh thấm
- Tuyến đã chia đoạn trong GIS, đã gán mã mặt cắt, đã có sổ Excel với **~1 400 đoạn**
- Đã có kết quả thật: Q từ **1,73 đến 69,33 l/s** tuỳ đoạn

⇒ **Mục tiêu không còn là "xây máy tính toán", mà là "nuôi số liệu tốt cho máy đã có".**

Vì ba giả định sau đang được áp **đồng loạt cho mọi đoạn tuyến**, bất kể địa chất:

| Giả định hiện tại | Thực tế trong kho dữ liệu |
|---|---|
| `Tiefe Stauer = 20,00 m` | 3 381 lớp địa tầng thật ở 904 hố khoan |
| Một lớp đồng nhất, `k = 2,0·10⁻⁴ m/s` | kf đo được trải **2,5·10⁻⁸ … 3,1·10⁻³ m/s** (5 bậc) |
| `Freier Grundwasserspiegel` | chưa ai kiểm có đoạn nào **gespannt** không |

Giả định thứ ba là rủi ro **an toàn**, không phải rủi ro **độ chính xác**: nếu có tầng sét phủ
mà nước bên dưới có áp, bài toán đổi bản chất — từ "bơm hạ nước" thành "chống đẩy nổi đáy hào".

## 2. Ưu tiên — theo độ nhạy đo được, không theo cảm tính

Bảng `Prüfungsvergleich_251016.xlsx` so bản tính cũ ↔ mới cho phép **đo** độ nhạy:

| Thay đổi đầu vào | Hệ quả |
|---|---|
| Mực nước lệch **3 cm** | Q đổi **2–3 %** |
| Mực nước lệch **0,7 m** (fid 131: 0,40 → 1,13) | Q đổi **30 %**, R đổi **10 %** |

⇒ Thứ tự ưu tiên bắt buộc:

```
P1  Wasserflurabstand (Rechenwert)   ← nhạy nhất, đổ công vào đây trước
P2  Hình học mặt cắt (wh_profil)     ← sai chiều sâu là sai cả kết luận trocken/berechnen
P3  Địa tầng + đáy tầng chứa         ← thay giả định "Stauer 20 m"
P4  kf theo lớp                      ← ít nhạy hơn P1 vì Q ~ √k, và đang chọn thiên an toàn
P5  Nhận diện gespannt               ← ít việc, nhưng là rào an toàn
```

> kf xếp **sau** mực nước là chuyện phản trực giác nhưng đúng: trong công thức
> `R = 1500·s·√k`, kf vào dưới dấu căn còn `s` vào tuyến tính. Sai kf một bậc đổi R
> khoảng 3 lần; sai `s` một bậc đổi R **mười** lần.

---

## 3. Năm gói dữ liệu

### 📦 Paket 1 — Wasserflurabstand dọc tuyến  ⭐ ưu tiên cao nhất

**Cần thu thập:**

| Trường | Nguồn | Trạng thái |
|---|---|---|
| Raster `Wasserstand DGM_neu` | Bên GIS/quy hoạch | ❌ **chưa có trong tay** |
| DGM (mô hình số địa hình) | Bên GIS | ❌ chưa có |
| Mặt nước ngầm nội suy | Bên GIS hoặc tự dựng | ❌ chưa có |
| Zonal stats từng đoạn (Min/Max/Mean/Median/Stdev/Majority) | Đã có trong Excel | ✅ ~1 400 đoạn |
| `Rechenwert` (trị số chọn) | Đã có trong Excel | ✅ nhưng **quy tắc chọn chưa rõ** |
| Chuỗi mực nước quan trắc | `RML_Prologs_Data/2_Validated/` | ✅ 258 trạm |
| Đo tay Lichtlot | 1_MONITORING_MANAGE | ✅ |

**Việc:**
1. Bóc sổ Excel → `config/trassenabschnitte.parquet` (khoá `fid`/`fid_sub`)
2. **Hỏi bằng được**: `Rechenwert` chọn theo quy tắc nào, ngưỡng `trocken` là bao nhiêu
3. Xin raster + DGM → tự tính lại zonal stats, đối chiếu với số trong Excel
4. Đối chiếu raster ↔ trạm quan trắc thật: raster nói Flurabstand 2,4 m mà logger cạnh đó nói
   1,1 m thì raster sai ở đoạn ấy — đây là **kiểm định duy nhất có thể làm được**
5. Thống kê mực nước thiết kế (max chuỗi + dự phòng), **ghi rõ chuỗi mới ~2 năm**

> ⚠️ **Mọi mực nước phải đi qua `messpunkt_hoehe(sid)` = `POK − Ws`.** Không bao giờ `gok − Ws`.
> Xem [Hoehenbezug_POK_GOK.md](../../../docs/Hoehenbezug_POK_GOK.md).

### 📦 Paket 2 — Katalog hình học mặt cắt

**Cần thu thập:** 65 mã `wh_profil` → hình học đầy đủ.

| Trường | Đơn vị | Có chưa |
|---|---|---|
| `grabentiefe_m` | m | ⚠️ chỉ họ `KP_*` đọc được từ tên |
| `sohlbreite_m` | m | ⚠️ chỉ `HDD_ANGL` (4,30 m) |
| `achsabstand_m` | m | ⚠️ chỉ `HDD_ANGL` |
| `n_systeme` (1S/2S/4S) | – | ✅ đọc từ tên |
| `n_graeben` (số hào song song) | – | ⚠️ chỉ `HDD_ANGL` (6 hào) |
| `boeschung_grad` | ° | ✅ 45° |
| `drainage_tiefe_m`, `drainage_dn` | m, mm | ⚠️ **biến thiết kế**, không cố định theo profil |

**Việc:** đọc 30 bản vẽ PDF → `config/grabenprofil_katalog.json`.
Chi tiết + bẫy: [Grabenprofil_Katalog.md](Grabenprofil_Katalog.md).

> 🔴 **Bẫy đã phát hiện:** hậu tố `_5,4m` là **Grabentiefe** ở họ `KP_*` nhưng là
> **Achsabstand** ở họ `HDD_ANGL`. Đọc nhầm ⇒ sai chiều sâu ⇒ sai luôn kết luận trocken/berechnen.
> Bản vẽ ghi rõ cả hai, đã kiểm chứng.

**Cần người:** file `.dwg` có kích thước chính xác hơn PDF — nhờ người có AutoCAD xuất bảng toạ độ.

### 📦 Paket 3 — Địa tầng & mô hình đất nền

**Nguồn:** `BoMe_Anhang_6_Datenbankauszug_V2.xlsx` (bản nháp V2) → `config/boden_*.parquet`

| Bảng | Nội dung | Quy mô |
|---|---|---|
| `boden_schichten.parquet` | station_id, ok_m, uk_m, petro, genese, stratigraphie, din18196 | **3 381 lớp / 904 hố** |
| `boden_proben.parquet` | 7 744 mẫu × 31 loại thí nghiệm (long) | 26 953 dòng |
| `koernungslinien.parquet` | probename, korngroesse_mm, durchgang_pct | 3 717 / 37 188 |
| `boden_index.parquet` | 1 dòng/hố: gok_m_nn, endteufe_m_nn, n_schichten, n_proben | 1 099 hố |

**Việc thêm:** bảng ánh xạ `config/petro_hydro_mapping.json`:
mã Petro (`S(g,u2)`, `^k,^mk`, `^mt`…) → `Grundwasserleiter` / `Geringleiter` / `Stauer` + dải kf.

> 🔴 **Bảng này PHẢI có người chuyên môn duyệt.** Code không được tự đoán — phân loại sai một
> lớp thành `Stauer` sẽ đổi hẳn `Tiefe Stauer` của cả đoạn tuyến.

**Về GOK / Endteufe *(theo yêu cầu: tạm chỉ ghi chú, chưa dùng)*:**

File có `GOK` cho **1 069 hố** trong khi `station_mapping.xlsx` chỉ có **240** — chênh lệch lớn,
nhưng **chưa nhập vào sổ trạm, chỉ ghi nhận**. Lý do hoãn: đây sẽ là **nguồn thứ ba** bên cạnh
GWM-Abnahme và trắc đạc, mà tài liệu lại đang là bản nháp. Ghi vào `boden_index.parquet` với
tên cột **có tiền tố nguồn** (`bome_gok_m_nn`, `bome_endteufe_m_nn`) để không ai lẫn với sổ trạm.

> 🔴 **`Endteufe` trong file này là CAO ĐỘ m NN, không phải chiều sâu.** Kiểm chứng:
> `GOK − Endteufe` ≥ 0 ở 785/785 hố, trung vị 15 m; `Endteufe` thô khớp `max(Schicht_UK)` ở
> **0 %** số hố, còn `GOK − Endteufe` khớp trong ±0,5 m ở 52 %. Trong `ausbau_index.parquet` thì
> `Endtiefe` **là chiều sâu**. Cùng tên, ngược hệ quy chiếu. Bắt buộc đặt tên `*_m_nn`.
>
> Ngược lại, `Schicht_OK`/`Schicht_UK` **là chiều sâu dưới GOK** — ngược hệ quy chiếu với
> `Endteufe` **trong cùng một sheet**. Chuẩn hoá cả hai về m NN ngay lúc bóc tách.

### 📦 Paket 4 — kf theo lớp

| Nguồn | Quy mô | Ưu tiên |
|---|---|---|
| kf hiện trường (`hydro_tests_index.parquet`) | **520 trạm**, 1 383 giá trị | **1 — thắng** |
| kf từ Körnung, 5 phương pháp (BoMe) | 485 hố: Beyer 483 · USBR 381 · Hazen 357 · Seiler 281 · Seelheim 273 | 2 — dự phòng |
| kf từ Durchlässigkeitsversuch (BoMe) | 32 giá trị | 1 |
| `verwendeter Kf-Wert` trong Excel | ~50 đoạn | ghi lại làm đối chứng |

**🚩 Yêu cầu bắt buộc: gắn cờ hiệu lực cho kf thực nghiệm.**

Công thức Beyer/Hazen chỉ đúng trong một dải cỡ hạt nhất định, và ta **kiểm được** vì file
có sẵn `Ungleichförmigkeitsgrad` (U) và `Korndurchmesser D10`:

| Phương pháp | Điều kiện hiệu lực | Số giá trị | Trong dải | **Ngoài dải** | Chưa kiểm được |
|---|---|---|---|---|---|
| Beyer | 1 < U < 20 · 0,06 < d₁₀ < 0,6 mm | 483 | 414 (86 %) | **42 (9 %)** | 27 (thiếu U/d₁₀) |
| Hazen | U < 5 · 0,1 < d₁₀ < 3 mm | 357 | 327 (92 %) | **14 (4 %)** | 16 (thiếu U/d₁₀) |
| Seiler · Seelheim · USBR | *chưa có văn liệu xác nhận dải* | 281 · 273 · 381 | – | – | **tất cả** |

*(Số đo lại bằng chính parser, 2026-08-07. Ước lượng nhanh ban đầu ghi "69 ngoài dải" là do gộp
nhóm **thiếu U/d₁₀** vào nhóm **ngoài dải** — hai thứ khác nhau: một cái là biết chắc sai điều
kiện, cái kia là không kiểm được. Cột cờ tách riêng bằng ba trạng thái `True/False/NA`.)*

> **`NA` ≠ `True`.** Ba phương pháp Seiler/Seelheim/USBR chưa tìm được dải áp dụng trong văn liệu
> đang có, nên cờ để `NA` — **không** mặc định là hợp lệ. Bịa một ngưỡng để bảng trông "đầy đủ"
> còn tệ hơn thừa nhận chưa biết.

Ba việc, **không được bỏ bất kỳ cái nào**:
1. `kf_korn.parquet` có cột `beyer_gueltig` / `hazen_gueltig` (bool) + `gueltigkeit_grund` (text)
2. Bất kỳ chỗ nào **hiển thị hoặc xuất** kf-Beyer/Hazen ngoài dải **phải kèm cảnh báo nhìn thấy được**
   (biểu tượng ⚠ + tooltip trong UI; cột `Warnung` trong Excel/PDF xuất ra)
3. Hàm trả kf trong thư viện **không được im lặng** trả giá trị ngoài dải — trả kèm cờ, hoặc
   raise nếu gọi ở chế độ nghiêm ngặt

> **kf hạt và kf hiện trường lệch có hệ thống** — đo trên 188 trạm có cả hai:
> trung vị `log10(Korn/Feld) = −0,34` (kf hạt thấp hơn ~2,2 lần), chỉ **34 %** nằm trong hệ số 3,
> **70 %** trong hệ số 10. Đây là chênh lệch bình thường giữa hai phương pháp, **không phải lỗi**.
> Nhưng: **cấm gộp hai bộ vào cùng một thống kê hay nội suy.** Luôn giữ cột nguồn.

**Ánh xạ tên hố khoan:** cột `Bohrung` trong Excel dùng viết tắt (`Epp 05`, `Wib 137`,
`Bis 19/20/18`, `Hoc-KRB-01`, `keine Info`) — 21 giá trị, phải chuẩn hoá về `P09-Epp-BK-0005`.
Ô nhiều hố phải tách thành danh sách. Dạng lạ để `null` + cờ, **không ép đoán**.

### 📦 Paket 5 — Nhận diện tầng chứa có áp (gespannt)

Ít việc nhất nhưng là **rào an toàn**. Cần: địa tầng (P3) + mực nước (P1) + `bezug`.

Quy tắc: nếu mực nước ổn định **cao hơn** nóc tầng chứa (có lớp phủ ít thấm bên trên)
⇒ `gespannt` ⇒ phải kiểm tra thêm **Auftriebssicherheit** và **hydraulischer Grundbruch**,
và công thức Q đổi (`Q = 2π·k·M·(H−h)/ln(R/r)` thay vì dạng không áp).

Kho có `kopf_oberkante_aquifer` (193 trạm) / `kopf_unterkante_aquifer` (184 trạm) từ Kopfdaten
thí nghiệm — dùng làm đối chứng.

---

## 4. Sản phẩm giao

```
DC-Absenkung/config/                       ← được git theo dõi
├── trassenabschnitte.parquet    # ~1 400 đoạn: fid, wh_profil, laenge, stats, Rechenwert, Q, R
├── grabenprofil_katalog.json    # 65 mã → hình học
├── boden_schichten.parquet      # 3 381 lớp
├── boden_proben.parquet         # 7 744 mẫu
├── boden_index.parquet          # 1 099 hố (bome_gok_m_nn, bome_endteufe_m_nn)
├── koernungslinien.parquet      # 3 717 đường cong
├── kf_korn.parquet              # kf 5 phương pháp + CỜ HIỆU LỰC
├── petro_hydro_mapping.json     # ánh xạ Petro → đơn vị thuỷ văn (người duyệt)
├── bohrung_alias.json           # "Epp 05" → "P09-Epp-BK-0005"
└── manifest.json                # sha256 nguồn, parser_version, extracted_at
```

Kèm `scripts/extract_*.py` — **dry-run mặc định**, `--apply` mới ghi, idempotent theo sha256
(đúng pattern đã dùng cho Hydro/Ausbau).

Và một **báo cáo QA**: bao nhiêu đoạn có đủ dữ liệu, bao nhiêu còn dùng giả định, danh sách
đoạn thiếu, danh sách mâu thuẫn giữa các nguồn.

---

## 4b. Bốn quy ước bắt buộc khi bóc tách

*(bổ sung 2026-08-07 theo góp ý rà soát — cả bốn đều là ràng buộc, không phải khuyến nghị)*

### 4b.1 Cờ mức độ tin cậy — theo **từng chiều**, rồi mới suy ra mức tổng

Góp ý ban đầu đề xuất một cột `data_completeness_level` 1/2/3. Đúng hướng, nhưng một số ordinal
duy nhất **trộn ba thứ độc lập** vào nhau: một đoạn có thể có raster tốt nhưng không có địa tầng,
đoạn khác ngược lại — cả hai cùng ra "mức 2" mà nguyên nhân khác hẳn, và báo cáo QA không nói
được phải đi xin cái gì.

⇒ Lưu **ba cờ nguồn riêng** + một mức tổng suy ra:

| Cột | Giá trị | Ý nghĩa |
|---|---|---|
| `src_wasserstand` | `raster` \| `nachbarstation` \| `annahme` | Wasserflurabstand từ đâu |
| `src_schichtung` | `bohrung` \| `interpoliert` \| `annahme_20m` | Đáy tầng chứa từ đâu |
| `src_kf` | `feldversuch` \| `koernung` \| `annahme_2e-4` | kf từ đâu |
| `dist_bohrung_m` | float | Khoảng cách tới hố khoan gần nhất đã dùng |
| **`completeness_level`** | 1 \| 2 \| 3 | **suy ra**: 1 = cả ba nguồn thật · 2 = ít nhất một nguồn nội suy/lân cận · 3 = còn dùng giả định |
| `completeness_note` | text | Liệt kê chiều nào đang giả định |

Báo cáo QA xuất bảng chéo `completeness_level × wh_profil` + danh sách đoạn mức 3, **sắp theo
chiều dài giảm dần** — đoạn dài đang chạy giả định là chỗ mất tiền nhiều nhất.

> Quy tắc: **mức tổng luôn = mức xấu nhất trong ba chiều.** Không lấy trung bình, không làm tròn lên.

### 4b.2 Hệ toạ độ — chốt cứng **EPSG:25832**

`ETRS89 / UTM zone 32N`. Căn cứ: cột trong sổ trạm tên thẳng là `x_koor_utm_25832_gepl` /
`y_koor_utm_25832_gepl`.

Ràng buộc:
- Hằng số `CRS_PROJEKT = "EPSG:25832"` khai **một chỗ duy nhất** trong `src/dc_absenkung/constants.py`;
  không hardcode lại ở bất kỳ script nào.
- Mọi lớp dữ liệu hình học (raster DGM, raster mực nước, tuyến chia đoạn, hố khoan BoMe,
  trạm Prologs) **phải kiểm CRS lúc đọc**; khác thì **reproject có ghi log**, tuyệt đối không
  giả định im lặng là đã cùng hệ.
- File nào không khai CRS ⇒ **dừng, hỏi người gửi**. Không được đoán "chắc là 25832".
- Cao độ: **DHHN2016 / m NN**. Ghi vào manifest; nếu nguồn nào dùng hệ cao độ khác thì
  đây là chỗ lệch hàng chục cm, phải bắt sớm.

> Lý do siết: sai CRS không báo lỗi — toạ độ vẫn là số hợp lệ, chỉ nằm sai chỗ vài trăm mét.
> Zonal statistics vẫn chạy, vẫn ra số, và số đó vô nghĩa. Đúng kiểu hỏng im lặng.

### 4b.3 Phiên bản nguồn (Data Lineage)

`manifest.json` ghi cho **từng file nguồn**:

```json
{
  "sources": [{
    "file": "BoMe_Anhang_6_Datenbankauszug_V2.xlsx",
    "sha256": "…",
    "size_bytes": 19890642,
    "mtime": "2026-08-06T14:47:00",
    "source_version": "V2_draft",
    "source_status": "entwurf",
    "sheets_used": ["Datenbank_Boden_Fels", "Abfrage_Körnungslinie_GTB_konfo"],
    "n_rows_in": 26953, "n_rows_out": 3381
  }],
  "parser_version": "0.1.0",
  "extracted_at": "…",
  "crs": "EPSG:25832",
  "hoehenbezug": "DHHN2016"
}
```

- `source_status`: `entwurf` \| `final` — **hiện tại là `entwurf`**. Mọi báo cáo sinh ra từ dữ liệu
  `entwurf` phải in dòng cảnh báo ở đầu.
- Bàn giao bản V3/Final ⇒ chỉ cần đổi file nguồn và chạy lại; sha256 khác ⇒ script tự bóc lại,
  giống ⇒ no-op.
- `parser_version` bump khi logic đổi, để phân biệt "dữ liệu đổi" với "cách đọc đổi".

### 4b.4 Giá trị đặc biệt & bí danh

**Sentinel** → `null` + cờ, không bao giờ để lọt vào phép tính:

| Giá trị | Ở đâu | Xử lý |
|---|---|---|
| `-999` | `Probenanfang`, `Probenende` (3 dòng) | `null` + `sentinel_flag=True` |
| ô trống | khắp nơi | `null` (không điền 0) |
| `"keine Info"` | `Bohrung` (Excel) | `null` + `bohrung_unmapped=True` |
| `"wh_profil"` | `wh_profil` (9 dòng) | **dòng tiêu đề lọt vào dữ liệu** — loại bỏ, đếm và báo |
| `"trocken"`, `"kein profil"` | các cột số của Excel | tách sang cột trạng thái, **không** ép thành số |
| `"> 5"`, `"1 -3"` | `Wasserflurabstand` (Fischer) | giữ nguyên text + parse ra `von_m`/`bis_m` |

**Bí danh hố khoan** → `config/bohrung_alias.json`:

```json
{
  "Epp 05":        {"stations": ["P09-Epp-BK-0005"], "unmapped": false},
  "Bis 19/20/18":  {"stations": ["P09-Bis-BK-0019","P09-Bis-BK-0020","P09-Bis-BK-0018"],
                    "unmapped": false, "note": "ô ghép nhiều hố"},
  "Hoc-KRB-01":    {"stations": [], "unmapped": true,  "note": "KRB ≠ BK, chưa rõ"},
  "keine Info":    {"stations": [], "unmapped": true}
}
```

Ba quy tắc: (1) **`stations` luôn là danh sách**, kể cả khi chỉ một phần tử — ô ghép nhiều hố là
chuyện bình thường, không phải ngoại lệ; (2) không ánh xạ được ⇒ `unmapped: true`, **không ép đoán**;
(3) file này **do người duyệt**, script chỉ sinh bản nháp + danh sách chưa khớp để điền tay.

## 5. Lộ trình

| Giai đoạn | Nội dung | Trạng thái |
|---|---|---|
| **A** | Paket 3 + 4 (bóc tách BoMe → parquet + cờ kf) | ✅ **XONG** 2026-08-07 |
| **B** | Paket 1 phần Excel + Paket 2 phần mã (sổ đoạn) | ✅ **XONG** 2026-08-07 |
| **B2** | Paket 2 phần hình học (đọc 30 bản vẽ → catalog) | ✅ **XONG** 2026-08-07 |
| **C** | Paket 1 phần GIS (raster, DGM, zonal stats) | ❌ chờ xin raster |
| **D** | `petro_hydro_mapping.json` + Paket 5 | ❌ chờ người chuyên môn duyệt |
| **E** | Báo cáo QA + đối chiếu với kết quả DC-Absenkung đã có | sau A–D |

### Kết quả giai đoạn A + B (đã chạy thật)

```
scripts/extract_boden_parameters.py --apply
scripts/extract_trassenabschnitte.py --apply
```

| Bảng | Dòng | Ghi chú |
|---|---|---|
| `boden_index` | 1 099 | 1 069 có GOK · 786 có Bohrtiefe |
| `boden_schichten` | 3 381 | đủ cả `*_m_ugok` và `*_m_nn` |
| `boden_proben` | 7 719 | mức MẪU |
| `boden_versuche` | 14 522 | mức THÍ NGHIỆM |
| `boden_ergebnisse` | 48 725 | dạng long, 1 dòng = 1 tham số |
| `koernungslinien` | 37 153 | – |
| `kf_korn` | 918 | **có cờ hiệu lực** |
| `trassenabschnitte` | **1 717** | 14 sheet × 3 workbook, tổng dài **182,7 km** |
| `bohrung_alias.json` | 21 | 19 ánh xạ được, 2 `unmapped` |

Số đọc được từ sổ đoạn (nhiều hơn hẳn ước lượng thô ban đầu):

* trạng thái: **berechnen 467 · trocken 320 · kein_profil 5 · chưa ghi 925**
* nguồn Wasserstand: raster 452 · lớp text 102 · **giả định 1 163**
* nguồn kf: feldversuch 440 · koernung 5 · **giả định 1 272**
* **477** ô chuỗi trạng thái nằm lẫn trong cột số → đã tách sang cột `status`
* **mọi đoạn hiện ở `completeness_level = 3`** vì `src_schichtung` còn là
  `annahme_20m` — đúng như thiết kế "mức tổng = mức xấu nhất", và sẽ tự cải thiện
  khi giai đoạn C/D ghép được địa tầng. Không được "làm đẹp" con số này.

Ba bẫy kiểu dữ liệu gặp lúc chạy, đã xử lý trong parser:
`Korngröße mm` là **chuỗi dấu phẩy Đức** (`"31,5"`) → đọc thẳng ra bảng rỗng 0 dòng mà không báo lỗi ·
`fid` có giá trị `"454_1"`, `"302_5 + 302_6"` → **là định danh, không phải số** ·
`wfa_klasse` trộn `"> 5"` với số → cột object, parquet từ chối ghi.

### Kết quả giai đoạn B2

```
scripts/extract_grabenprofile.py --apply     # → config/grabenprofil_katalog.json
```

**54 mã mặt cắt** từ 15/30 bản vẽ. Chỉ nhận trị số **có nhãn ngữ nghĩa**; kích thước trần
trên hình để `null` + `pruefhinweise` (cần `.dwg`).

* `boeschung_grad` **54/54** · `lastfreier_streifen_m` 46 · `entwaesserung` 46 ·
  `arbeitsbreite_min_m` 40 · `grabentiefe_m` 28 · `achsabstand_m` 14
* `sohlbreite_m` / `n_graeben` / `drainage_tiefe_m`: **0/54** — cần AutoCAD
* ✅ **Tự kiểm 42/42 khớp, 0 lệch** — quy tắc hậu tố ở
  [Grabenprofil_Katalog.md §2](Grabenprofil_Katalog.md) (`KP_* → Grabentiefe`,
  `HDD_ANGL → Achsabstand`) nay đã kiểm trên toàn catalog, không còn là suy luận từ 2 ví dụ
* Chuẩn hoá cách viết số (`_4m` ≡ `_4,0m`) thu hồi **5,2 km**: 29 197 → **23 976 m** chưa có hình học
* Còn thiếu: `WH_4S_RG_OBW` 8 079 m (bản vẽ chỉ có 1S/2S) · `RGP_2S` 5 008 m (mã cũ) ·
  họ `RG_MUF` 4 810 m + `RV_ANGL` 1 326 m (**16 bản vẽ không nhúng mã vào text**)

Ba bẫy nữa, đều không ném lỗi: **nhãn viết hai tầng** (regex một dòng khớp 0/54) ·
**cửa sổ ghép dòng phải theo hình học chứ không theo chỉ số dòng** · **bbox khối đã ghép phải
giữ vị trí NHÃN** — sửa cái này mới đưa tự kiểm từ 25/43 lên 42/42; trước đó việc nới cửa sổ
chỉ làm **tăng số ca LỆCH từ 6 lên 18**, tức là "phủ nhiều hơn" mà sai nhiều hơn.

**Chưa lên kế hoạch viết code tính toán.** Sau giai đoạn E mới quyết định: chỉ chuẩn bị đầu vào
cho DC-Absenkung, hay tự cài đặt Herth/Arndts để chạy kịch bản hàng loạt. Quyết sớm là quyết mù.

## 6. Cần quyết / cần xin

**Cần bạn quyết:**
1. Duyệt kế hoạch này để bắt đầu giai đoạn A + B?
2. Ai duyệt `petro_hydro_mapping.json`?
3. GOK từ BoMe — xác nhận **chỉ ghi chú, chưa nhập sổ trạm** (như đã thống nhất)?
4. Repo này tôi đặt ở `PYTHON/DC-Absenkung` (ngang hàng `1_MONITORING_MANAGE`), đã `git init`,
   chưa có remote. Đúng ý chưa? *(Tên viết là `DC-Absenkung` theo đúng tên phần mềm — bạn gõ
   "DC-Absendkung", tôi hiểu là lỗi gõ; muốn giữ nguyên thì đổi lại được.)*

**Cần xin từ bên khác:**
5. Raster `Wasserstand DGM_neu` + DGM + tuyến chia đoạn dạng GIS (khoá `fid`) — **chặn giai đoạn C**
6. Quy tắc chọn `Rechenwert` và ngưỡng `trocken` — hỏi người đang tính
7. `Tiefe Stauer = 20 m` và `p = 0,20`: giả định tạm hay có căn cứ?
8. Bản phát hành chính thức của BoMe Anhang 6 (hiện là nháp V2)
9. File `.dwg` → bảng toạ độ mặt cắt (cần AutoCAD)
10. 4 mã profil cũ (`RGP_2S`, `WHKP_2S_3m/4m`, `WHP_2S_Muffe`) ánh xạ sang mã mới thế nào?

## 7. Ba điểm bản kế hoạch cũ ghi sai

| Điểm | Bản cũ | Đúng |
|---|---|---|
| Bán kính ảnh hưởng | Sichardt `R = 3000·s·√k` | Hồ sơ dùng **`R = 1500·s·√k`** (dạng rãnh thấm) |
| "Chưa có hình học tuyến" | Coi như bế tắc | Có **catalog 65 mặt cắt** + tuyến đã chia ~1 400 đoạn với `fid`; thiếu là **raster mực nước**, không phải hình học |
| Trọng tâm | Xây máy tính toán từ đầu | Máy đã có (DC-Absenkung); việc là **nuôi số liệu** |

Bản cũ vẫn đúng ở: bẫy `Endteufe` m NN, bẫy `gok − Ws`, sentinel −999, tài liệu là bản nháp,
44 BGU-ID `P09-Hoc-BK-*` không có trong sổ trạm, và lệch hệ thống kf hạt ↔ kf hiện trường.
