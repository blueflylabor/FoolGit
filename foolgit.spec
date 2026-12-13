# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_submodules

hiddenimports = ['PyQt6', 'PyQt6.QtWidgets', 'PyQt6.QtCore', 'PyQt6.QtGui']
hiddenimports += collect_submodules('foolgit_pkg.gui')


a = Analysis(
    ['foolgit-gui'],
    pathex=[],
    binaries=[],
    datas=[('foolgit_pkg', 'foolgit_pkg')],
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='FoolGit',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=['foolgit_pkg/assets/FoolGit.icns'],
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='FoolGit',
)
app = BUNDLE(
    coll,
    name='FoolGit.app',
    icon='foolgit_pkg/assets/FoolGit.icns',
    bundle_identifier='com.foolgit.app',
)
