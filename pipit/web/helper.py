"""Start one of Pipit's own modules in a process of its own, which saves memory here."""

import os
import sys
from pathlib import Path

from gi.repository import Gio


def run(module):
    """Returns the process. Raises GLib.Error if it cannot start."""
    launcher = Gio.SubprocessLauncher.new(Gio.SubprocessFlags.NONE)
    root = str(Path(__file__).parent.parent.parent)
    launcher.setenv("PYTHONPATH", os.pathsep.join(
        p for p in (root, os.environ.get("PYTHONPATH")) if p), True)
    # Never run a file with a fitting name from the folder that Pipit was started in.
    launcher.set_cwd("/")
    return launcher.spawnv([sys.executable, "-P", "-m", module])
