"""Process-wide protection for what the user types."""

import resource


def no_crash_dumps():
    """Keep typed passwords out of crash files.

    Ubuntu pipes crash dumps to a reporter, which Linux skips only when the
    limit is exactly 1. Web processes inherit it.
    """
    try:
        _, hard = resource.getrlimit(resource.RLIMIT_CORE)
        resource.setrlimit(resource.RLIMIT_CORE, (1, hard))
    except (OSError, ValueError):
        pass


def base_domain(host):
    """The part of a host its owner registered: `evil.com` in `google.evil.com`."""
    import gi
    gi.require_version("Soup", "3.0")
    from gi.repository import GLib, Soup
    try:
        return Soup.tld_get_base_domain(host)
    except GLib.Error:  # An IP address or a local name.
        return host
