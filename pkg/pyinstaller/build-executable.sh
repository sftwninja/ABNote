#!/bin/bash
# Build single executable for ABNote using PyInstaller
set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"

cd "$PROJECT_ROOT"

echo "=== Building ABNote executable with PyInstaller ==="

# Install PyInstaller if not present
pip show pyinstaller > /dev/null 2>&1 || pip install pyinstaller

# Build
pyinstaller \
    --name=abnote \
    --onefile \
    --windowed \
    --icon=data/icons/abnote.svg \
    --add-data="data:data" \
    --hidden-import=PySide6.QtSvg \
    --hidden-import=PySide6.QtPrintSupport \
    --collect-all=pdfplumber \
    --collect-all=pdfminer \
    --clean \
    src/abnote/__main__.py

echo ""
echo "=== Build complete ==="
echo "Executable: $PROJECT_ROOT/dist/abnote"
ls -lh dist/abnote
