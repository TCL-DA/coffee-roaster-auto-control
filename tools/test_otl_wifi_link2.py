"""Kiểm phần thêm ở bản 1.5: hai dòng module wifi, hai kiểu máy rang, tệp nhật ký gửi O Tesla.

    python -m pytest tools/test_otl_wifi_link2.py -q

Không đụng phần cứng: mọi lần đọc Modbus / gửi UDP đều thay bằng hàm giả.
"""
import io
import os
import re
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import otl_aset  # noqa: E402
import otl_wifi_link as app  # noqa: E402
import otl_wifi_log as wlog  # noqa: E402
import otl_wifi_vault as vault  # noqa: E402


@pytest.fixture(autouse=True)
def _clean_log():
    wlog.clear()
    yield
    wlog.clear()


# ── Nhật ký: luật số 1 là KHÔNG để lọt mật khẩu wifi ─────────────────────────
@pytest.mark.parametrize("line, secret", [
    ("AT+WSKEY=WPA2PSK,AES,MatKhauQuanCaPhe", "MatKhauQuanCaPhe"),
    ("AT+WAKEY=WPA2PSK,AES,0936198938", "0936198938"),
    ('{"ssid": "Shop", "key": "bimat12345"}', "bimat12345"),
    ("/api/wifi/remember?ssid=Shop&key=bimat12345", "bimat12345"),
    ("password=Suppa$ecret", "Suppa$ecret"),
])
def test_log_never_keeps_a_wifi_password(line, secret):
    assert secret not in wlog.hide(line)
    assert "***" in wlog.hide(line)


def test_log_keeps_the_parts_needed_for_debugging():
    """Che mật khẩu nhưng phải giữ tên lệnh và kiểu mã hoá, không thì nhật ký vô dụng."""
    out = wlog.hide("AT+WSKEY=WPA2PSK,AES,bimat12345")
    assert out.startswith("AT+WSKEY=WPA2PSK,AES,")


def test_log_hides_password_passed_through_log_params():
    wlog.log("at.cmd", cmd="AT+WSKEY=WPA2PSK,AES,bimat12345")
    assert "bimat12345" not in wlog.report("1.5", [])


def test_log_ring_buffer_keeps_newest_and_says_it_dropped_the_rest():
    for i in range(wlog.LIMIT + 50):
        wlog.log("fill", n=i)
    text = wlog.report("1.5", [])
    assert "đã bỏ bớt phần đầu" in text
    assert "n=%d" % (wlog.LIMIT + 49) in text          # việc mới nhất phải còn


def test_log_report_marks_an_empty_section_instead_of_leaving_it_blank():
    """Khối trống làm người đọc tưởng là bình thường — phải ghi rõ là không có số liệu."""
    assert "không có số liệu" in wlog.report("1.5", [("Máy tính", [])])


def test_log_report_still_comes_out_when_the_scan_fails(monkeypatch):
    """Khách bấm xuất nhật ký đúng lúc mạng hỏng — vẫn phải ra tệp, vì đó mới là lúc cần tệp nhất."""
    monkeypatch.setattr(app, "scan_udp", lambda wait=1.5: (_ for _ in ()).throw(OSError("mạng chết")))
    text = app.log_report()
    assert "Dò lỗi" in text and "mạng chết" in text


# ── Hai dòng module: chuỗi dò nào moi được module ra thì phải ghi lại ────────
class _FakeSock:
    """Ổ cắm UDP giả: chỉ module nào nhận đúng `answers_to` mới trả lời."""

    def __init__(self, answers_to, ip="192.168.1.50", mac="D4AD20D972F1"):
        self.answers_to, self.ip, self.mac = answers_to, ip, mac
        self.sent, self._queue = [], []

    def setsockopt(self, *a):
        pass

    def settimeout(self, *a):
        pass

    def bind(self, *a):
        pass

    def close(self):
        pass

    def sendto(self, data, addr):
        self.sent.append((data, addr[0]))
        if data == self.answers_to:
            self._queue.append((("%s,%s,mid" % (self.ip, self.mac)).encode(), (self.ip, 48899)))

    def recvfrom(self, n):
        if not self._queue:
            raise __import__("socket").timeout()
        return self._queue.pop(0)


def _scan_with(monkeypatch, answers_to):
    sock = _FakeSock(answers_to)
    monkeypatch.setattr(app.socket, "socket", lambda *a, **k: sock)
    monkeypatch.setattr(app, "_arp_macs", lambda: {})
    monkeypatch.setattr(app, "_local_broadcasts", lambda: ["192.168.1.255"])
    return sock, app.scan_udp(1.0)


