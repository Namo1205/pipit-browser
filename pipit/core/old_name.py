"""Take over the data of versions before 1.5.0, when Pipit was called Lite."""

import os
import sys
from pathlib import Path

from . import paths

_FILES = ("settings.json", "bookmarks.json", "history.json", "session.json", "cookies.sqlite",
          "cookies.sqlite-wal", "cookies.sqlite-shm", "webkit", "filters")


def move():
    """Moved, not copied, so that clearing the history leaves none behind."""
    for new in (paths.config_dir(), paths.data_dir()):
        old = Path(new).with_name("lite")
        if new.exists() or not any((old / name).is_file() for name in _FILES[:2]):
            continue
        paths.ensure(new)
        for name in _FILES:
            try:
                os.rename(old / name, new / name)
            except FileNotFoundError:
                pass
            except OSError as error:
                print(f"pipit: could not take over {old / name}: {error}", file=sys.stderr)
        try:
            old.rmdir()  # Only if nothing else is in it.
        except OSError:
            pass
