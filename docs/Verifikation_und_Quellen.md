# Kiểm thử trên dữ liệu thật & Nguồn đối chiếu tiêu chuẩn Đức

## 1. Kết quả kiểm chứng trên hồ sơ chuẩn `Sch_467` (Rhein-Main-Link)

Thông số đầu vào trích từ PDF xuất bởi phần mềm thương mại **DC-Absenkung** (`docs/DC_Absenkung_Methodik.md` §3):
* Mặt cắt: `Sch_467_WH_2S_HDD_ANGL_5,0` — 6 hào song song sâu $1{,}80\text{ m}$, rộng $4{,}30\text{ m}$, khoảng cách trục $5{,}00\text{ m}$, dài $L = 123{,}16\text{ m}$.
* Hệ thoát nước: 2 rãnh thấm ngang (*Horizontaldrainage DN100*) tại $x = -0{,}70\text{ m}$ và $x = 30{,}00\text{ m}$ ($B_s = 30{,}70\text{ m}$), sâu $3{,}00\text{ m}$, rộng $b = 0{,}10\text{ m}$.
* Địa chất thủy văn trong hồ sơ: $t_{\text{GW}} = 1{,}00\text{ m u. GOK}$, `Tiefe Stauer` $= 20{,}00\text{ m u. GOK}$ ($H = 19{,}00\text{ m}$), $k = 2{,}0\cdot 10^{-4}\text{ m/s}$, chế độ *Freier Grundwasserspiegel*.

| Đại lượng | PDF DC-Absenkung | Code Python (`hydraulik.py` — Chapman + Dachler ΔL) | Kiểm chứng 2D FDM (`loese_2d_querschnitt_fdm`) | Sai lệch / Nhận xét |
| :--- | :---: | :---: | :---: | :--- |
| Lưu lượng tổng $Q$ [l/s] | **20,70** | **20,02** | 35,3 – 39,4 *(dòng 2D toàn bề dày $19\text{ m}$)* | Lệch **-3,3 %** so với DC-Absenkung |
| Bán kính ảnh hưởng $R$ [m] | **37** | **38,2** ($C=1500$) | *(dùng biên $R$)* | Lệch **+3,2 %** |
| Mực nước tại tim giữa 2 rãnh [m u. GOK] | **2,56** | **2,56** | **2,60** | Khớp gần như tuyệt đối (sai lệch $\le 4\text{ cm}$) |
| Mực nước tại mép hào (cách rãnh $0{,}70\text{ m}$) [m u. GOK] | **2,87** | **2,82** | **2,95** | Khớp trong $\pm 5\text{–}8\text{ cm}$ |

---

## 2. Hướng dẫn kiểm thử trên dữ liệu THẬT (`config/*.parquet`)

Trong kho `config/` đã có sẵn dữ liệu thật bóc tách từ dự án Rhein-Main-Link:
* `config/trassenabschnitte.parquet`: **1 717 đoạn tuyến** (tổng dài $182{,}7\text{ km}$, từ 3 workbook Excel).
* `config/boden_schichten.parquet`: **4 750 lớp địa tầng** từ **1 461 hố khoan** (BoMe V3_draft).
* `config/kf_korn.parquet`: **1 356 mẫu `kf` đường cong hạt** kèm cờ hiệu lực Beyer/Hazen.
* `config/grabenprofil_katalog.json`: **54 mã mặt cắt** từ bản vẽ PDF + `config/grabenprofil_overrides.json` bổ sung tạm cho hào sâu ~3 m.

### Quy trình chạy kiểm thử cục bộ trên máy của bạn

```powershell
# Bước 1: Cài thư viện (bắt buộc có pyarrow để đọc .parquet)
pip install -r requirements.txt

# Bước 2: Chạy bộ unit & regression test tự động (14 test cases)
python -m unittest discover -s tests -v

# Bước 3: Kiểm thử toàn bộ dữ liệu thật (1 717 đoạn, 4 750 lớp địa tầng, 1 356 dòng kf_korn)
python scripts/verify_real_data.py
python scripts/verify_real_data.py --apply

# Bước 4: Chạy tính toán riêng cho các đoạn hào đào sâu ~3 m (2,5 – 3,5 m)
python scripts/calc_wasserhaltung.py --tiefe-min 2.5 --tiefe-max 3.5 --fdm --apply

# Bước 5: Chạy báo cáo kiểm định QA toàn diện
python scripts/qa_report.py --apply
```

### Checklist 6 điểm cần soát khi chạy trên dữ liệu thật

1. **Độ phủ `petro_hydro_mapping.json`:** Kiểm tra tỷ lệ lớp `unbekannt` trên 4 750 lớp thật trong `boden_schichten.parquet`. Mọi mã Petro chưa có quy tắc phải bổ sung rồi chuyển chuyên gia địa chất ký duyệt (`"_geprueft": true`).
2. **Chặn `kf` ngoài dải:** Đảm bảo 100 % mẫu `beyer_gueltig == False` hoặc `hazen_gueltig == False` trong `kf_korn.parquet` bị chặn khi `strict_korn=True` và ghi dòng cảnh báo vào cột `warnungen`.
3. **Phát hiện đoạn có áp (`gespannt`) & kiểm tra UPL:** Rà toàn bộ danh sách đoạn có `situation_gw == "gespannt"` hoặc `upl_ok == False` trong sheet `Berechnung_Ergebnisse` và Mục 5 của file Word `.docx`.
4. **Đối chiếu chéo `DC_Vergleich`:** Kiểm tra trung vị `|ΔQ%|` và `|ΔR%|` giữa `q_calc_ls` và `q_dc_ls` trên các đoạn đã có kết quả DC-Absenkung trong `trassenabschnitte.parquet`. Nếu một đoạn lệch lớn hơn 20 %, cần kiểm tra:
   * `drainage_tiefe_m` trong `grabenprofil_overrides.json` có khớp chiều sâu rãnh thực tế trong `.dba` không;
   * Đoạn đó dùng `Horizontaldrainage` hay `Brunnen`;
   * Hệ số thấm `kf_verwendet_ms` có đang được nâng bảo thủ so với `kf_gemessen_ms` không.
