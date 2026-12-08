"""TallyHold 桌面入口：托盘 + pywebview 窗口 + 本机 uvicorn。"""

from __future__ import annotations

import argparse
import logging
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.app.config import FRONTEND_DIST, HOST, PORT
from backend.app.desktop_runtime import APP_TITLE, DesktopRuntime

logger = logging.getLogger("desktop")

# 同一 Windows 登录会话里只留一个托盘实例。进程退出后互斥量会自动释放。
INSTANCE_MUTEX_NAME = "Local\\TallyHold.Desktop.SingleInstance"
ERROR_ALREADY_EXISTS = 183
_instance_mutex = None


def decide_close(exiting: bool) -> str:
    """托盘选择退出时才真正关闭；点窗口关闭按钮则隐藏并继续在后台运行。"""
    return "quit" if exiting else "hide"


def owns_instance(handle: int | None, last_error: int) -> bool:
    """互斥量创建失败时仍允许启动，避免 API 异常把程序卡死。已被占用则本进程不是主实例。"""
    if not handle:
        return True
    return last_error != ERROR_ALREADY_EXISTS


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="TallyHold 桌面模式")
    parser.add_argument("--server-only", action="store_true", help="只启动后端，不打开窗口和托盘")
    parser.add_argument(
        "--minimized",
        action="store_true",
        help="启动后直接进托盘，不打开窗口（开机自启动用）",
    )
    parser.add_argument("--host", default=HOST)
    parser.add_argument("--port", type=int, default=PORT)
    return parser.parse_args(argv)


def ensure_frontend(*, attached: bool) -> None:
    if attached:
        return
    if (FRONTEND_DIST / "index.html").exists():
        return
    print("未找到 frontend/dist/index.html。请先构建前端，或改用浏览器开发模式：")
    print("  cd frontend")
    print("  npm run build")
    print("或直接运行 .\\start.ps1")
    raise SystemExit(1)


def asset_file(name: str) -> Path:
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent)) / "assets" / name
    return ROOT / "assets" / name


def make_tray_icon():
    from PIL import Image, ImageDraw, ImageFont

    path = asset_file("app.png")
    if path.exists():
        return Image.open(path).convert("RGBA")

    image = Image.new("RGBA", (64, 64), (109, 94, 252, 255))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((2, 2, 61, 61), radius=14, fill=(109, 94, 252, 255))
    font = ImageFont.load_default()
    draw.text((32, 32), "钥", fill="white", font=font, anchor="mm")
    return image


def apply_window_icon(window) -> None:
    """把同一枚图标设到标题栏和任务栏。打包后的 exe 图标由 PyInstaller 写入。"""
    ico = asset_file("app.ico")
    native = getattr(window, "native", None)
    if native is None or not ico.exists():
        return
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.LoadImageW.argtypes = [
        wintypes.HINSTANCE,
        wintypes.LPCWSTR,
        ctypes.c_uint,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_uint,
    ]
    user32.LoadImageW.restype = wintypes.HANDLE
    user32.SendMessageW.argtypes = [wintypes.HWND, ctypes.c_uint, wintypes.WPARAM, wintypes.LPARAM]
    user32.SendMessageW.restype = ctypes.c_ssize_t

    image_icon = 1
    lr_loadfromfile = 0x0010
    wm_seticon = 0x0080
    big = user32.LoadImageW(None, str(ico), image_icon, 32, 32, lr_loadfromfile)
    small = user32.LoadImageW(None, str(ico), image_icon, 16, 16, lr_loadfromfile)
    handle = getattr(native, "Handle", None)
    if handle is None:
        return
    hwnd = handle.ToInt64() if hasattr(handle, "ToInt64") else int(handle)
    if big:
        user32.SendMessageW(hwnd, wm_seticon, 1, big)
    if small:
        user32.SendMessageW(hwnd, wm_seticon, 0, small)


def hide_to_background(window) -> None:
    """在窗口关闭回调里直接 Hide。pywebview 的 hide() 会 Invoke，在 UI 线程上会卡住。"""
    native = getattr(window, "native", None)
    hide = getattr(native, "Hide", None)
    if callable(hide):
        hide()
        return
    window.hide()


def show_from_tray(window) -> None:
    native = getattr(window, "native", None)
    show = getattr(native, "Show", None)
    activate = getattr(native, "Activate", None)
    if callable(show):
        show()
        if callable(activate):
            activate()
        return
    window.show()
    try:
        window.restore()
    except Exception:
        pass


def acquire_gui_instance() -> bool:
    """拿到托盘实例所有权。另一个桌面进程已在运行时返回 False。"""
    global _instance_mutex
    import ctypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_bool, ctypes.c_wchar_p]
    kernel32.CreateMutexW.restype = ctypes.c_void_p
    handle = kernel32.CreateMutexW(None, False, INSTANCE_MUTEX_NAME)
    last_error = ctypes.get_last_error()
    if not owns_instance(handle, last_error):
        if handle:
            kernel32.CloseHandle(handle)
        return False
    _instance_mutex = handle
    return True


