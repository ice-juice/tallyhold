"""通知发送用的本机代理。Telegram 走 HTTP/SOCKS5；邮件走 SOCKS5。"""

from __future__ import annotations

import urllib.request
from typing import Any
from urllib.parse import quote

from backend.app.services.local_secrets import as_bool, get_secret


def _secret(key: str) -> str:
    try:
        return (get_secret(key) or "").strip()
    except Exception:
        return ""


def proxy_settings() -> dict[str, Any] | None:
    if not as_bool(_secret("proxy_enabled")):
        return None
    host = _secret("proxy_host")
    port_raw = _secret("proxy_port") or "7890"
    if not host:
        return None
    try:
        port = int(port_raw)
    except ValueError:
        return None
    if port <= 0 or port > 65535:
        return None
    kind = (_secret("proxy_type") or "http").lower()
    if kind not in ("http", "https", "socks5"):
        kind = "http"
    return {
        "type": kind,
        "host": host,
        "port": port,
        "user": _secret("proxy_user"),
        "password": _secret("proxy_password"),
    }


def channel_uses_proxy(channel: str) -> bool:
    cfg = proxy_settings()
    if not cfg:
        return False
    if channel == "telegram":
        return as_bool(_secret("telegram_use_proxy"), default=True)
    if channel == "card_telegram":
        return as_bool(_secret("card_telegram_use_proxy"), default=True)
    if channel == "email":
        return as_bool(_secret("email_use_proxy"), default=False)
    if channel == "bark":
        return as_bool(_secret("bark_use_proxy"), default=True)
    if channel == "card_bark":
        return as_bool(_secret("card_bark_use_proxy"), default=True)
    return False


def _auth_prefix(cfg: dict[str, Any]) -> str:
    user = cfg.get("user") or ""
    password = cfg.get("password") or ""
    if not user:
        return ""
    return f"{quote(str(user), safe='')}:{quote(str(password), safe='')}@"


def http_proxy_url(cfg: dict[str, Any]) -> str:
    scheme = "http" if cfg["type"] in ("http", "https") else "socks5"
    return f"{scheme}://{_auth_prefix(cfg)}{cfg['host']}:{cfg['port']}"


def http_opener(channel: str):
    """HTTP/SOCKS5 opener for a notify channel. None means direct connection."""
    if not channel_uses_proxy(channel):
        return None
    cfg = proxy_settings()
    if not cfg:
        return None
    if cfg["type"] == "socks5":
        try:
            import socks
            from sockshandler import SocksiPyHandler
        except ImportError:
            raise RuntimeError("SOCKS5 需要安装 PySocks：pip install PySocks")
        handler = SocksiPyHandler(
            socks.SOCKS5,
            cfg["host"],
            int(cfg["port"]),
            username=cfg["user"] or None,
            password=cfg["password"] or None,
        )
        return urllib.request.build_opener(handler)
    url = http_proxy_url(cfg)
    return urllib.request.build_opener(urllib.request.ProxyHandler({"http": url, "https": url}))


def telegram_opener(channel: str = "telegram"):
    return http_opener(channel)


def wrap_smtp_socket(host: str, port: int, timeout: float):
    if not channel_uses_proxy("email"):
        return None
    cfg = proxy_settings()
    if not cfg:
        return None
    if cfg["type"] != "socks5":
        raise RuntimeError("邮件代理仅支持 SOCKS5，请在代理页改类型或关闭邮件走代理")
    try:
        import socks
    except ImportError as exc:
        raise RuntimeError("SOCKS5 需要安装 PySocks：pip install PySocks") from exc
    sock = socks.socksocket()
    sock.settimeout(timeout)
    sock.set_proxy(
        socks.SOCKS5,
        cfg["host"],
        int(cfg["port"]),
        True,
        cfg["user"] or None,
        cfg["password"] or None,
    )
    sock.connect((host, port))
    return sock