@pytest.mark.parametrize("vendor", app.VENDORS)
def test_scan_finds_a_module_of_either_vendor(monkeypatch, vendor):
    sock, found = _scan_with(monkeypatch, vendor["key"])
    assert [m["ip"] for m in found] == ["192.168.1.50"]
    assert found[0]["key"] == vendor["id"], "phải ghi lại chuỗi dò nào có tác dụng"


def test_scan_stops_at_the_first_keyword_that_works(monkeypatch):
    """Máy đã giao khách đều là dòng m1 — tìm ra bằng chuỗi m1 thì đừng bắn tiếp cho chậm."""
    sock, found = _scan_with(monkeypatch, app.VENDORS[0]["key"])
    assert found and {d for d, _ip in sock.sent} == {app.VENDORS[0]["key"]}


def test_scan_tries_the_second_keyword_when_the_first_finds_nothing(monkeypatch):
    sock, found = _scan_with(monkeypatch, b"khong-ai-dung-chuoi-nay")
    assert not found
    assert {d for d, _ip in sock.sent} == {v["key"] for v in app.VENDORS}


def test_scan_learns_the_mac_prefix_so_later_scans_can_aim_straight_at_it(monkeypatch):
    app.MODULE_OUIS.discard("AA:BB:CC")
    sock = _FakeSock(app.VENDORS[0]["key"], mac="AABBCCDDEEFF")
    monkeypatch.setattr(app.socket, "socket", lambda *a, **k: sock)
    monkeypatch.setattr(app, "_arp_macs", lambda: {})
    monkeypatch.setattr(app, "_local_broadcasts", lambda: ["192.168.1.255"])
    app.scan_udp(1.0)
    assert "AA:BB:CC" in app.MODULE_OUIS


# ── Tên wifi gốc của cả hai dòng đều phải nhận ra và đều phải giấu tên hãng ──
@pytest.mark.parametrize("ssid", ["USR-DR404_72F0", "RS485 TO WIFI/ETH_72F0", "RS485_TO_WIFI-ETH_72F0"])
def test_factory_wifi_of_both_vendors_is_recognised(ssid):
    assert app._is_factory_ap(ssid)
    assert vault.is_module_ap(ssid), "máy tính phải chịu nối vào wifi gốc này thì mới cài được module"


@pytest.mark.parametrize("ssid", ["USR-DR404_72F0", "RS485 TO WIFI/ETH_72F0"])
def test_factory_wifi_name_is_never_shown_in_full(ssid):
    """Tệp giao khách không được mang tên đối tác — trang chỉ hiện 4 ký tự cuối."""
    assert app._ap_label(ssid) == "…72F0"


def test_our_own_wifi_name_is_shown_in_full():
    assert app._ap_label("OTL Roaster") == "OTL Roaster"


@pytest.mark.parametrize("ssid", ["USR-DR404_72F0", "RS485 TO WIFI/ETH_72F0"])
def test_factory_wifi_name_counts_as_off_standard(ssid):
    info = {"tmode": "modbus", "netp": "TCP,server,8899,10.10.100.100", "uart": "9600,8,1,None,NFC",
            "mode": "AP", "ap_ssid": ssid}
    assert "ap_name" in app.std_issues(info)


def test_our_own_wifi_name_is_already_standard():
    info = {"tmode": "modbus", "netp": "TCP,server,8899,10.10.100.100", "uart": "9600,8,1,None,NFC",
            "mode": "AP", "ap_ssid": "OTL Roaster"}
    assert app.std_issues(info) == []


# ── Hai kiểu máy rang: nhận đúng kiểu thì mới sinh đúng tệp .aset ────────────
class _FakeConn:
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _probe_with(monkeypatch, table):
    """`table` tra (slave, ô, số ô) → list giá trị, None = hết giờ, "exc" = máy báo lỗi ô."""
    monkeypatch.setattr(app.socket, "create_connection", lambda *a, **k: _FakeConn())

    def fake(sock, uid, addr, count, timeout):
        v = table.get((uid, addr, count))
        if v == "exc":
            raise app.UiError("modbus_exc", exc=2)
        return v

    monkeypatch.setattr(app, "_modbus_req", fake)
    return app.probe("192.168.1.50")


def test_probe_recognises_the_otl_control_board(monkeypatch):
    r = _probe_with(monkeypatch, {(1, 0, 2): [1874, 2149]})
    assert r["kind"] == app.MACH_OTL and r["id"] == 1 and r["bt"] == 187.4 and r["et"] == 214.9


