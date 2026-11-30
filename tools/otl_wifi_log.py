"""Nhật ký phiên làm việc — khách bấm "Xuất log", ra MỘT tệp .txt gửi O Tesla để tìm lỗi từ xa.

Vì sao cần: máy rang nằm ở quán của khách, O Tesla không vào được mạng đó. Khách chỉ biết "không thấy module".
Tệp này chép lại đủ: máy tính đang ở wifi nào, đã bắn gói dò nào đi đâu, module đáp gì, lệnh AT nào bị từ chối,
đọc Modbus ở ô nào thì hết giờ — nhìn là biết kẹt ở khâu nào.

Ba luật của tệp nhật ký (tệp này nằm trong tay khách, không chỉ O Tesla đọc):
  1. KHÔNG ghi mật khẩu wifi — mọi khoá bị thay bằng *** (xem `hide`).
  2. KHÔNG ghi tên hãng module — dùng mã nội bộ m1 / m2, bảng tra để trong repo (otl_wifi_link.VENDORS).
  3. Vòng đệm có hạn: chỉ giữ LIMIT sự kiện gần nhất nên phiên chạy cả ngày cũng không ngốn RAM.
"""
import os
import platform
import re
import sys
import time
from collections import deque

LIMIT = 3000                         # ~400 KB tệp chữ — đủ vài chục lần dò, vẫn gửi Zalo được
_events = deque(maxlen=LIMIT)
_t0 = time.time()

# Mật khẩu wifi nằm ở tham số CUỐI của hai lệnh này: AT+WSKEY=WPA2PSK,AES,<mật khẩu>
_KEY_CMD = re.compile(r"(AT\+W[SA]KEY=[^,\r\n]*(?:,[^,\r\n]*)?,)[^\r\n]*", re.I)
# Khoá do người dùng gõ / đọc từ máy tính, đi trong tham số JSON hoặc chuỗi truy vấn
_KEY_PARAM = re.compile(r"((?:^|[&?\"'])(?:key|pass|password|psk|wskey|wakey)\"?\s*[=:]\s*\"?)[^&,\"'\r\n]+", re.I)


def hide(text):
    """Bỏ mật khẩu khỏi một dòng bất kỳ trước khi ghi nhật ký."""
    s = str(text)
    s = _KEY_CMD.sub(r"\1***", s)
    return _KEY_PARAM.sub(r"\1***", s)


def log(event, **params):
    """Ghi một việc vừa làm. `event` là mã ngắn kiểu 'scan.udp', tham số là số liệu đo được."""
    _events.append((round(time.time() - _t0, 2), str(event),
                    {k: hide(v) for k, v in params.items() if v is not None}))


def events():
    return list(_events)


def clear():
    _events.clear()


def _fmt(t, event, params):
    body = " ".join(f"{k}={v}" for k, v in params.items())
    return f"[{t:8.2f}s] {event:<18} {body}".rstrip()


def header(version):
    """Dòng đầu tệp: đủ để biết khách chạy bản nào, trên máy gì — hỏi lại khách là mất một vòng Zalo."""
    tz = time.strftime("%z") or "?"
    return [f"OTL WiFi Link {version} — nhật ký chẩn đoán / diagnostic log",
            f"Thời điểm / time : {time.strftime('%Y-%m-%d %H:%M:%S')} (UTC{tz})",
            f"Phiên dài / uptime: {round(time.time() - _t0)} s",
            f"Máy / system     : {platform.system()} {platform.release()} ({platform.machine()})",
            f"Python           : {platform.python_version()} · {'đóng gói exe' if getattr(sys, 'frozen', False) else 'chạy mã nguồn'}",
            f"Thư mục / dir    : {os.path.dirname(os.path.abspath(__file__))}"]


def report(version, sections):
    """Ghép tệp cuối cùng: đầu tệp + các khối trạng thái gọi bên ngoài đưa vào + toàn bộ dòng thời gian.

    `sections` là list (tên khối, list dòng) — phần nào đo hỏng thì bên gọi tự ghi câu lỗi vào đó,
    không được để trống, vì khối trống làm người đọc tưởng là bình thường.
    """
    out = header(version) + [""]
    for name, lines in sections:
        out.append("── " + name + " " + "─" * max(0, 60 - len(name)))
        out += [hide(ln) for ln in (lines or ["(không có số liệu / no data)"])]
        out.append("")
    evs = events()
    out.append("── Dòng thời gian / timeline (%d việc) %s" % (len(evs), "─" * 24))
    out += [_fmt(*e) for e in evs] or ["(chưa làm gì / nothing yet)"]
    if len(_events) == LIMIT:
        out.insert(len(out) - len(evs), f"(đã bỏ bớt phần đầu — chỉ giữ {LIMIT} việc gần nhất)")
    return "\n".join(out) + "\n"


def filename():
    return time.strftime("OTL-WiFi-Link-log-%Y%m%d-%H%M.txt")
