# -*- coding: utf-8 -*-
"""OTL WiFi Link — nối Artisan ĐANG CÀI SẴN trên máy (Windows) sang module wifi, GIỮ NGUYÊN mọi cài đặt khác.

Làm đúng việc O Tesla làm tay trên máy 15 kg ngày 29/11/2026:
  1. Artisan chưa bấm ON (chưa lấy mẫu) thì đóng êm — Artisan tự lưu cài đặt lúc thoát, nên phải chờ nó thoát hẳn
     rồi mới ghi, ghi trước thì Artisan ghi đè lại.
  2. Chỉ đổi 3 khoá [Modbus]: type = 3 (TCP), host = IP module, port = cổng module. Kênh đọc, nút, đường cong… giữ nguyên.
  3. Mở lại Artisan. Người dùng chỉ còn bấm ON.

Artisan lưu cài đặt bằng QSettings: Windows = HKCU\\Software\\artisan-scope\\Artisan, mỗi nhóm .aset là một khoá con.
Artisan 4/5 chỉ ghi khoá KHÁC mặc định ⇒ thiếu khoá "type" nghĩa là type = 0 (Serial RTU).
Artisan chưa từng dùng Modbus (thiết bị đọc nhiệt không phải Modbus) ⇒ không đủ kênh đọc, phải nạp tệp .aset đầy đủ
— hàm noi() từ chối bằng mã "art_none" để trang chỉ sang nút tải tệp .aset.
"""
import os
import re
import subprocess
import sys
import time

KEY = r"Software\artisan-scope\Artisan"
MODBUS_DEVICE = 29                 # Device\id của Artisan cho thiết bị "MODBUS"
TCP_TYPE = 3                       # [Modbus] type: 0 Serial RTU · 1 Serial ASCII · 2 Serial Binary · 3 TCP · 4 UDP
CLOSE_WAIT = 20                    # giây chờ Artisan thoát sau lệnh đóng êm
NO_WINDOW = 0x08000000             # CREATE_NO_WINDOW — lệnh phụ không nháy cửa sổ đen


class LoiArtisan(Exception):
    def __init__(self, code):
        super().__init__(code)
        self.code = code


def _run(args, timeout=15):
    return subprocess.run(args, capture_output=True, text=True, timeout=timeout,
                          creationflags=NO_WINDOW if sys.platform == "win32" else 0)


def _reg_values(sub):
    """Mọi giá trị của một khoá con Artisan → dict; khoá không có → None."""
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, KEY + ("\\" + sub if sub else "")) as k:
            out, i = {}, 0
            while True:
                try:
                    name, val, _ = winreg.EnumValue(k, i)
                except OSError:
                    return out
                out[name] = val
                i += 1
    except OSError:
        return None


def _as_int(v, default):
    try:
        return int(str(v).strip())
    except (TypeError, ValueError):
        return default


def artisan_pids():
    r = _run(["tasklist", "/FI", "IMAGENAME eq artisan.exe", "/FO", "CSV", "/NH"])
    pids = []
    for line in r.stdout.splitlines():
        m = re.match(r'"artisan\.exe","(\d+)"', line.strip(), re.I)
        if m:
            pids.append(int(m.group(1)))
    return pids


def _tcp_dang_noi(pids, port):
    """Artisan đang giữ kết nối TCP tới cổng Modbus ⇒ đang lấy mẫu qua mạng."""
    r = _run(["netstat", "-ano", "-p", "tcp"])
    for line in r.stdout.splitlines():
        p = line.split()
        if len(p) >= 5 and p[3].upper() == "ESTABLISHED" and p[2].rsplit(":", 1)[-1] == str(port) \
                and _as_int(p[4], -1) in pids:
            return True
    return False


