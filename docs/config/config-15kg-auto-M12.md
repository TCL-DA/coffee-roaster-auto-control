# M12 — máy rang 15 kg OTL-15 AUTO, panel DOP-110CS, board V400

Chủ máy 03/12/2026: code và HMI y chang **M11**. Trong ngày có lúc lắp board V300, sau đó **đổi lại V400**. Phần cứng lấy theo
[config-15kg-auto-M11.md](config-15kg-auto-M11.md), **chưa hỏi lại từng mục**. Tên khách tra ở bảng ngoài repo
(`112_Quanly\BANG-TRA-MA-MAY.md`).

| Hạng mục | Bản dùng |
|---|---|
| Firmware | **v3.15.4**, env `may15kg`, cùng file với M11 — SHA-256 `5AE6DF058598A66566D9A2D6785B41C0A4093E24077E0F576A60E40A85D498BA` |
| HMI | **v28.114.8**, trùng từng byte M11 (SHA-256 `2CC42062…`) |

## Trạng thái 03/12/2026

- Board V400: **đã nạp** qua ST-Link, Verified OK.
- Đọc RAM sau khi nạp: qua hết bước tự kiểm, HMI / BT / ET / biến tần gió / biến tần trống không lỗi, thẻ SD OK, BT ≈ 31 °C,
  ET ≈ 30 °C. Relay ngoài không được kiểm vì cấu hình đang tắt.
- `$M62` trên HMI đang là **0x848C**: áp hút, loader, tách đá, cỡ 15 kg. Đang TẮT so với M11 (0x8EBC): cân, relay ngoài, đốt khói, khuấy relay riêng — chờ chủ máy xác nhận.
- `$M29` = 1 (premix). **Chưa chạy thử máy / chưa đốt.**

## Board V300 đã tháo ra

Đang chứa firmware v3.15.4 env `may15kg_v300` (SHA-256 `B0A65F37…`). ⛔ Không nạp chéo bin V400 ↔ V300: bin V400 trên V300 thì
còi (PA4) đóng ngắt relay CH2, chân đèn lỗi (PC13) là relay CH1 gas, và mất bus Modbus. Trên board V300 này HMI không trả lời
(mã 281); đổi sang board V400 thì HMI thông, chưa tìm nguyên nhân trên board V300.
