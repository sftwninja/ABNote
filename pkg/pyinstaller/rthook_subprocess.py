# Runtime hook to fix subprocess calls in PyInstaller bundle
# Prevents bundled libraries from interfering with system tools

import os
import subprocess

# Save original environment
_original_env = os.environ.copy()

# Libraries that should use system versions, not bundled ones
_problematic_vars = ['LD_LIBRARY_PATH', 'LD_PRELOAD']

_original_run = subprocess.run
_original_popen_init = subprocess.Popen.__init__


def _clean_env(env=None):
    """Remove PyInstaller's library paths from environment for subprocess calls."""
    if env is None:
        env = os.environ.copy()
    else:
        env = env.copy()

    for var in _problematic_vars:
        if var in env:
            # Remove paths that point to PyInstaller's temp directory
            paths = env[var].split(os.pathsep)
            cleaned = [p for p in paths if '_MEI' not in p and '/tmp/' not in p]
            if cleaned:
                env[var] = os.pathsep.join(cleaned)
            else:
                del env[var]

    return env


def _patched_run(*args, **kwargs):
    """Patched subprocess.run that cleans environment."""
    if 'env' not in kwargs:
        kwargs['env'] = _clean_env()
    else:
        kwargs['env'] = _clean_env(kwargs['env'])
    return _original_run(*args, **kwargs)


def _patched_popen_init(self, *args, **kwargs):
    """Patched Popen.__init__ that cleans environment."""
    if 'env' not in kwargs:
        kwargs['env'] = _clean_env()
    else:
        kwargs['env'] = _clean_env(kwargs['env'])
    return _original_popen_init(self, *args, **kwargs)


# Apply patches
subprocess.run = _patched_run
subprocess.Popen.__init__ = _patched_popen_init
