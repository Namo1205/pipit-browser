"""Where Pipit keeps its files (XDG base directories)."""

import os
from pathlib import Path


def _base(variable, fallback):
    value = os.environ.get(variable, "")
    root = Path(value) if os.path.isabs(value) else Path.home() / fallback
    return root / "pipit"


def config_dir():
    return _base("XDG_CONFIG_HOME", ".config")


def data_dir():
    return _base("XDG_DATA_HOME", ".local/share")


def cache_dir():
    return _base("XDG_CACHE_HOME", ".cache")


def ensure(path):
    """Create a private directory if needed and return it."""
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    path.chmod(0o700)
    return path
