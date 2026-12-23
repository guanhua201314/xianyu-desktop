# -*- mode: python ; coding: utf-8 -*-
block_cipher = None

a = Analysis(
    ['fishwatch_desktop.py'],
    pathex=[],
    binaries=[],
    datas=[
        ('fishwatch/static', 'fishwatch/static'),
        ('handoff/acceptance/rules.json', 'handoff/acceptance'),
        ('handoff/acceptance/events.jsonl', 'handoff/acceptance'),
    ],
    hiddenimports=['pystray', 'PIL'],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)
pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)
exe = EXE(
    pyz, a.scripts, [], exclude_binaries=True,
    name='FishWatch', debug=False, bootloader_ignore_signals=False,
    strip=False, upx=False, console=False,
)
coll = COLLECT(exe, a.binaries, a.zipfiles, a.datas, name='FishWatch-win-x64')
