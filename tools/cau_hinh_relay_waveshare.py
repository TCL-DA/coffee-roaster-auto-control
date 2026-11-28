# -*- coding: utf-8 -*-
"""Cấu hình module Waveshare Modbus RTU Relay 8 kênh về chuẩn OTL: slave ID 7, baud 38400, 8N1 — 28/11/2026.

Board auto (firmware OTL) hỏi module relay ngoài ở ID 7 / 38400 (Config.h IO_RELAY_MODBUS_ID, MACHINE_RS485_BAUD).
Module mới xuất xưởng thường là ID 3 / 9600. Hướng dẫn: docs/guide/guide-waveshare-modbus-relay.md (mục 7–8).

Dùng (cáp USB-RS485 nối thẳng module; nên tháo dây RS485 từ board auto trong lúc cấu hình):
    python tools/cau_hinh_relay_waveshare.py COM7            dò ID + baud hiện tại (chỉ ĐỌC)
    python tools/cau_hinh_relay_waveshare.py COM7 --ghi      dò rồi ghi ID 7 + baud 38400, kiểm lại ở 38400/ID 7

Chỉ dùng FC01 (đọc coil) để dò và FC06 (ghi thanh ghi 0x4000 ID / 0x2000 baud) để cấu hình — KHÔNG bật/tắt relay
(CH1 = trống/quạt, CH2 = khuấy trên máy thật).
"""
import sys
import time

import serial

ID_DICH, BAUD_DICH, MA_BAUD = 7, 38400, {4800: 0, 9600: 1, 19200: 2, 38400: 3, 57600: 4, 115200: 5}
REG_ID, REG_BAUD = 0x4000, 0x2000


def crc16(b):
    c = 0xFFFF
    for x in b:
        c ^= x
        for _ in range(8):
            c = (c >> 1) ^ 0xA001 if c & 1 else c >> 1
    return bytes([c & 0xFF, c >> 8])


def khung(*b):
    b = bytes(b)
    return b + crc16(b)


def hoi(s, req, n_tra, cho=0.25):
    s.reset_input_buffer()
    s.write(req)
    s.flush()
    t = time.time()
    r = b""
    while time.time() - t < cho and len(r) < n_tra:
        r += s.read(n_tra - len(r))
    return r


def doc_coil(s, sid):
    """FC01 đọc 8 coil từ 0x0000. Trả byte trạng thái hoặc None."""
    r = hoi(s, khung(sid, 0x01, 0, 0, 0, 8), 6)
    if len(r) == 6 and r[0] == sid and r[1] == 0x01 and crc16(r[:4]) == r[4:]:
        return r[3]
    return None


def ghi_reg(s, sid, reg, val):
    req = khung(sid, 0x06, reg >> 8, reg & 0xFF, val >> 8, val & 0xFF)
    r = hoi(s, req, 8, 0.5)
    return r == req                                   # FC06 trả lại nguyên khung khi thành công


def mo(cong, baud):
    return serial.Serial(cong, baud, bytesize=8, parity="N", stopbits=1, timeout=0.05)


def do_tim(cong):
    uu_tien = [(9600, 3), (38400, 7), (9600, 7), (38400, 3), (9600, 1), (38400, 1)]
    for baud, sid in uu_tien:
        with mo(cong, baud) as s:
            v = doc_coil(s, sid)
            if v is not None:
                return baud, sid, v
    for baud in (9600, 38400, 19200, 115200, 57600, 4800):
        with mo(cong, baud) as s:
            print("  quét ID 1..247 ở %d ..." % baud, flush=True)
            for sid in range(1, 248):
                v = doc_coil(s, sid)
                if v is not None:
                    return baud, sid, v
    return None


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    cong, ghi = sys.argv[1], "--ghi" in sys.argv
    kq = do_tim(cong)
    if not kq:
        print("KHÔNG thấy module (kiểm dây A/B, nguồn 24 V của module, GND chung)")
        sys.exit(2)
    baud, sid, v = kq
    print("THẤY module: baud %d, ID %d, relay đang bật (bit CH1..CH8) = %s" % (baud, sid, format(v, "08b")[::-1]))
    if (baud, sid) == (BAUD_DICH, ID_DICH):
        print("ĐÃ ĐÚNG chuẩn OTL (ID 7 / 38400) — không cần ghi.")
        return
    if not ghi:
        print("Chưa đúng chuẩn. Chạy lại với --ghi để đặt ID 7 / 38400.")
        return
    with mo(cong, baud) as s:
        if sid != ID_DICH:
            ok = ghi_reg(s, sid, REG_ID, ID_DICH)
            print("ghi ID %d -> %d: %s" % (sid, ID_DICH, "OK" if ok else "không thấy phản hồi chuẩn"))
            time.sleep(0.3)
            sid = ID_DICH if doc_coil(s, ID_DICH) is not None else sid
            print("  đọc lại ở ID %d (%d baud): %s" % (ID_DICH, baud, "trả lời" if sid == ID_DICH else "KHÔNG trả lời"))
            if sid != ID_DICH:
                sys.exit(3)
        if baud != BAUD_DICH:
            ok = ghi_reg(s, ID_DICH, REG_BAUD, MA_BAUD[BAUD_DICH])
            print("ghi baud %d -> %d: %s" % (baud, BAUD_DICH, "OK" if ok else "không thấy phản hồi chuẩn"))
    time.sleep(0.5)
    with mo(cong, BAUD_DICH) as s:
        v = doc_coil(s, ID_DICH)
    if v is None:
        print("KIỂM LẠI ở 38400 / ID 7: chưa trả lời — ngắt nguồn module rồi cấp lại, chạy lại lệnh dò.")
        sys.exit(4)
    print("KIỂM LẠI ở 38400 / ID 7: TRẢ LỜI — module đã đúng chuẩn OTL.")


if __name__ == "__main__":
    main()
