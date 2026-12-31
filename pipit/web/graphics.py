"""Who paints: the graphics chip or the processor. `apply` must run before GTK is imported.

The chip keeps large videos smooth with less than half of the work. Painting with the
processor instead saves 100 MB in an empty window and 100 to 200 MB for every page, but at
2560 x 1440 it manages only 16 pictures per second.

A mixture, WEBKIT_SKIA_ENABLE_CPU_RENDERING, saves a quarter of the memory of the chip, but
scrolling at that size drops from 60 to 34 pictures per second with twice the work.
"""

import os
from pathlib import Path

# Read by GTK or WebKit at startup. GDK_DEBUG is for GTK up to 4.14, GDK_DISABLE for later
# versions. OpenGL must stay allowed: some pages, such as YouTube's, use it in any case, and
# without it WebKit 2.52 crashes with the whole window.
_WITH_CHIP = {"GDK_DEBUG": "vulkan-disable", "GDK_DISABLE": "vulkan"}
_WITHOUT_CHIP = {**_WITH_CHIP, "GSK_RENDERER": "cairo", "WEBKIT_DMABUF_RENDERER_FORCE_SHM": "1"}
_UNTIL_2_0_2 = {"GDK_DEBUG": "gl-disable,vulkan-disable", "GDK_DISABLE": "gl,vulkan",
                "WEBKIT_DISABLE_DMABUF_RENDERER": "1"}
_DRIVERS = "__EGL_VENDOR_LIBRARY_FILENAMES"
_MESA = "/usr/share/glvnd/egl_vendor.d/50_mesa.json"
_MESA_CHIPS = {"amdgpu", "radeon", "i915", "xe"}
_NVIDIA = "nvidia"
_added = []
saves_memory = False  # Whether the processor paints


def apply(wanted="auto"):
    """`wanted` is the setting: auto, smooth or least. Values set by the user win.

    On its own Pipit uses only chips whose driver is part of Ubuntu's Mesa. With others,
    such as Nvidia's, and in virtual machines, WebKit's pages may stay empty.
    """
    global saves_memory
    good = _main_chip() in _MESA_CHIPS and (
        _NVIDIA not in _chips().values() or os.environ.get("XDG_SESSION_TYPE") == "wayland")
    saves_memory = wanted == "least" or wanted == "auto" and not good
    for name, value in (_WITHOUT_CHIP if saves_memory else _WITH_CHIP).items():
        _add(name, value)
    if good and os.path.exists(_MESA):
        # A second chip's driver would only cost memory (35 MB), and that chip can rest.
        _add(_DRIVERS, _MESA)


def forget_last_run():
    """Pipit restarts itself with the values of the last run, perhaps of an older version."""
    for values in (_WITHOUT_CHIP, _UNTIL_2_0_2):
        for name, value in values.items():
            if os.environ.get(name) == value:
                del os.environ[name]
    if os.environ.get(_DRIVERS) == _MESA:
        del os.environ[_DRIVERS]


def _add(name, value):
    if name not in os.environ:
        os.environ[name] = value
        _added.append(name)


def _chips():
    """The driver of each graphics chip, by the chip's folder."""
    return {device: os.path.basename(os.path.realpath(device / "driver"))
            for device in {(card / "device").resolve()
                           for card in Path("/sys/class/drm").glob("renderD*")}}


def _main_chip():
    """The driver of the chip that shows the desktop, or None if that is not certain."""
    chips = _chips()
    if len(chips) == 1:
        return next(iter(chips.values()))
    for device, driver in chips.items():
        try:
            if (device / "boot_vga").read_text().strip() == "1":
                return driver
        except OSError:
            pass
    return None


def added_variables():
    """Names that programs started by Pipit must not inherit."""
    return tuple(_added)
