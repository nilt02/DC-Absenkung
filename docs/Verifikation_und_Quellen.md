# Kiểm chứng, giới hạn và nguồn

> Bản 15.12.2026 (repo 0.3.0, nhánh `feature/wasserhaltung-rechenkern`). Ghi **mọi** phép kiểm, cả kết quả xấu.
> Đánh giá dẫn tới bản này: `1_MONITORING_MANAGE/docs/DANH_GIA_DC_ABSENKUNG_2026-12-14.md`.
> Bản trước (Dachler ΔL + `tanh`, FDM cũ) đã bị thay: lệch +45 % khi s nhỏ và −36 % khi s lớn.

## 1. Công thức DC-Absenkung (giải mã từ model + PDF)

Rãnh thấm (Sickerschlitz, UFC 3-220-05 Abb. 4-3 c):

    Q = [0,73 + 0,27·s/H] · k · x · (H² − (H − s)²) / L,   L = max(1500·s·√k, 3H),   H = Stauer − GW

- `k` = kf của lớp **chứa rãnh** (rãnh đúng ranh giới ⇒ lớp trên). DC không thấy lớp nào khác.
- Hai rãnh: mức dâng ở tim `C1C2·(H − s)·s/L`, C1C2 = 0,745; lặp `s = s_ziel + dâng(s)`. Model nhiều hào (FT2):
  DC chỉ tính MỘT lần từ `s = đáy rãnh − GW` (`dc_einschritt`). "Sichere Seite": C1C2 = 1,3.
- Một rãnh ở tim hào (Ausführungsplanung): `s = s_ziel + d/(1500·√k)`, d = nửa bề rộng đáy.
- Đích hạ = đáy hào + 0,50 m; `GW ≥ đích` ⇒ `trocken`.

Giếng (Mehrbrunnenanlage, Forchheimer/Weyrauch):

    Q_halten = π·k·(H² − (H − s)²) / (ln R − mean ln x_i),   H = đáy giếng − GW,   R = 1,5·√(H·k·t/p)   (t = 30 d, p = 0,2)

- `x_i` tính tới **điểm bất lợi nhất trên đáy hố** (ln r điều hoà ⇒ cực trị nằm trên biên, quét chu vi là đủ).
- **Q Absenkphase = 1,375 × Q Halten**; sổ FT2 ghi Q Absenkphase. Konverter in cả hai cột (12,06/8,77; 9,77/7,11; 7,96/5,79).
- Fassungsvermögen nach Sichardt: `h_filter = q_i / (π·d·√k/15)`; dự trữ `H − s − h_filter ≥ 0`. Đội chọn giếng sâu hơn mức tối
  thiểu 0,1–0,7 m (trung vị 0,4) ⇒ `waehle_brunnentiefe(zuschlag_m = 0,40)`.

Có áp (Girinskij): `F(h) = h²` khi h ≤ D, `2Dh − D²` khi h > D; khớp lời giải số 0,996 và 1,000.

## 2. Tái lập Q của DC-Absenkung

| Phép kiểm | Số ca | Kết quả | Test |
|---|---|---|---|
| PDF `Sch_467` / `Sch_469` / `fid_462` | 3 | Q 20,63/9,89/69,47 so với 20,70/9,86/69,33 l/s (−0,3/+0,3/+0,2 %); R 37/36/36 m khớp; mực nước tim 2,56/2,40/2,30 so với 2,56/2,40/2,31 m | `test_hydraulik` |
| PDF `HE5-WHB-0303` (AP, một rãnh) | 1 | mực nước trong rãnh 2,34 m khớp; Q +6,5 % | `test_hydraulik` |
| Model FT2, rãnh, đầu vào lấy từ model | 347 | \|ΔQ\| trung vị 0,6 %, p90 8 %, lệch hệ thống +0,07 %; R ±1 m ở > 80 % | `test_referenzfaelle` |
| Model FT2, giếng | 231 | \|ΔQ\| trung vị 0,3 %, p90 1,1 %; R ±1 m ở 229/229 | `test_referenzfaelle` |
| Model AP HE5_022_026_030 | 15 | DC thấp hơn 0,3–6,5 % (có hệ thống); **0338: −32 %** (s = 0,02 m, xem §5) | `test_referenzfaelle`, `pruefe_planertabelle` |
| Konverter Ried (Trafostand) | 1 | 8,766 / 8,77 (halten), 7,10 / 7,11 (Weyrauch) | `test_hydraulik` |
| Konverter, hố lớn, điểm bất lợi trên đáy | nhiều | 4,16 / 4,162 … khớp | thủ công |
| Tổng Q | 578 | rãnh và giếng ±3 % | `test_referenzfaelle` |
| Không xu thế theo s (s ≥ 0,20 m) | 5 nhóm | trung vị mỗi nhóm trong ±5 % | `test_referenzfaelle` |

