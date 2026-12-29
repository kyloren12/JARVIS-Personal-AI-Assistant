# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for the JARVIS Windows desktop bundle.

Run from the project root through build_windows.bat:
    .venv\\Scripts\\python.exe -m PyInstaller --noconfirm --clean --distpath dist-windows --workpath build\\pyinstaller packaging\\jarvis.spec
"""

from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules

ROOT = Path(SPECPATH).resolve().parent

hiddenimports = (
    collect_submodules("app")
    + collect_submodules("uvicorn")
    + collect_submodules("webview")
    + ["websockets", "h11", "httpx", "httpcore", "onnxruntime", "cv2", "numpy", "psutil", "cryptography", "pypdf"]
)

a = Analysis(
    [str(ROOT / "desktop" / "jarvis_desktop.py")],
    pathex=[str(ROOT / "backend")],
    binaries=[],
    datas=[
        (str(ROOT / "backend" / "models"), "backend/models"),
        (str(ROOT / "frontend" / "dist"), "frontend/dist"),
    ],
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "matplotlib", "pytest", "IPython"],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="JARVIS",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="JARVIS",
)
