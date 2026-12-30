"""Crash-safe JSON files."""

import json
import os
import sys
import tempfile
from pathlib import Path

VERSION = 1


def load(path, default):
    """Return the stored data, or `default` if it is missing or unreadable.

    `default` also sets the expected type. A damaged file is kept as `.bak`.
    """
    path = Path(path)
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
        data = document["data"]
        if not isinstance(data, type(default)):
            raise ValueError("unexpected data type")
        return data
    except FileNotFoundError:
        return default
    except (ValueError, KeyError, TypeError) as error:
        backup = path.with_name(path.name + ".bak")
        print(f"pipit: {path} is damaged ({error}); kept as {backup}", file=sys.stderr)
        try:
            os.replace(path, backup)
        except OSError:
            pass
        return default
    except OSError as error:
        print(f"pipit: cannot read {path}: {error}", file=sys.stderr)
        return default


def save(path, data):
    """Write to a temporary file, then rename. Returns False on failure."""
    path = Path(path)
    temporary = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        # mkstemp creates the file readable by the user only.
        handle, temporary = tempfile.mkstemp(prefix=path.name, dir=path.parent)
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            json.dump({"version": VERSION, "data": data}, stream, ensure_ascii=False)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        return True
    except OSError as error:
        print(f"pipit: cannot save {path}: {error}", file=sys.stderr)
        if temporary and os.path.exists(temporary):
            os.unlink(temporary)
        return False


def delete_files(folder):
    """Delete all files in `folder` but leave the folders. WebKit's network
    process crashes if its cache folders go away while it runs."""
    for parent, _folders, files in os.walk(folder):
        for name in files:
            try:
                os.unlink(os.path.join(parent, name))
            except OSError:
                pass  # WebKit deletes files too.