Chỉ từ **tên profil** (hình học từ model cùng loại, không đọc model của đoạn đó), ca FT2: rãnh trung vị 1,8 %, p90 23 %,
tổng 4 933 / 5 075 l/s; giếng trung vị 9,6 %, p90 23 %, tổng 602 / 599 l/s. Ca lệch lớn là ca sát đích (đèn vàng).
`Sch_467` đi đường này lệch −4 % (test cho 5 %).

## 3. Mặt cắt số (`querschnitt.py`)

| Phép kiểm | Kết quả |
|---|---|
| Charny (đập đồng nhất, mặt thoáng) | ±1 / 2 / 3 % tuỳ ca |
| Giếng hoàn chỉnh (Dupuit, đối xứng trục) | ±2 % |
| Hội tụ lưới, `HE5-WHB-0303` | 48,2 / 49,7 / 50,3 l/s ở ô 0,10 / 0,05 / 0,025 m |
| Đặt Stauer ở đáy giếng | tái lập công thức DC 1–2 % |

## 4. Phát hiện (DC-Absenkung cho Q nhỏ hơn thực tế)

1. **Lớp thấm mạnh ngay dưới rãnh.** Đèn đỏ khi trong vòng 1 m dưới đáy rãnh có lớp k ≥ 5 × k lớp rãnh. HE5-WHB-0301/0302/0303:
   DC 2,30 / 1,22 / 2,30 l/s; mặt cắt với mọi lớp 5,0–16,0 / 10,1–27,1 / 17,7–47,5 l/s (kh/kv = 10 … 1).
   Thêm 0269, 0270, 0305, 0337, 0339, 0340 (k gấp 8–20): đẳng hướng ~2–3 ×, kh/kv = 10 ≈ DC ⇒ đỏ theo quy tắc, độ lớn phụ thuộc dị hướng.
2. **Giếng khi tầng chứa sâu dưới đáy giếng.** DC chỉ tính tới đáy giếng. Nếu tầng chứa tới 20 m: lời giải dừng cho 3–6 × Q Absenkphase
   của DC (trung vị 4,7 đẳng hướng, 3,3 với kh/kv = 10); Stauer ở 8 m: ~2 ×. Ba ô RG_MUF của HE5_022_026_030: 25,8–35,3 thay vì 6,0 l/s,
   59,1–77,6 thay vì 19,0, 20,1–30,7 thay vì 3,8.
