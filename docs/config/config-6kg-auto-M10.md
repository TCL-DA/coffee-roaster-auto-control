# Cấu hình máy rang 6 kg auto — mã M10 — panel DOP-110CS, board V300

Hồ sơ trả lời bảng hỏi `CHECKLIST-bien-the-may.md`. Chủ máy trả lời 06/11/2026.
Build bằng env **`may6kg`** trong `platformio.ini`. Firmware **v3.15.0** (đã nạp 10/11/2026) +
HMI **v28.114-khongUSB** (máy không cắm USB vào panel).
(Tên khách: xem bảng tra ngoài repo. Đổi tên từ `config-6kg-110cs-261106.md` ngày 10/11/2026.)

> **Sửa 10/11/2026 (chủ máy, lúc nạp máy):** board là **V300** (không phải V400), và **cảm biến áp hút
> đọc qua biến tần GIÓ** (ID 5), không phải biến tần trống. Env `may6kg` đã đổi theo: thêm `-DV300=true`,
> bỏ `-DMACHINE_VACUUM_FROM_DRUM=1`. Các mục bên dưới đã sửa theo.

---

## 1. Thiết bị và cổng

| Thiết bị | Cổng | ID | Baud | Ghi chú |
|---|---|---|---|---|
| Đồng hồ BT | Modbus RS485 (UART4, board V300) | 1 | 38400 | mặc định |
| Đồng hồ ET | Modbus RS485 | 2 | 38400 | mặc định |
| Biến tần TRỐNG | Modbus RS485 | 4 | 38400 | điều khiển tốc độ trống |
| Biến tần GIÓ | Modbus RS485 | 5 | 38400 | **có** — PID áp hút lái qua biến tần này |
| Module relay ngoài | — | 7 | — | **KHÔNG lắp** → quạt khay nguội + tay đảo chạy relay trên board |
| Cân + loader | USART3 (cổng cân-loader) | — | 2400 | **có cân tự động** |
| Artisan / app | USART2 (cổng máy tính) | cấu hình | cấu hình | như máy khác |

**Board: V300** (chủ máy sửa 10/11; 06/11 khai V400) → Modbus ở UART4, máy tính ở USART2, cân-loader ở USART3.

## 2. Nguồn nhiệt

- **Gas**, **CÓ dây tín hiệu lửa** báo về board → giữ nguyên chốt mồi hụt 75 s (báo mã 414, cắt gas, huỷ mẻ).
- Không phải bếp điện, không dùng `MACHINE_HEAT_ELECTRIC_VX4`.

## 3. Gió, trống, áp hút

- Trống: biến tần RS485 ID 4.
- Gió: biến tần RS485 ID 5, lái bằng PID áp hút (`readWriteAirINV_PID`) như máy 30 kg.
- **Cảm biến áp hút đọc qua biến tần GIÓ (ID 5)** — như máy 30 kg (chủ máy sửa 10/11; 06/11 khai biến tần trống).
  → `MACHINE_VACUUM_FROM_DRUM` để mặc định 0.

## 4. Núm vặn tay (VR)

**Có đủ 3 núm**: gas + gió + trống → `$M62` bit 0 và bit 1 = 1.
(Thợ muốn chuyển sang nút +/− trên HMI thì bật `$M63`.)

## 5. Panel

**DOP-110CS** — 1024 × 600, **không có cổng mạng** (không web 6081, không VNC, không Modbus TCP).
Bản HMI: `NAP-PANEL_6kg_110CS_ZOOM114-NN7_261106.dpa` (xem `_HUONG-DAN.txt` cạnh nó).
Nạp qua **cáp USB**, không nạp mạng được.

---

## Cờ build (env `may6kg`)

```
-DV300=true                          ; board V300 (Config.h bỏ V400 mặc định khi env đã chọn board)
-DMACHINE_HAS_AUTO_ESCAPE_SWITCH=1   ; HMI v28 có ô "Chế độ xả khay" $M53
-DMACHINE_BATCH_KG=6                 ; mẻ danh định 6 kg (LOADER_MIN_NETW suy ra = 4,8 kg)
-DMACHINE_HAS_IO_RELAY_MODULE=0      ; không lắp module relay ngoài ID 7
```

Các cờ còn lại giữ mặc định `Config.h`: có biến tần gió (đọc cả áp hút), có cảm biến áp hút, có cân, bếp gas thường.

**Đã nạp board 10/11/2026** (ST-Link, OpenOCD `transport select swd`): Verified OK. RAM 83,1 %, Flash 43,3 %
(113.556 B), `firmware.bin` SHA-1 `26cc01c6…`.

**Số đo build 06/11/2026:** RAM 83,1 % (40.840/49.152 B), Flash 43,3 % (113.556/262.144 B).
So với env `genericSTM32F103RC` (máy 30 kg): Flash nhỏ hơn 504 B — đúng phần mã ghi relay ngoài bị bỏ.

---

## Tuỳ chọn máy `$M62` — KHAI TRÊN HMI khi lắp máy

Firmware **không ghim** `MACHINE_OPT_FIXED` (= 0) nên máy bật lên sẽ báo
*"Machine not set up: Expert opens Settings › System › Machine"* và **chặn rang** cho tới khi khai.
Lý do không ghim: khai sai một ô thì sửa trên màn 10 giây, còn ghim lúc build thì phải nạp lại board.

Giá trị đúng cho máy này: **`0x861F` = 34335**

| Bit | Giá trị | Tuỳ chọn |
|---|---|---|
| 0 | 1 | núm vặn gas + gió |
| 1 | 1 | núm vặn trống (⇒ VR 3 núm) |
| 2 | 1 | cảm biến áp hút + PID gió |
| 3 | 1 | nạp liệu tự động (loader) |
| 4 | 1 | đầu cân (nạp theo khối lượng) |
| 5 | **0** | module relay ngoài — KHÔNG lắp |
| 6–8 | 0 | cỡ máy = mã 0 = **6 kg** |
| 9 | 1 | đốt khói (afterburner) |
| 10 | 1 | tách đá (destoner) |
| 11 | **0** | khuấy + quạt khay nguội relay riêng — không được bật khi không có relay ngoài |
| 15 | 1 | đã cấu hình |

⛔ Bit 11 phải = 0: firmware có `static_assert` cấm "khuấy riêng" khi không có module relay ngoài.
