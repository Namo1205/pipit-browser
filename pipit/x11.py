"""What GTK leaves to the window manager: staying on top, and an icon of its own.

Only for windows on X11, where any program may ask the window manager. On Wayland
only the user can do this, from the window's own menu.
"""

import ctypes

_CLIENT_MESSAGE = 33
_TO_WINDOW_MANAGER = 1 << 20 | 1 << 19


class _Message(ctypes.Structure):
    _fields_ = [("type", ctypes.c_int), ("serial", ctypes.c_ulong), ("send_event", ctypes.c_int),
                ("display", ctypes.c_void_p), ("window", ctypes.c_ulong),
                ("message_type", ctypes.c_ulong), ("format", ctypes.c_int),
                ("data", ctypes.c_long * 5)]


class _Event(ctypes.Union):
    _fields_ = [("message", _Message), ("room", ctypes.c_long * 24)]


class _ClassHint(ctypes.Structure):
    _fields_ = [("name", ctypes.c_char_p), ("group", ctypes.c_char_p)]


def _xid(window):
    """The number of a GTK window that is on the screen, or 0."""
    surface = window.get_surface()
    return surface.get_xid() if hasattr(surface, "get_xid") else 0


def _with_display(run):
    try:
        library = ctypes.CDLL("libX11.so.6")
    except OSError:
        return False
    library.XOpenDisplay.restype = ctypes.c_void_p
    library.XInternAtom.restype = ctypes.c_ulong
    library.XDefaultRootWindow.restype = ctypes.c_ulong
    display = library.XOpenDisplay(None)
    if not display:
        return False
    display = ctypes.c_void_p(display)
    run(library, display)
    library.XSync(display, 0)
    library.XCloseDisplay(display)
    return True


def keep_above(window):
    """Ask for a window to stay above all others. False if that cannot be asked."""
    xid = _xid(window)

    def send(library, display):
        def atom(name):
            return library.XInternAtom(display, name, 0)

        event = _Event()
        event.message.type = _CLIENT_MESSAGE
        event.message.send_event = 1
        event.message.window = xid
        event.message.message_type = atom(b"_NET_WM_STATE")
        event.message.format = 32
        # Add this state, and that one, as a program and not as a pager
        event.message.data[:] = (1, atom(b"_NET_WM_STATE_ABOVE"), atom(b"_NET_WM_STATE_STICKY"),
                                 1, 0)
        root = library.XDefaultRootWindow(display)
        library.XSendEvent(display, ctypes.c_ulong(root), 0, ctypes.c_long(_TO_WINDOW_MANAGER),
                           ctypes.byref(event))

    return bool(xid) and _with_display(send)


def set_class(window, name):
    """Belong to another entry of the system's menu, with its icon and name."""
    xid, text = _xid(window), name.encode()

    def change(library, display):
        library.XSetClassHint(display, ctypes.c_ulong(xid),
                              ctypes.byref(_ClassHint(text, text)))

    return bool(xid) and _with_display(change)
