"""Where Pipit keeps its files (XDG base directories).

The first profile uses the folders themselves, any other `profiles/<id>` inside them.
"""

import os
from pathlib import Path


def _base(variable, fallback, profile):
    value = os.environ.get(variable, "")
    root = Path(value) if os.path.isabs(value) else Path.home() / fallback
    return root / "pipit" / "profiles" / profile if profile else root / "pipit"


def config_dir(profile=""):
    return _base("XDG_CONFIG_HOME", ".config", profile)


def data_dir(profile=""):
    return _base("XDG_DATA_HOME", ".local/share", profile)


def cache_dir(profile=""):
    return _base("XDG_CACHE_HOME", ".cache", profile)


def ensure(path):
    """Create a private directory if needed and return it."""
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    path.chmod(0o700)
    return path