3. **Đoạn ngắn**: hai đầu hở cộng thêm (hai nửa vòng tròn) ⇒ thông tin "Kurzer Abschnitt" khi > 50 % Q.
4. **Có áp**: UPL ở trạng thái ban đầu. Không đạt và điểm lấy nước nằm trong tầng chứa, giữ được đích ⇒ vàng ("Wasserhaltung vor
   Erreichen der Aushubtiefe in Betrieb nehmen"); không tới tầng chứa hoặc không đạt đích ⇒ đỏ.
5. **Thời gian**: Sch_467 (1D, không bổ cập) Q 26 → 10 → 5 l/s sau 1/7/30 ngày; đường 10 cm ~60/160/330 m so với R = 37 m.

## 5. Kết quả kiểm bảng Planer (15.12.2026, bản chép cục bộ của M:)

| Bảng | BMK | Đỏ | Vàng | Không tính | Ghi chú |
|---|---|---|---|---|---|
| `20261117_RML_gbm_HE5_022_026_030` (+ 15 model) | 19 | 12 | 4 | 0 | 15 Q tái lập 0,3–6,5 % (0338: −32 %); chiều sâu rãnh cần thiết 0302 = 2,5 m như đội chọn; 0264: Mittelwert 8,8e-08 ≠ Median 8,8e-04 (lỗi chép số) |
| HE5_015_016_017 (+ 1 model) | 51 | 12 | 13 | 13 | 12 × `WH_2S_RV_ANGL` không có hình học; 0188 hở lớp 8 / 8,5 m; 11 BMK UPL ở trạng thái ban đầu |
| Bauschheim HE5_018–020 | 29 | 3 | 5 | 3 | 0231, 0241, 0242: lớp chồng nhau (đáy 4,5 m, nóc lớp sau 4 m) |

Tổng HE5_022_026_030 trên 15 BMK có số: bảng 197,6 l/s, tính lại 199,3; mặt cắt 106,4 (kh/kv = 10) đến 249,0 (đẳng hướng).
Với lớp đồng nhất quanh rãnh và Stauer 40–50 m (0299, 0300, 0304), công thức cho NHIỀU hơn mặt cắt (≈ 1,4–2,9 ×) ⇒ phía an toàn.

### Review độc lập (15.12.2026)

Gemini 4 Neon (High) qua agy, chỉ đọc, trên diff `af3a346..902cae8`. Mỗi điểm được tái hiện trước khi sửa; test ở
`tests/test_grenzfaelle.py` (7 ca, tổng 55 test).

| # | Phát hiện | Kiểm | Xử lý |
|---|---|---|---|
| F1 | Báo cáo dừng (`KeyError delta_q_pct`) khi không BMK nào có Q bảng; bảng 0 l/s không bị báo | tái hiện | sắp xếp chỉ khi có cột; 0 l/s mà tính lại > 0 ⇒ vàng |
| F2 | Rãnh/giếng dưới Stauer (ví dụ Stauer 3,956 m, giếng làm tròn 4,0 m) làm mặt cắt dừng cả đoạn | tái hiện | điểm lấy nước cắt ở Stauer; độ sâu giếng chọn không vượt Stauer; lỗi mặt cắt ⇒ vàng, không mất Q công thức |
| F3 | Giếng xuyên vào lớp thấm gấp 100 chỉ vàng khi tắt mặt cắt | tái hiện (kf 1e-5 / 1e-3, sâu 5,4 m) | quy tắc đỏ mới theo hệ số k (bảng §3 Berechnung_Plan) |
| F4 | "Rinne zu flach: 2,40 m nötig, Sohle 2,40 m" — câu tự mâu thuẫn | tái hiện | câu nêu mực nước cần ở rãnh; không có cảnh báo DC mà điểm kiểm không tới đích ⇒ đỏ kèm mực nước |
| F5 | `"nan"`/`inf` đọc thành số; Aquifer-OK NaN thành có áp | tái hiện | `_zahl` trả None; NaN ⇒ không biết |
| F6 | Cột Q không ghi l/s; dò khối lớp vượt 7 cột | không có ở 3 bố cục đã biết | kiểm đơn vị (dừng với lỗi rõ), dò giới hạn 7 cột |
| F7 | Tiêu chí hội tụ của mặt cắt chấp nhận khi bước kr còn dư | đúng một phần: Q ổn định (13,7093 l/s ở 103/200/500 vòng; 0303 và Sch_467 như nhau với tiêu chí chặt) | giữ tiêu chí; `konvergiert`/`bilanzfehler` ra đèn vàng |
| F8 | Biên: `dc_einschritt` khi rãnh trên GW; epsilon ranh lớp; hở ≤ 1 cm; `-99999` trong `.dba` | tái hiện (190 ô `h_filter_m` ở 8 model) | kẹp, epsilon, khe ≤ 1 cm nối liền, `-99999` ⇒ NaN |

Chạy lại sau sửa: ba bảng Planer cùng số đèn như trên; chỉ "davon berechnet" của HE5_015_016_017 từ 49 xuống 37
(12 `RV_ANGL` không hình học trước đây bị đếm là đã tính). Danh sách FT2: `berechnen` 400, `kein_profil` 91 (trước 401 / 90),
đèn không đổi (grau 1 297, gelb 389, grün 20, rot 11).

## 6. Giới hạn và điểm còn mở

- **s < 0,20 m**: DC cao hơn tới 30 % (in R = 5 m) mà chưa rõ vì sao; các ca này đèn vàng và nằm ngoài phép thử xu thế.
- **Stauer** không có trong bảng Planer; model AP dùng 20–50 m. Q của công thức phụ thuộc qua L ≥ 3H. Không có model:
  nóc lớp đáy kf ≤ 1·10⁻⁶ m/s, không thì max(20 m, đáy mô hình) + ghi chú.
- `WH_2S_HDD_ANGL_8,0m`: khoảng cách rãnh 43,2 m lệch quy luật `(n − 1)·trục + 5,70`; profil 4S và `RV_ANGL` chưa có hình học.
- Danh sách FT2 (`trassenabschnitte.parquet`): 1 265/1 717 đoạn không có `rechenwert_m`; ở 301 đoạn sổ ghi `trocken`, số WFA
  nằm trong cột chữ `wfa_klasse` (ví dụ "2.31") ⇒ sửa ở `extract_trassenabschnitte.py` nếu còn cần danh sách FT2.
- FT2: chỉ 31 đoạn có tên lỗ khoan ⇒ trạng thái áp "unbekannt" (vàng), không còn âm thầm đổi thành `frei`. Đường FT2 tính
  một lớp kf, nên không phát hiện lớp thấm mạnh dưới rãnh; đường bảng Planer có đủ lớp.
- Mặt cắt số: dừng, không bổ cập, không tính đoạn bên cạnh; giếng = giếng thay thế với khoảng cách trung bình (chặn dưới).
- γ_H 1,35 / 1,80 là BS-P của DIN 1054:2010-12 (BS-T 1,30/1,60); EAU bản mới ghi 1,45 / 1,90 ⇒ phải đối chiếu DIN 1054:2021-04 bản gốc.
- `petro_hydro_mapping.json` chưa duyệt (`_geprueft: false`).

## 7. Nguồn

- UFC 3-220-05 *Dewatering and Groundwater Control*, Abb. 4-3 và 4-5:
  <https://buildingcriteria1.tpub.com/ufc_3_220_05/ufc_3_220_050038.htm>, <https://buildingcriteria1.tpub.com/ufc_3_220_05/ufc_3_220_050040.htm>
- Herth, W. & Arndts, E. (1994): *Theorie und Praxis der Grundwasserabsenkung*, 3. Aufl., Ernst & Sohn (DC-Absenkung trích dẫn).
- Chapman, T. G. (1956): *Groundwater flow to trenches and wellpoints*, J. Inst. Eng. Australia 28, 275–280.
- Sichardt (Fassungsvermögen, R = 3000·s·√k), Weyrauch (R theo thời gian), Girinskij (dòng có áp/không áp).
- Charny (Dupuit–Forchheimer đập đồng nhất) cho kiểm chứng lời giải số.
- DIN 1054 / DIN EN 1997-1 (UPL, HYD), DIN 4124 (hào, khoảng an toàn 0,50 m), DIN 18130-1 (kf), WHG §§ 8–10.
- EAU 2012 E 0-1 và EAU bản mới (γ_H), đọc qua trích đoạn.
- DC-Software Doster & Christmann GmbH, DC-Absenkung: <https://www.dc-software.de/>
- Nội bộ: `1_MONITORING_MANAGE/downloads/DC Absenkung/` (PDF, sổ, bản vẽ); M: `15_Berechnung/02_Bauwasserhaltung/03_…/4_Berechnung_FT2/`
  (958 model) và `07_Bauwasserhaltung_Ausfuehrungsplanung/03_Bauwasserberechnung/` (bảng Planer, model AP, Konverter).
