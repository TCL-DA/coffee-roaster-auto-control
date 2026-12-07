# Máy M13 — 30 kg auto, panel DOP-110WS, board V400

Chốt phần cứng 07/12/2026 (bảng hỏi `CHECKLIST-bien-the-may.md`).

| Mục | Giá trị |
|---|---|
| Board | **V400** |
| Panel | DOP-110WS (có cổng mạng) |
| Núm vặn (VR) | **không** — gas / gió / trống +/− trên HMI |
| Bếp | **premix** (HMI `$M29` = 1), có tín hiệu lửa |
| Áp hút | có — ACI biến tần **gió** ID 5 (`MACHINE_VACUUM_FROM_DRUM` = 0) |
| Biến tần | trống ID 4, gió ID 5 (RS485, USART2, 38400) |
| Relay ngoài ID 7 | CH1 trống/quạt · CH2 khuấy · CH3 van phễu cân (xi lanh loader) · CH6 đèn rang |
| Loader + cân | có — đầu cân USART3, 2400 baud |
| Đốt khói / tách đá | có / có |
| `$M62` | **0x8EFC** (áp hút · loader · cân · relay ngoài · cỡ 30 kg · đốt khói · tách đá · khuấy riêng · đã cấu hình) |
| Silo | 2 silo, giao tiếp **RS485** với tủ silo, đổi silo **theo thời gian** — **CHƯA làm**, chờ cấu hình giao tiếp |

Firmware: env `may30kg` (= mặc định `Config.h`, trùng từng byte env `genericSTM32F103RC`), từ v3.16.3.
HMI: v28.113.4 (gốc HMI 30 kg 110WS v28.113.2 + đèn + van phễu + ô rpm trống `$M64` + giữ gas + trục đồ thị).
