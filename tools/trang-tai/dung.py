# -*- coding: utf-8 -*-
"""Dựng thư mục trang tải (bản đẩy lên GitHub Pages) từ mã nguồn trong repo.

    python tools/trang-tai/dung.py <thu-muc-ra> [--zip <tep.zip>] [--zip-wifi <tep.zip>] [--anh <anh.jpg>]

Hai gói: nút class="tai" = bản cắm dây, nút class="tai2" = OTL WiFi Link (tab QUA WIFI).

Vì sao cần script này: repo giữ MÃ NGUỒN, không giữ gói .zip 8 MB và ảnh máy (ảnh thuộc F:\\Kho-anh).
Thư mục dựng ra mới là thứ `git push` lên repo PUBLIC `TCL-DA/otl-artisan-connector`.
Ảnh và gói .zip đã có sẵn trong thư mục ra thì không cần truyền lại.
"""
import argparse
import io
import os
import re
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.dirname(HERE)

# Mã nguồn trang: chép thẳng
NGUON = ("index.html", "app.css", "do-web.js", "test-do-web.mjs", "test-trang.py", "README.md")
# Tệp mẫu .aset: đổi tên khi xuất bản, vì trang gọi chúng bằng tên "mau-<mã máy>.aset"
MAU = [(os.path.join(TOOLS, "otl_artisan_3kg_frecon.aset"), "mau-3kg-frecon.aset"),
       (os.path.join(TOOLS, "otl_artisan_1kg_bus.aset"), "mau-1kg-bus.aset"),
       (os.path.join(TOOLS, "otl_artisan_auto_board.aset"), "mau-auto-board.aset")]
ANH = "may-rang.jpg"


def ten_goi(thu_muc, lop="tai"):
    """Tên tệp .zip ĐỌC TỪ CHÍNH TRANG (thuộc tính href của nút tải có class `lop`).

    Ghi cứng tên tệp ở đây thì mỗi lần lên bản mới lại phải sửa hai chỗ, quên một chỗ là khách bấm
    nút tải ra trang 404 mà script vẫn báo xong.
    """
    html = io.open(os.path.join(thu_muc, "index.html"), encoding="utf-8").read()
    m = re.search(r'class="%s"[^>]*?\shref="([^"]+\.zip)"' % lop, html)
    if not m:
        raise SystemExit("index.html không có nút tải class=%r trỏ tới tệp .zip nào" % lop)
    return m.group(1)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("ra", help="thư mục đích (bản sao git của repo trang)")
    ap.add_argument("--zip", help="gói .zip giao khách, nếu chưa có trong thư mục đích")
    ap.add_argument("--zip-wifi", help="gói OTL WiFi Link .zip, nếu chưa có trong thư mục đích")
    ap.add_argument("--anh", help="ảnh máy rang .jpg, nếu chưa có trong thư mục đích")
    a = ap.parse_args()

    os.makedirs(a.ra, exist_ok=True)
    for ten in NGUON:
        shutil.copy2(os.path.join(HERE, ten), os.path.join(a.ra, ten))
        print("chép", ten)
    for goc, ten in MAU:
        shutil.copy2(goc, os.path.join(a.ra, ten))
        print("chép", ten, "<-", os.path.basename(goc))

    goi = ten_goi(a.ra)
    goi_wifi = ten_goi(a.ra, "tai2")
    if a.anh:
        shutil.copy2(a.anh, os.path.join(a.ra, ANH))
    if a.zip:
        shutil.copy2(a.zip, os.path.join(a.ra, goi))
    if a.zip_wifi:
        shutil.copy2(a.zip_wifi, os.path.join(a.ra, goi_wifi))

    thieu = [t for t in (ANH, goi, goi_wifi) if not os.path.exists(os.path.join(a.ra, t))]
    if thieu:
        print("CHƯA XONG — còn thiếu:", ", ".join(thieu), file=sys.stderr)
        print("Truyền thêm --anh / --zip / --zip-wifi rồi chạy lại.", file=sys.stderr)
        return 1
    # Mã kiểm công bố trên trang phải khớp gói thật — lệch là khách tưởng tệp bị tráo.
    import hashlib
    html = io.open(os.path.join(a.ra, "index.html"), encoding="utf-8").read()
    for ten, ma_id in ((goi, "sha"), (goi_wifi, "sha-wifi")):
        m = re.search(r'id="%s">([0-9A-F]{64})<' % ma_id, html)
        that = hashlib.sha256(open(os.path.join(a.ra, ten), "rb").read()).hexdigest().upper()
        if not m or m.group(1) != that:
            print("DỪNG — mã kiểm #%s trên trang KHÁC %s (%s)" % (ma_id, ten, that), file=sys.stderr)
            return 3

    # Tệp mẫu .aset đi lên web công khai: không được còn dấu vết máy khách nào.
    for _, ten in MAU:
        noi_dung = open(os.path.join(a.ra, ten), encoding="utf-8").read().lower()
        for xau in ("daknong", "c:/users", "c:\\users", "@gmail"):
            if xau in noi_dung:
                print("DỪNG — %s còn chứa %r, không được xuất bản." % (ten, xau), file=sys.stderr)
                return 2

    print("xong:", os.path.abspath(a.ra))
    return 0


if __name__ == "__main__":
    sys.exit(main())
