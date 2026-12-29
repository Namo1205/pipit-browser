"""Compile the filter lists, in a process of its own.

Compiling needs several hundred MB for a few seconds. Ending the process gives
all of it back. Run with: python3 -m pipit.web.compile_filters
"""

import json
import os
import sys

import gi

gi.require_version("WebKit", "6.0")
from gi.repository import GLib, WebKit  # noqa: E402

from ..core import blockrules, paths  # noqa: E402
from ..core.filterlist import Rules  # noqa: E402
from . import filter_files  # noqa: E402

MAX_RULES = 150000  # WebKit's limit.


def main():
    os.nice(10)
    name = filter_files.identifier()
    rules = Rules()
    for path in filter_files.files():
        text = filter_files.read(path)
        rules.add_list(text)
        if path.name.startswith(filter_files.EXTRA):
            rules.domains |= blockrules.parse(text)  # Hosts files and plain domains.
    source = json.dumps(rules.result()[-MAX_RULES:]).encode()
    del rules

    folder = paths.ensure(filter_files.compiled_dir())
    store = WebKit.UserContentFilterStore.new(str(folder))
    loop, status = GLib.MainLoop(), []

    def saved(_store, result):
        try:
            store.save_finish(result)
            status.append(0)
        except GLib.Error as error:
            print(f"pipit: could not compile ad filters: {error.message}", file=sys.stderr)
            status.append(1)
        loop.quit()

    store.save(name, GLib.Bytes.new(source), None, saved)
    loop.run()
    return status[0]


if __name__ == "__main__":
    sys.exit(main())
