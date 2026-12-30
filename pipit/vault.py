"""Saved logins, kept by Ubuntu's keyring service in a keyring of their own.

The keyring file is encrypted with a password that Ubuntu asks for itself, so
Pipit never sees it. The site and user name are stored in the item's label:
unlike attributes, labels are encrypted on disk.

libsecret only opens the encrypted connection and shows Ubuntu's questions. The rest asks
the service directly: libsecret would load the items of all keyrings, also those of other
programs, and keep the password it last handled.
"""

from gi.repository import Gio, GLib

from .core import memory
from .core.logins import Key
from .core.profiles import FIRST_KEYRING

OLD_KEYRING = "Lite passwords"  # Until version 1.4.0
SCHEMA = "io.github.Namo1205.Pipit.Login"
DETAILS = "pipit:"  # Start of what is kept here besides logins
SECRET, ROOT = "org.freedesktop.Secret.", "/org/freedesktop/secrets"
AT_ONCE = 100  # Questions to the service that may wait for an answer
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
        self._service = self._owner = None  # The connection, and who is at its other end
        self._keyring = ""  # Its address in the service
        self._items = {}    # Key -> address of the item in the service
        self._timer = self._watch = 0
        self._usable = False
        self._opening = False
        self._question = None  # Ubuntu's window for the password
        self.on_change = lambda: None

    # Opening and locking

    @property
    def unlocked(self):
        return self._usable

    def check(self, done):
        """`done(state, error)` with NEW, LOCKED or OPEN."""
        _run(self._check(), done)

    def _check(self):
        if not self._name:
            raise GLib.Error("A window for a guest has no saved passwords.")
        import gi
        gi.require_version("Secret", "1")
        from gi.repository import Secret
        if self._service and self._service.get_name_owner() != self._owner:
            # The keyring service has started anew and does not know our encryption any more.
            Secret.Service.disconnect()
            self._found("")
            self._service = None
        if self.unlocked:
            return OPEN
        if self._opening and self._keyring:
            return LOCKED
        if not self._service:
            result = yield lambda cb: Secret.Service.get(
                Secret.ServiceFlags.OPEN_SESSION, None, cb)
            self._service = Secret.Service.get_finish(result)
            self._owner = self._service.get_name_owner()
        found = {}
        for path in (yield from self._property(ROOT, "Service", "Collections")):
            found[(yield from self._property(path, "Collection", "Label"))] = path
        self._found(found.get(self._name) or (
            found.get(OLD_KEYRING) if self._name == FIRST_KEYRING else "") or "")
        if not self._keyring:
            return NEW
        if not (yield from self._property(self._keyring, "Collection", "Locked")):
            # Left open by a crash or by another program: ask again.
            yield from self._call(ROOT, "Service", "Lock", self._only())
        return LOCKED

    def _found(self, keyring):
        """Use the keyring at this address, and notice when another program locks it."""
        if keyring == self._keyring:
            return
        bus = self._service.get_connection()
        if self._watch:
            bus.signal_unsubscribe(self._watch)
        self._keyring, self._usable, self._items = keyring, False, {}
        self._watch = keyring and bus.signal_subscribe(
            self._owner, "org.freedesktop.DBus.Properties", "PropertiesChanged", keyring, None,
            Gio.DBusSignalFlags.NONE, self._on_changed) or 0

    def _on_changed(self, _bus, _sender, _path, _interface, _signal, about):
        locked = about.get_child_value(1).lookup_value("Locked", GLib.VariantType("b"))
        if locked and locked.get_boolean() and self._usable:
            self._usable, self._items = False, {}
            self.on_change()

    def _only(self):
        """Our keyring, as the service wants to read it."""
        return GLib.Variant("(ao)", ([self._keyring],))

    def unlock(self, done):
        """Ask for the keyring password, or for a new one the first time.

        `done(opened, error)`; opened is False if the user cancelled.
        """
        if self._opening:
            done(False, "Ubuntu is already asking for the password.")
            return

        def finished(opened, error):
            self._opening = False
            self._question = None
            if error:
                self.lock()  # It may be open already.
            done(bool(opened), error)

        _run(self._unlock(), finished)

    def _unlock(self):
        state = yield from self._check()
        self._opening = True
        if state == NEW:
            about = GLib.Variant("a{sv}", {
                SECRET + "Collection.Label": GLib.Variant("s", self._name)})
            answer = yield from self._call(ROOT, "Service", "CreateCollection",
                                           GLib.Variant.new_tuple(about, GLib.Variant("s", "")))
            self._found((yield from self._allowed(answer, "o")))
        elif state == LOCKED:
            answer = yield from self._call(ROOT, "Service", "Unlock", self._only())
            if not (yield from self._allowed(answer, "ao")):
                return False
        if not self._keyring:
            return False
        names = yield from self._labels(
            (yield from self._property(self._keyring, "Collection", "Items")))
        # The newest last. It counts if an old one could not be removed when it was replaced.
        for path in sorted(names, key=lambda path: (len(path), path)):
            origin, space, username = names[path].partition(" ")
            if space:
                self._items[Key(origin, username)] = path
        self._usable = True
        self._touch()
        self.on_change()
        return True

    def _allowed(self, answer, kind):
        """What the service gave, after the user answered Ubuntu's question if there is one."""
        from gi.repository import Secret
        given, question = answer.unpack()
        if question == "/":
            return given
        prompt = Secret.Prompt(
            g_flags=Gio.DBusProxyFlags.DO_NOT_LOAD_PROPERTIES, g_object_path=question,
            g_connection=self._service.get_connection(), g_name=self._service.get_name(),
            g_interface_name=SECRET + "Prompt")
        prompt.init(None)
        self._question = question
        result = yield lambda cb: prompt.perform(None, GLib.VariantType(kind), None, cb)
        allowed = prompt.perform_finish(result)
        return allowed.unpack() if allowed else ""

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
        if self._question:
            question, self._question = self._question, None
            self._at_once(question, "Prompt", "Dismiss")
        if not self._keyring:
            return
        was_open, self._usable = self._usable, False
        self._items = {}
        self._at_once(ROOT, "Service", "Lock", self._only())
        if was_open:
            self.on_change()
            memory.give_back()  # Passwords that were read must not stay in memory.

    def _at_once(self, path, interface, method, arguments=None):
        try:
            self._service.get_connection().call_sync(
                self._service.get_name(), path, SECRET + interface, method, arguments, None,
                Gio.DBusCallFlags.NONE, 5000, None)
        except GLib.Error as error:
            print(f"pipit: could not lock the saved passwords: {error.message}")

    # Logins. All of these need an open vault.

    def keys(self):
        return sorted(key for key in self._items
                      if not key.origin.startswith(DETAILS)) if self.unlocked else []

    def details(self, kind):
        """The addresses or cards, kept in place of logins: see core/details.py."""
        return sorted(key for key in self._items
                      if key.origin == kind) if self.unlocked else []

    def _call(self, path, interface, method, arguments=None):
        bus = self._service.get_connection()
        result = yield lambda cb: bus.call(
            self._service.get_name(), path, interface if "." in interface else SECRET + interface,
            method, arguments, None, Gio.DBusCallFlags.NONE, -1, None, cb)
        return bus.call_finish(result)

    def _property(self, path, interface, name):
        answer = yield from self._call(path, "org.freedesktop.DBus.Properties", "Get",
                                       GLib.Variant("(ss)", (SECRET + interface, name)))
        return answer.unpack()[0]

    def _labels(self, paths):
        """{address: label} of items. Many at once, because each answer takes its time."""
        bus, waiting, names = self._service.get_connection(), list(paths), {}
        question, failed = GLib.Variant("(ss)", (SECRET + "Item", "Label")), []

        def ask_all(done):
            asked = [0]

            def more():
                while waiting and asked[0] < AT_ONCE:
                    path = waiting.pop()
                    asked[0] += 1
                    bus.call(self._service.get_name(), path, "org.freedesktop.DBus.Properties",
                             "Get", question, None, Gio.DBusCallFlags.NONE, -1, None,
                             lambda _bus, result, p=path: got(p, result))
                if not asked[0]:
                    done()

            def got(path, result):
                asked[0] -= 1
                try:
                    names[path] = bus.call_finish(result).unpack()[0]
                except GLib.Error as error:
                    failed.append(error)
                more()

            more()

        yield ask_all
        if failed:
            raise failed[0]  # Rather than showing a list with gaps
        return names

    def password(self, key, done):
        """`done(password, error)`. It crosses the message bus encrypted."""
        def steps():
            session = GLib.Variant("(o)", (self._service.get_session_dbus_path(),))
            answer = yield from self._call(self._items[key], "Item", "GetSecret", session)
            value = self._service.decode_dbus_secret(answer.get_child_value(0))
            return value.get_text() if value else None
        self._use(steps, done)

    def passwords(self, done):
        """`done({key: password})` of all logins, read one after the other."""
        waiting, found = list(self.keys()), {}

        def next_one():
            if not waiting:
                done(found)
                return
            key = waiting.pop()

            def got(text, _error):
                if text:
                    found[key] = text
                next_one()

            self.password(key, got)

        next_one()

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
                    self._keyring, "Collection", "CreateItem",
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
                self.lock()
                yield from self._call(self._keyring, "Collection", "Delete")
                self._found("")
            return True
        _run(steps(), done)

    def _use(self, steps, done):
        if not self.unlocked:
            done(None, "Your passwords are locked.")
            return
        self._touch()
        _run(steps(), done)
