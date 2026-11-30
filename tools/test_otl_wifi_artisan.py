# -*- coding: utf-8 -*-
"""Bản 1.6 (29/11/2026): hỏi máy rang nhiều lượt + nút "Nối Artisan" đang cài sẵn (Windows).

    python -m pytest tools/test_otl_wifi_artisan.py -q

Không đụng Artisan thật: phần registry chạy trên một khoá THỬ riêng (HKCU\\Software\\otl-test-artisan\\Artisan),
tiến trình / cổng / đóng / mở Artisan đều được thay bằng hàm giả.
"""
import sys

import pytest

import otl_wifi_artisan as A
import otl_wifi_link as app

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="registry Artisan chỉ có trên Windows")
KEY_THU = r"Software\otl-test-artisan\Artisan"


# ── Hỏi máy rang nhiều lượt ───────────────────────────────────────────────────
def test_probe_ben_asks_again_when_the_module_just_restarted(monkeypatch):
    """M11 29/11: lượt đầu sau khi module khởi động lại im lặng, lượt sau mới có số."""
    ans = iter([None, None, {"kind": "otl", "id": 1, "bt": 175.7, "et": 171.0}])
    calls = []
    monkeypatch.setattr(app, "probe", lambda ip, port=8899: calls.append(1) or next(ans))
    monkeypatch.setattr(app.time, "sleep", lambda s: None)
    r = app.probe_ben("10.10.100.254")
    assert r and r["bt"] == 175.7 and len(calls) == 3


def test_probe_ben_stops_at_the_first_answer(monkeypatch):
    calls = []
    monkeypatch.setattr(app, "probe", lambda ip, port=8899: calls.append(1) or {"kind": "otl", "id": 1, "bt": 1, "et": 2})
    assert app.probe_ben("1.2.3.4") and len(calls) == 1


def test_probe_ben_gives_up_after_the_set_number_of_rounds(monkeypatch):
    calls = []
    monkeypatch.setattr(app, "probe", lambda ip, port=8899: calls.append(1))
    monkeypatch.setattr(app.time, "sleep", lambda s: None)
    assert app.probe_ben("1.2.3.4") is None and len(calls) == app.PROBE_ROUNDS


# ── Nối Artisan đang cài sẵn ──────────────────────────────────────────────────
@pytest.fixture
def reg(monkeypatch):
    """Khoá registry THỬ có sẵn cài đặt Artisan đọc máy rang qua cáp (giống máy M11 trước khi nối wifi)."""
    import winreg
    monkeypatch.setattr(A, "KEY", KEY_THU)
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, KEY_THU + r"\Device") as k:
        winreg.SetValueEx(k, "id", 0, winreg.REG_DWORD, A.MODBUS_DEVICE)
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, KEY_THU + r"\Modbus") as k:
        winreg.SetValueEx(k, "comport", 0, winreg.REG_SZ, "COM8")
        winreg.SetValueEx(k, "baudrate", 0, winreg.REG_DWORD, 57600)
        winreg.SetValueEx(k, "input2register", 0, winreg.REG_DWORD, 1)
        winreg.SetValueEx(k, "host", 0, winreg.REG_SZ, "10.10.100.254")
    monkeypatch.setattr(A, "_exe", lambda: None)            # không mở Artisan thật
    yield
    for sub in (r"\Device", r"\Modbus", ""):
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, KEY_THU + sub)
        except OSError:
            pass
    try:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, r"Software\otl-test-artisan")
    except OSError:
        pass


def test_connect_changes_only_the_three_link_keys_and_keeps_the_rest(reg, monkeypatch):
    monkeypatch.setattr(A, "artisan_pids", lambda: [])
    r = A.noi("192.168.1.72", 8899)
    mb = A._reg_values("Modbus")
    assert (mb["type"], mb["host"], mb["port"]) == (3, "192.168.1.72", 8899)
    assert (mb["comport"], mb["baudrate"], mb["input2register"]) == ("COM8", 57600, 1)   # giữ nguyên
    assert r["restarted"] is False


def test_connect_closes_a_running_artisan_first_then_writes(reg, monkeypatch):
    """Artisan lưu cài đặt lúc thoát ⇒ phải đóng xong rồi mới ghi, không thì bị ghi đè lại."""
    order = []
    monkeypatch.setattr(A, "artisan_pids", lambda: [] if "dong" in order else [4242])
    monkeypatch.setattr(A, "_com_bi_giu", lambda com: False)
    monkeypatch.setattr(A, "_dong_em", lambda timeout=0: order.append("dong") or True)
    real = A._ghi
    monkeypatch.setattr(A, "_ghi", lambda ip, port: order.append("ghi") or real(ip, port))
    r = A.noi("192.168.1.72", 8899)
    assert order == ["dong", "ghi"] and r["restarted"] is True


def test_connect_refuses_while_artisan_is_sampling(reg, monkeypatch):
    monkeypatch.setattr(A, "artisan_pids", lambda: [4242])
    monkeypatch.setattr(A, "_com_bi_giu", lambda com: True)     # Artisan đang giữ COM8 = đã bấm ON
    with pytest.raises(A.LoiArtisan) as e:
        A.noi("192.168.1.72", 8899)
    assert e.value.code == "art_on"
    assert "type" not in A._reg_values("Modbus")                # không ghi gì


def test_connect_refuses_when_artisan_will_not_close(reg, monkeypatch):
    monkeypatch.setattr(A, "artisan_pids", lambda: [4242])
    monkeypatch.setattr(A, "_com_bi_giu", lambda com: False)
    monkeypatch.setattr(A, "_dong_em", lambda timeout=0: False)
    with pytest.raises(A.LoiArtisan) as e:
        A.noi("192.168.1.72", 8899)
    assert e.value.code == "art_busy" and "type" not in A._reg_values("Modbus")


def test_connect_sends_a_non_modbus_artisan_to_the_aset_file(reg, monkeypatch):
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, KEY_THU + r"\Device", 0, winreg.KEY_SET_VALUE) as k:
        winreg.SetValueEx(k, "id", 0, winreg.REG_DWORD, 0)       # thiết bị khác Modbus
    monkeypatch.setattr(A, "artisan_pids", lambda: [])
    with pytest.raises(A.LoiArtisan) as e:
        A.noi("192.168.1.72", 8899)
    assert e.value.code == "art_none"


def test_state_reports_when_artisan_already_points_at_the_module(reg, monkeypatch):
    monkeypatch.setattr(A, "artisan_pids", lambda: [])
    A.noi("192.168.1.72", 8899)
    st = A.trang_thai()
    assert st["can"] and st["tcp"] and st["host"] == "192.168.1.72" and st["port"] == 8899


def test_tcp_sampling_detection_reads_netstat(monkeypatch):
    out = ("  TCP    192.168.1.69:50123   192.168.1.72:8899   ESTABLISHED   4242\n"
           "  TCP    192.168.1.69:50124   20.1.2.3:443        ESTABLISHED   4242\n")
    monkeypatch.setattr(A, "_run", lambda args, timeout=15: type("R", (), {"stdout": out})())
    assert A._tcp_dang_noi([4242], 8899) is True
    assert A._tcp_dang_noi([999], 8899) is False


def test_api_maps_artisan_refusals_to_ui_error_codes(monkeypatch):
    def tu_choi(ip, port):
        raise A.LoiArtisan("art_on")
    monkeypatch.setattr(app.otl_wifi_artisan, "noi", tu_choi)
    with pytest.raises(app.UiError) as e:
        app.artisan_connect({"ip": "192.168.1.72", "port": 8899})
    assert e.value.code == "art_on"
