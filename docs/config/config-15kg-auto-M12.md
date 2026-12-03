# M12 — máy rang 15 kg OTL-15 AUTO, panel DOP-110CS, board V300

Chủ máy 03/12/2026: code và HMI y chang **M11**, sau đó báo thêm **board là V300**. Các mục phần cứng khác lấy theo
[config-15kg-auto-M11.md](config-15kg-auto-M11.md), **chưa hỏi lại từng mục**. Tên khách tra ở bảng ngoài repo
(`112_Quanly\BANG-TRA-MA-MAY.md`).

## Khác M11 đúng một chỗ: board

| | M11 (V400) | M12 (V300) |
|---|---|---|
| Env | `may15kg` | **`may15kg_v300`** |
| Modbus RS485 (BT, ET, biến tần, relay ngoài) | USART2 | **UART4** |
| Máy tính / Artisan / debug | UART4 | **USART2** |
| HMI | USART1 | USART1 |
| Relay CH1 gas · CH2 · CH5 | PA0 · PA1 · PC4 | **PC13 · PA4 · PC5** |
| Còi · đèn lỗi · CS thẻ SD | PA4 · PC13 · PC5 | **PA1 · PA0 · PC4** |
| Ngõ vào CH5 | PA11 | **PA8** |

⛔ **Không nạp chéo bin V400 ↔ V300.** Bin V400 trên board V300: còi (PA4) đóng ngắt relay CH2, chân đèn lỗi (PC13) là
relay CH1 gas, và mất bus Modbus.

## Firmware — v3.15.4, env `may15kg_v300`

`-DV300=true` + toàn bộ cờ của `may15kg`. RAM 83,1 %, Flash 43,8 %. SHA-256 `B0A65F378D147BD403A4AD2D9C603927068FC6003E97192EB509FB621E288208`.

## HMI — v28.114.8

Trùng từng byte bản M11 (SHA-256 `2CC42062…`). `$M62` khai trên HMI: **0x8EBC (36540)**.

## Trạng thái 03/12/2026

- Lỡ nạp bin V400 của M11 trước khi chủ máy báo board V300; đã nạp thay bản V300, Verified OK.
- HMI chủ máy báo đã nạp. Với cả hai bản firmware, board đứng ở bước tự kiểm đầu tiên: **HMI chưa trả lời (mã 281)**.
  Chưa rõ nguyên nhân, chưa tới bước kiểm BT / ET / biến tần / relay ngoài / thẻ SD — **chưa chạy thử máy**.
