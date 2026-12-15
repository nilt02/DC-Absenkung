# Kiến trúc tính và các quyết định (0.3.0, 15.12.2026)

> Thay bản "Giai đoạn D–E" (Dachler ΔL, `tanh`, FDM Laplace). Số kiểm chứng: [Verifikation_und_Quellen.md](Verifikation_und_Quellen.md).

## 1. Luồng

```
Danh sách FT2 (trassenabschnitte.parquet)          Bảng Planer theo BMK (*_Berechnung_Wassermenge.xlsx)
  + địa tầng/kf BoMe (stratigraphy)                   lớp + kf Mittelwert/90 % + HGW5/MGW (planertabelle)
  + hình học từ tên profil (resolve_graben_geometrie, stand = FT2 | AP)    + model .dba nếu có (dba)
                      └──────────────► abschnitt.berechne_abschnitt ◄──────────────┘
                                         │  hydraulik (công thức DC)
                                         │  querschnitt (mặt cắt số, hai dị hướng)
                                         │  geotechnik (UPL)
                                         ▼
                              reporting (Excel / Word / Markdown, tiếng Đức)
```

Hai đường dùng **một** hàm tính để không bao giờ ra hai con số khác nhau cho cùng một đoạn.

## 2. FT2 và Ausführungsplanung

| | FT2 (Genehmigungsplanung 10/2025) | AP (theo BMK, cuốn chiếu từ 11/2026) |
|---|---|---|
| Rãnh | hai rãnh ngoài cùng của cụm hào, khống chế ở tim | một rãnh ở tim **mỗi** hào cáp, khống chế ở góc đáy |
| Chiều dài rãnh | L + 2 × chiều sâu (mái đầu) | L của đoạn |
| Kết quả | cho cả cụm | **cho một hào** (như bảng Planer) |
| Lặp mức dâng | một bước (`dc_einschritt`) khi model nhiều hào | dạng kín |
| kf | một lớp (BoMe / sổ) | từng lớp, Mittelwert (đội dùng), 90 % làm cận trên |
| Chiều sâu rãnh | theo profil (2,8–3,0 m) | bảng; không có: dò từ 2,4 m bước 0,1 m |

## 3. Đèn

| Đèn | Khi nào |
|---|---|
| **rot** | lớp k ≥ 5 × k lớp rãnh trong vòng 1 m dưới đáy rãnh; giếng xuyên vào lớp k ≥ 5 × kf công thức (kf ở đích + 0,5 m), xét tới 1 m dưới đáy giếng; mặt cắt kh/kv = 10 ≥ 2 × Q công thức (rãnh và giếng); rãnh quá nông (mực nước ở điểm kiểm không xuống tới đích); rãnh không tới tầng chứa có áp; UPL không đạt mà điểm lấy nước không giải trừ được |
| **gelb** | mực nước < 0,20 m trên đích; trạng thái áp không biết; hình học suy từ profil cùng loại; tầng chứa sâu hơn đáy giếng > 1 m (dòng từ dưới lên không có trong công thức; độ lớn do mặt cắt quyết định, đỏ khi ≥ 2 ×); Sichardt vượt; đích hạ ở/dưới Stauer; mặt cắt không tính được hoặc không hội tụ sạch (chưa hội tụ hoặc sai số cân bằng ≥ 1 %); UPL không đạt nhưng hạ nước trong tầng chứa giải trừ được; bảng/model lệch nhau (GW > 1 cm, chiều dài > 6 cm, kf > 1 %); kf Mittelwert/Median ngoài 10–90 %; tính lại lệch bảng > 10 %; bảng ghi 0 l/s mà tính lại có nước |
| **grün** | đã tính, không có điều trên |
| **grau** | không tính được (thiếu mực nước, hình học, lớp hở/chồng; trạng thái `kein_profil` không vào số "berechnet") — câu giải thích nói vì sao |

`info` (ví dụ "Kurzer Abschnitt", "Stauer angesetzt") chỉ ghi chú, không đổi đèn.

## 4. Quyết định đã chốt

- Không sao chép DC-Absenkung; tái lập để kiểm, và đo phần DC không thấy bằng mặt cắt số.
- Hình học: `manuell` (`grabenprofil_overrides.json`, rỗng) > `modell` (`grabenprofil_modelle.json`, từ 958 model FT2) > `familie` > `katalog`.
  Các số đoán cũ trong overrides đã bỏ.
- kf phòng thí nghiệm của mẫu dính không bao giờ làm kf tầng chứa (chỉ cảnh báo).
- Lỗ khoan không gặp tầng chứa: Stauer = max(20 m, đáy lỗ khoan), nguồn `annahme_20m`, có ghi chú.
- `.dba`: lớp lưu **đáy lớp** (m u. GOK), không phải bề dày; bố trí rãnh ở trường 0x98 (0 einzel, 1 doppel, 2 ring).
- Hệ số an toàn γ_H giữ 1,35 / 1,80 (BS-P DIN 1054:2010-12) đến khi đối chiếu DIN 1054:2021-04.
