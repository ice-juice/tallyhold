"""版本号一致性。

版本号写在三个互不相干的地方：后端 FastAPI、前端 package.json、安装包
脚本。漂移的后果是装出两个同号但内容不同的包，所以这里锁住它们。
"""

from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SEMVER = re.compile(r"^\d+\.\d+\.\d+$")


def backend_version() -> str:
    text = (ROOT / "backend" / "app" / "main.py").read_text(encoding="utf-8")
    match = re.search(r'FastAPI\([^)]*version="([^"]+)"', text)
    assert match, "backend/app/main.py 里没找到 FastAPI(version=...)"
    return match.group(1)


def frontend_version() -> str:
    data = json.loads((ROOT / "frontend" / "package.json").read_text(encoding="utf-8"))
    return str(data["version"])


def lock_versions() -> list[str]:
    data = json.loads((ROOT / "frontend" / "package-lock.json").read_text(encoding="utf-8"))
    return [str(data["version"]), str(data["packages"][""]["version"])]


def installer_version() -> str:
    text = (ROOT / "installer" / "tallyhold.iss").read_text(encoding="utf-8")
    match = re.search(r'#define\s+MyAppVersion\s+"([^"]+)"', text)
    assert match, "installer/tallyhold.iss 里没找到 MyAppVersion"
    return match.group(1)


def test_version_is_semver():
    assert SEMVER.match(backend_version())


def test_backend_frontend_and_installer_agree():
    backend = backend_version()
    assert frontend_version() == backend
    assert installer_version() == backend


def test_package_lock_matches_package_json():
    """npm 会用 lock 里的版本，改了 package.json 忘了 lock 就对不上。"""
    for found in lock_versions():
        assert found == frontend_version()


def test_installer_filename_follows_the_version():
    """安装包文件名要带版本号，否则两个版本的产物会互相覆盖。"""
    text = (ROOT / "installer" / "tallyhold.iss").read_text(encoding="utf-8")
    assert "OutputBaseFilename=tallyhold-setup-{#MyAppVersion}" in text