def test_probe_recognises_the_1kg_machine_read_straight_off_the_rs485_bus(monkeypatch):
    """Máy 1 kg không có board: BT ở slave 1 ô 4096, ET ở slave 2 ô 4096."""
    r = _probe_with(monkeypatch, {(1, app.BUS_REG, 1): [1874], (2, app.BUS_REG, 1): [2149]})
    assert r["kind"] == app.MACH_BUS and r["bt"] == 187.4 and r["et"] == 214.9


def test_probe_does_not_mistake_a_temperature_controller_for_a_control_board(monkeypatch):
    """Bộ đo nhiệt rời trả lời cả ô 0 nhưng ra số vô lý — chọn nhầm kiểu là sinh sai tệp .aset."""
    r = _probe_with(monkeypatch, {(1, 0, 2): [30000, -9999],
                                  (1, app.BUS_REG, 1): [1874], (2, app.BUS_REG, 1): [2149]})
    assert r["kind"] == app.MACH_BUS and not r.get("odd")


def test_probe_needs_both_slaves_before_calling_it_a_bus_machine(monkeypatch):
    """Chỉ một trong hai bộ đo trả lời thì chưa đủ kết luận — không được đoán bừa."""
    assert _probe_with(monkeypatch, {(1, app.BUS_REG, 1): [1874]}) is None


def test_probe_reports_a_working_link_with_odd_readings_instead_of_no_machine(monkeypatch):
    """Đầu dò nhiệt tuột thì bộ đo trả số báo lỗi. Báo "không thấy máy" là sai: app sẽ đi dò lại tốc độ vô ích."""
    r = _probe_with(monkeypatch, {(1, 0, 2): [32767, 32767]})
    assert r is not None and r["odd"] and r["kind"] == app.MACH_OTL


def test_probe_says_nothing_found_when_the_machine_never_answers(monkeypatch):
    assert _probe_with(monkeypatch, {}) is None


def test_probe_keeps_trying_other_ids_when_one_rejects_the_register(monkeypatch):
    r = _probe_with(monkeypatch, {(1, 0, 2): "exc", (2, 0, 2): [1874, 2149]})
    assert r["kind"] == app.MACH_OTL and r["id"] == 2


# ── Tệp .aset cho máy 1 kg ───────────────────────────────────────────────────
def _modbus(text):
    lines = text.splitlines()
    s, e = otl_aset._section(lines, "Modbus")
    return dict(ln.split("=", 1) for ln in lines[s + 1:e] if "=" in ln)


def test_bus_aset_points_artisan_at_the_module_over_tcp():
    m = _modbus(otl_aset.make_aset("192.168.1.77", 8899, 1, kind="bus"))
    assert (m["type"], m["host"], m["port"]) == ("3", "192.168.1.77", "8899")


def test_bus_aset_keeps_the_wiring_of_the_1kg_machine_untouched():
    """Mỗi ô đọc đã ghi sẵn slave riêng (1, 2, 4, 5) — ghi đè ID vào là Artisan đọc sai thiết bị."""
    m = _modbus(otl_aset.make_aset("192.168.1.77", kind="bus"))
    assert (m["input1slave"], m["input1register"]) == ("1", "4096")
    assert (m["input2slave"], m["input2register"]) == ("2", "4096")
    assert (m["input3slave"], m["input4slave"]) == ("4", "5")
    assert not any(k.endswith("deviceId") for k in m)


def test_otl_aset_still_writes_the_device_id():
    m = _modbus(otl_aset.make_aset("192.168.1.77", 8899, 3, kind="otl"))
    assert m["input1deviceId"] == "3"


def test_bus_aset_applies_the_chart_options_that_do_apply():
    text = otl_aset.make_aset("192.168.1.77", kind="bus", opts={"unit": "F", "xmin": "15", "w": "kg"})
    lines = text.splitlines()
    s, e = otl_aset._section(lines, "Axis")
    axis = dict(ln.split("=", 1) for ln in lines[s + 1:e] if "=" in ln)
    assert axis["xmax"] == "900" and axis["ymax"] == "482"           # 250 °C → 482 °F
    assert "Mode=F" in text and "weight=kg" in text