def _com_bi_giu(com):
    """Mở thử cổng COM: bị từ chối (lỗi 5) = có chương trình đang giữ — Artisan đang lấy mẫu qua cáp."""
    if not com or not re.fullmatch(r"COM\d+", com.upper()):
        return False
    import ctypes
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateFileW.restype = ctypes.c_void_p
    h = k32.CreateFileW("\\\\.\\" + com.upper(), 0xC0000000, 0, None, 3, 0, None)
    if h in (None, ctypes.c_void_p(-1).value):
        return ctypes.get_last_error() == 5
    k32.CloseHandle(ctypes.c_void_p(h))
    return False


def _exe():
    """Đường dẫn artisan.exe: theo đăng ký đuôi .aset của Windows, không có thì thư mục cài mặc định."""
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, r"Artisan.Settings\shell\open\command") as k:
            m = re.match(r'\s*"([^"]+\.exe)"', winreg.QueryValue(k, None) or "", re.I)
            if m and os.path.isfile(m.group(1)):
                return m.group(1)
    except OSError:
        pass
    for base in (os.environ.get("ProgramFiles", r"C:\Program Files"), os.environ.get("ProgramFiles(x86)", "")):
        p = os.path.join(base, "Artisan", "artisan.exe")
        if base and os.path.isfile(p):
            return p
    return None


def trang_thai():
    """Tình trạng Artisan trên máy này — trang dùng để bật / tắt nút "Nối Artisan"."""
    if sys.platform != "win32":
        return {"can": False, "why": "os"}
    dev = _reg_values("Device")
    mb = _reg_values("Modbus")
    if dev is None and mb is None:
        return {"can": False, "why": "none"}
    mb = mb or {}
    typ = _as_int(mb.get("type"), 0)
    port = _as_int(mb.get("port"), 502)
    pids = artisan_pids()
    if pids:
        dang = _tcp_dang_noi(pids, port) if typ in (3, 4) else _com_bi_giu(str(mb.get("comport") or ""))
    else:
        dang = False
    modbus = _as_int((dev or {}).get("id"), -1) == MODBUS_DEVICE
    return {"can": modbus, "why": None if modbus else "none", "running": bool(pids), "sampling": dang,
            "tcp": typ == TCP_TYPE, "host": str(mb.get("host") or ""), "port": port, "exe": bool(_exe())}


def _dong_em(timeout=CLOSE_WAIT):
    """Đóng Artisan như bấm nút X (không ép) — Artisan tự lưu cài đặt rồi thoát. Hết giờ vẫn chạy ⇒ False."""
    _run(["taskkill", "/IM", "artisan.exe"])
    end = time.time() + timeout
    while time.time() < end:
        if not artisan_pids():
            return True
        time.sleep(0.5)
    return False


def _ghi(ip, port):
    import winreg
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, KEY + r"\Modbus", 0, winreg.KEY_SET_VALUE) as k:
        winreg.SetValueEx(k, "type", 0, winreg.REG_DWORD, TCP_TYPE)
        winreg.SetValueEx(k, "host", 0, winreg.REG_SZ, ip)
        winreg.SetValueEx(k, "port", 0, winreg.REG_DWORD, int(port))


def noi(ip, port):
    """Trỏ Artisan sang module wifi. Mã lỗi: art_os · art_none (dùng tệp .aset) · art_on (đang ON) · art_busy (không đóng)."""
    st = trang_thai()
    if st.get("why") == "os":
        raise LoiArtisan("art_os")
    if not st["can"]:
        raise LoiArtisan("art_none")
    if st["sampling"]:
        raise LoiArtisan("art_on")
    dang_mo = st["running"]
    if dang_mo and not _dong_em():
        raise LoiArtisan("art_busy")
    _ghi(ip, port)
    exe = _exe()
    if exe:
        subprocess.Popen([exe], cwd=os.path.dirname(exe), close_fds=True,
                         creationflags=0x00000008 | 0x00000200)   # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    return {"ip": ip, "port": int(port), "restarted": dang_mo, "opened": bool(exe)}
