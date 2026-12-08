"""桌面包装的后端生命周期：探测端口、拉起/停止本机 uvicorn。不包含业务规则。"""

from __future__ import annotations

import logging
import socket
import threading
import time
import urllib.error
import urllib.request
from typing import Any

from backend.app.config import HOST, PORT

logger = logging.getLogger(__name__)

APP_TITLE = "TallyHold"
DEFAULT_APP = "backend.app.main:app"


class _NullStream:
    def write(self, text: str = "") -> int:
        return len(text or "")

    def flush(self) -> None:
        return None

    def isatty(self) -> bool:
        return False


def ensure_stdio() -> None:
    """窗口版 exe 没有控制台时 sys.stdout 为 None，uvicorn 彩色日志会在启动时崩溃。"""
    import sys

    if sys.stdout is None:
        sys.stdout = _NullStream()
    if sys.stderr is None:
        sys.stderr = _NullStream()


def port_in_use(host: str, port: int, timeout: float = 0.3) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(timeout)
        return sock.connect_ex((host, port)) == 0


class DesktopRuntime:
    def __init__(
        self,
        host: str = HOST,
        port: int = PORT,
        app: Any = DEFAULT_APP,
    ) -> None:
        self.host = host
        self.port = port
        self.app = app
        self.server: Any = None
        self.thread: threading.Thread | None = None
        self.owned = False

    @property
    def url(self) -> str:
        return f"http://{self.host}:{self.port}"

    @property
    def health_url(self) -> str:
        return f"{self.url}/api/health"

    def port_busy(self) -> bool:
        return port_in_use(self.host, self.port)

    def status_label(self) -> str:
        if self.owned and self.thread is not None and self.thread.is_alive():
            return "后端：运行中（本进程）"
        if self.port_busy():
            return "后端：运行中（外部）"
        return "后端：未运行"

    def health_ok(self, timeout: float = 1.0) -> bool:
        try:
            with urllib.request.urlopen(self.health_url, timeout=timeout) as resp:
                return 200 <= getattr(resp, "status", 0) < 300
        except (urllib.error.URLError, TimeoutError, OSError):
            return False

    def wait_until_ready(self, timeout: float = 30.0) -> bool:
        deadline = time.time() + timeout
        while time.time() < deadline:
            if self.health_ok(timeout=0.5):
                return True
            if self.owned and self.thread is not None and not self.thread.is_alive():
                return False
            time.sleep(0.1)
        return False

    def start(self) -> str:
        if self.port_busy():
            self.owned = False
            logger.info("端口 %s:%s 已被占用，桌面模式接入已有后端，不再重复启动", self.host, self.port)
            return "attached"

        import uvicorn

        ensure_stdio()
        config = uvicorn.Config(
            self.app,
            host=self.host,
            port=self.port,
            log_level="info",
        )
        self.server = uvicorn.Server(config)
        self.server.install_signal_handlers = lambda: None
        self.thread = threading.Thread(target=self.server.run, daemon=True, name="uvicorn-desktop")
        self.thread.start()
        self.owned = True
        logger.info("已在 %s 启动本机后端", self.url)
        return "started"

    def stop(self) -> None:
        if not self.owned or self.server is None:
            self.owned = False
            return
        logger.info("正在停止本进程拉起的后端")
        self.server.should_exit = True
        if self.thread is not None:
            self.thread.join(timeout=10)
        self.owned = False
        self.server = None
        self.thread = None
