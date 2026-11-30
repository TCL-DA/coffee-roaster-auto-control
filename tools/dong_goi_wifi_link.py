"""Đóng gói OTL WiFi Link thành bộ giao khách (Windows exe + bản macOS + 2 tệp PDF) trong một lệnh.

    python tools/dong_goi_wifi_link.py                 # dựng exe rồi đóng zip
    python tools/dong_goi_wifi_link.py --khong-build   # chỉ đóng zip từ exe đã dựng sẵn

Bản v1.0–v1.4 đóng bằng tay nên mỗi lần lại sót tệp. Danh sách tệp dưới đây là NGUỒN DUY NHẤT: thêm tệp mới vào
app thì sửa ở đây, và script tự đối chiếu với tệp .spec của PyInstaller để hai bên không lệch nhau.

⛔ Đóng exe đang chạy thì PyInstaller báo WinError 5 — tắt app trước khi chạy script này.
"""
import argparse
import io
import os
import re
import shutil
import subprocess
import sys
import time
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
PHAT_HANH = r"F:\Project\112_Quanly\122_Manual_AI\otl-wifi-link\phat-hanh"
PDF_DIR = os.path.dirname(PHAT_HANH)

# Bản macOS chạy thẳng mã nguồn (python3 -I) nên phải chép ĐỦ mã; thiếu một tệp là app chết lúc khởi động.
APP_FILES = ["otl_wifi_link.py", "otl_wifi_link.html", "otl_wifi_link.css", "otl_wifi_link_te.css", "otl_wifi_link.js",
             "otl_wifi_i18n.js", "otl_wifi_motion.js", "otl_wifi_guide.js",
             "otl_aset.py", "otl_artisan_template.aset", "otl_artisan_bus.aset",
             "otl_artisan_esp32.aset",
             "otl_wifi_vault.py", "otl_wifi_log.py", "otl_wifi_artisan.py", "ed25519_tiny.py"]
PDFS = [("Huong-dan_User-guide.pdf", "Huong-dan_User-guide_v%s.pdf"),
        ("Guide-utilisateur.pdf", "Guide-utilisateur_v%s.pdf")]


def version():
    text = io.open(os.path.join(HERE, "otl_wifi_link.py"), encoding="utf-8").read()
    return re.search(r'^VERSION = "([^"]+)"', text, re.M).group(1)


def check_spec():
    """Tệp .spec và danh sách trên phải khớp — lệch nhau thì exe thiếu tệp mà chỉ khách mới phát hiện ra."""
    spec = io.open(os.path.join(HERE, "OTL WiFi Link.spec"), encoding="utf-8").read()
    missing = [f for f in APP_FILES
               if f.endswith((".html", ".css", ".js", ".aset")) and "('%s'" % f not in spec]
    if missing:
        raise SystemExit("Tệp .spec thiếu: " + ", ".join(missing))
    for mod in ("otl_aset", "otl_wifi_vault", "otl_wifi_log", "otl_wifi_artisan", "ed25519_tiny"):
        if "'%s'" % mod not in spec:
            raise SystemExit("Tệp .spec thiếu hiddenimport: " + mod)


def check_files():
    missing = [f for f in APP_FILES if not os.path.exists(os.path.join(HERE, f))]
    if missing:
        raise SystemExit("Thiếu tệp nguồn: " + ", ".join(missing))


def build_exe():
    exe = os.path.join(HERE, "dist", "OTL WiFi Link.exe")
    if os.path.exists(exe):
        try:
            os.remove(exe)              # PyInstaller không ghi đè được exe đang chạy — báo sớm cho dễ hiểu
        except OSError as e:
            raise SystemExit("Không xoá được exe cũ (app đang chạy?): %s" % e)
    r = subprocess.run([sys.executable, "-m", "PyInstaller", "--noconfirm", "OTL WiFi Link.spec"],
                       cwd=HERE, capture_output=True, text=True)
    if r.returncode or not os.path.exists(exe):
        raise SystemExit("Dựng exe hỏng:\n" + (r.stderr or r.stdout)[-2500:])
    return exe