@pytest.mark.parametrize("opt", [{"mixcool": "combined"}, {"vac": "0"}, {"lbl": "fr"}])
def test_bus_aset_ignores_button_options_it_has_no_buttons_for(opt):
    """Máy 1 kg không có dải nút Charge/Drop/Cooling/Mixer — chọn mấy mục đó không được làm hỏng tệp."""
    assert "[Modbus]" in otl_aset.make_aset("192.168.1.77", kind="bus", opts=opt)


def test_unknown_machine_kind_falls_back_instead_of_crashing():
    assert _modbus(otl_aset.make_aset("192.168.1.77", kind="may-la"))["type"] == "3"


def test_bus_template_carries_no_trace_of_the_customer_machine():
    """Repo này từng để PUBLIC — mẫu lấy từ tệp của khách phải sạch đường dẫn và tên thư mục của họ."""
    text = io.open(os.path.join(otl_aset.HERE, otl_aset.TEMPLATES["bus"]), encoding="utf-8").read()
    assert not re.search(r"VU[_ ]?DAO|FINERO|D:/Artisan|55_1KG", text, re.I)
    for key in ("profilepath", "settingspath"):
        assert re.search(r"^%s=\s*$" % key, text, re.M), key + " phải rỗng"


# ── Rò mật khẩu wifi qua nhật ký (lỗi tìm ra lúc rà bảo mật 28/10/2026) ──────
# Hỏi AT+WSKEY / AT+WAKEY thì module TRẢ VỀ NGUYÊN mật khẩu wifi của khách. Tệp nhật ký khách gửi qua Zalo
# nên câu trả lời đó tuyệt đối không được chép vào. Che theo TÊN LỆNH chứ không theo hình dạng câu trả lời.
@pytest.mark.parametrize("cmd", app.SECRET_CMDS)
def test_the_router_password_never_reaches_the_log(cmd):
    assert "MatKhauCuaKhach" not in app._safe_reply(cmd, "+ok=WPA2PSK,AES,MatKhauCuaKhach")


@pytest.mark.parametrize("cmd", app.SECRET_CMDS)
def test_the_encryption_type_is_kept_so_the_log_is_still_useful(cmd):
    assert app._safe_reply(cmd, "+ok=WPA2PSK,AES,MatKhauCuaKhach") == "+ok=WPA2PSK,AES,***"


def test_an_open_network_is_not_dressed_up_as_having_a_password():
    """Thêm *** vào wifi mở làm người đọc tưởng có mật khẩu — đúng cái tín hiệu sai cần tránh."""
    assert app._safe_reply("AT+WSKEY", "+ok=OPEN,NONE") == "+ok=OPEN,NONE"


def test_a_harmless_reply_that_looks_the_same_is_left_alone():
    """AT+UART trả về '+ok=9600,8,1,None,NFC' — cùng hình dạng, che đi là mất thông tin cần cho chẩn đoán."""
    assert app._safe_reply("AT+UART", "+ok=9600,8,1,None,NFC") == "+ok=9600,8,1,None,NFC"


def test_a_silent_module_is_marked_rather_than_logged_as_empty():
    assert app._safe_reply("AT+VER", "") == "(im lặng)"


def test_whole_log_file_has_no_password_after_reading_module_info(monkeypatch):
    """Chốt chặn cuối: dựng nguyên tệp nhật ký từ một phiên AT giả có mật khẩu, tệp phải sạch."""
    replies = {"AT+WSKEY": "+ok=WPA2PSK,AES,MatKhauCuaKhach",
               "AT+WAKEY": "+ok=WPA2PSK,AES,MatKhauAPcuaKhach"}
    monkeypatch.setattr(app, "at_session",
                        lambda ip, cmds, wait=1.0, raw=False:
                        [(c, app._safe_reply(c, replies.get(c, "+ok=x")) if not raw else "+ok=x") for c in cmds]
                        if [wlog.log("at.cmd", ip=ip, cmd=c, reply=app._safe_reply(c, replies.get(c, "+ok=x")))
                            for c in cmds] else [])
    monkeypatch.setattr(app, "scan_udp", lambda wait=1.5: [{"ip": "10.10.100.254", "mac": "AA", "via": "udp"}])
    monkeypatch.setattr(app, "probe", lambda *a, **k: None)
    text = app.log_report("10.10.100.254")
    assert "MatKhauCuaKhach" not in text and "MatKhauAPcuaKhach" not in text


