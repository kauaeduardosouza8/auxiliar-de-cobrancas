# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path

raiz=Path(SPECPATH)
icone=raiz/"assets"/"app_icon.ico"
qml=raiz/"qml"
extensao=raiz/"extensao_whatsapp_chrome"
arquivos_extensao=[
    (str(extensao/nome),extensao.name)
    for nome in ("manifest.json","background.js","conectar.html","conectar.js")
]

a=Analysis(
    [str(raiz/"main.pyw")],
    pathex=[str(raiz)],
    binaries=[],
    datas=[(str(icone),"assets"),(str(qml),"qml")]+arquivos_extensao,
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz=PYZ(a.pure)

exe=EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Auxiliar de Cobrancas",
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
    icon=str(icone),
)

coll=COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name="Auxiliar de Cobrancas",
)
