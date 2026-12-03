# M11 · M12 — máy rang 15 kg OTL-15 AUTO, panel DOP-110CS

Hồ sơ phần cứng do chủ máy trả lời bảng hỏi ngày **28/11/2026**. Máy xuất khẩu; tên khách tra ở bảng
ngoài repo (`112_Quanly\BANG-TRA-MA-MAY.md`).

| Hạng mục | Cấu hình |
|---|---|
| Board | **V400** (mặc định `Config.h`) |
| Panel | **DOP-110CS** (không cổng mạng, nạp HMI qua USB) — **không cắm USB** ghi mẻ |
| Núm VR | **Không có** — gas / gió / trống chỉnh trên HMI |
| Bếp | Gas **premix** (ô `$M29` trên màn Configuration, Lua bật ở lần chạy đầu) · có tín hiệu lửa về CH1 |
| Biến tần trống | RS485 ID 4 |
| Biến tần gió | RS485 ID 5 |
| Áp hút | Cảm biến đấu ACI biến tần **GIÓ** (`MACHINE_VACUUM_FROM_DRUM = 0`, mặc định) |
| Relay ngoài ID 7 | **Có** — CH1 trống/quạt · CH2 khuấy (mixer) · **CH8 đèn rang 220 VAC** (nút W40024) · CH3 trống (**không** van phễu) |
| Loader / cân | Có / có |
| Đốt khói / tách đá | Có / có |
| Ngôn ngữ mặc định | English |

## Firmware — env `may15kg` (v3.15.3)

```
-DMACHINE_HAS_AUTO_ESCAPE_SWITCH=1 -DMACHINE_BATCH_KG=15 -DMACHINE_LAMP_IO_CH=8 -DMACHINE_HAS_HOPPER_VALVE=0
```

- `MACHINE_LAMP_IO_CH=8`: nút đèn W40024 ghi coil relay ngoài CH8 (bản vẽ 30 kg 1 tủ dùng CH6).
- `MACHINE_HAS_HOPPER_VALVE=0`: không ghi CH3 theo hút liệu (máy 30 kg 1 tủ: CH3 = van phễu cân tự mở).
- Dựng 28/11/2026: RAM 83,1 %, Flash 43,7 %. Env `genericSTM32F103RC` dựng lại **trùng từng byte** bản trước khi thêm hai cờ.

## Cấu hình máy `$M62` (khai trên HMI: Settings › System › Machine)

**0x8EBC (36540)** = bit 2 áp hút · 3 loader · 4 cân · 5 relay ngoài · 6–8 cỡ = 2 (15 kg) · 9 đốt khói · 10 tách đá ·
11 khuấy/quạt khay relay riêng · 15 đã cấu hình. Bit 0–1 (VR) = 0.

## HMI — v28.114.5 (110CS, không USB)

Gốc: bản 110CS không USB của M10 **trước** khi đổi áp hút sang biến tần trống. Thêm:

- Nút **Drum light** trong ngăn Auxiliary (hiện khi `$M62` bit 5).
- Ô **Drum max speed (rpm)** `$M64` (20…120, mặc định 49) ở Settings › Auto roast, safety. Hai ô rpm ở màn chính
  đọc `$520` = Hz×100 (W40085) × `$M64` / 5000 — Lua tính. Firmware không đọc `$M64` (chỉ đọc `$M0..$M63`).
- Nút Lưu cấu hình ghi cỡ 15 kg (bản v28 gốc ghi cố định cỡ 30 kg; firmware không dùng bit cỡ).

## Trạng thái

28/11/2026: dựng xong firmware + HMI — **chưa nạp, chưa chạy bàn thử**. Gói nạp:
`112_Quanly\43_Update_CMS_26\00_NAP-MAY_BAN-MOI-NHAT\M11_…`.

29/11/2026: M11 đã nạp firmware **v3.15.4** (tag `v3.15.4`, env `may15kg`), Verified OK.

03/12/2026: máy **M12** dùng chung hồ sơ này — chủ máy chốt code và HMI y chang M11 (phần cứng chưa hỏi lại từng mục).
Đã nạp firmware v3.15.4 (cùng file .bin, SHA-256 `5AE6DF05…`), Verified OK; HMI v28.114.8 chủ máy báo đã nạp. Ngay sau
khi nạp, board đứng ở bước tự kiểm vì HMI chưa trả lời (mã 281) — **chưa chạy thử máy**.
