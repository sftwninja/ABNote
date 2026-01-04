# -*- mode: python ; coding: utf-8 -*-
# PyInstaller spec file for ABNote

import sys
from pathlib import Path

block_cipher = None

# Project root
PROJECT_ROOT = Path(SPECPATH).parent.parent

# Runtime hook to fix subprocess environment
RUNTIME_HOOKS = [str(Path(SPECPATH) / 'rthook_subprocess.py')]

a = Analysis(
    [str(PROJECT_ROOT / 'src' / 'abnote' / '__main__.py')],
    pathex=[str(PROJECT_ROOT / 'src')],
    binaries=[],
    datas=[
        (str(PROJECT_ROOT / 'data'), 'data'),
    ],
    hiddenimports=[
        'PySide6.QtSvg',
        'PySide6.QtPrintSupport',
        'pdfplumber',
        'pdfminer',
        'pdfminer.six',
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=RUNTIME_HOOKS,
    excludes=[],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

# Collect all pdfplumber and pdfminer modules
from PyInstaller.utils.hooks import collect_all

for pkg in ['pdfplumber', 'pdfminer']:
    try:
        pkg_datas, pkg_binaries, pkg_hiddenimports = collect_all(pkg)
        a.datas += pkg_datas
        a.binaries += pkg_binaries
        a.hiddenimports += pkg_hiddenimports
    except Exception:
        pass

# Exclude system libraries that cause conflicts with external tools
# Filter binaries - handle both 2-tuple and 3-tuple formats
EXCLUDE_LIBS = [
    'libstdc++',
    'libgcc_s',
    'libreadline',
    'libssl',
    'libcrypto',
    'libncurses',
    'libtinfo',
]

def should_exclude(entry):
    name = entry[0] if entry else ''
    return any(lib in name for lib in EXCLUDE_LIBS)

a.binaries = [b for b in a.binaries if not should_exclude(b)]

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

# For onefile builds, we need to use a.binaries, a.datas etc directly
exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='abnote',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
