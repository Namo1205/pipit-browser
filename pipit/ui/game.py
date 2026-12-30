"""A bird that hops over stones, for the time without a connection."""

import random

from gi.repository import Gdk, Graphene, Gsk, Gtk

WIDTH, HEIGHT, GROUND = 560, 170, 146
BIRD_X, BIRD = 64, 30
LIFT, GRAVITY = 520, 1500          # Pixels in a second, and in a second squared
SLOWEST, FASTEST, QUICKER = 230, 520, 7


class Hop(Gtk.Widget):
    best = 0  # Until Pipit closes

    def __init__(self):
        super().__init__(width_request=WIDTH, height_request=HEIGHT, focusable=True,
                         halign=Gtk.Align.CENTER, margin_top=16,
                         tooltip_text="Space, the up arrow or a click: hop")
        self._timer = 0
        self._words = "Press space to hop"
        self._reset()
        keys = Gtk.EventControllerKey()
        keys.connect("key-pressed", self._on_key)
        self.add_controller(keys)
        click = Gtk.GestureClick()
        click.connect("pressed", lambda *_: (self.grab_focus(), self.hop()))
        self.add_controller(click)
        self.connect("unmap", lambda _g: self._stop())

    def _reset(self):
        self.height = self._rise = 0.0  # Of the bird over the ground
        self.stones = []                # [left edge, width, height]
        self.score, self._way, self._last = 0, 0.0, 0

    def _on_key(self, _keys, key, _code, _state):
        if key not in (Gdk.KEY_space, Gdk.KEY_Up):
            return False
        self.hop()
        return True

    def hop(self):
        if not self._timer:
            self._reset()
            self._timer = self.add_tick_callback(lambda _g, clock: self._tick(clock))
        if self.height == 0:
            self._rise = LIFT

    def _stop(self):
        if self._timer:
            self.remove_tick_callback(self._timer)
            self._timer = 0

    def _tick(self, clock):
        now = clock.get_frame_time() / 1e6
        self.move(min(now - self._last, 0.05) if self._last else 0)
        self._last = now
        return self._timer != 0

    def move(self, seconds):
        """Everything that happens in so much time."""
        speed = min(SLOWEST + self.score * QUICKER, FASTEST)
        self._rise -= GRAVITY * seconds
        self.height = max(self.height + self._rise * seconds, 0)
        self._way -= speed * seconds
        for stone in self.stones:
            stone[0] -= speed * seconds
        if self.stones and self.stones[0][0] < -40:
            self.stones.pop(0)
            self.score += 1
        if self._way <= 0:
            self.stones.append([WIDTH, random.randint(14, 34), random.randint(16, 42)])
            self._way = random.uniform(0.95, 1.9) * speed
        if any(left < BIRD_X + BIRD - 6 and left + wide > BIRD_X + 6 and self.height < high - 5
               for left, wide, high in self.stones):
            Hop.best = max(Hop.best, self.score)
            self._words = f"{self.score} stones. Best: {Hop.best}. Space to try again"
            self._stop()
        self.queue_draw()

    # Drawing, with rounded boxes only

    def do_snapshot(self, snapshot):
        ink = self.get_color()
        pale = ink.copy()
        pale.alpha = 0.3

        def blob(x, y, width, height, radius, colour):
            area = Graphene.Rect().init(x, y, width, height)
            shape = Gsk.RoundedRect()
            shape.init_from_rect(area, radius)
            snapshot.push_rounded_clip(shape)
            snapshot.append_color(colour, area)
            snapshot.pop()

        blob(0, GROUND, WIDTH, 2, 1, pale)
        for left, wide, high in self.stones:
            blob(left, GROUND - high, wide, high, min(wide, high) / 3, pale)
        top = GROUND - BIRD - self.height
        wing = 4 if self.height else 0
        blob(BIRD_X - 8, top + 12, 16, 6, 3, _colour("#1f6f8b"))         # Tail
        blob(BIRD_X, top + 6, 26, 20, 10, _colour("#1f6f8b"))            # Body
        blob(BIRD_X + 16, top, 16, 16, 8, _colour("#2a88a9"))            # Head
        blob(BIRD_X + 30, top + 6, 8, 4, 2, _colour("#e8913c"))          # Beak
        blob(BIRD_X + 24, top + 4, 4, 4, 2, _colour("#ffffff"))          # Eye
        blob(BIRD_X + 3, top + 10 - wing, 15, 9, 4, _colour("#8fc7da"))  # Wing
        if not self.height:
            blob(BIRD_X + 11, top + 26, 2, 4, 1, _colour("#e8913c"))
            blob(BIRD_X + 16, top + 26, 2, 4, 1, _colour("#e8913c"))
        text = self.create_pango_layout(str(self.score) if self._timer else self._words)
        snapshot.save()
        snapshot.translate(Graphene.Point().init(
            WIDTH - text.get_pixel_size()[0] - 8 if self._timer else
            (WIDTH - text.get_pixel_size()[0]) / 2, 6))
        snapshot.append_layout(text, ink)
        snapshot.restore()


def _colour(text):
    colour = Gdk.RGBA()
    colour.parse(text)
    return colour
