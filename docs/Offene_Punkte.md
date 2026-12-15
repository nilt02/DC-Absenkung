# Offene Punkte und Entscheidungen (Stand 15.12.2026)

> Sổ các vấn đề còn mở của DC-Absenkung, để tra lại khi cần. Số liệu và căn cứ: [Verifikation_und_Quellen.md](Verifikation_und_Quellen.md) §5–6, [Berechnung_Plan.md](Berechnung_Plan.md).
> Cập nhật khi một mục được đóng (ghi ngày + người quyết).

## A. Chờ quyết định của user

| # | Vấn đề | Bối cảnh | Trạng thái |
|---|---|---|---|
| E1 | γ_H cho kiểm HYD | Code dùng 1,35 / 1,80 (BS-P, DIN 1054:2010-12; BS-T 1,30 / 1,60). Trích đoạn EAU bản mới ghi 1,45 / 1,90. Chưa đọc bản gốc DIN 1054:2021-04 | mở — ai đối chiếu bản gốc? |
| E2 | `petro_hydro_mapping.json` | `_geprueft: false`; 99,8 % lớp được gán, quyết định lớp là Grundwasserleiter / Geringleiter / Stauer ảnh hưởng UPL và Stauer | mở — cần người duyệt (ĐCTV) |
| E3 | Báo Ayelen / Joshua | Phát hiện: DC bỏ sót lớp thấm dưới rãnh (0301–0303: 5–20 × DC) và tầng chứa dưới đáy giếng (3–6 ×; ba ô RG_MUF 26–35 thay vì 6 l/s). Đã quyết KHÔNG soạn thư vội (14.12) | mở — user quyết có/khi nào báo |

## B. Câu hỏi kỹ thuật chưa giải

| # | Vấn đề | Chi tiết |
|---|---|---|
| T1 | s < 0,20 m | DC cao hơn tới 30 % so với tính lại (ví dụ 0338: −32 %, s = 0,02 m). Chưa rõ vì sao; các ca này đèn vàng, nằm ngoài phép thử xu thế |
| T2 | Stauer không có trong bảng Planer | Model AP dùng 20–50 m. Không có model: nóc lớp đáy kf ≤ 1e-6 m/s, không thì max(20 m, đáy mô hình) và ghi chú "Annahme". Q phụ thuộc qua L ≥ 3H |
| T3 | Hình học thiếu | `WH_2S_RV_ANGL` (12 BMK ở HE5_015_016_017) và profil 4S chưa có hình học ⇒ `kein_profil` |
| T4 | `WH_2S_HDD_ANGL_8,0m` | Khoảng rãnh 43,2 m lệch quy luật `(n − 1)·trục + 5,70` của các profil khác |
| T5 | Danh sách FT2 | `trassenabschnitte.parquet`: 1 265/1 717 đoạn không có `rechenwert_m`; ở 301 đoạn `trocken` số WFA nằm trong cột chữ `wfa_klasse` (ví dụ "2.31"). Sửa ở `extract_trassenabschnitte.py` nếu còn dùng danh sách FT2 |
| T6 | Trạng thái áp FT2 | Chỉ 31 đoạn có tên lỗ khoan ⇒ `unbekannt` (vàng) |
| T7 | Mặt cắt số | Dừng, không bổ cập, không tính đoạn bên cạnh; giếng = giếng thay thế (chặn dưới). Tiêu chí hội tụ có thể nhận dư kr nhỏ; Q ổn định (13,7093 l/s ở 103/200/500 vòng) nên giữ, đèn vàng khi `konvergiert` sai hoặc sai số cân bằng ≥ 1 % |

## C. Lỗi dữ liệu trong bảng Planer (cần báo người lập bảng)

| BMK / bảng | Lỗi |
|---|---|
| HE5-WHB-0264 (HE5_022_026_030) | kf Mittelwert 8,8e-08 ≠ Median 8,8e-04 (lỗi chép số) |
| HE5-WHB-0188 (HE5_015_016_017) | hở lớp giữa 8 m và 8,5 m |
| HE5-WHB-0231 / 0241 / 0242 (Bauschheim) | lớp chồng nhau (đáy 4,5 m, nóc lớp sau 4 m) |
| 11 BMK UPL (HE5_015_016_017) | trạng thái áp ban đầu chưa nêu trong bảng |

## D. Ghi chú vận hành

- Nhánh `feature/wasserhaltung-rechenkern` (từ `af3a346` = zip nguyên trạng). Review độc lập F1–F8: xem Verifikation §5.
- Kiểm bảng: `python scripts/pruefe_planertabelle.py <bảng.xlsx> --modelle <thư mục .dba>`; model AP lấy từ M: `…/03_Bauwasserberechnung/01_Trasse/03_Sektionen/<Sektion>`.
- Nguồn kết quả đã tính: `1_MONITORING_MANAGE/downloads/DC Absenkung/`, M: `4_Berechnung_FT2/`. Tra ở đây trước khi xin PDF.
