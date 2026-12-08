"""开机自启动。

注册表路径和入口名都通过环境变量指到测试专用的键上，所以这些测试绝不会
碰到真实的 HKCU\\...\\CurrentVersion\\Run。
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.app.routers import settings as settings_router
from backend.app.services import autostart

TEST_KEY = r"Software\TallyHoldTest\Run"
pytestmark = pytest.mark.skipif(os.name != "nt", reason="开机自启动只在 Windows 上实现")


def _delete_test_key() -> None:
    import winreg

    for path in (TEST_KEY, r"Software\TallyHoldTest"):
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, path)
        except OSError:
            pass


@pytest.fixture
def fake_exe(tmp_path, monkeypatch):
    """把启动项指向一个临时 exe，并把注册表写到测试键上。"""
    exe = tmp_path / "TallyHold" / "tallyhold.exe"
    exe.parent.mkdir(parents=True, exist_ok=True)
    exe.write_bytes(b"MZ")
    monkeypatch.setenv("ASSET_AUTOSTART_KEY", TEST_KEY)
    monkeypatch.setenv("ASSET_AUTOSTART_NAME", "TallyHoldTest")
    monkeypatch.setenv("ASSET_AUTOSTART_EXE", str(exe))
    _delete_test_key()
    yield exe
    _delete_test_key()


# ---- 纯函数部分，不碰注册表 ----


def test_build_command_quotes_path_and_adds_flag():
    cmd = autostart.build_command(Path(r"C:\Program Files\TallyHold\tallyhold.exe"))
    assert cmd == r'"C:\Program Files\TallyHold\tallyhold.exe" --minimized'


def test_parse_command_handles_quoted_path_with_spaces():
    exe, minimized = autostart.parse_command(r'"C:\a b\tallyhold.exe" --minimized')
    assert exe == r"C:\a b\tallyhold.exe"
    assert minimized is True


def test_parse_command_handles_unquoted_and_flagless():
    assert autostart.parse_command(r"C:\x\tallyhold.exe") == (r"C:\x\tallyhold.exe", False)
    assert autostart.parse_command("") == ("", False)
    assert autostart.parse_command(None) == ("", False)


def test_same_target_compares_resolved_paths(tmp_path):
    exe = tmp_path / "tallyhold.exe"
    exe.write_bytes(b"MZ")
    assert autostart.same_target(autostart.build_command(exe), exe) is True
    assert autostart.same_target(autostart.build_command(exe), tmp_path / "other.exe") is False
    assert autostart.same_target("", exe) is False
    assert autostart.same_target(autostart.build_command(exe), None) is False


def test_dev_mode_is_unsupported(monkeypatch):
    """没打包、也没给 exe 覆盖时不可用，并给出原因让前端禁用开关。"""
    monkeypatch.delenv("ASSET_AUTOSTART_EXE", raising=False)
    monkeypatch.setattr(sys, "frozen", False, raising=False)
    assert autostart.exe_path() is None
    assert autostart.supported() is False
    assert "开发模式" in autostart.unsupported_reason()


# ---- 注册表读写，全部落在测试键上 ----


def test_enable_then_disable_round_trip(fake_exe):
    assert autostart.status()["enabled"] is False

    st = autostart.enable()
    assert st["supported"] is True
    assert st["enabled"] is True
    assert st["stale"] is False
    assert st["command"] == autostart.build_command(fake_exe)

    st = autostart.disable()
    assert st["enabled"] is False
    assert st["command"] == ""


def test_disable_is_idempotent(fake_exe):
    assert autostart.disable()["enabled"] is False
    assert autostart.disable()["enabled"] is False


def test_enable_twice_keeps_single_entry(fake_exe):
    autostart.enable()
    first = autostart.status()["command"]
    autostart.enable()
    assert autostart.status()["command"] == first


def test_stale_entry_is_reported_and_fixed_by_reenabling(fake_exe, tmp_path, monkeypatch):
    """换过安装目录后，旧启动项要被识别出来，再开一次就纠正。"""
    autostart.enable()
    moved = tmp_path / "NewPlace" / "tallyhold.exe"
    moved.parent.mkdir(parents=True, exist_ok=True)
    moved.write_bytes(b"MZ")
    monkeypatch.setenv("ASSET_AUTOSTART_EXE", str(moved))

    st = autostart.status()
    assert st["enabled"] is True
    assert st["stale"] is True

    st = autostart.enable()
    assert st["stale"] is False
    assert st["command"] == autostart.build_command(moved)


def test_set_enabled_dispatches(fake_exe):
    assert autostart.set_enabled(True)["enabled"] is True
    assert autostart.set_enabled(False)["enabled"] is False


def test_enable_refuses_when_unsupported(monkeypatch):
    monkeypatch.delenv("ASSET_AUTOSTART_EXE", raising=False)
    monkeypatch.setattr(sys, "frozen", False, raising=False)
    with pytest.raises(RuntimeError):
        autostart.enable()


# ---- API ----


@pytest.fixture
def client():
    app = FastAPI()
    app.include_router(settings_router.router)
    return TestClient(app)


def test_api_get_reports_status(client, fake_exe):
    body = client.get("/api/settings/autostart").json()
    assert body["supported"] is True
    assert body["enabled"] is False


def test_api_put_toggles(client, fake_exe):
    body = client.put("/api/settings/autostart", json={"enabled": True}).json()
    assert body["enabled"] is True
    assert body["command"] == autostart.build_command(fake_exe)

    body = client.put("/api/settings/autostart", json={"enabled": False}).json()
    assert body["enabled"] is False


def test_api_put_returns_400_when_unsupported(client, monkeypatch):
    monkeypatch.delenv("ASSET_AUTOSTART_EXE", raising=False)
    monkeypatch.setattr(sys, "frozen", False, raising=False)
    res = client.put("/api/settings/autostart", json={"enabled": True})
    assert res.status_code == 400
    assert "开发模式" in res.json()["detail"]
