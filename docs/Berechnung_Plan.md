# Kế hoạch & Tài liệu Triển khai Tính toán Bauwasserhaltung (Giai đoạn D–E)

> Cập nhật nối tiếp Giai đoạn A, B, B2 (`config/` đã cập nhật BoMe V3_draft:
> 1 461 hố khoan, 4 750 lớp địa tầng, 1 356 dòng `kf_korn`, 1 717 đoạn tuyến, 54 mã mặt cắt).
> Kế thừa toàn bộ quy ước trong [`Datenerfassung_Plan.md`](Datenerfassung_Plan.md),
> [`DC_Absenkung_Methodik.md`](DC_Absenkung_Methodik.md) và [`Grabenprofil_Katalog.md`](Grabenprofil_Katalog.md).

---

## 1. Bốn nguyên tắc kỹ thuật chốt cứng theo tiêu chuẩn Đức & hồ sơ dự án

1. **Bán kính ảnh hưởng `R`:**
   * `REICHWEITE_C_SICKERSCHLITZ = 1500` ($R = 1500 \cdot s \cdot \sqrt{k}$) cho rãnh thấm ngang / hào cáp kéo dài (khớp hồ sơ PDF DC-Absenkung).
   * `REICHWEITE_C_BRUNNEN = 3000` ($R = 3000 \cdot s \cdot \sqrt{k}$) cho hệ thống giếng khoan (*Brunnen*).
2. **Thuỷ lực Herth/Arndts (1994) & Chapman (1956):**
   * Hai rãnh thấm ngang song song (*Horizontaldrainage DN100*): xét xâm nhập không hoàn toàn qua chiều dài cản thuỷ lực **Dachler** $\Delta L = \frac{H}{\pi}\ln\!\left(\frac{2H}{\pi b}\right)$, hệ số **Chapman** $f_{\text{Ch}} = 0{,}73 + 0{,}27\frac{s}{H}$, tính mực nước tại các **Maßgebende Punkte** (mép hào và tim giữa hai rãnh).
   * Hệ giếng khoan (*Brunnen*): hỗ trợ cả hai chế độ **frei** (không áp) và **gespannt** (có áp), kiểm tra công suất cực đại 1 giếng theo **Sichardt** ($v_{\max} = \frac{\sqrt{k}}{15}$) và cộng dồn *Superposition*.
   * Bộ giải số **2D FDM Laplace** (`scipy.sparse`) kiểm chứng chéo mặt cắt ngang nhiều lớp và trích xuất gradient thấm thoát $i_{\max}$ tại đáy hào.
3. **An toàn địa kỹ thuật DIN EN 1997-1 / DIN 1054 & DIN 4124:**
   * **Paket 5 (`gespannt`):** Tự động nhận diện nước có áp khi có lớp phủ ít thấm (*Deckschicht*) và mực nước cao hơn nóc tầng chứa → bắt buộc chạy kiểm tra đẩy nổi **UPL** ($\gamma_{G,\text{dst}} = 1{,}05$, $\gamma_{G,\text{stb}} = 0{,}95$) và tính chiều cao cần giảm áp (*Entspannungsbrunnen*).
   * **HYD (*Hydraulischer Grundbruch*):** Kiểm tra $\mu_{\text{HYD}} = \frac{\gamma_H \gamma_w i}{\gamma_{G,\text{stb}} \gamma'} \le 1{,}00$ ($\gamma_H = 1{,}35$ đất thuận lợi / $1{,}80$ đất bất lợi, BS-T).
   * **DIN 4124:** Kiểm tra mái dốc $\le 45^\circ$ (đất rời/dính mềm khi sâu $> 1{,}25\text{ m}$), *Lastfreier Streifen* $\ge 0{,}60\text{ m}$, và mực nước hạ thấp tối thiểu $0{,}50\text{ m}$ dưới đáy hào.
4. **Kỷ luật dữ liệu & QA:**
   * Giữ nguyên 3 cờ nguồn độc lập (`src_wasserstand`, `src_schichtung`, `src_kf`), `completeness_level = max(...)`.
   * Không gộp `kf` hiện trường với `kf` đường cong hạt; mọi `kf` hạt phải đi qua `kf.kf_mit_flag(strict=True)`.
   * Chuẩn hoá `wh_profil` qua `ProfilCode.canonical`; bảo vệ tuyệt đối bẫy hậu tố `KP_*` vs `HDD_ANGL`.
   * Mọi báo cáo `.xlsx`, `.docx`, `.md` tự động in banner cảnh báo nếu nguồn còn ở trạng thái `entwurf` hoặc `petro_hydro_mapping.json` chưa duyệt (`_geprueft: false`).

---

## 2. Danh sách Task đã triển khai (Task 1 – Task 5)

| Task | Module / File | Chức năng |
| :--- | :--- | :--- |
| **Task 1** | `config/petro_hydro_mapping.json`<br>`config/grabenprofil_overrides.json`<br>`src/dc_absenkung/stratigraphy.py` | Phân loại địa tầng DIN 4022 → `Grundwasserleiter`/`Geringleiter`/`Stauer`, tìm `Tiefe Stauer` thật & `Deckschicht`, chọn `kf` ưu tiên có chặn ngoài dải, và ghép hình học mặt cắt (có file override tạm cho các hào ~3 m trong lúc chờ `.dwg`). |
| **Task 2** | `src/dc_absenkung/geotechnik.py` | Nhận diện `gespannt` (Paket 5), kiểm tra **UPL**, **HYD** (DIN 1054 Tab. A 2.1), gradient **Sichardt**, và hình học hào **DIN 4124**. |
| **Task 3** | `src/dc_absenkung/hydraulik.py` | Lõi tính **Chapman + Dachler ΔL** (2 rãnh song song), **Herth/Arndts Brunnen** (*frei*/*gespannt* + *Superposition*), và bộ giải **2D FDM Laplace**. |
| **Task 4** | `src/dc_absenkung/reporting.py`<br>`scripts/calc_wasserhaltung.py`<br>`scripts/qa_report.py`<br>`scripts/verify_real_data.py` | Chạy hàng loạt (dry-run mặc định, `--apply`), lọc theo độ sâu `--tiefe-min/--tiefe-max`, đối chiếu với kết quả DC-Absenkung, kiểm thử trên dữ liệu thật và xuất báo cáo **Excel (.xlsx) + Word (.docx) + Markdown (.md)**. |
| **Task 5** | `tests/test_hydraulik.py`<br>`tests/test_geotechnik.py`<br>`tests/test_stratigraphy_and_reporting.py`<br>`docs/Verifikation_und_Quellen.md` | Kiểm thử tự động hồi quy trên hồ sơ thật `Sch_467`, bẫy hậu tố `HDD_ANGL`/`KP_*`, chặn `kf` ngoài dải, `gespannt`/UPL, kiểm tra 5 sheet Excel + báo cáo Word và tài liệu nguồn đối chiếu chuẩn Đức. |
