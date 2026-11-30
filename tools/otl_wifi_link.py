"""OTL WiFi Link — tìm IP và cài nhanh module wifi nối máy rang với Artisan (bản giao khách).

Chạy:  Windows: OTL WiFi Link.exe (Start) hoặc  python tools/otl_wifi_link.py
        macOS:   bấm đúp "OTL WiFi Link.command" hoặc  python3 otl_wifi_link.py   (chỉ thư viện chuẩn, Python ≥ 3.8)
        → mở Chrome (không có Chrome thì trình duyệt mặc định) trang otl_wifi_link.html.
        --demo: số liệu giả (chụp ảnh hướng dẫn, không đụng module thật) · --no-browser --port N: dùng cho bài kiểm.
        --sign <mã thử>: (máy O Tesla, cần _otl_secret.key) in mã mở chế độ kỹ thuật viên cho khách.
macOS: "OTL WiFi Link.command" + thư mục app/ (otl_wifi_link.py/.html/.css/.js, otl_wifi_motion.js, otl_wifi_guide.js,
        otl_aset.py, otl_artisan_template.aset, otl_wifi_vault.py, ed25519_tiny.py).
Trình duyệt không gửi được UDP nên dò tìm + lệnh AT chạy ở đây; trang HTML chỉ là giao diện.
Máy chủ chỉ nghe 127.0.0.1; lệnh ghi phải có header X-OTL (trang web lạ không gọi được).

Giao thức (đo trên module 7.04T.18 ngày 19/10/2026; dòng m2 theo tài liệu hãng 28/10/2026):
  · Dò:     chuỗi dò UDP cổng 48899 (broadcast) → '<ip>,<mac>,<mid>' — xem VENDORS, bắn CẢ HAI chuỗi
  · AT:     gửi '+ok' rồi 'AT+XXX\\r' cùng cổng       → '+ok=...\\r\\n\\r\\n' hoặc '+ERR=n'
  · Modbus: TCP server 8899, module tự đổi Modbus TCP ↔ RTU cho máy rang — xem MACHINES (hai kiểu máy).
Nhật ký: mọi việc ghi vào otl_wifi_log để khách xuất tệp .txt gửi O Tesla tìm lỗi từ xa (xem /api/log).
"""
import base64
import ipaddress
import json
import os
import platform
import re
import secrets
import socket
import struct
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import webbrowser

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))   # python3 -I bỏ thư mục script ⇒ thêm lại TRƯỚC khi nạp module riêng
import otl_aset  # noqa: E402
import otl_wifi_artisan  # noqa: E402
import otl_wifi_log as wlog  # noqa: E402
import otl_wifi_vault  # noqa: E402
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

DISCOVER_PORT = 48899

# ── Hai dòng module wifi O Tesla đang dùng ──────────────────────────────────
# Dòng m2 chạy ĐÚNG phần mềm của dòng m1 (hãng sau mua lõi của hãng trước): cùng bộ lệnh AT, cùng IP gốc
# 10.10.100.254, cùng cổng dò 48899. Tài liệu m2 bị thay chữ máy móc — còn sót chuỗi hex 7777772E7573722E636E
# giải ra đúng chuỗi dò của m1 ⇒ chuỗi dò ghi trong tài liệu m2 KHÔNG đáng tin. Vì vậy mỗi lần dò bắn CẢ HAI
# chuỗi; module đáp chuỗi nào thì ghi chuỗi đó vào nhật ký (mã 'scan.hit') — chạy thật rồi là biết chắc.
# Mã m1 / m2 dùng THAY tên hãng: tệp nhật ký nằm trong tay khách, không được lộ tên đối tác.
VENDORS = ({"id": "m1", "key": b"www.usr.cn", "ap": r"^USR-", "oui": ("D4:AD:20",)},
           {"id": "m2", "key": b"www.waveshare.com", "ap": r"^RS485[ _-]?TO[ _-]?WIFI", "oui": ()})
DISCOVER_KEYS = tuple((v["key"], v["id"]) for v in VENDORS)
DISCOVER_MSG = VENDORS[0]["key"]     # chuỗi mở phiên AT: module nào cũng nhận chuỗi của m1 (chung phần mềm lõi)
FACTORY_AP = re.compile("|".join("(?:%s)" % v["ap"] for v in VENDORS), re.I)   # tên wifi module mới / vừa reset
AT_QUIT = b"AT+Q\r"                  # thoát chế độ lệnh — phiên AT bỏ dở làm module KHÔNG trả lời dò (đo 19/10/2026)
AP_DEFAULT_IP = "10.10.100.254"      # IP module khi tự phát wifi
MODBUS_PORT = 8899
IDLE_EXIT_SEC = 90                   # trang đóng (không còn ping) quá lâu thì tự thoát
WIN_CHROME = [r"C:\Program Files\Google\Chrome\Application\chrome.exe",
              r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
              os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe")]
TXN_ID = 0x4F54                      # mã giao dịch Modbus TCP riêng — lọc trả lời giữa luồng của máy khác
SWEEP_TIMEOUT = 0.4                  # giây chờ mỗi IP khi quét dự phòng cổng 8899
# OUI đã biết chỉ dùng để BẮN THÊM gói dò thẳng tới IP đó (gói phát rộng hay rơi trên wifi). Dòng m2 chưa đo
# được OUI ⇒ học lúc chạy: module tìm ra bằng cách khác thì nhớ OUI của nó cho những lần dò sau trong phiên.
MODULE_OUIS = {o for v in VENDORS for o in v["oui"]}
STATIC = {"/app.css": ("otl_wifi_link.css", "text/css; charset=utf-8"),
          "/te.css": ("otl_wifi_link_te.css", "text/css; charset=utf-8"),
          "/i18n.js": ("otl_wifi_i18n.js", "text/javascript; charset=utf-8"),
          "/app.js": ("otl_wifi_link.js", "text/javascript; charset=utf-8"),
          "/motion.js": ("otl_wifi_motion.js", "text/javascript; charset=utf-8"),
          "/guide.js": ("otl_wifi_guide.js", "text/javascript; charset=utf-8"),
          "/guide.pdf": ("Huong-dan_User-guide.pdf", "application/pdf"),
          "/guide-fr.pdf": ("Guide-utilisateur.pdf", "application/pdf")}
VERSION = "1.6"
BAUDS = (57600, 9600, 38400, 19200, 115200)   # thứ tự tự dò: tốc độ máy OTL hay dùng trước
TECH_BAUDS = (4800, 9600, 19200, 38400, 57600, 115200)
PROBE_IDS = (1, 2, 3, 4, 5)          # ID Modbus thử khi đọc (cài trên HMI máy, thường là 1)
PROBE_TIMEOUT = 0.8                  # giây chờ mỗi ID

# ── Hai kiểu máy rang mà Artisan đọc qua module ─────────────────────────────
# "otl": board CMS của O Tesla — MỘT slave trả BT ở ô 0 và ET ở ô 1 của cùng một lệnh đọc.
# "bus": Artisan đọc THẲNG bus RS485, không có board ở giữa — bộ đo nhiệt rời: BT = slave 1 ô 4096,
#        ET = slave 2 ô 4096 (máy 1 kg; các nút gas/gió ghi thẳng biến tần slave 4 và 5).
#        Tệp .aset của hai kiểu khác hẳn nhau nên phải nhận ra kiểu máy rồi mới sinh tệp đúng.
# "esp32": cổng nối ESP32 tự viết — ESP32 đọc bo mạch chính rồi đăng lại ở slave 1, ô 0 = BT và ô 2 = ET,
#          cổng 502. Nó TỰ PHÁT WIFI ("OTL-06 Auto", IP cố định 192.168.4.1) nên không có gì để dò và cũng
#          không nhận lệnh AT nào — chỉ việc thử đọc thẳng. Bản đồ lấy từ mã nguồn firmware, đo 28/10/2026.
MACH_OTL, MACH_BUS, MACH_ESP32 = "otl", "bus", "esp32"
ESP32_AP = "OTL-06 Auto"
ESP32_IP, ESP32_PORT = "192.168.4.1", 502
ESP32_BT_REG, ESP32_ET_REG = 0, 2
BUS_REG = 4096                       # ô nhiệt độ của bộ đo nhiệt rời (0x1000)
BUS_BT_ID, BUS_ET_ID = 1, 2
TEMP_OK = (-20.0, 700.0)             # khoảng °C coi là số đo thật — lọc trường hợp đọc trúng thanh ghi khác
PUBLIC_KEY_HEX = "22adb18a126b1dfea89ac2894db13bc30d4405c3da145d6b9ba6c4d2d018dfc1"   # = license_otl.py, chỉ KIỂM
TECH_PREFIX = b"OTL-WIFI-TECH:"
TECH_CHALLENGE_SEC = 1800            # mã thử sống 30 phút
AT_TRIES = 4                         # số lần hỏi lại khi module không đáp gói mở phiên lệnh


INFO_CMDS = ["AT+VER", "AT+WMODE", "AT+NETP", "AT+WANN", "AT+LANN", "AT+UART",
             "AT+WSSSID", "AT+WSKEY", "AT+WAP", "AT+WAKEY", "AT+TMODE", "AT+WSLK"]
# Hỏi hai lệnh này thì module TRẢ VỀ NGUYÊN MẬT KHẨU wifi ('+ok=WPA2PSK,AES,<mật khẩu>'). Nhật ký của khách
# gửi qua Zalo nên tuyệt đối không được chép câu trả lời đó — che theo TÊN LỆNH, vì nhìn riêng câu trả lời thì
# không phân biệt nổi với câu trả lời vô hại của AT+UART ('+ok=9600,8,1,None,NFC').
SECRET_CMDS = ("AT+WSKEY", "AT+WAKEY")
SET_WAIT = 2.5                       # lệnh ghi (có '=') ghi bộ nhớ, trả chậm — chờ ít thì câu trả lời rơi sang lệnh sau
AT_REPLY = re.compile(r"\+(?:ok|ERR)[^\r\n]*")

# Chuẩn OTL của module (đo trên module đang chạy với Artisan 19/10/2026). Module mới mua để chế độ truyền thẳng
# (Through) ⇒ Artisan TCP không đọc được dù đúng tốc độ; AT+TMODE=Modbus bật chuyển Modbus TCP ↔ RTU.
STD_NETP = "TCP,Server,8899,10.10.100.100"
STD_UART_FMT = ["8", "1", "None", "NFC"]
STD_AP_SSID = "OTL Roaster"
MODES = ("AP", "STA")             # module không có AP+STA (AT+WMODE=APSTA → +ERR=-4, đo 19/10/2026)
BAD_CHARS = re.compile(r"[,\r\n]")   # dấu phẩy / xuống dòng làm vỡ cú pháp lệnh AT

_last_ping = time.time()


class UiError(Exception):
    """Lỗi có mã — trang HTML tự dịch câu báo theo ngôn ngữ đang chọn (VI / EN)."""

    def __init__(self, code: str, **params):
        super().__init__(code)
        self.code, self.params = code, params


def _base_dir():
    return getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))