# ── Tên công ty phải giữ chữ hoa (lỗi áo teenage engineering 28/10/2026) ─────
# Bộ style gốc để wordmark chữ thường; bê nguyên về thì tiêu đề thành "otl wifi link" — viết sai tên công ty.
def test_the_company_name_is_never_forced_to_lowercase():
    css = io.open(os.path.join(os.path.dirname(os.path.abspath(app.__file__)),
                               "otl_wifi_link_te.css"), encoding="utf-8").read()
    rules = re.findall(r"([^{}]*)\{([^{}]*)\}", css)
    lowered = [sel.strip() for sel, body in rules
               if "text-transform:lowercase" in body.replace(" ", "")]
    assert not any(sel.endswith("h1") or ".top" in sel for sel in lowered), \
        "ép chữ thường lên tiêu đề = viết sai tên OTL: " + ", ".join(lowered)


# ── Kiểu máy thứ ba: cổng nối ESP32 (đọc mã nguồn firmware 28/10/2026) ──────
# Firmware mở hai cửa với bản đồ ô nhớ KHÁC NHAU: bên RTU ghi ET vào ô 1, bên TCP ghi vào ô 2
# (`#define ET_TCP 2`, chú thích trong mã ghi nhầm là 1). Ô 1 bên TCP có tồn tại nhưng không bao giờ
# được ghi ⇒ đọc ra mãi bằng 0. Bê tệp .aset chạy serial sang TCP mà quên đổi là ET đứng im.
def test_esp32_aset_reads_et_from_the_register_the_tcp_side_actually_writes():
    m = _modbus(otl_aset.make_aset(otl_aset.ESP32_IP, otl_aset.ESP32_PORT, kind="esp32"))
    assert m["input2register"] == "2", "ô 1 bên TCP không bao giờ được firmware ghi ⇒ ET sẽ đứng im ở 0"
    assert m["input1register"] == "0", "BT ở ô 0"


def test_esp32_aset_points_at_the_module_own_wifi():
    """ESP32 tự phát wifi, IP softAP cố định — không có gì để dò."""
    m = _modbus(otl_aset.make_aset(otl_aset.ESP32_IP, otl_aset.ESP32_PORT, kind="esp32"))
    assert (m["type"], m["host"], m["port"]) == ("3", "192.168.4.1", "502")


def test_esp32_aset_keeps_the_gas_and_air_registers_from_the_firmware_map():
    m = _modbus(otl_aset.make_aset(otl_aset.ESP32_IP, otl_aset.ESP32_PORT, kind="esp32"))
    assert (m["input3register"], m["input4register"]) == ("3", "4")
    assert m["input3slave"] == m["input4slave"] == "1", "ESP32 đăng tất cả ở slave 1"


def test_esp32_aset_does_not_overwrite_the_slave_ids():
    m = _modbus(otl_aset.make_aset(otl_aset.ESP32_IP, otl_aset.ESP32_PORT, 7, kind="esp32"))
    assert not any(k.endswith("deviceId") for k in m)
    assert m["input1slave"] == "1"


def test_probe_recognises_the_esp32_gateway_on_its_own_port(monkeypatch):
    r = _probe_with_port(monkeypatch, app.ESP32_PORT,
                         {(1, app.ESP32_BT_REG, 1): [1874], (1, app.ESP32_ET_REG, 1): [2149]})
    assert r["kind"] == app.MACH_ESP32 and r["bt"] == 187.4 and r["et"] == 214.9


def test_probe_does_not_report_esp32_when_the_et_register_is_the_unwritten_one(monkeypatch):
    """Chỉ ô 0 trả lời còn ô 2 im = không phải ESP32; đoán bừa là sinh sai tệp .aset."""
    r = _probe_with_port(monkeypatch, app.ESP32_PORT, {(1, app.ESP32_BT_REG, 1): [1874]})
    assert r is None or r["kind"] != app.MACH_ESP32


def test_probe_skips_the_esp32_check_on_the_usual_port(monkeypatch):
    """Cổng 8899 là của module mua sẵn — khỏi tốn thời gian thử kiểu ESP32 ở đó."""
    r = _probe_with_port(monkeypatch, app.MODBUS_PORT, {(1, 0, 2): [1874, 2149]})
    assert r["kind"] == app.MACH_OTL


def _probe_with_port(monkeypatch, port, table):
    monkeypatch.setattr(app.socket, "create_connection", lambda *a, **k: _FakeConn())

    def fake(sock, uid, addr, count, timeout):
        v = table.get((uid, addr, count))
        if v == "exc":
            raise app.UiError("modbus_exc", exc=2)
        return v

    monkeypatch.setattr(app, "_modbus_req", fake)
    return app.probe("192.168.4.1", port)
