"""Low memory graphics. Must run before GTK is imported."""

import os

# Read by GTK or WebKit at startup. GDK_DEBUG is for GTK up to 4.14,
# GDK_DISABLE for later versions.
_VARIABLES = {
    "GSK_RENDERER": "cairo",
    "GDK_DEBUG": "gl-disable,vulkan-disable",
    "GDK_DISABLE": "gl,vulkan",
    "WEBKIT_DISABLE_DMABUF_RENDERER": "1",
}
_added = []


def apply():
    """Turn GPU use off. Values set by the user win."""
    for name, value in _VARIABLES.items():
        if name not in os.environ:
            os.environ[name] = value
            _added.append(name)


def added_variables():
    """Names that programs started by Pipit must not inherit."""
    return tuple(_added)
