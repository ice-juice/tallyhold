"""版本号一致性。

Python 侧只有一个来源：config.APP_VERSION。main.py 和 desktop.spec 都从
那里取。前端 package.json / package-lock.json 和安装包脚本读不到 Python，
只能靠这里锁住 —— 漂移的后果是装出两个同号但内容不同的包。
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from backend.app.config import APP_VERSION

ROOT = Path(__file__).resolve().parents[2]
SEMVER = re.compile(r"^\d+\.\d+\.\d+$")


def _read(*parts: str) -> str:
    return (ROOT.joinpath(*parts)).read_text(encoding="utf-8")


def test_version_is_semver():
    assert SEMVER.match(APP_VERSION), APP_VERSION


def test_version_fits_the_windows_version_resource():
    """exe 的 FixedFileInfo 要四段数字，段数超了打包会在 spec 里炸。"""
    parts = APP_VERSION.split(".")
    assert len(parts) <= 4
    assert all(p.isdigit() for p in parts)


def test_main_uses_the_constant_instead_of_a_literal():
    text = _read("backend", "app", "main.py")
    assert "version=APP_VERSION" in text
    # 写死的版本号会绕过唯一来源。
    assert not re.search(r'FastAPI\([^)]*version="\d', text)


def test_frontend_package_json_matches():
    data = json.loads(_read("frontend", "package.json"))
    assert data["version"] == APP_VERSION


def test_package_lock_matches():
    """npm 用的是 lock 里的版本，改了 package.json 忘了 lock 就对不上。"""
    data = json.loads(_read("frontend", "package-lock.json"))
    assert data["version"] == APP_VERSION
    assert data["packages"][""]["version"] == APP_VERSION


def test_installer_script_matches():
    text = _read("installer", "tallyhold.iss")
    match = re.search(r'#define\s+MyAppVersion\s+"([^"]+)"', text)
    assert match, "installer/tallyhold.iss 里没找到 MyAppVersion"
    assert match.group(1) == APP_VERSION


def test_installer_filename_follows_the_version():
    """安装包文件名要带版本号，否则两个版本的产物会互相覆盖。"""
    assert "OutputBaseFilename=tallyhold-setup-{#MyAppVersion}" in _read(
        "installer", "tallyhold.iss"
    )


def test_spec_builds_the_version_resource_from_the_constant():
    """exe 的版本资源必须由 APP_VERSION 生成，不能是另写一份静态文件。"""
    spec = _read("desktop.spec")
    assert "APP_VERSION" in spec
    assert 'config.py' in spec
    assert "version=str(VERSION_FILE)" in spec
    assert "_write_version_resource" in spec
