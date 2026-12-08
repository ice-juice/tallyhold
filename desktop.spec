# -*- mode: python ; coding: utf-8 -*-
# 仅打包前端构建产物与代码。不要把 data/secrets.enc、data/cards.enc、.local.key、app.db 打进包。

from pathlib import Path

from PyInstaller.utils.hooks import collect_dynamic_libs, collect_submodules

ROOT = Path(SPECPATH)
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
