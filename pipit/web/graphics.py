"""Low memory graphics. `apply` must run before GTK is imported."""

import os
from pathlib import Path

# Read by GTK or WebKit at startup. GDK_DEBUG is for GTK up to 4.14,
# GDK_DISABLE for later versions.
_VARIABLES = {
    "GSK_RENDERER": "cairo",
    "GDK_DEBUG": "gl-disable,vulkan-disable",
    "GDK_DISABLE": "gl,vulkan",
    "WEBKIT_DISABLE_DMABUF_RENDERER": "1",
}
_DRIVERS = "__EGL_VENDOR_LIBRARY_FILENAMES"
_MESA = "/usr/share/glvnd/egl_vendor.d/50_mesa.json"
_added = []


def apply():
    """Turn GPU use off. Values set by the user win."""
    for name, value in _VARIABLES.items():
        if name not in os.environ:
            os.environ[name] = value
            _added.append(name)


def skip_drivers():
    """Keep graphics drivers out of memory. Call before the first page opens.

    This process never draws with one, but WebKit would load them all: 15 MB.
    Pages may need one for 3D. If the computer has two graphics chips, theirs is
    the smaller driver, which also lets the bigger chip rest.
    """
    if "WEBKIT_DISABLE_DMABUF_RENDERER" not in _added or _DRIVERS in os.environ:
        return
    import ctypes
    os.environ[_DRIVERS] = os.devnull
    try:  # The list of drivers is read once, at the first call.
        find = ctypes.CDLL("libEGL.so.1").eglGetDisplay
        find.argtypes, find.restype = [ctypes.c_void_p], ctypes.c_void_p
        find(None)
    except (OSError, AttributeError):
        pass
    if _chips() != {"nvidia"} and os.path.exists(_MESA):
        os.environ[_DRIVERS] = _MESA
        _added.append(_DRIVERS)
    else:
        del os.environ[_DRIVERS]


def _chips():
    return {os.path.basename(os.path.realpath(card / "device" / "driver"))
            for card in Path("/sys/class/drm").glob("renderD*")}


def added_variables():
    """Names that programs started by Pipit must not inherit."""
    return tuple(_added)
