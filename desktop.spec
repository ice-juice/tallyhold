# -*- mode: python ; coding: utf-8 -*-
# 仅打包前端构建产物与代码。不要把 data/secrets.enc、data/cards.enc、.local.key、app.db 打进包。

import re
from pathlib import Path

from PyInstaller.utils.hooks import collect_dynamic_libs, collect_submodules

ROOT = Path(SPECPATH)


def _app_version() -> str:
    """从 config.py 读版本号。正则读而不 import，免得打包脚本去拉业务依赖。"""
    text = (ROOT / "backend" / "app" / "config.py").read_text(encoding="utf-8")
    match = re.search(r'^APP_VERSION\s*=\s*"([^"]+)"', text, re.M)
    if not match:
        raise SystemExit("backend/app/config.py 里没找到 APP_VERSION")
    return match.group(1)


def _write_version_resource(version: str) -> Path:
    """生成 exe 的版本资源（右键属性→详细信息里显示的内容）。

    每次打包都按 APP_VERSION 重新生成，所以不会和代码里的版本号脱节。
    FixedFileInfo 要的是四段数字，补零到四段。
    """
    parts = [int(x) for x in version.split(".")][:4]
    quad = tuple(parts + [0] * (4 - len(parts)))
    body = f"""VSVersionInfo(
  ffi=FixedFileInfo(
    filevers={quad},
    prodvers={quad},
    mask=0x3f,
    flags=0x0,
    OS=0x40004,
    fileType=0x1,
    subtype=0x0,
    date=(0, 0),
  ),
  kids=[
    StringFileInfo([
      StringTable('040904B0', [
        StringStruct('CompanyName', 'TallyHold'),
        StringStruct('FileDescription', 'TallyHold'),
        StringStruct('FileVersion', '{version}'),
        StringStruct('InternalName', 'tallyhold'),
        StringStruct('OriginalFilename', 'tallyhold.exe'),
        StringStruct('ProductName', 'TallyHold'),
        StringStruct('ProductVersion', '{version}'),
      ]),
    ]),
    VarFileInfo([VarStruct('Translation', [0x409, 1200])]),
  ],
)
"""
    out = ROOT / "build" / "version_info.txt"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(body, encoding="utf-8")
    return out


APP_VERSION = _app_version()
VERSION_FILE = _write_version_resource(APP_VERSION)
try:
    import webview

    _hookspath = [str(Path(webview.__file__).resolve().parent / "__pyinstaller")]
except Exception:
    _hookspath = []
FORBIDDEN_SUFFIXES = ("secrets.enc", "cards.enc", ".local.key", "app.db")

hidden = collect_submodules("backend")
hidden += collect_submodules("uvicorn")
hidden += [
    "webview",
    "webview.platforms.winforms",
    "webview.platforms.edgechromium",
    "pystray",
    "pystray._win32",
    "PIL",
    "PIL.Image",
    "PIL.ImageDraw",
    "PIL.ImageFont",
    "clr",
    "clr_loader",
    "pythonnet",
]


def _safe_datas(items):
    kept = []
    for item in items:
        text = "/".join(str(part) for part in item).replace("\\", "/")
        if any(token in text for token in FORBIDDEN_SUFFIXES):
            continue
        kept.append(item)
    return kept


a = Analysis(
    [str(ROOT / "desktop.py")],
    pathex=[str(ROOT)],
    binaries=collect_dynamic_libs("pythonnet") + collect_dynamic_libs("webview"),
    datas=[
        (str(ROOT / "frontend" / "dist"), "frontend/dist"),
        (str(ROOT / "assets" / "app.ico"), "assets"),
        (str(ROOT / "assets" / "app.png"), "assets"),
    ],
    hiddenimports=hidden,
    hookspath=_hookspath,
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)
a.datas = _safe_datas(a.datas)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="tallyhold",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    icon=str(ROOT / "assets" / "app.ico"),
    version=str(VERSION_FILE),
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    name="tallyhold",
)
