from __future__ import annotations

import socket
from pathlib import Path

from fastapi import FastAPI

from backend.app.config import bundle_root, runtime_root
from backend.app.desktop_runtime import DesktopRuntime, port_in_use

ROOT = Path(__file__).resolve().parents[2]


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _mini_app() -> FastAPI:
    app = FastAPI()

    @app.get("/api/health")
    def health():
        return {"ok": True}

    return app


def test_port_in_use_detects_listener():
    port = _free_port()
    assert port_in_use("127.0.0.1", port) is False
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.bind(("127.0.0.1", port))
    listener.listen(1)
    try:
        assert port_in_use("127.0.0.1", port) is True
    finally:
        listener.close()


def test_start_stop_owned_server():
    port = _free_port()
    runtime = DesktopRuntime(host="127.0.0.1", port=port, app=_mini_app())
    assert runtime.start() == "started"
    assert runtime.owned
    assert runtime.wait_until_ready(timeout=10)
    assert runtime.health_ok()
    assert "本进程" in runtime.status_label()
    runtime.stop()
    assert runtime.owned is False
    assert port_in_use("127.0.0.1", port) is False


def test_attach_does_not_stop_external_server():
    port = _free_port()
    holder = DesktopRuntime(host="127.0.0.1", port=port, app=_mini_app())
    assert holder.start() == "started"
    assert holder.wait_until_ready(timeout=10)
    try:
        guest = DesktopRuntime(host="127.0.0.1", port=port, app=_mini_app())
        assert guest.start() == "attached"
        assert guest.owned is False
        assert "外部" in guest.status_label()
        guest.stop()
        assert holder.health_ok()
    finally:
        holder.stop()


def test_runtime_root_honors_env(monkeypatch, tmp_path):
    monkeypatch.setenv("ASSET_BASE_DIR", str(tmp_path))
    assert runtime_root() == tmp_path


def test_bundle_root_honors_env(monkeypatch, tmp_path):
    monkeypatch.setenv("ASSET_BUNDLE_DIR", str(tmp_path))
    assert bundle_root() == tmp_path


def test_ensure_stdio_replaces_missing_streams(monkeypatch):
    import sys

    from backend.app.desktop_runtime import ensure_stdio

    monkeypatch.setattr(sys, "stdout", None)
    monkeypatch.setattr(sys, "stderr", None)
    ensure_stdio()
    assert sys.stdout is not None and sys.stdout.isatty() is False
    assert sys.stderr is not None and sys.stderr.isatty() is False


def test_app_icon_is_packed_with_the_window():
    from desktop import asset_file

    assert asset_file("app.ico").exists()
    assert asset_file("app.png").exists()
    spec = (ROOT / "desktop.spec").read_text(encoding="utf-8")
    assert "app.ico" in spec
    assert "assets" in spec


def test_close_hides_until_tray_quit():
    from desktop import decide_close, owns_instance

    assert decide_close(False) == "hide"
    assert decide_close(True) == "quit"
    assert owns_instance(None, 183) is True
    assert owns_instance(1, 0) is True
    assert owns_instance(1, 183) is False


def test_minimized_flag_is_off_by_default():
    """开机自启动走 --minimized：直接进托盘，不弹窗口。"""
    from desktop import parse_args

    assert parse_args([]).minimized is False
    assert parse_args(["--minimized"]).minimized is True
    assert parse_args(["--minimized"]).server_only is False


def test_autostart_command_uses_the_minimized_flag():
    """注册表里写的命令行必须带 --minimized，否则开机会弹窗口。"""
    from backend.app.services.autostart import MINIMIZED_FLAG, build_command
    from desktop import parse_args

    cmd = build_command(Path(r"C:\x\tallyhold.exe"))
    assert MINIMIZED_FLAG in cmd
    # 这个 flag 必须真的被入口认识，不然自启动会直接报参数错误。
    assert parse_args([MINIMIZED_FLAG]).minimized is True


def test_packaging_files_do_not_ship_secrets():
    spec = (ROOT / "desktop.spec").read_text(encoding="utf-8")
    script = (ROOT / "build-desktop.ps1").read_text(encoding="utf-8")
    assert 'datas=[' in spec
    assert "frontend" in spec and "dist" in spec
    assert "secrets.enc" not in spec.split("datas=[", 1)[1].split("]", 1)[0]
    assert ".local.key" not in spec.split("datas=[", 1)[1]
    assert "data\\" not in spec.split("datas=[", 1)[1].split("]", 1)[0]
    assert "secrets.enc" in script
    assert "不会打进" in script or "不含" in script