def _write_exec(z, src, arc):
    """Chép tệp vào gói KÈM quyền chạy (rwxr-xr-x).

    Windows không có bit "chạy được" nên zipfile.write() ghi quyền 666; giải nén trên Mac thì .command mất
    quyền chạy ⇒ bấm đúp mở bằng TextEdit chứ không chạy app. Phải tự đặt quyền vào external_attr.
    (Lỗi này có trong gói v1.0–v1.5 đóng tay; sửa 28/10/2026.)
    """
    info = zipfile.ZipInfo(arc, date_time=time.localtime(os.path.getmtime(src))[:6])
    info.external_attr = (0o100755 << 16)
    info.create_system = 3                  # 3 = Unix: Mac mới đọc phần quyền
    info.compress_type = zipfile.ZIP_DEFLATED
    with io.open(src, "rb") as f:
        z.writestr(info, f.read())


def pack(ver, exe):
    root = "OTL-WiFi-Link-v%s" % ver
    out = os.path.join(PHAT_HANH, root + ".zip")
    os.makedirs(PHAT_HANH, exist_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.write(exe, "%s/Windows/OTL WiFi Link.exe" % root)
        _write_exec(z, os.path.join(HERE, "OTL WiFi Link.command"), "%s/macOS/OTL WiFi Link.command" % root)
        for f in APP_FILES:
            z.write(os.path.join(HERE, f), "%s/macOS/app/%s" % (root, f))
        for src, _ in PDFS:
            p = os.path.join(PDF_DIR, src)
            if os.path.exists(p):
                z.write(p, "%s/%s" % (root, src))
            else:
                print("  ! chưa có PDF:", src)
    return out


def pack_mac(ver):
    """Gói RIÊNG cho Mac — không kèm exe Windows (12,8 MB thừa khi gửi qua AnyDesk / Zalo).

    PHẢI gửi dạng .zip chứ không gửi thư mục rời: chép thẳng từ Windows (AnyDesk, Drive, USB) thì tệp
    .command mất quyền chạy, bấm đúp trên Mac mở ra TextEdit. Quyền nằm trong zip mới sống sót.
    """
    root = "OTL-WiFi-Link-v%s-macOS" % ver
    out = os.path.join(PHAT_HANH, root + ".zip")
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        _write_exec(z, os.path.join(HERE, "OTL WiFi Link.command"), "%s/OTL WiFi Link.command" % root)
        for f in APP_FILES:
            z.write(os.path.join(HERE, f), "%s/app/%s" % (root, f))
        for src, _ in PDFS:
            pdf = os.path.join(PDF_DIR, src)
            if os.path.exists(pdf):
                z.write(pdf, "%s/%s" % (root, src))
        for extra in ("DOC-TRUOC-KHI-CHAY.txt", "OTL-06-Auto-ESP32-WiFi.aset"):
            src = os.path.join(PHAT_HANH, root, extra)
            if os.path.exists(src):
                z.write(src, "%s/%s" % (root, extra))
            else:
                print("  ! gói Mac thiếu:", extra)
    return out


def copy_pdfs(ver):
    """Chép PDF kèm số bản vào thư mục phát hành — khách hỏi "bản nào" là tra được ngay."""
    for src, fmt in PDFS:
        p = os.path.join(PDF_DIR, src)
        if os.path.exists(p):
            shutil.copy2(p, os.path.join(PHAT_HANH, fmt % ver))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--khong-build", action="store_true", help="dùng exe đã dựng sẵn trong dist/")
    a = ap.parse_args()
    ver = version()
    print("OTL WiFi Link v%s" % ver)
    check_files()
    check_spec()
    exe = os.path.join(HERE, "dist", "OTL WiFi Link.exe")
    if not a.khong_build:
        exe = build_exe()
    elif not os.path.exists(exe):
        raise SystemExit("Chưa có dist/OTL WiFi Link.exe — bỏ cờ --khong-build đi.")
    copy_pdfs(ver)
    out = pack(ver, exe)
    print("Xong:", out, "(%.1f MB)" % (os.path.getsize(out) / 1e6))
    mac = pack_mac(ver)
    print("Xong:", mac, "(%.1f MB)" % (os.path.getsize(mac) / 1e6))


if __name__ == "__main__":
    main()
