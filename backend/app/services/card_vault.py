"""信用卡完整卡号的本机加密保险库。

卡号不入 app.db、不进导出、不进通知、不进打包，只落在 data/cards.enc：
Windows 用 DPAPI 绑定当前用户，其它环境退回本机随机钥。复用 local_secrets 的加密原语。
"""

from __future__ import annotations

import json
import logging
import os
import re
from pathlib import Path

from backend.app.config import CARDS_VAULT_PATH
from backend.app.services.local_secrets import _decrypt_bytes, _encrypt_bytes

logger = logging.getLogger(__name__)

_NON_DIGIT_RE = re.compile(r"[^0-9]")
MIN_PAN_LEN = 13
MAX_PAN_LEN = 19


def vault_path() -> Path:
    override = (os.environ.get("ASSET_CARDS_PATH") or "").strip()
    return Path(override) if override else CARDS_VAULT_PATH


def normalize_number(raw: str | None) -> str:
    """去掉空格和短横，只留数字。"""
    return _NON_DIGIT_RE.sub("", str(raw or ""))


def luhn_ok(digits: str) -> bool:
    if not digits.isdigit():
        return False
    total = 0
    for index, char in enumerate(reversed(digits)):
        value = int(char)
        if index % 2 == 1:
            value *= 2
            if value > 9:
                value -= 9
        total += value
    return total % 10 == 0


def validate_number(raw: str | None) -> str:
    digits = normalize_number(raw)
    if not digits:
        raise ValueError("请填写卡号")
    if not (MIN_PAN_LEN <= len(digits) <= MAX_PAN_LEN):
        raise ValueError(f"卡号位数应在 {MIN_PAN_LEN}~{MAX_PAN_LEN} 位之间")
    if not luhn_ok(digits):
        raise ValueError("卡号校验失败，请核对后重填")
    return digits


def mask_number(last4: str | None) -> str | None:
    tail = (last4 or "").strip()
    if not tail:
        return None
    return f"•••• •••• •••• {tail}"


def _read_all() -> dict[str, str]:
    target = vault_path()
    if not target.exists():
        return {}
    try:
        envelope = json.loads(target.read_text(encoding="utf-8"))
        plain = _decrypt_bytes(envelope)
        raw = json.loads(plain.decode("utf-8"))
    except Exception:
        logger.exception("读取卡号保险库失败")
        return {}
    if not isinstance(raw, dict):
        return {}
    return {str(k): str(v) for k, v in raw.items() if v}


def _write_all(data: dict[str, str]) -> None:
    target = vault_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    envelope = {"v": 1, **_encrypt_bytes(json.dumps(data, ensure_ascii=False).encode("utf-8"))}
    target.write_text(json.dumps(envelope, ensure_ascii=False), encoding="utf-8")


def set_number(card_id: int, raw: str | None) -> str:
    """写入完整卡号，返回末四位。校验失败抛 ValueError。"""
    digits = validate_number(raw)
    data = _read_all()
    data[str(card_id)] = digits
    _write_all(data)
    return digits[-4:]


def get_number(card_id: int) -> str | None:
    return _read_all().get(str(card_id)) or None


def has_number(card_id: int) -> bool:
    return bool(get_number(card_id))


def clear_number(card_id: int) -> bool:
    data = _read_all()
    if str(card_id) not in data:
        return False
    data.pop(str(card_id), None)
    _write_all(data)
    return True
