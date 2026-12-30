"""Bar above the page with a question or a message about it."""

from gi.repository import GLib, Gtk

from .widgets import box, clear, label, text_button


WAIT = 900  # Milliseconds. A click meant for the page must not answer a question.


class Notice(Gtk.Box):
    def __init__(self):
        super().__init__(spacing=8, visible=False)
        self.add_css_class("update-bar")
        self.text = label("", hexpand=True, wrap=True)
        self.buttons = box(spacing=8, valign=Gtk.Align.CENTER)
        self.append(self.text)
        self.append(self.buttons)
        self._shown, self._timer = None, 0
        clicks = Gtk.GestureClick(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        clicks.connect("pressed", self._on_click)
        self.add_controller(clicks)

    def show_message(self, message):
        """(text, ((button text, action), …)) or None. The last button is the suggested one."""
        shown = message and (message[0], tuple(text for text, _run in message[1]))
        self.set_visible(bool(message))
        if shown == self._shown:
            self._actions = message and [run for _text, run in message[1]]
            return
        self._shown = shown
        clear(self.buttons)
        if not message:
            return
        self.text.set_text(message[0])
        self._actions = [run for _text, run in message[1]]
        for number, (text, _run) in enumerate(message[1]):
            button = text_button(text, lambda n=number: self._chosen(n), focus_on_click=False)
            self.buttons.append(button)
        button.add_css_class("suggested-action")
        self._wait()

    def _wait(self):
        # Pale but not insensitive: a button that wakes up under the mouse misses a click.
        self.buttons.add_css_class("not-yet")
        if self._timer:
            GLib.source_remove(self._timer)
        self._timer = GLib.timeout_add(WAIT, self._ready)

    def _on_click(self, *_):
        if self._timer:  # Somebody is clicking without having read this.
            self._wait()

    def _chosen(self, number):
        if not self._timer:
            self._actions[number]()

    def _ready(self):
        self._timer = 0
        self.buttons.remove_css_class("not-yet")
        return GLib.SOURCE_REMOVE

    def press(self, text):
        """For tests: press the button with this text."""
        names = self._shown[1]
        self._actions[names.index(text)]()