# ── UDP: dò tìm + lệnh AT ────────────────────────────────────────────────────
def _xfer(sock, ip, msg, wait):
    """Gửi 1 gói, gom trả lời tới khi đủ khung AT hoặc hết giờ."""
    sock.sendto(msg, (ip, DISCOVER_PORT))
    buf, end = b"", time.time() + wait
    while time.time() < end:
        try:
            data, _ = sock.recvfrom(1024)
        except socket.timeout:
            continue
        buf += data
        if buf.endswith(b"\r\n\r\n") or (msg == DISCOVER_MSG and buf):
            break
    return buf


def _local_ips():
    """IP của máy tính trên các mạng đang nối. macOS: tên máy thường chỉ phân giải ra 127.0.0.1 ⇒ thêm mẹo
    'connect' UDP (không gửi gói nào) để hệ điều hành chỉ ra IP của card mạng đi tới địa chỉ đó."""
    ips = set()
    try:
        ips.update(info[4][0] for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET))
    except OSError:
        pass
    for probe in ("8.8.8.8", AP_DEFAULT_IP):
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.connect((probe, 80))
            ips.add(s.getsockname()[0])
        except OSError:
            pass
        finally:
            s.close()
    return sorted(ip for ip in ips if not ip.startswith(("127.", "169.254.", "0.")))


def _local_broadcasts():
    return sorted({"255.255.255.255", AP_DEFAULT_IP} |
                  {str(ipaddress.ip_network(ip + "/24", strict=False).broadcast_address) for ip in _local_ips()})


def _local_prefixes():
    return sorted({ip.rsplit(".", 1)[0] for ip in _local_ips()})


def _port_open(ip, port=MODBUS_PORT):
    try:
        with socket.create_connection((ip, port), timeout=SWEEP_TIMEOUT):
            return True
    except OSError:
        return False


def _is_module_web(ip):
    """Trang cài đặt của module đòi đăng nhập (HTTP 401). Chỉ hỏi những IP ĐÃ mở cổng 8899 nên 401 ở đó gần như
    chắc chắn là module — không soi tên hãng trong realm nữa vì mỗi dòng module ghi một realm khác."""
    try:
        urllib.request.urlopen(f"http://{ip}/", timeout=1.5)
    except urllib.error.HTTPError as e:
        realm = (e.headers.get("WWW-Authenticate") or "")[:60]
        wlog.log("scan.web", ip=ip, code=e.code, realm=realm)       # realm thật ghi lại để lần sau nhận nhanh hơn
        return e.code == 401
    except OSError:
        return False
    return False


ARP_LINE = re.compile(r"\(?(\d+\.\d+\.\d+\.\d+)\)?\s+(?:at\s+)?([0-9a-fA-F]{1,2}(?:[:-][0-9a-fA-F]{1,2}){5})")


def parse_arp(text):
    """Windows: '  192.168.1.180   d4-ad-20-d9-72-f1   dynamic'
    macOS:   '? (192.168.1.180) at d4:ad:20:d9:72:f1 on en0 ifscope [ethernet]' (macOS bỏ số 0 đầu: '0:1a:…')."""
    return {ip: ":".join(x.zfill(2) for x in re.split(r"[:-]", mac)).upper() for ip, mac in ARP_LINE.findall(text)}


