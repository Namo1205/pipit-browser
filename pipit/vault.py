"""Saved logins, kept by Ubuntu's keyring service in a keyring of their own.

The keyring file is encrypted with a password that Ubuntu asks for itself, so
Pipit never sees it. The site and user name are stored in the item's label:
unlike attributes, labels are encrypted on disk.
"""

from gi.repository import Gio, GLib

from .core.logins import Key
from .core.profiles import FIRST_KEYRING

OLD_KEYRING = "Lite passwords"  # Until version 1.4.0
SCHEMA = "io.github.Namo1205.Pipit.Login"
IDLE_SECONDS = 600
NEW, LOCKED, OPEN = "new", "locked", "open"


def _run(steps, done):
    """Run a generator whose yields start asynchronous calls.

    Each yield is a function taking the callback, and gives the result.
    `done(value, error)` gets what the generator returned.
    """
    def step(_source=None, result=None):
        try:
            start = steps.send(result)
        except StopIteration as end:
            done(end.value, "")
        except GLib.Error as error:
            done(None, error.message)
        else:
            start(step)
    step()


class Vault:
    def __init__(self, name=FIRST_KEYRING):
        """`name` is the keyring's. Each profile has one, with its own password."""
        self._name = name
        self._service = self._keyring = None
        self._items = {}   # Key -> address of the item in the service
        self._timer = 0
        self._usable = False
        self._opening = False
        self.on_change = lambda: None

    # Opening and locking

    @property
    def unlocked(self):
        return self._usable and not self._keyring.get_locked()

    def check(self, done):
        """`done(state, error)` with NEW, LOCKED or OPEN."""
        _run(self._check(), done)

    def _check(self):
        import gi
        gi.require_version("Secret", "1")
        from gi.repository import Secret
        if self.unlocked:
            return OPEN
        if self._opening and self._keyring:
            return LOCKED
        if not self._service:
            flags = Secret.ServiceFlags
            result = yield lambda cb: Secret.Service.get(
                flags.OPEN_SESSION | flags.LOAD_COLLECTIONS, None, cb)
            self._service = Secret.Service.get_finish(result)
        else:
            result = yield lambda cb: self._service.load_collections(None, cb)
            self._service.load_collections_finish(result)
        found = {c.get_label(): c for c in self._service.get_collections() or ()}
        self._keyring = found.get(self._name) or (
            found.get(OLD_KEYRING) if self._name == FIRST_KEYRING else None)
        if not self._keyring:
            return NEW
        if not self._keyring.get_locked():
            # Left open by a crash or by another program: ask again.
            yield from self._lock()
        return LOCKED

    def _lock(self):
        result = yield lambda cb: self._service.lock([self._keyring], None, cb)
        self._service.lock_finish(result)

    def unlock(self, done):
        """Ask for the keyring password, or for a new one the first time.

        `done(opened, error)`; opened is False if the user cancelled.
        """
        if self._opening:
            done(False, "Ubuntu is already asking for the password.")
            return

        def finished(opened, error):
            self._opening = False
            done(bool(opened), error)

        _run(self._unlock(), finished)

    def _unlock(self):
        from gi.repository import Secret
        state = yield from self._check()
        self._opening = True
        if state == NEW:
            result = yield lambda cb: Secret.Collection.create(
                self._service, self._name, None, Secret.CollectionCreateFlags.NONE, None, cb)
            try:
                self._keyring = Secret.Collection.create_finish(result)
            except GLib.Error as error:
                if "dismissed" in error.message.lower():
                    return False
                raise
        elif state == LOCKED:
            result = yield lambda cb: self._service.unlock([self._keyring], None, cb)
            if not self._service.unlock_finish(result)[0]:
                return False
        if not self._keyring:
            return False
        result = yield lambda cb: self._keyring.load_items(None, cb)
        self._keyring.load_items_finish(result)
        self._items = {}
        for item in self._keyring.get_items():
            origin, space, username = item.get_label().partition(" ")
            if space:
                self._items[Key(origin, username)] = item.get_object_path()
        self._usable = True
        self._touch()
        self.on_change()
        return True

    def _touch(self):
        """Lock again when not used for a while."""
        if self._timer:
            GLib.source_remove(self._timer)
        self._timer = GLib.timeout_add_seconds(IDLE_SECONDS, self._timed_out)

    def _timed_out(self):
        self._timer = 0
        self.lock()
        return GLib.SOURCE_REMOVE

    def lock(self):
        """Lock at once. Waits for the service, so it also works while quitting."""
        if self._timer:
            GLib.source_remove(self._timer)
            self._timer = 0
        if not self._usable:
            return
        self._usable = False
        self._items = {}
        try:
            self._service.lock_sync([self._keyring], None)
        except GLib.Error as error:
            print(f"pipit: could not lock the saved passwords: {error.message}")
        self.on_change()

    # Logins. All of these need an open vault.

    def keys(self):
        return sorted(self._items) if self.unlocked else []

    # libsecret's item objects keep the password they last handled. These call
    # the service directly instead, so that Pipit only holds item addresses.

    def _call(self, path, interface, method, arguments=None):
        bus = self._service.get_connection()
        result = yield lambda cb: bus.call(
            self._service.get_name(), path, "org.freedesktop.Secret." + interface, method,
            arguments, None, Gio.DBusCallFlags.NONE, -1, None, cb)
        return bus.call_finish(result)

    def password(self, key, done):
        """`done(password, error)`. It crosses the message bus encrypted."""
        def steps():
            session = GLib.Variant("(o)", (self._service.get_session_dbus_path(),))
            answer = yield from self._call(self._items[key], "Item", "GetSecret", session)
            value = self._service.decode_dbus_secret(answer.get_child_value(0))
            return value.get_text() if value else None
        self._use(steps, done)

    def save(self, logins, done):
        """Add or replace logins, {Key: password}. `done(count, error)`."""
        def steps():
            from gi.repository import Secret
            for key, password in logins.items():
                about = GLib.Variant("a{sv}", {
                    "org.freedesktop.Secret.Item.Label":
                        GLib.Variant("s", f"{key.origin} {key.username}"),
                    "org.freedesktop.Secret.Item.Attributes":
                        GLib.Variant("a{ss}", {"xdg:schema": SCHEMA})})
                secret = self._service.encode_dbus_secret(
                    Secret.Value.new(password, -1, "text/plain"))
                answer = yield from self._call(
                    self._keyring.get_object_path(), "Collection", "CreateItem",
                    GLib.Variant.new_tuple(about, secret, GLib.Variant("b", False)))
                path = answer.unpack()[0]
                if path == "/":
                    raise GLib.Error("The keyring did not save the password.")
                old = self._items.get(key)
                self._items[key] = path
                if old:  # Removed only once the new one is safe.
                    yield from self._call(old, "Item", "Delete")
            self.on_change()
            return len(logins)
        self._use(steps, done)

    def remove(self, key, done):
        def steps():
            yield from self._call(self._items[key], "Item", "Delete")
            self._items.pop(key, None)
            self.on_change()
            return True
        self._use(steps, done)

    def delete_all(self, done):
        """Delete the whole keyring, for a profile that is removed. `done(ok, error)`."""
        def steps():
            state = yield from self._check()
            if state != NEW:
                path = self._keyring.get_object_path()
                self.lock()
                yield from self._call(path, "Collection", "Delete")
                self._keyring = None
            return True
        _run(steps(), done)

    def _use(self, steps, done):
        if not self.unlocked:
            done(None, "Your passwords are locked.")
            return
        self._touch()
        _run(steps(), done)
