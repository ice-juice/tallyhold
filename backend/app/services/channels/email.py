"""邮件 SMTP 发送渠道。配置优先读本机加密文件，其次环境变量。"""

from __future__ import annotations

import os
import smtplib
from email.message import EmailMessage


def _cfg(name: str, secret_key: str, default: str = "", *, strip: bool = True) -> str:
    try:
        from backend.app.services.local_secrets import resolve

        value = resolve(secret_key, name, strip=strip)
    except Exception:
        value = os.environ.get(name, "")
        if strip and name != "SMTP_PASSWORD":
            value = (value or "").strip()
    if not value:
        return default
    return value


def _safe_error(exc: BaseException, password: str) -> str:
    text = str(exc).strip() or type(exc).__name__
    if password and password in text:
        text = text.replace(password, "******")
    return text


def _smtp_config() -> tuple[dict[str, object] | None, str | None]:
    host = _cfg("SMTP_HOST", "smtp_host")
    user = _cfg("SMTP_USER", "smtp_user")
    password = _cfg("SMTP_PASSWORD", "smtp_password", strip=False)
    from_addr = _cfg("SMTP_FROM", "smtp_from") or user
    port_raw = _cfg("SMTP_PORT", "smtp_port", "587") or "587"

    missing: list[str] = []
    if not host:
        missing.append("SMTP_HOST")
    if not user:
        missing.append("SMTP_USER")
    if password == "":
        missing.append("SMTP_PASSWORD")
    if missing:
        return None, "缺少 SMTP 配置: " + ", ".join(missing)

    try:
        port = int(port_raw)
    except (TypeError, ValueError):
        return None, "SMTP_PORT 无效"
    if port <= 0 or port > 65535:
        return None, "SMTP_PORT 无效"

    return {
        "host": host,
        "port": port,
        "user": user,
        "password": password,
        "from_addr": from_addr,
    }, None


def _send_smtp(cfg: dict[str, object], msg: EmailMessage, password: str) -> None:
    from backend.app.services.channels.proxy import wrap_smtp_socket

    host = str(cfg["host"])
    port = int(cfg["port"])
    sock = wrap_smtp_socket(host, port, 30)
    if sock is None:
        with smtplib.SMTP(host, port, timeout=30) as smtp:
            _login_and_send(smtp, cfg, msg, password)
        return

    smtp = smtplib.SMTP(timeout=30)
    try:
        smtp.sock = sock
        smtp.file = None
        smtp._host = host
        code, _reply = smtp.getreply()
        if code != 220:
            raise smtplib.SMTPConnectError(code, "代理建立 SMTP 连接失败")
        _login_and_send(smtp, cfg, msg, password)
    finally:
        try:
            smtp.quit()
        except Exception:
            smtp.close()


def _login_and_send(smtp: smtplib.SMTP, cfg: dict[str, object], msg: EmailMessage, password: str) -> None:
    smtp.ehlo()
    smtp.starttls()
    smtp.ehlo()
    smtp.login(str(cfg["user"]), password)
    smtp.send_message(msg)


def send_email(to: str, subject: str, body: str, *, html: str | None = None) -> dict:
    password = ""
    try:
        cfg, err = _smtp_config()
        if err or cfg is None:
            return {"ok": False, "error": err or "SMTP 配置无效"}

        password = str(cfg["password"])
        recipient = (to or "").strip() if isinstance(to, str) else str(to or "").strip()
        if not recipient:
            return {"ok": False, "error": "收件人为空"}

        msg = EmailMessage()
        msg["From"] = str(cfg["from_addr"])
        msg["To"] = recipient
        msg["Subject"] = subject if isinstance(subject, str) else str(subject or "")
        msg.set_content(body if isinstance(body, str) else str(body or ""))
        if html:
            msg.add_alternative(html, subtype="html")

        _send_smtp(cfg, msg, password)
        return {"ok": True}
    except Exception as exc:
        return {"ok": False, "error": _safe_error(exc, password)}