def focus_existing_window(title: str = APP_TITLE, attempts: int = 20) -> bool:
    """第二次启动时把已经隐藏的窗口重新显示出来，然后本进程退出。"""
    import ctypes
    import time

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.FindWindowW.argtypes = [ctypes.c_wchar_p, ctypes.c_wchar_p]
    user32.FindWindowW.restype = ctypes.c_void_p
    user32.ShowWindow.argtypes = [ctypes.c_void_p, ctypes.c_int]
    user32.ShowWindow.restype = ctypes.c_bool
    user32.SetForegroundWindow.argtypes = [ctypes.c_void_p]
    user32.SetForegroundWindow.restype = ctypes.c_bool
    for _ in range(attempts):
        hwnd = user32.FindWindowW(None, title)
        if hwnd:
            user32.ShowWindow(hwnd, 5)
            user32.SetForegroundWindow(hwnd)
            return True
        time.sleep(0.1)
    return False


def run_gui(runtime: DesktopRuntime, *, hidden: bool = False) -> None:
    import pystray
    import webview

    # 默认会静默取消下载，出账报表导出就会表现为点击没反应。
    webview.settings["ALLOW_DOWNLOADS"] = True

    exiting = {"value": False}
    background_notified = {"value": False}
    window = webview.create_window(
        APP_TITLE,
        runtime.url,
        width=1280,
        height=840,
        confirm_close=False,
        min_size=(900, 600),
        hidden=hidden,
    )

    def on_closing() -> bool:
        if decide_close(exiting["value"]) == "quit":
            return True
        hide_to_background(window)
        if not background_notified["value"]:
            background_notified["value"] = True
            try:
                tray.notify("程序仍在后台运行。左键托盘图标可打开窗口，右键可以选择退出。", APP_TITLE)
            except Exception:
                logger.exception("托盘提示失败")
        return False

    def on_shown() -> None:
        try:
            apply_window_icon(window)
        except Exception:
            logger.exception("设置窗口图标失败")

    window.events.closing += on_closing
    window.events.shown += on_shown

    def show_window(icon=None, item=None) -> None:
        show_from_tray(window)

    def quit_app(icon=None, item=None) -> None:
        exiting["value"] = True
        runtime.stop()
        try:
            tray.stop()
        except Exception:
            pass
        for item_window in list(webview.windows):
            try:
                item_window.destroy()
            except Exception:
                pass

    tray = pystray.Icon(
        APP_TITLE,
        make_tray_icon(),
        APP_TITLE,
        menu=pystray.Menu(
            pystray.MenuItem(lambda _: runtime.status_label(), None, enabled=False),
            pystray.MenuItem("关闭窗口后仍在后台运行", None, enabled=False),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("打开窗口", show_window, default=True),
            pystray.MenuItem("退出", quit_app),
        ),
    )
    threading.Thread(target=tray.run, name="tray", daemon=True).start()
    try:
        webview.start()
    finally:
        exiting["value"] = True
        runtime.stop()
        try:
            tray.stop()
        except Exception:
            pass


def setup_logging() -> None:
    fmt = "%(asctime)s %(levelname)s %(name)s: %(message)s"
    if getattr(sys, "frozen", False):
        from backend.app.config import DATA_DIR

        DATA_DIR.mkdir(parents=True, exist_ok=True)
        logging.basicConfig(filename=str(DATA_DIR / "desktop.log"), level=logging.INFO, format=fmt)
        return
    logging.basicConfig(level=logging.INFO, format=fmt)


def _ensure_stdio() -> None:
    from backend.app.desktop_runtime import ensure_stdio

    ensure_stdio()


def _note(text: str) -> None:
    logger.info(text)
    if not getattr(sys, "frozen", False):
        return
    try:
        from backend.app.config import DATA_DIR

        DATA_DIR.mkdir(parents=True, exist_ok=True)
        with (DATA_DIR / "desktop.log").open("a", encoding="utf-8") as handle:
            handle.write(text + "\n")
    except OSError:
        pass


def main(argv: list[str] | None = None) -> int:
    _ensure_stdio()
    setup_logging()
    args = parse_args(argv)
    if not args.server_only and not acquire_gui_instance():
        # 开机自启动时不该把已有实例的窗口弹出来，静默退出即可。
        if args.minimized:
            _note("已有实例在运行，--minimized 启动静默退出。")
            return 0
        focused = focus_existing_window()
        print("程序已在后台运行，已打开现有窗口。" if focused else "程序已在后台运行。请从托盘图标打开窗口。")
        return 0
    from backend.app.config import FRONTEND_DIST

    _note(f"frozen={getattr(sys, 'frozen', False)} meipass={getattr(sys, '_MEIPASS', '')} frontend={FRONTEND_DIST}")
    runtime = DesktopRuntime(host=args.host, port=args.port)
    mode = runtime.start()
    _note(f"backend mode={mode}")
    ensure_frontend(attached=(mode == "attached"))
    if mode == "started" and not runtime.wait_until_ready():
        print(f"后端启动超时，请检查 {runtime.health_url}")
        runtime.stop()
        return 1
    if mode == "attached" and not runtime.health_ok():
        print(f"端口 {args.host}:{args.port} 已被占用，但 {runtime.health_url} 不可用。请先结束占用进程，避免双开抢端口。")
        return 1
    print(f"{APP_TITLE} {runtime.status_label()}  {runtime.url}")
    _note(runtime.status_label())
    if args.server_only:
        print("server-only 模式：不打开窗口。Ctrl+C 结束（仅停止本进程拉起的后端）。")
        try:
            threading.Event().wait()
        except KeyboardInterrupt:
            pass
        finally:
            runtime.stop()
        return 0
    try:
        run_gui(runtime, hidden=args.minimized)
    except Exception:
        import traceback

        _note(traceback.format_exc())
        raise
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except SystemExit:
        raise
    except Exception:
        import traceback

        _note(traceback.format_exc())
        raise