def _arp_macs():
    args = ["arp", "-a"] if os.name == "nt" else ["arp", "-an"]   # -n: macOS khỏi tra tên (chậm)
    try:
        out = subprocess.run(args, capture_output=True, text=True, timeout=5,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
    except (OSError, subprocess.SubprocessError):
        return {}
    return parse_arp(out)


def sweep_tcp():
    """Dò dự phòng: wifi chặn UDP giữa thiết bị (đo 19/10/2026: ping + TCP qua, UDP 48899 mất)
    ⇒ quét /24 tìm cổng 8899 mở rồi xác nhận trang cài đặt USR. Module tìm kiểu này KHÔNG nhận lệnh AT."""
    hosts = [f"{p}.{i}" for p in _local_prefixes() for i in range(1, 255)]
    with ThreadPoolExecutor(max_workers=96) as ex:
        opened = [ip for ip, ok in zip(hosts, ex.map(_port_open, hosts)) if ok]
        usr = [ip for ip, ok in zip(opened, ex.map(_is_module_web, opened)) if ok]
    macs = _arp_macs()
    wlog.log("scan.tcp", nets=len(_local_prefixes()), open8899=len(opened), modules=len(usr))
    return [_learn({"ip": ip, "mac": macs.get(ip, ""), "via": "tcp"}) for ip in usr]


def _learn(mod):
    """Nhớ OUI của module vừa tìm ra để lần dò sau bắn gói thẳng tới nó (nhanh hơn, không phụ thuộc gói phát rộng)."""
    oui = (mod.get("mac") or "")[:8].upper()
    if len(oui) == 8 and oui not in MODULE_OUIS:
        MODULE_OUIS.add(oui)
        wlog.log("scan.oui", oui=oui)
    return mod


_udp_sent = {"any": True}             # lần dò gần nhất có gửi được gói UDP nào không


def scan(wait=1.5):
    found = scan_udp(wait)
    if found:
        return found
    found = sweep_tcp()
    # macOS 15+: chưa cho Terminal quyền Mạng cục bộ ⇒ MỌI gói tới mạng LAN bị chặn ('No route to host') —
    # nếu không báo thì khách chỉ thấy "không có module" mà không biết vì sao.
    if not found and sys.platform == "darwin" and not _udp_sent["any"]:
        raise UiError("mac_lan")            # trang dịch: Cài đặt hệ thống → Quyền riêng tư → Mạng cục bộ → bật Terminal
    return found


def _blast(sock, key, dsts):
    """Bắn một chuỗi dò tới mọi đích. Trả (số gói gửi được, câu lỗi cuối nếu có)."""
    sent, fail = 0, ""
    for dst in dsts:
        try:
            sock.sendto(key, (dst, DISCOVER_PORT))
            sent += 1
            _udp_sent["any"] = True
        except OSError as e:
            fail = str(e)[:60]          # mạng không tới được — bỏ qua địa chỉ đó
    return sent, fail


def _collect(sock, found, kid, until):
    """Gom trả lời '<ip>,<mac>,<mid>' tới mốc `until`. Ghi luôn chuỗi dò nào đã moi được module ra."""
    while time.time() < until:
        try:
            data, addr = sock.recvfrom(512)
        except socket.timeout:
            continue
        parts = data.decode("ascii", "replace").split(",")
        if len(parts) >= 2 and parts[0] == addr[0]:
            mac = parts[1].upper()
            found[mac] = _learn({"ip": addr[0], "mac": ":".join(mac[i:i + 2] for i in range(0, len(mac), 2)),
                                 "via": "udp", "key": kid})
            wlog.log("scan.hit", ip=addr[0], mac=found[mac]["mac"], key=kid,
                     mid=parts[2][:16] if len(parts) > 2 else None)


def scan_udp(wait=1.5):
    """Dò module trên mạng. Hai dòng module dùng hai chuỗi dò khác nhau và chưa chắc chuỗi nào đúng (xem VENDORS)
    ⇒ bắn LẦN LƯỢT từng chuỗi chứ không bắn chồng: chuỗi nào moi được module ra thì biết chắc, ghi vào nhật ký.
    Chuỗi của dòng m1 bắn trước vì toàn bộ máy đã giao khách đều dùng dòng đó."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    sock.settimeout(0.2)
    found = {}
    try:
        sock.bind(("", 0))
        # KHÔNG phát rộng AT+Q: nhiều gói AT+Q dồn rồi mới dò thì module im (đo 19/10/2026). Module kẹt phiên lệnh
        # vẫn được quét TCP tìm ra; at_session gửi AT+Q THẲNG tới IP để gỡ kẹt.
        known = [ip for ip, mac in _arp_macs().items() if any(mac.startswith(o) for o in MODULE_OUIS)]
        _udp_sent["any"] = False
        dsts = _local_broadcasts() + known
        share = max(0.5, wait / len(DISCOVER_KEYS))     # chia đều thời gian chờ cho từng chuỗi
        for i, (key, kid) in enumerate(DISCOVER_KEYS):
            sent, fail = _blast(sock, key, dsts)
            wlog.log("scan.udp", key=kid, dst=len(dsts), sent=sent, err=fail or None)
            _collect(sock, found, kid, time.time() + share)
            if found:                   # chuỗi này đã ra module — khỏi thử chuỗi sau cho nhanh
                break
            if i + 1 < len(DISCOVER_KEYS):
                wlog.log("scan.none", key=kid)
    finally:
        sock.close()
    return sorted(found.values(), key=lambda m: m["ip"])


def _drain(sock, quiet=0.15):
    """Đọc bỏ mọi gói còn đợi tới khi im `quiet` giây."""
    old = sock.gettimeout()
    sock.settimeout(quiet)
    try:
        while True:
            sock.recvfrom(1024)
    except (socket.timeout, OSError):
        pass
    finally:
        sock.settimeout(old)


def at_session(ip, cmds, wait=1.0, raw=False):
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.settimeout(0.2)
    try:
        for _ in range(AT_TRIES):           # wifi rơi gói / module bận ⇒ thử lại (đo 19/10/2026: lúc có lúc không)
            sock.sendto(AT_QUIT, (ip, DISCOVER_PORT))   # gỡ kẹt phiên lệnh cũ (của mình hay công cụ khác)
            _drain(sock, 0.3)
            if _xfer(sock, ip, DISCOVER_MSG, 2.0):      # module đáp dò sau ~0,6 s
                break
            wlog.log("at.retry", ip=ip)
        else:
            wlog.log("at.dead", ip=ip, tries=AT_TRIES)
            raise UiError("no_reply", ip=ip)
        _drain(sock, 0.6)                   # trả lời dò trùng / đến muộn không được lọt vào lệnh đầu
        sock.sendto(b"+ok", (ip, DISCOVER_PORT))
        _drain(sock, 0.3)
        out = []
        for cmd in cmds:
            _drain(sock, 0.1)
            data = _xfer(sock, ip, (cmd + "\r").encode("ascii"), SET_WAIT if "=" in cmd else wait)
            text = data.decode("utf-8", "replace")
            if raw:
                out.append((cmd, text))
                continue
            found = AT_REPLY.findall(text)
            reply = found[-1] if found else ""
            wlog.log("at.cmd", ip=ip, cmd=cmd, reply=_safe_reply(cmd, reply))
            out.append((cmd, reply))
        return out
    finally:
        try:
            sock.sendto(AT_QUIT, (ip, DISCOVER_PORT))   # LUÔN thoát chế độ lệnh, không để module kẹt
        except OSError:
            pass
        sock.close()


def _safe_reply(cmd, reply):
    """Câu trả lời đưa vào nhật ký. Lệnh hỏi mật khẩu thì chỉ giữ hai tham số đầu (kiểu mã hoá) — đủ để chẩn
    đoán, không lộ mật khẩu wifi của khách."""
    if not reply:
        return "(im lặng)"
    parts = reply.split(",")
    if cmd.split("=")[0].upper() in SECRET_CMDS and reply.startswith("+ok=") and len(parts) > 2:
        return ",".join(parts[:2]) + ",***"
    return reply


def _val(reply):
    return reply[4:] if reply.startswith("+ok=") else None


def module_info(ip):
    r = {c: _val(v) for c, v in at_session(ip, INFO_CMDS)}

    def field(cmd, i):
        v = r.get(cmd)
        parts = v.split(",") if v else []
        return parts[i] if i < len(parts) else None

    return {
        "ver": r.get("AT+VER"),
        "mode": r.get("AT+WMODE"),
        "netp": r.get("AT+NETP"),
        "wan_mode": field("AT+WANN", 0), "wan_ip": field("AT+WANN", 1),
        "wan_mask": field("AT+WANN", 2), "wan_gw": field("AT+WANN", 3),
        "lan_ip": field("AT+LANN", 0),
        "uart": r.get("AT+UART"),
        "sta_ssid": r.get("AT+WSSSID"),
        "sta_auth": field("AT+WSKEY", 0),          # KHÔNG trả mật khẩu wifi về trang
        "ap_ssid": field("AT+WAP", 1),
        "ap_auth": field("AT+WAKEY", 0),
        "tmode": r.get("AT+TMODE"),
        "link": r.get("AT+WSLK"),
    }


def std_issues(info):
    """Mục lệch chuẩn OTL: tmode · netp · uart_fmt · ap_name (tên wifi gốc của hãng, chỉ khi module đang phát wifi)."""
    out = []
    if (info.get("tmode") or "").lower() != "modbus":
        out.append("tmode")
    netp = (info.get("netp") or "").split(",")
    if len(netp) < 3 or netp[0].upper() != "TCP" or netp[1].lower() != "server" or netp[2] != str(MODBUS_PORT):
        out.append("netp")
    if (info.get("uart") or "").split(",")[1:5] != STD_UART_FMT:
        out.append("uart_fmt")
    if (info.get("mode") or "").upper() in ("AP", "APSTA") and FACTORY_AP.match(info.get("ap_ssid") or ""):
        out.append("ap_name")
    return out


def module_info_std(ip):
    info = module_info(ip)
    info["std"] = std_issues(info)
    return info


# ── Modbus TCP qua module (module tự đổi sang RTU cho board) ─────────────────
# Tốc độ + ID Modbus của máy rang cài trên HMI máy, mỗi máy có thể khác nhau.
# Module phải cùng tốc độ thì máy mới trả lời.
def _modbus_req(sock, uid, addr, count, timeout):
    """Một lệnh đọc FC 3 trên kết nối sẵn có → list giá trị · None nếu hết giờ · UiError nếu máy báo lỗi."""
    sock.sendall(struct.pack(">HHHBBHH", TXN_ID, 0, 6, uid, 3, addr, count))
    ok = struct.pack(">HHHBBB", TXN_ID, 0, 3 + 2 * count, uid, 3, 2 * count)
    exc = struct.pack(">HHHBB", TXN_ID, 0, 3, uid, 0x83)
    buf, end = b"", time.time() + timeout
    while time.time() < end:
        sock.settimeout(max(0.05, end - time.time()))
        try:
            data = sock.recv(512)
        except socket.timeout:
            break
        if not data:
            break
        buf += data
        i = buf.find(ok)
        if i >= 0 and len(buf) >= i + len(ok) + 2 * count:
            return list(struct.unpack(f">{count}h", buf[i + len(ok):i + len(ok) + 2 * count]))
        j = buf.find(exc)
        if j >= 0 and len(buf) > j + len(exc):
            # KHÔNG đặt tên tham số là "code": trùng tham số vị trí của UiError ⇒ TypeError, không phải
            # lỗi có mã (lỗi này nằm im trong bản 1.0–1.4, nuốt mất vòng "thử ID khác" của probe).
            raise UiError("modbus_exc", exc=buf[j + len(exc)])
    return None


def _plausible(r):
    return all(TEMP_OK[0] <= r[k] <= TEMP_OK[1] for k in ("bt", "et"))


def _probe_otl(sock, ids, timeout):
    """Board CMS: một lệnh đọc 2 ô liền nhau, ID cài trên HMI nên phải thử lần lượt."""
    for uid in ids:
        try:
            v = _modbus_req(sock, uid, 0, 2, timeout)
        except UiError as e:
            wlog.log("probe.exc", kind=MACH_OTL, id=uid, err=e.params.get("exc"))
            continue                    # máy trả lời nhưng báo lỗi ô — tốc độ đúng, thử ID khác
        if v:
            return {"kind": MACH_OTL, "id": uid, "bt": v[0] / 10, "et": v[1] / 10}
    return None


def _probe_bus(sock, timeout):
    """Bộ đo nhiệt rời: hai slave cố định, mỗi cái một lệnh đọc. Thiếu một trong hai coi như không phải kiểu này."""
    out = []
    for uid in (BUS_BT_ID, BUS_ET_ID):
        try:
            v = _modbus_req(sock, uid, BUS_REG, 1, timeout)
        except UiError as e:
            wlog.log("probe.exc", kind=MACH_BUS, id=uid, err=e.params.get("exc"))
            return None
        if not v:
            return None
        out.append(v[0] / 10)
    return {"kind": MACH_BUS, "id": BUS_BT_ID, "bt": out[0], "et": out[1]}


def _probe_esp32(sock, timeout):
    """Cổng nối ESP32: một slave, nhưng BT và ET KHÔNG liền ô — ô 1 ở giữa không bao giờ được firmware ghi."""
    out = []
    for reg in (ESP32_BT_REG, ESP32_ET_REG):
        try:
            v = _modbus_req(sock, 1, reg, 1, timeout)
        except UiError as e:
            wlog.log("probe.exc", kind=MACH_ESP32, reg=reg, err=e.params.get("exc"))
            return None
        if not v:
            return None
        out.append(v[0] / 10)
    return {"kind": MACH_ESP32, "id": 1, "bt": out[0], "et": out[1]}


def probe(ip, port=MODBUS_PORT, ids=PROBE_IDS, timeout=PROBE_TIMEOUT):
    """Thử lần lượt hai kiểu máy → {kind, id, bt, et} · None nếu máy rang không trả lời gì.

    Một khung trả lời Modbus đúng đã đủ chứng tỏ module thông với máy rang (tức là đúng tốc độ cổng). Nhưng đọc
    trúng ô của kiểu máy KIA cũng ra một con số, nên xét thêm số đo có giống nhiệt độ không: kiểu nào ra số hợp
    lý thì chọn kiểu đó. Có trả lời mà không kiểu nào hợp lý thì vẫn trả kết quả, kèm cờ `odd` — đường truyền
    tốt nhưng số đo lạ (hay gặp lúc đầu dò nhiệt tuột: bộ đo trả giá trị báo lỗi). Báo "không thấy máy" trong
    trường hợp đó là sai, app sẽ đi dò lại tốc độ một cách vô ích.
    """
    odd = None
    with socket.create_connection((ip, port), timeout=3) as sock:
        finders = [lambda: _probe_otl(sock, ids, timeout), lambda: _probe_bus(sock, timeout)]
        if port == ESP32_PORT:          # cổng 502 ⇒ thử kiểu ESP32 TRƯỚC: nó đáp cùng slave 1 như board CMS,
            finders.insert(0, lambda: _probe_esp32(sock, timeout))   # phân biệt được là nhờ ô ET (2 thay vì 1)
        for find in finders:
            r = find()
            if not r:
                continue
            if _plausible(r):
                wlog.log("probe.ok", kind=r["kind"], id=r["id"], bt=r["bt"], et=r["et"])
                return r
            wlog.log("probe.odd", kind=r["kind"], id=r["id"], bt=r["bt"], et=r["et"])
            odd = odd or dict(r, odd=True)
    if not odd:
        wlog.log("probe.none", ip=ip, port=port)
    return odd


PROBE_ROUNDS = 3                     # lượt hỏi máy rang trước khi kết luận "không trả lời"
PROBE_GAP = 2.0                      # giây nghỉ giữa hai lượt


def probe_ben(ip, port=MODBUS_PORT):
    """Hỏi máy rang tới PROBE_ROUNDS lượt, mỗi lượt một kết nối mới, nghỉ PROBE_GAP giây giữa hai lượt.

    Máy M11 29/11/2026: module vừa khởi động lại (đổi chế độ / tốc độ) thì một lượt hỏi duy nhất ở mọi tốc độ đều
    im lặng ⇒ app báo "không tốc độ nào trả lời"; chẩn đoán lại vài giây sau, mở kết nối mới, đọc được ngay ở 57600.
    Một lượt im không đủ để kết luận — nhất là ngay sau khi module khởi động lại.
    """
    for k in range(PROBE_ROUNDS):
        r = globals()["probe"](ip, port)     # tra lúc gọi: chế độ demo / bài kiểm thay hàm probe
        if r:
            return r
        if k < PROBE_ROUNDS - 1:
            wlog.log("probe.retry", ip=ip, port=port, lan=k + 2)
            time.sleep(PROBE_GAP)
    return None


def modbus_bt_et(ip, port=MODBUS_PORT):
    r = probe(ip, port)
    if not r:
        raise UiError("modbus_timeout", ip=ip, port=port)
    return r


def modbus_read(ip, port, uid, addr, count):
    with socket.create_connection((ip, port), timeout=3) as s:
        v = _modbus_req(s, uid, addr, count, 1.5)
    if v is None:
        raise UiError("modbus_timeout", ip=ip, port=port)
    return v


# ── Tự động: dò tốc độ + ID, chỉnh module cho khớp máy rang ──────────────────
_auto = {"running": False, "log": [], "result": None, "t0": 0.0}
_auto_lock = threading.Lock()


def _log(ev, **params):
    """Mốc hiện trên màn hình lúc đang chạy tự động — ghi luôn vào nhật ký chung để còn xuất tệp gửi O Tesla."""
    _auto["log"].append({"code": ev, "params": params, "t": round(time.time() - _auto["t0"], 1)})
    wlog.log("auto." + ev, **params)


def _uart_baud(info):
    try:
        return int((info.get("uart") or "").split(",")[0])
    except ValueError:
        return None


def _netp_port(info):
    parts = (info.get("netp") or "").split(",")
    return int(parts[2]) if len(parts) > 2 and parts[2].isdigit() else MODBUS_PORT


def set_uart(ip, baud):
    """Đổi tốc độ cổng nối máy rang (8N1) rồi khởi động lại module — tốc độ mới chỉ có hiệu lực sau khởi động lại."""
    (_, reply), = at_session(ip, [f"AT+UART={int(baud)},8,1,None,NFC"])
    if not reply.startswith("+ok"):
        raise UiError("at_refused", cmd="AT+UART", reply=reply[:40])
    at_session(ip, ["AT+Z"], wait=0.3)


def wait_module(mac, old_ip, port, timeout=60):
    """Chờ module khởi động lại, tìm lại theo MAC (IP có thể đổi). Wifi chặn UDP ⇒ nhận IP cũ khi cổng mở lại."""
    time.sleep(6)
    end = time.time() + timeout
    while time.time() < end:
        ap = _auto.get("ap")
        if ap and not otl_wifi_vault.pc_on(ap):
            try:
                otl_wifi_vault.pc_connect(ap, otl_wifi_vault.recall(ap), timeout=30)
                _wait_ap_ip()
            except OSError:
                pass                    # wifi module chưa phát lại — vòng sau thử tiếp
        for m in scan_udp(1.0):
            if m["mac"] == mac:
                time.sleep(1.5)         # cổng nối máy rang lên sau wifi một chút
                return m["ip"]
        if _port_open(old_ip, port):
            time.sleep(1.5)
            return old_ip
    return None


def _done(ok, **res):
    _auto["result"] = {"ok": ok, **res}
    return _auto["result"]


def auto_fix(ip, mac, nested=False):
    if not nested:
        _auto.update(running=True, log=[], result=None, t0=time.time(), ap=None, need=None)
    try:
        info = module_info(ip)
        cur = _uart_baud(info)
        issues = std_issues(info)
        fix = [i for i in issues if i != "ap_name"]
        if fix:                             # module mới / bị cài sai ⇒ đưa về chuẩn OTL rồi mới dò
            _log("std", items=",".join(fix))
            _write(ip, _std_cmds(fix, cur or BAUDS[0]))
            at_session(ip, ["AT+Z"], wait=0.3)
            ip = wait_module(mac, ip, MODBUS_PORT)
            if not ip:
                _log("lost")
                return _done(False, reason="lost")
            cur = cur or BAUDS[0]
        port = MODBUS_PORT if fix else _netp_port(info)
        _log("check", baud=cur)
        r = probe_ben(ip, port)
        if r:
            _log("found", baud=cur, id=r["id"], kind=r["kind"])
            return _finish(ip, port, cur, bool(fix), issues, r)
        _log("no_reply", baud=cur)
        for b in [x for x in BAUDS if x != cur]:
            _log("try", baud=b)
            set_uart(ip, b)
            ip = wait_module(mac, ip, port)
            if not ip:
                _log("lost")
                return _done(False, reason="lost")
            r = probe_ben(ip, port)
            if r:
                _log("found", baud=b, id=r["id"], kind=r["kind"])
                return _finish(ip, port, b, True, issues, r)
            _log("no_reply", baud=b)
        if cur:                         # không tốc độ nào khớp ⇒ trả module về như cũ
            _log("restore", baud=cur)
            set_uart(ip, cur)
            ip = wait_module(mac, ip, port) or ip
        return _done(False, reason="not_found", ip=ip)
    except UiError as e:
        _log("error", err=e.code)
        return _done(False, reason=e.code)
    except OSError as e:
        _log("error", err="net", msg=str(e)[:120])
        return _done(False, reason="net")
    except Exception as e:              # lỗi lập trình: báo ra nhật ký, không chết im
        _log("error", err="bug", msg=f"{type(e).__name__}: {e}"[:160])
        return _done(False, reason="bug")
    finally:
        if not nested:
            _auto["running"] = False


def _write(ip, cmds):
    for cmd, reply in at_session(ip, cmds):
        if not reply.startswith("+ok"):
            raise UiError("at_refused", cmd=cmd.split("=")[0], reply=reply[:40])


def _std_cmds(items, baud):
    cmds = []
    if "tmode" in items:
        cmds.append("AT+TMODE=Modbus")
    if "netp" in items:
        cmds.append("AT+NETP=" + STD_NETP)
    if "uart_fmt" in items:
        cmds.append(f"AT+UART={int(baud)}," + ",".join(STD_UART_FMT))
    return cmds


def _finish(ip, port, baud, changed, issues, r):
    renamed = False
    if "ap_name" in issues:             # sau cùng: máy tính đang bắt wifi gốc sẽ rớt, phải bắt lại "OTL Roaster"
        _log("ap_name", ssid=STD_AP_SSID)
        _write(ip, [f"AT+WAP=11BGN,{STD_AP_SSID},Auto"])
        at_session(ip, ["AT+Z"], wait=0.3)
        renamed = True
    return _done(True, ip=ip, port=port, baud=baud, changed=changed, renamed=renamed, ssid=STD_AP_SSID, **r)


# ── Cài trọn gói module mới / vừa reset: máy tính tự nối wifi module → chuẩn OTL + dò tốc độ → nối module vào wifi quán ─
_setup = {"orig": None, "made": [], "key_evt": threading.Event(), "key": None}


def _is_factory_ap(ssid):
    return bool(FACTORY_AP.match(ssid or ""))


def _ap_label(ssid):
    """Wifi gốc của module mang tên hãng ⇒ trang chỉ hiện 4 ký tự cuối (không lộ tên đối tác)."""
    return ("…" + ssid[-4:]) if _is_factory_ap(ssid) else ssid


def _wait_ap_ip(timeout=20):
    end = time.time() + timeout
    while time.time() < end:
        if any(ip.startswith("10.10.100.") for ip in _local_ips()):
            return True
        time.sleep(1)
    return False


def pcwifi_state():
    mods = [{"ssid": n["ssid"], "label": _ap_label(n["ssid"]), "signal": n["signal"],
             "factory": _is_factory_ap(n["ssid"])}
            for n in otl_wifi_vault.pc_visible() if otl_wifi_vault.is_module_ap(n["ssid"])]
    return {"current": otl_wifi_vault.pc_current(), "modules": mods}


def _join(ssid):
    _log("pc_join", ssid=_ap_label(ssid), factory=_is_factory_ap(ssid))
    if not otl_wifi_vault.pc_on(ssid):
        if otl_wifi_vault.pc_connect(ssid, otl_wifi_vault.recall(ssid)):
            _setup["made"].append(ssid)
    _auto["ap"] = ssid
    if not _wait_ap_ip():
        raise UiError("pc_join", ssid=_ap_label(ssid))


def _find_ap_module(timeout=45):
    end = time.time() + timeout
    while time.time() < end:
        ap = _auto.get("ap")
        if ap and not otl_wifi_vault.pc_on(ap):     # wifi module không có internet ⇒ Windows hay tự nhảy về wifi quán
            try:
                otl_wifi_vault.pc_connect(ap, otl_wifi_vault.recall(ap), timeout=30)
                _wait_ap_ip()
            except OSError:
                pass
        for m in scan_udp(1.2):
            if m["ip"] == AP_DEFAULT_IP:
                return m
        time.sleep(1)
    return None


def _pc_back():
    orig = _setup["orig"]
    _auto["ap"] = None
    if orig and not otl_wifi_vault.pc_on(orig):
        _log("pc_back", ssid=orig)
        try:
            otl_wifi_vault.pc_connect(orig, None, timeout=30)
        except OSError:
            pass
    for s in _setup["made"]:            # không để máy tự nhảy vào wifi module về sau (wifi đó không có internet)
        otl_wifi_vault.pc_forget(s)
    _setup["made"] = []


def setup_run(ap_ssid):
    _auto.update(running=True, log=[], result=None, t0=time.time(), ap=None, need=None)
    _setup.update(orig=None, made=[], key=None)
    _setup["key_evt"].clear()
    try:
        cur = otl_wifi_vault.pc_current()
        if cur and not otl_wifi_vault.is_module_ap(cur):
            _setup["orig"] = cur
        _join(ap_ssid)
        _log("find")
        m = _find_ap_module()
        if not m:
            _log("lost")
            _pc_back()
            return _done(False, reason="lost")
        r = auto_fix(m["ip"], m["mac"], nested=True)
        if not r.get("ok"):
            _pc_back()
            return r
        r = {k: v for k, v in r.items() if k != "ok"}   # _done(True, **r) mà r còn khoá "ok" ⇒ TypeError (lỗi chạy thật 19/10/2026)
        if r.get("renamed"):                    # wifi riêng vừa đổi tên ⇒ chờ module khởi động xong rồi máy tính nối "OTL Roaster"
            time.sleep(8)
            _join(STD_AP_SSID)
            m = _find_ap_module() or m
        orig = _setup["orig"]
        if not orig:                            # máy tính không có wifi quán ⇒ module chạy wifi riêng, xong
            return _done(True, **{**r, "ip": m["ip"], "mode": "AP", "ssid": STD_AP_SSID})
        key = otl_wifi_vault.recall(orig) or otl_wifi_vault.pc_key(orig)
        if key is None and otl_wifi_vault.pc_auth(orig) != "open":
            _auto["need"] = {"ssid": orig}      # không đọc được mật khẩu wifi quán ⇒ chờ người dùng gõ (hoặc bỏ qua)
            _log("need_key", ssid=orig)
            _setup["key_evt"].wait(timeout=600)
            _auto["need"] = None
            key = _setup["key"]
            if not key:                         # bỏ qua: giữ wifi riêng của module
                _pc_back()
                return _done(True, **{**r, "ip": m["ip"], "mode": "AP", "ssid": STD_AP_SSID})
        _log("sta", ssid=orig)
        _write(m["ip"], [f"AT+WSSSID={orig}", f"AT+WSKEY=WPA2PSK,AES,{key}" if key else "AT+WSKEY=OPEN,NONE",
                         "AT+WANN=DHCP", "AT+WMODE=STA"])
        if key:
            otl_wifi_vault.remember(orig, key)
        at_session(m["ip"], ["AT+Z"], wait=0.3)
        _pc_back()
        _log("find_shop", ssid=orig)
        ip = wait_module(m["mac"], "0.0.0.0", MODBUS_PORT, timeout=90)
        if not ip:
            _log("lost")
            return _done(False, reason="sta_lost", ssid=orig)
        pr = probe_ben(ip, MODBUS_PORT)
        _log("found" if pr else "no_reply", baud=r.get("baud"), id=(pr or r).get("id"))
        return _done(True, **{**r, **(pr or {}), "ip": ip, "mode": "STA", "ssid": orig, "mac": m["mac"]})
    except UiError as e:
        _log("error", err=e.code)
        _pc_back()
        return _done(False, reason=e.code)
    except OSError as e:
        _log("error", err="net", msg=str(e)[:120])
        _pc_back()
        return _done(False, reason="net")
    except Exception as e:              # lỗi lập trình: vẫn báo ra nhật ký + đưa máy tính về, không chết im
        _log("error", err="bug", msg=f"{type(e).__name__}: {e}"[:160])
        _pc_back()
        return _done(False, reason="bug")
    finally:
        _auto["running"] = False


def setup_start(req):
    ssid = _check_text(req.get("ssid"), "sta_ssid", 1, 32)
    if not otl_wifi_vault.is_module_ap(ssid):
        raise UiError("bad_input", msg="ssid")
    with _auto_lock:
        if _auto["running"]:
            raise UiError("busy")
        _auto["running"] = True
    threading.Thread(target=globals()["setup_run"], args=(ssid,), daemon=True).start()
    return {"started": True}


def setup_key(req):
    key = str(req.get("key") or "")
    if key:
        _check_text(key, "sta_key", 8, 63)
    _setup["key"] = key or None
    _setup["key_evt"].set()
    return {"ok": True}


def auto_start(req):
    ip = _check_ip(req.get("ip", ""), "module_ip")
    mac = str(req.get("mac", ""))[:17]
    with _auto_lock:
        if _auto["running"]:
            raise UiError("busy")
        _auto["running"] = True
    threading.Thread(target=globals()["auto_fix"], args=(ip, mac), daemon=True).start()
    return {"started": True}


def auto_state():
    return {k: _auto.get(k) for k in ("running", "log", "result", "need")}


# ── Wifi cho module: quét quanh module, gợi ý mật khẩu đã nhớ / máy tính đã lưu ─
def wifi_scan(ip):
    _check_ip(ip, "module_ip")
    (_, text), = at_session(ip, ["AT+WSCAN"], wait=8.0, raw=True)
    nets = otl_wifi_vault.parse_wscan(text)
    saved, pc = set(otl_wifi_vault.saved_names()), set(otl_wifi_vault.pc_known())
    for n in nets:
        n["saved"], n["pc"] = n["ssid"] in saved, n["ssid"] in pc
    return {"networks": nets}


def wifi_key(ssid):
    ssid = _check_text(ssid, "sta_ssid", 1, 32)
    key = otl_wifi_vault.recall(ssid)
    if key:
        return {"key": key, "source": "tool"}
    key = otl_wifi_vault.pc_key(ssid)
    return {"key": key, "source": "pc"} if key else {"key": None, "source": None}


def wifi_remember(req):
    ssid = _check_text(req.get("ssid"), "sta_ssid", 1, 32)
    key = str(req.get("key", ""))
    if key:
        _check_text(key, "sta_key", 8, 63)
    otl_wifi_vault.remember(ssid, key)
    return {"saved": True}


def wifi_forget(req):
    otl_wifi_vault.forget(_check_text(req.get("ssid"), "sta_ssid", 1, 32))
    return {"saved": False}


# ── Nối Artisan đang cài sẵn sang module (Windows, bản 1.6) — chỉ đổi type/host/port, giữ mọi cài đặt khác ─
def artisan_state():
    try:
        return otl_wifi_artisan.trang_thai()
    except (OSError, subprocess.SubprocessError) as e:
        wlog.log("artisan.state_err", msg=str(e)[:120])
        return {"can": False, "why": "err"}


def artisan_connect(req):
    ip = _check_ip(req.get("ip", ""), "ip")
    port = int(req.get("port", MODBUS_PORT))
    if not 1 <= port <= 65535:
        raise UiError("bad_input", msg="port")
    try:
        r = otl_wifi_artisan.noi(ip, port)
    except otl_wifi_artisan.LoiArtisan as e:
        wlog.log("artisan.refuse", code=e.code)
        raise UiError(e.code)
    wlog.log("artisan.ok", ip=ip, port=port, restarted=r["restarted"])
    return r


# ── Chẩn đoán & nhật ký: khách gửi O Tesla để tìm lỗi từ xa (KHÔNG kèm mật khẩu wifi) ─
def _sec_pc():
    try:
        cur = otl_wifi_vault.pc_current()
    except (OSError, subprocess.SubprocessError) as e:
        cur = "(không đọc được: %s)" % str(e)[:60]
    return ["IP máy tính / PC IP : " + (", ".join(_local_ips()) or "(không có — máy chưa vào mạng nào)"),
            "Wifi đang dùng / SSID: " + (cur or "(không rõ)"),
            "Phát rộng tới / bcast: " + ", ".join(_local_broadcasts()),
            "Gửi được gói UDP     : " + ("có" if _udp_sent["any"] else "KHÔNG — mạng chặn, xem mã mac_lan")]


def _sec_mods(mods):
    if not mods:
        return ["Không thấy module nào. Xem dòng thời gian: gói dò đã bắn đi chưa, quét cổng 8899 ra gì."]
    return ["%s  mac=%s  tìm bằng=%s  chuỗi dò=%s" % (m["ip"], m.get("mac") or "?", m.get("via"), m.get("key") or "-")
            for m in mods]


def _sec_module(ip):
    """Toàn bộ cấu hình module đang chọn. module_info đã bỏ sẵn mật khẩu wifi, chỉ giữ kiểu mã hoá."""
    try:
        info = module_info(ip)
    except (UiError, OSError) as e:
        return None, ["Module %s: không hỏi được — %s" % (ip, getattr(e, "code", str(e)[:80])),
                      "Module đang kẹt phiên lệnh, hoặc mạng không tới được nó."]
    issues = std_issues(info)
    lines = ["%-9s: %s" % (k, v) for k, v in info.items()]
    lines.append("lệch chuẩn OTL: " + (", ".join(issues) if issues else "không — đúng chuẩn"))
    return info, lines


def _sec_roaster(ip, info):
    """Máy rang có trả lời qua module không, và là kiểu máy nào."""
    try:
        r = probe(ip, _netp_port(info) if info else MODBUS_PORT)
    except (UiError, OSError) as e:
        return ["Đọc thử lỗi: " + getattr(e, "code", str(e)[:80])]
    if not r:
        return ["Máy rang KHÔNG trả lời. Thường do: tốc độ cổng của module khác tốc độ cài trên máy rang,",
                "hai dây A/B đấu ngược, hoặc máy rang đang tắt."]
    kind = {MACH_OTL: "board CMS (BT ô 0, ET ô 1)",
            MACH_BUS: "đọc thẳng bus RS485 (BT slave 1, ET slave 2, ô %d)" % BUS_REG}[r["kind"]]
    out = ["Kiểu máy : %s = %s" % (r["kind"], kind),
           "Đọc được : ID %s · BT %s °C · ET %s °C" % (r["id"], r["bt"], r["et"])]
    if r.get("odd"):
        out.append("CẢNH BÁO: đường truyền tốt nhưng số đo ngoài khoảng %s–%s °C — xem lại đầu dò nhiệt." % TEMP_OK)
    return out


def _sections(ip=None):
    mods = []
    try:
        mods = scan_udp(1.5)
    except (UiError, OSError) as e:
        mods_lines = ["Dò lỗi: " + getattr(e, "code", str(e)[:80])]
    else:
        mods_lines = _sec_mods(mods)
    out = [("Máy tính / computer", _sec_pc()), ("Module tìm thấy / modules found", mods_lines)]
    ip = ip or (mods[0]["ip"] if mods else None)
    if ip:
        _check_ip(ip, "ip")
        info, lines = _sec_module(ip)
        out.append(("Module %s" % ip, lines))
        out.append(("Máy rang / roaster", _sec_roaster(ip, info)))
    else:
        out.append(("Module", ["Chưa chọn module nào nên không hỏi được cấu hình."]))
    if _auto["result"] or _auto["log"]:
        out.append(("Lần chạy tự động gần nhất / last auto run",
                    ["kết quả: " + json.dumps(_auto["result"], ensure_ascii=False)]))
    return out


def log_report(ip=None):
    """Tệp .txt khách bấm tải về rồi gửi O Tesla — đủ để biết kẹt ở khâu nào mà không cần vào mạng của khách."""
    return wlog.report(VERSION, _sections(ip))


def diagnostics(ip=None):
    """Bản gọn để khách chép dán vào Zalo (không kèm dòng thời gian — dài quá không dán nổi)."""
    lines = wlog.header(VERSION)
    for name, body in _sections(ip):
        lines += ["", "── " + name] + list(body)
    return {"text": wlog.hide("\n".join(lines))}


# ── Chế độ kỹ thuật viên: mở bằng mã O Tesla ký (ed25519, khoá công khai như license) ─
_tech = {"challenge": None, "until": 0.0, "unlocked": False}


def tech_challenge():
    if not _tech["challenge"] or time.time() > _tech["until"]:
        _tech.update(challenge=secrets.token_hex(4).upper(), until=time.time() + TECH_CHALLENGE_SEC)
    return {"challenge": _tech["challenge"], "unlocked": _tech["unlocked"]}


def _code_bytes(code):
    s = re.sub(r"[^A-Z2-7]", "", str(code).upper())
    try:
        return base64.b32decode(s + "=" * (-len(s) % 8))
    except (ValueError, base64.binascii.Error):
        return b""


def tech_unlock(req):
    import ed25519_tiny                 # nạp muộn: chỉ cần khi mở chế độ kỹ thuật
    sig, ch = _code_bytes(req.get("code", "")), _tech["challenge"]
    if not ch or time.time() > _tech["until"] or len(sig) != 64 or \
            not ed25519_tiny.verify(sig, TECH_PREFIX + ch.encode(), bytes.fromhex(PUBLIC_KEY_HEX)):
        raise UiError("tech_bad")
    _tech["unlocked"] = True
    return {"unlocked": True}


def sign_code(challenge):
    """Chạy ở máy O Tesla (có tools/_otl_secret.key): python otl_wifi_link.py --sign <mã thử>."""
    import ed25519_tiny
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "_otl_secret.key"), "rb") as f:
        sk = f.read()
    sig = ed25519_tiny.sign(TECH_PREFIX + challenge.strip().upper().encode(), sk, ed25519_tiny.publickey(sk))
    s = base64.b32encode(sig).decode().rstrip("=")
    return "-".join(s[i:i + 4] for i in range(0, len(s), 4))


def _need_tech():
    if not _tech["unlocked"]:
        raise UiError("tech_locked")


def tech_at(req):
    _need_tech()
    ip, cmd = _check_ip(req.get("ip", ""), "module_ip"), str(req.get("cmd", "")).strip()
    if not re.fullmatch(r"AT\+[A-Z0-9]+(=[^\r\n]{0,120})?", cmd):
        raise UiError("bad_cmd")
    (_, reply), = at_session(ip, [cmd])
    return {"cmd": cmd, "reply": reply}


def tech_read(req):
    _need_tech()
    ip = _check_ip(req.get("ip", ""), "module_ip")
    port, uid, addr, count = (int(req.get(k, d)) for k, d in (("port", MODBUS_PORT), ("id", 1), ("addr", 0), ("count", 2)))
    if not (1 <= uid <= 247 and 0 <= addr <= 65535 and 1 <= count <= 20):
        raise UiError("bad_input", msg="id 1-247, addr 0-65535, count 1-20")
    return {"values": modbus_read(ip, port, uid, addr, count)}


def tech_uart(req):
    _need_tech()
    ip, baud = _check_ip(req.get("ip", ""), "module_ip"), int(req.get("baud", 0))
    if baud not in TECH_BAUDS:
        raise UiError("bad_input", msg="baud")
    set_uart(ip, baud)
    new_ip = wait_module(str(req.get("mac", ""))[:17], ip, int(req.get("port", MODBUS_PORT)))
    return {"ip": new_ip, "baud": baud}


# ── Kiểm số liệu nhập + dựng lệnh ghi ────────────────────────────────────────
def _check_ip(v, field):
    try:
        ipaddress.IPv4Address(v)
    except ValueError:
        raise UiError("bad_ip", field=field, value=str(v)[:40])
    return v


def _check_text(v, field, lo, hi):
    if not isinstance(v, str) or not (lo <= len(v) <= hi) or BAD_CHARS.search(v):
        raise UiError("bad_text", field=field, lo=lo, hi=hi)
    return v


def build_apply_cmds(req):
    cmds = []
    wan = req.get("wan")
    if wan:
        if wan.get("dhcp"):
            cmds.append("AT+WANN=DHCP")
        else:
            ip = _check_ip(wan.get("ip", ""), "ip")
            mask = _check_ip(wan.get("mask", ""), "mask")
            gw = _check_ip(wan.get("gw", ""), "gw")
            cmds.append(f"AT+WANN=static,{ip},{mask},{gw}")
    sta = req.get("sta")
    if sta:
        cmds.append("AT+WSSSID=" + _check_text(sta.get("ssid"), "sta_ssid", 1, 32))
        key = sta.get("key", "")
        cmds.append("AT+WSKEY=OPEN,NONE" if key == "" else
                    "AT+WSKEY=WPA2PSK,AES," + _check_text(key, "sta_key", 8, 63))
    ap = req.get("ap")
    if ap:
        key = ap.get("key", "")
        cmds.append("AT+WAKEY=OPEN,NONE" if key == "" else
                    "AT+WAKEY=WPA2PSK,AES," + _check_text(key, "ap_key", 8, 63))
    mode = req.get("mode")
    if mode:
        if mode not in MODES:
            raise UiError("bad_mode")
        cmds.append("AT+WMODE=" + mode)
    if not cmds:
        raise UiError("nothing")
    return cmds


def apply_settings(req):
    ip = _check_ip(req.get("ip", ""), "module_ip")
    cmds = build_apply_cmds(req)
    # Trả về trang chỉ TÊN lệnh (phần trước '='): không gửi ngược mật khẩu wifi.
    results = [(c.split("=")[0], r) for c, r in at_session(ip, cmds)]
    if any(not r.startswith("+ok") for _, r in results):
        return {"results": results, "restarted": False}   # có lệnh hỏng ⇒ KHÔNG khởi động lại, giữ cấu hình đang chạy
    at_session(ip, ["AT+Z"], wait=0.3)  # khởi động lại để áp cấu hình mới (~10 s)
    return {"results": results, "restarted": True}


# ── Máy chủ web nội bộ ───────────────────────────────────────────────────────
class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _send(self, code, body, ctype="application/json; charset=utf-8"):
        data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _file(self, data, name, ctype="text/plain; charset=utf-8"):
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Disposition", 'attachment; filename="%s"' % name)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _host_ok(self):
        return self.headers.get("Host", "").split(":")[0] in ("127.0.0.1", "localhost")

    def _run(self, fn):
        """Chạy một lời gọi API và ghi lại kết quả. Nhật ký chỉ giữ ĐƯỜNG DẪN (đã che mật khẩu) và mã lỗi —
        không chép số liệu trả về, vì có cái dài cả trang mà chẳng giúp gì cho việc tìm lỗi."""
        t0, path = time.time(), self.path
        try:
            data = fn()
        except UiError as e:
            wlog.log("api.err", path=path, code=e.code,
                     chi_tiet=" ".join("%s=%s" % kv for kv in e.params.items()) or None)
            return self._send(200, {"ok": False, "code": e.code, "params": e.params})
        except OSError as e:            # mạng không tới được, bị từ chối kết nối…
            wlog.log("api.err", path=path, code="net", msg=str(e)[:120])
            return self._send(200, {"ok": False, "code": "net", "params": {"msg": str(e)[:160]}})
        except (ValueError, TypeError, AttributeError) as e:   # số liệu gửi lên sai kiểu (vd cổng không phải số)
            wlog.log("api.err", path=path, code="bad_input", msg="%s: %s" % (type(e).__name__, e))
            return self._send(200, {"ok": False, "code": "bad_input", "params": {"msg": str(e)[:160]}})
        wlog.log("api", path=path, ms=round((time.time() - t0) * 1000))
        self._send(200, {"ok": True, "data": data})

    def do_GET(self):
        global _last_ping
        if not self._host_ok():
            return self._send(403, {"ok": False, "error": "host"})
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        _last_ping = time.time()
        if u.path in ("/", "/index.html"):
            with open(os.path.join(_base_dir(), "otl_wifi_link.html"), "rb") as f:
                return self._send(200, f.read(), "text/html; charset=utf-8")
        if u.path == "/api/ping":
            return self._send(200, {"ok": True, "ver": VERSION})
        if u.path == "/api/scan":
            return self._run(scan)
        if u.path == "/api/info":
            return self._run(lambda: globals()["module_info_std"](_check_ip(q.get("ip", ""), "ip")))
        if u.path == "/api/test":
            return self._run(lambda: modbus_bt_et(_check_ip(q.get("ip", ""), "ip"),
                                                  int(q.get("port", MODBUS_PORT))))
        if u.path == "/api/auto":
            return self._run(auto_state)
        if u.path == "/api/artisan":
            return self._run(lambda: globals()["artisan_state"]())
        if u.path == "/api/diag":
            return self._run(lambda: diagnostics(q.get("ip") or None))
        if u.path == "/api/log":             # nút "Xuất nhật ký" — tải thẳng tệp .txt để khách gửi O Tesla
            try:
                text = log_report(q.get("ip") or None)
            except Exception as e:           # dựng báo cáo mà chết thì càng phải giao được tệp: gói lỗi vào tệp
                text = wlog.report(VERSION, [("Dựng báo cáo lỗi", ["%s: %s" % (type(e).__name__, e)])])
            return self._file(text.encode("utf-8"), wlog.filename())
        if u.path == "/api/tech/challenge":
            return self._run(tech_challenge)
        if u.path == "/api/pcwifi":
            return self._run(lambda: globals()["pcwifi_state"]())
        if u.path == "/api/wifi/scan":
            return self._run(lambda: globals()["wifi_scan"](q.get("ip", "")))
        if u.path == "/api/aset":            # tệp cài đặt Artisan cho module đang chọn — bấm là tải về
            try:
                ip = _check_ip(q.get("ip", ""), "ip")
                opts = {k: q[k] for k in list(otl_aset.CHOICES) + ["prefix"] if k in q}   # tuỳ chọn cá nhân hoá (lọc trong otl_aset)
                kind = q.get("kind") if q.get("kind") in otl_aset.TEMPLATES else MACH_OTL   # kiểu máy app dò ra
                data = otl_aset.make_aset(ip, int(q.get("port", MODBUS_PORT)), int(q.get("id", 1)),
                                          _base_dir(), opts, kind).encode("utf-8")
            except (UiError, ValueError, OSError) as e:
                return self._send(400, {"ok": False, "error": str(e)})
            return self._file(data, f"OTL-Artisan-{ip}.aset", "application/octet-stream")
        if u.path == "/api/wifi/key":          # lời gọi GET duy nhất trả về mật khẩu ⇒ đòi header riêng
            if self.headers.get("X-OTL") != "1":
                return self._send(403, {"ok": False, "error": "chặn"})
            return self._run(lambda: wifi_key(q.get("ssid", "")))
        if u.path in STATIC:
            fn, ctype = STATIC[u.path]
            for d in (_base_dir(), os.path.dirname(_base_dir()), os.path.dirname(os.path.dirname(_base_dir()))):   # macOS: PDF nằm ngoài thư mục app
                try:
                    with open(os.path.join(d, fn), "rb") as f:
                        return self._send(200, f.read(), ctype)
                except OSError:
                    continue
            return self._send(404, {"ok": False, "error": "không có"})
        self._send(404, {"ok": False, "error": "không có"})

    def do_POST(self):
        if not self._host_ok() or self.headers.get("X-OTL") != "1":
            return self._send(403, {"ok": False, "error": "chặn"})
        u = urlparse(self.path)
        if u.path == "/api/quit":
            self._send(200, {"ok": True})
            threading.Thread(target=self.server.shutdown, daemon=True).start()
            return
        routes = {"/api/apply": apply_settings, "/api/auto": auto_start, "/api/tech/unlock": tech_unlock,
                  "/api/wifi/remember": wifi_remember, "/api/wifi/forget": wifi_forget,
                  "/api/setup": setup_start, "/api/setup/key": setup_key, "/api/artisan": artisan_connect,
                  "/api/tech/at": tech_at, "/api/tech/read": tech_read, "/api/tech/uart": tech_uart}
        if u.path not in routes:
            return self._send(404, {"ok": False, "error": "không có"})
        try:
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
        except (ValueError, json.JSONDecodeError):
            return self._send(400, {"ok": False, "error": "JSON hỏng"})
        fn = globals()[routes[u.path].__name__]  # tra lúc gọi: chế độ demo thay hàm
        return self._run(lambda: fn(body))


def _open_page(url):
    """Ưu tiên Chrome (quy ước của chủ máy); không có thì trình duyệt mặc định (Edge / Safari)."""
    try:
        if sys.platform == "darwin":
            if subprocess.run(["open", "-a", "Google Chrome", url], capture_output=True).returncode == 0:
                return
        else:
            chrome = next((p for p in WIN_CHROME if os.path.exists(p)), None)
            if chrome:
                subprocess.Popen([chrome, url])
                return
    except OSError:
        pass
    webbrowser.open(url)


def _idle_watch(server):
    while True:
        time.sleep(5)
        if time.time() - _last_ping > IDLE_EXIT_SEC and not _auto["running"]:   # đang dò dở thì không tắt
            server.shutdown()
            return


# ── Chế độ demo: số liệu giả để chụp ảnh hướng dẫn khách ─────────────────────
DEMO_MOD = {"ip": "192.168.1.50", "mac": "02:00:00:00:00:50", "via": "udp", "key": "m1"}
DEMO_READ = {"kind": MACH_OTL, "id": 1, "bt": 187.4, "et": 214.9}
DEMO_INFO = {"ver": "1.0", "mode": "STA", "netp": "TCP,Server,8899,10.10.100.100", "wan_mode": "DHCP",
             "wan_ip": "192.168.1.50", "wan_mask": "255.255.255.0", "wan_gw": "192.168.1.1", "lan_ip": "10.10.100.254",
             "uart": "9600,8,1,None,NFC", "sta_ssid": "Coffee-Shop", "sta_auth": "WPA2PSK",
             "ap_ssid": "OTL Roaster", "ap_auth": "OPEN", "tmode": "Modbus", "link": "Coffee-Shop"}


def _demo_auto(ip, mac):
    _auto.update(running=True, log=[], result=None, t0=time.time())
    for code, params, wait in (("check", {"baud": 9600}, 1), ("no_reply", {"baud": 9600}, 0.5),
                               ("try", {"baud": 57600}, 3), ("found", {"baud": 57600, "id": 1}, 0)):
        _log(code, **params)
        time.sleep(wait)
    DEMO_INFO["uart"] = "57600,8,1,None,NFC"
    _done(True, ip=ip, port=MODBUS_PORT, baud=57600, changed=True, **DEMO_READ)
    _auto["running"] = False


def _demo_setup(ssid):
    _auto.update(running=True, log=[], result=None, t0=time.time(), ap=None, need=None)
    for code, params, wait in (("pc_join", {"ssid": "…72F0", "factory": True}, 1.5), ("find", {}, 1), ("std", {"items": "tmode,netp"}, 2),
                               ("check", {"baud": 115200}, 1), ("no_reply", {"baud": 115200}, .4), ("try", {"baud": 57600}, 2.5),
                               ("found", {"baud": 57600, "id": 1}, .6), ("ap_name", {"ssid": "OTL Roaster"}, 1.5),
                               ("pc_join", {"ssid": "OTL Roaster", "factory": False}, 1.5), ("sta", {"ssid": "Coffee-Shop"}, 2),
                               ("pc_back", {"ssid": "Coffee-Shop"}, 1.5), ("find_shop", {"ssid": "Coffee-Shop"}, 2.5),
                               ("found", {"baud": 57600, "id": 1}, 0)):
        _log(code, **params)
        time.sleep(wait)
    DEMO_INFO["uart"] = "57600,8,1,None,NFC"
    _done(True, ip="192.168.1.50", port=MODBUS_PORT, baud=57600, mode="STA", ssid="Coffee-Shop", changed=True, **DEMO_READ)
    _auto["running"] = False


def _use_demo():
    global scan, module_info, modbus_bt_et, apply_settings, auto_fix, diagnostics, scan_udp, wifi_scan, setup_run, pcwifi_state
    global log_report, probe, artisan_state, artisan_connect
    def artisan_state():                # def (không lambda): do_POST tra hàm theo __name__
        return {"can": True, "why": None, "running": True, "sampling": False, "tcp": False,
                "host": "", "port": 502, "exe": True}

    def artisan_connect(req):
        return {"ip": req.get("ip"), "port": int(req.get("port", MODBUS_PORT)), "restarted": True, "opened": True}
    scan_udp = lambda wait=1.5: [dict(DEMO_MOD)]
    module_info = lambda ip: dict(DEMO_INFO)
    def modbus_bt_et(ip, port=MODBUS_PORT):     # demo: 9600 lệch máy rang, tự dò sang 57600 mới trả lời
        if not DEMO_INFO["uart"].startswith("57600"):
            raise UiError("modbus_timeout", ip=ip, port=port)
        return dict(DEMO_READ)
    apply_settings = lambda req: {"results": [[c, "+ok"] for c in ("AT+WANN",)], "restarted": True}
    auto_fix = _demo_auto
    setup_run = _demo_setup
    _demo_seen = {"n": 0}

    def pcwifi_state():                 # lần dò đầu: chưa có module trên mạng, thấy wifi gốc của module
        return {"current": "Coffee-Shop", "modules": [{"ssid": "USR-XXXX_72F0", "label": "…72F0", "signal": 96, "factory": True}]}

    def scan(wait=1.5):
        _demo_seen["n"] += 1
        time.sleep(1.2)
        return [] if _demo_seen["n"] == 1 and "--demo-new" in sys.argv else [dict(DEMO_MOD)]
    wifi_scan = lambda ip: {"networks": [
        {"ssid": "Coffee-Shop", "signal": 92, "ch": 6, "secure": True, "saved": True, "pc": True},
        {"ssid": "Coffee-Shop-5G", "signal": 71, "ch": 11, "secure": True, "saved": False, "pc": True},
        {"ssid": "Guest", "signal": 54, "ch": 1, "secure": False, "saved": False, "pc": False},
        {"ssid": "Neighbor", "signal": 23, "ch": 3, "secure": True, "saved": False, "pc": False}]}
    probe = lambda ip, port=MODBUS_PORT, ids=PROBE_IDS, timeout=PROBE_TIMEOUT: dict(DEMO_READ)
    diagnostics = lambda ip=None: {"text": "OTL WiFi Link (demo)\nModules (UDP): 192.168.1.50 02:00:00:00:00:50"}
    log_report = lambda ip=None: wlog.report(VERSION, [("Chế độ demo", ["Số liệu giả — chụp ảnh hướng dẫn."])])


def main():
    if "--sign" in sys.argv:
        print(sign_code(sys.argv[sys.argv.index("--sign") + 1]))
        return
    if "--demo" in sys.argv:
        _use_demo()
    port = int(sys.argv[sys.argv.index("--port") + 1]) if "--port" in sys.argv else 0
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    wlog.log("start", ver=VERSION, args=" ".join(a for a in sys.argv[1:] if not a.isdigit()) or "(không cờ nào)")
    url = f"http://127.0.0.1:{server.server_address[1]}/"
    print("OTL WiFi Link:", url, flush=True)
    threading.Thread(target=_idle_watch, args=(server,), daemon=True).start()
    if "--no-browser" not in sys.argv:          # --no-browser: dùng cho bài kiểm, không bật cửa sổ
        _open_page(url)
    server.serve_forever()


if __name__ == "__main__":
    main()