5. **Bẫy hậu tố `wh_profil`:** Kiểm tra không có mã `HDD_ANGL_*` nào bị gán nhầm `grabentiefe_m = 4,8 / 5,4 m` (hào `HDD_ANGL` luôn sâu $1{,}80\text{ m}$).
6. **Cập nhật hình học từ `.dwg`:** Sau khi xuất bảng toạ độ từ AutoCAD (`Rev02_RML_Grabenprofile...dwg`), cập nhật lại `sohlbreite_m` và `n_graeben` trong `config/grabenprofil_overrides.json` và chuyển `"geprueft": true`.

---

## 3. Nguồn tài liệu kỹ thuật & Tiêu chuẩn Đức đối chiếu

### A. Tài liệu & hồ sơ nội bộ trong repo
* `docs/DC_Absenkung_Methodik.md` — Phương pháp tính dựng lại từ PDF xuất của DC-Absenkung (`Sch_467`, `fid_462`, `Sch_1_33`) và bảng độ nhạy `Prüfungsvergleich_251016.xlsx` (`fid 128, 130, 131, 132`).
* `docs/Datenerfassung_Plan.md` — Kế hoạch 5 gói dữ liệu (Paket 1–5) và 4 quy ước bắt buộc (§4b.1–4b.4).
* `docs/Grabenprofil_Katalog.md` — Danh mục 65 mã mặt cắt hào và tự kiểm 42/42 bẫy hậu tố.

### B. Tài liệu chuyên ngành thuỷ địa chất & phần mềm chuẩn Đức
* **Herth, W. & Arndts, E. (1994):** *Theorie und Praxis der Grundwasserabsenkung* (3., überarbeitete und erweiterte Auflage), Ernst & Sohn, Berlin. (Tài liệu gốc được DC-Absenkung trích dẫn trực tiếp cho phương pháp hạ mực nước ngầm và bán kính ảnh hưởng $R = 1500 \cdot s \cdot \sqrt{k}$ / $3000 \cdot s \cdot \sqrt{k}$.)
* **Chapman, T. G. (1956):** *Groundwater flow to trenches and wellpoints*, Journal of the Institution of Engineers, Australia, Vol. 28, pp. 275–280. (Cơ sở công thức *Verfahren nach Chapman* cho rãnh thấm ngang / *Sickerschlitz*.)
* **Beyer, W. (1964):** *Zur Bestimmung der Wasserdurchlässigkeit von Kiesen und Sanden aus der Kornverteilungskurve*, Wasserwirtschaft-Wassertechnik (WWT), 14(6), pp. 165–168. (Dải hiệu lực $1 < U < 20$, $0{,}06 < d_{10} < 0{,}60\text{ mm}$.)
* **Hazen, A. (1892):** *Some physical properties of sands and gravels*, 24th Annual Report, Massachusetts State Board of Health. (Dải hiệu lực $U < 5$, $0{,}10 < d_{10} < 3{,}00\text{ mm}$.)
* **DC-Software Doster & Christmann GmbH (München) — DC-Absenkung:** https://www.dc-software.de/

### C. Tiêu chuẩn DIN / Eurocode & Luật nước tại Đức
* **DIN EN 1997-1 & DIN 1054 (Bảng A 2.1):** *Baugrund – Sicherheitsnachweise im Erd- und Grundbau* (UPL — đẩy nổi, HYD — phá hoại thuỷ lực, tổ hợp BS-T): https://www.din.de/
* **DIN 4124:** *Baugruben und Gräben – Böschungen, Verbau, Arbeitsraumbreiten* (hình học hào đào lộ thiên, mái dốc, *Lastfreier Streifen*, khoảng cách an toàn mực nước ngầm $\ge 0{,}50\text{ m}$): https://www.din.de/
* **DIN 18130-1 / DIN 18196 / DIN EN ISO 14688:** Phân loại đất và xác định hệ số thấm $k_f$: https://www.din.de/
* **VOB/C — ATV DIN 18305:** *Wasserhaltungsarbeiten* (quy cách kỹ thuật thi công và đo bóc khối lượng thoát nước hố móng): https://www.din.de/
* **WHG (Wasserhaushaltsgesetz §§ 8–10, § 49):** Luật quản lý tài nguyên nước CHLB Đức (quy định xin phép khai thác/xả thải nước ngầm thi công *Wasserrechtliche Erlaubnis*): https://www.gesetze-im-internet.de/whg_2009/
* **DWA-A 138 / DWA-Regelwerk (Thấm trả & xử lý nước thải thi công):** https://de.dwa.de/
