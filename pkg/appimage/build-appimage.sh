#!/bin/bash
# Build AppImage for ABNote
# Requires: python3, pip, wget

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
BUILD_DIR="$PROJECT_ROOT/build/appimage"
APP_DIR="$BUILD_DIR/ABNote.AppDir"
VERSION="1.0.0"

echo "=== Building ABNote AppImage ==="
echo "Project root: $PROJECT_ROOT"
echo "Build dir: $BUILD_DIR"

# Clean previous build
rm -rf "$BUILD_DIR"
mkdir -p "$BUILD_DIR"

# Download python-appimage tool if not present
if ! command -v python-appimage &> /dev/null; then
    echo "Installing python-appimage..."
    pip install python-appimage
fi

# Build AppImage using python-appimage
cd "$PROJECT_ROOT"

python-appimage build app \
    --python-version=3.11 \
    --name=ABNote \
    --icon=data/icons/abnote.svg \
    --linux-tag=manylinux_2_28_x86_64 \
    . \
    -r requirements.txt

# Move result to build dir
mv ABNote-*.AppImage "$BUILD_DIR/" 2>/dev/null || true

echo ""
echo "=== Build complete ==="
echo "AppImage location: $BUILD_DIR/"
ls -la "$BUILD_DIR/"*.AppImage 2>/dev/null || echo "AppImage not found in expected location"
