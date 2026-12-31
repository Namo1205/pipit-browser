"""Start Pipit, after checking that the system packages are there."""

import sys

PACKAGES = "python3-gi gir1.2-gtk-4.0 gir1.2-webkit-6.0"


def _missing():
    """Name what cannot be loaded, without loading WebKit itself."""
    try:
        import gi
    except ImportError:
        return "PyGObject"
    repository = gi.Repository.get_default()
    for name, version in (("Gtk", "4.0"), ("WebKit", "6.0")):
        if version not in repository.enumerate_versions(name):
            return f"{name} {version}"
        gi.require_version(name, version)
    gi.require_version("Gdk", "4.0")
    return ""


def _sandbox_blocked():
    """True if Ubuntu would stop WebKit's page sandbox, which ends the app."""
    try:
        with open("/proc/sys/kernel/apparmor_restrict_unprivileged_userns",
                  encoding="ascii") as stream:
            if stream.read().strip() != "1":
                return False
    except OSError:
        return False
    import subprocess
    try:
        return subprocess.run(
            ["bwrap", "--unshare-user", "--ro-bind", "/", "/", "true"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False).returncode != 0
    except OSError:
        return True


def _explain(title, message):
    print(f"{title}. {message}", file=sys.stderr)
    import shutil
    import subprocess
    if shutil.which("notify-send"):  # For launches without a terminal.
        subprocess.run(["notify-send", title, message], check=False)


def main():
    missing = _missing()
    if missing:
        _explain("Pipit cannot start",
                 f"It needs {missing}. Install it with:\n  sudo apt install {PACKAGES}")
        return 1
    if _sandbox_blocked():
        _explain("Pipit cannot start",
                 "Ubuntu is blocking the sandbox that isolates web pages. Install or reinstall "
                 "the pipit-browser package. To run from source after that:\n"
                 "  aa-exec -p pipit-browser -- ./run.py")
        return 1

    from .web import hardening
    hardening.no_crash_dumps()
    from .core import old_name
    old_name.move()
    from .core.settings import Settings
    from .web import graphics
    if "--reopen" in sys.argv:
        graphics.forget_last_run()
    graphics.apply(Settings()["graphics"])
    from .app import App
    app = App()
    code = app.run(sys.argv)
    if app.restart:
        import os
        os.execv("/usr/bin/pipit-browser", ["pipit-browser", "--reopen"])
    return code


if __name__ == "__main__":
    sys.exit(main())
