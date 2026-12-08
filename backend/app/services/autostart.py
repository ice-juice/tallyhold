"""开机自启动：读写 HKCU 的 Run 项。

状态以注册表为准，不入库 —— 入库会和系统实际状态漂移（用户在任务管理器
里禁用了启动项，库里却还是 true）。

只有打包后的 exe 才有稳定的启动路径，所以开发模式下这项功能不可用，
status() 会给出原因，前端据此禁用开关。
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
ENTRY_NAME = "TallyHold"
# 自启动时直接进托盘，不弹窗口。
MINIMIZED_FLAG = "--minimized"


def run_key() -> str:
    """注册表路径。测试用 ASSET_AUTOSTART_KEY 指到别处，避免动真实 Run 项。"""
    return (os.environ.get("ASSET_AUTOSTART_KEY") or "").strip() or RUN_KEY


def entry_name() -> str:
    return (os.environ.get("ASSET_AUTOSTART_NAME") or "").strip() or ENTRY_NAME


def is_windows() -> bool:
    return os.name == "nt"


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def exe_path() -> Path | None:
    """当前应该被写进启动项的可执行文件。开发模式下没有，返回 None。"""
    override = (os.environ.get("ASSET_AUTOSTART_EXE") or "").strip()
    if override:
        return Path(override)
    if is_frozen():
        return Path(sys.executable).resolve()
    return None


def build_command(exe: Path | str) -> str:
    """注册表里存的命令行。路径带空格，必须加引号。"""
    return f'"{Path(exe)}" {MINIMIZED_FLAG}'


def parse_command(value: str | None) -> tuple[str, bool]:
    """从注册表值里取出 exe 路径和是否带 --minimized。"""
    text = (value or "").strip()
    if not text:
        return "", False
    if text.startswith('"'):
        end = text.find('"', 1)
        if end == -1:
            return text.strip('"'), False
        exe = text[1:end]
        rest = text[end + 1 :]
    else:
        parts = text.split(" ", 1)
        exe = parts[0]
        rest = parts[1] if len(parts) > 1 else ""
    return exe, MINIMIZED_FLAG in rest


def same_target(stored: str | None, exe: Path | str | None) -> bool:
    """比对注册表里记录的 exe 和当前 exe 是否同一个文件。"""
    if exe is None:
        return False
    stored_exe, _ = parse_command(stored)
    if not stored_exe:
        return False
    try:
        return Path(stored_exe).resolve() == Path(exe).resolve()
    except OSError:
        return str(stored_exe).casefold() == str(exe).casefold()


def unsupported_reason() -> str:
    if not is_windows():
        return "开机自启动只支持 Windows。"
    if exe_path() is None:
        return "开发模式没有固定的程序路径，装好桌面版后才能设置开机自启动。"
    return ""


def supported() -> bool:
    return not unsupported_reason()


def _read_value() -> str | None:
    if not is_windows():
        return None
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, run_key(), 0, winreg.KEY_READ) as key:
            value, _ = winreg.QueryValueEx(key, entry_name())
    except FileNotFoundError:
        return None
    except OSError:
        return None
    return str(value)


def status() -> dict:
    """前端用这个渲染开关。stale 表示启动项指向的是旧位置的 exe。"""
    reason = unsupported_reason()
    stored = _read_value()
    exe = exe_path()
    enabled = stored is not None
    return {
        "supported": not reason,
        "reason": reason,
        "enabled": enabled,
        "command": stored or "",
        "target": str(exe) if exe else "",
        # 启动项还在，但指向的 exe 已经不是当前这个（换了安装目录 / 重装过）。
        "stale": bool(enabled and exe is not None and not same_target(stored, exe)),
    }


def enable() -> dict:
    """写入启动项。已存在也会重写一遍，顺带把指向旧路径的项纠正过来。"""
    reason = unsupported_reason()
    if reason:
        raise RuntimeError(reason)
    import winreg

    exe = exe_path()
    assert exe is not None  # unsupported_reason 已经挡掉
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, run_key(), 0, winreg.KEY_SET_VALUE) as key:
        winreg.SetValueEx(key, entry_name(), 0, winreg.REG_SZ, build_command(exe))
    return status()


def disable() -> dict:
    if not is_windows():
        raise RuntimeError(unsupported_reason() or "开机自启动只支持 Windows。")
    import winreg

    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER, run_key(), 0, winreg.KEY_SET_VALUE
        ) as key:
            winreg.DeleteValue(key, entry_name())
    except FileNotFoundError:
        pass
    except OSError:
        pass
    return status()


def set_enabled(flag: bool) -> dict:
    return enable() if flag else disable()
