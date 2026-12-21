# -*- mode: python ; coding: utf-8 -*-

import os


a = Analysis(
    ['lanzador.py'],
    pathex=[],
    binaries=[],
    datas=[('templates', 'templates'), ('static', 'static'), ('staticfiles', 'staticfiles')],
    hiddenimports=[
        'PySide6.QtCore',
        'PySide6.QtGui',
        'PySide6.QtNetwork',
        'PySide6.QtWebChannel',
        'PySide6.QtWebEngineCore',
        'PySide6.QtWebEngineWidgets',
        'PySide6.QtWidgets',
        'qtpy',
        'reportlab.graphics.barcode.common',
        'reportlab.graphics.barcode.code128',
        'reportlab.graphics.barcode.code39',
        'reportlab.graphics.barcode.code93',
        'reportlab.graphics.barcode.ecc200datamatrix',
        'reportlab.graphics.barcode.usps',
        'reportlab.graphics.barcode.usps4s',
        'webview.platforms.qt',
        'whitenoise.middleware',
        'whitenoise.storage',
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['clr', 'clr_loader', 'pythonnet'],
    noarchive=False,
    optimize=0,
)
a.datas = [entry for entry in a.datas if entry[0] != 'db.sqlite3']
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='ControlStock',
    icon=os.path.join(SPECPATH, 'static', 'img', 'BribBur.ico'),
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
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='ControlStock',
)
