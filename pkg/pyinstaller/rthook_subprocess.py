# Runtime hook to fix library path conflicts in PyInstaller bundle
# Cleans LD_LIBRARY_PATH at startup to prevent bundled libs from
# interfering with system tools (tesseract, xdg-open, /bin/sh, etc.)

import os
import sys

def _clean_library_path():
    """Remove PyInstaller's temp directory from LD_LIBRARY_PATH."""
    for var in ['LD_LIBRARY_PATH', 'LD_PRELOAD']:
        if var in os.environ:
            paths = os.environ[var].split(os.pathsep)
            # Remove paths containing PyInstaller's temp dir markers
            cleaned = [p for p in paths if '_MEI' not in p]
            if cleaned:
                os.environ[var] = os.pathsep.join(cleaned)
            else:
                del os.environ[var]

# Clean at import time (before Qt or anything else runs)
_clean_library_path()
