"""A model of programs/compositor.slurb with the form and the tally in its
windows: what the programs print and the frame the compositor leaves after
a sequence of input events. Every event takes full effect before the next,
as the hosted kernel reads a script line only when nothing else can run.
The model draws the whole screen from the windows as they end; the
compositor redraws only what changes, so a hash that matches shows that
what it changes is enough."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from screen import WIDTH, HEIGHT, frame_hash  # noqa: E402
from paint import cursor  # noqa: E402
from form import Form, Widget, GLYPHS, PANEL, ACCENT, LABEL, BUTTON, ENTER, ESCAPE, TAB, SPACE  # noqa: E402,F401

DESK = 0x2f4f6f
SWITCH, MAXIMIZE, RESTORE, MINIMIZE, CLOSE_WINDOW = 11, 12, 18, 21, 23


class Canvas:
    """Pixels of w by h that clip what is drawn."""

    def __init__(self, w, h, colour=0):
        self.w, self.h = w, h
        self.pixels = [colour] * (w * h)

    def fill(self, x, y, w, h, colour):
        left, right = max(x, 0), min(x + w, self.w)
        if left >= right:
            return
        for row in range(max(y, 0), min(y + h, self.h)):
            self.pixels[row * self.w + left:row * self.w + right] = [colour] * (right - left)

    def box(self, x, y, w, h, colour):
        self.fill(x, y, w, 1, colour)
        self.fill(x, y + h - 1, w, 1, colour)
        self.fill(x, y, 1, h, colour)
        self.fill(x + w - 1, y, 1, h, colour)

    def put(self, x, y, colour):
        if 0 <= x < self.w and 0 <= y < self.h:
            self.pixels[y * self.w + x] = colour

    def write(self, x, y, text, colour):
        for i, c in enumerate(text):
            for row, bits in enumerate(GLYPHS[ord(c)]):
                for column in range(8):
                    if bits & (128 >> column):
                        self.put(x + i * 8 + column, y + row, colour)


class FormWindow(Form):
    """The form's panel without its title bar, as Form.Window shows it."""
    title, area, most = "Coffee order", (400, 368), (640, 480)

    def __init__(self):
        super().__init__()
        for w in self.widgets:
            w.x, w.y = w.x - 312, w.y - 216

    def fill(self, *args):
        self.target.fill(*args)

    def box(self, *args):
        self.target.box(*args)

    def write(self, *args):
        self.target.write(*args)

    def surface(self, w, h):
        self.target = Canvas(w, h, PANEL)
        for i, widget in enumerate(self.widgets):
            self.draw(i, widget)
        return self.target


class Tally:
    """Counts the keys it gets; Crash makes it fault."""
    title, area, most = "Tally", (280, 168), (480, 360)

    def __init__(self):
        self.count = self.key = self.buttons = 0
        self.focus = self.pressed = None
        self.widgets = [Widget(BUTTON, 16, 120, 96, 28, "Clear"), Widget(BUTTON, 136, 120, 96, 28, "Crash")]

    def at(self, x, y):
        for i, w in enumerate(self.widgets):
            if w.x <= x < w.x + w.w and w.y <= y < w.y + w.h:
                return i
        return None

    def press(self, key):
        self.count, self.key = self.count + 1, key

    def pointer(self, x, y, buttons):
        """The button chosen, or None."""
        was, self.buttons = self.buttons, buttons
        if buttons & 1 and not was & 1:
            i = self.at(x, y)
            if i is not None:
                self.pressed = self.focus = i
        elif not buttons & 1 and was & 1 and self.pressed is not None:
            pressed, self.pressed = self.pressed, None
            if self.at(x, y) == pressed:
                if pressed == 0:
                    self.count = self.key = 0
                return pressed
        return None

    def last(self):
        if 33 <= self.key <= 126:
            return "Last: " + chr(self.key)
        if self.key == 32:
            return "Last: space"
        return f"Last: code {self.key}" if self.key else "Last: none"

    def surface(self, w, h):
        canvas = Canvas(w, h, PANEL)
        canvas.write(16, 16, f"Keys: {self.count}", 0x202020)
        canvas.write(16, 44, self.last(), 0x202020)
        for i, b in enumerate(self.widgets):
            canvas.fill(b.x, b.y, b.w, b.h, 0xb8c0cc if self.pressed == i else 0xe0e0e0)
            canvas.box(b.x, b.y, b.w, b.h, 0x707070)
            canvas.write(b.x + (b.w - len(b.text) * 8) // 2, b.y + 6, b.text, 0x101010)
            if self.focus == i:
                canvas.box(b.x - 3, b.y - 3, b.w + 6, b.h + 6, ACCENT)
                canvas.box(b.x - 2, b.y - 2, b.w + 4, b.h + 4, ACCENT)
        return canvas


class Window:
    def __init__(self, app, x, y):
        self.app, self.x, self.y = app, x, y
        self.w, self.h = app.area
        self.normal = None


class Compositor:
    def __init__(self):
        self.windows = [Window(FormWindow(), 80, 80), Window(Tally(), 420, 320)]
        self.order = [0, 1]
        self.hidden = set()
        self.focus = 1
        self.x, self.y, self.buttons = 512, 384, 0
        self.drag = self.dragged = self.ox = self.oy = 0
        self.printed = ""
        self.status = [0, 0]
        self.result = None

    def gone(self, i, closed):
        """Window i goes, closed by the compositor or because its program ended."""
        if i not in self.order:
            return
        self.order.remove(i)
        if self.dragged == i:
            self.drag = 0
        self.focus = self.order[-1] if self.order else None
        if closed and i == 0:
            self.printed += "closed\n"
        if not self.order and not self.hidden:
            self.result = 0

    def raise_(self, i):
        if i in self.hidden:
            self.hidden.remove(i)
        else:
            self.order.remove(i)
        self.order.append(i)
        self.focus = i

    def minimize(self, i):
        self.order.remove(i)
        self.hidden.add(i)
        self.focus = self.order[-1] if self.order else None

    def maximize(self, i):
        w = self.windows[i]
        if w.normal:
            w.x, w.y, w.w, w.h = w.normal
            w.normal = None
        else:
            w.normal = w.x, w.y, w.w, w.h
            w.x, w.y = 0, 0
            w.w, w.h = w.app.most

    def under(self, x, y):
        for i in reversed(self.order):
            w = self.windows[i]
            if w.x <= x < w.x + w.w + 2 and w.y <= y < w.y + w.h + 26:
                return i
        return None

    def forward(self, i, x, y, buttons):
        w = self.windows[i]
        cx, cy = min(max(x - w.x - 1, 0), 1023), min(max(y - w.y - 25, 0), 1023)
        if i == 0:
            self.deliver(0, "p", cx, cy, buttons)
        elif w.app.pointer(cx, cy, buttons) == 1:
            self.status[1] = -1
            self.gone(1, False)

    def deliver(self, i, kind, *values):
        app = self.windows[i].app
        if i == 1:
            app.press(values[0])
            return
        app.event(kind, *values)
        if app.result is not None:
            self.printed += app.result
            self.gone(0, False)

    def pointer(self, x, y, buttons):
        was, self.buttons = self.buttons, buttons
        self.x, self.y = x, y
        if self.drag:
            w = self.windows[self.dragged]
            if self.drag == 1:
                w.x = min(max(x - self.ox, 40 - w.w - 2), 984)
                w.y = min(max(y - self.oy, 0), 742)
                if not buttons & 1:
                    self.drag = 0
            elif self.drag == 2:
                w.w = min(max(x + self.ox - w.x - 1, 160), w.app.most[0])
                w.h = min(max(y + self.oy - w.y - 25, 80), w.app.most[1])
                if not buttons & 1:
                    self.drag = 0
            else:
                drag = self.dragged
                if buttons == 0:
                    self.drag = 0
                if drag in self.order:
                    self.forward(drag, x, y, buttons)
            return
        if not buttons & 1 or was & 1:
            return
        i = self.under(x, y)
        if i is None:
            return
        self.raise_(i)
        w = self.windows[i]
        right, bottom = w.x + 1 + w.w, w.y + 25 + w.h
        self.dragged = i
        if y < w.y + 25:
            if right - 20 <= x < right - 4 and w.y + 5 <= y < w.y + 21:
                self.gone(i, True)
                return
            if right - 40 <= x < right - 24 and w.y + 5 <= y < w.y + 21:
                self.maximize(i)
                return
            if right - 60 <= x < right - 44 and w.y + 5 <= y < w.y + 21:
                self.minimize(i)
                return
            if not w.normal:
                self.drag, self.ox, self.oy = 1, x - w.x, y - w.y
        elif right - 12 <= x < right and bottom - 12 <= y < bottom:
            if not w.normal:
                self.drag, self.ox, self.oy = 2, right - x, bottom - y
        elif w.x < x < right and y < bottom:
            self.drag = 3
            self.forward(i, x, y, buttons)

    def event(self, kind, *values):
        if self.result is not None:
            raise ValueError("the compositor has already ended")
        if kind == "p":
            self.pointer(*values)
        elif values[0] == SWITCH and self.order:
            self.raise_(self.order[0])
        elif values[0] in (RESTORE, SWITCH):
            if self.hidden:
                self.raise_(min(self.hidden))
        elif self.focus is not None:
            if values[0] == MAXIMIZE:
                self.maximize(self.focus)
            elif values[0] == MINIMIZE:
                self.minimize(self.focus)
            elif values[0] == CLOSE_WINDOW:
                self.gone(self.focus, True)
            else:
                self.deliver(self.focus, "k", values[0])

    def end(self):
        """The script ends with the windows still open."""
        self.result = -5
        if 0 in self.order or 0 in self.hidden:
            self.printed += "closed\n"

    def frame(self):
        screen = Canvas(WIDTH, HEIGHT, DESK)
        for i in self.order:
            w = self.windows[i]
            x, y, active = w.x, w.y, i == self.focus
            screen.box(x, y, w.w + 2, w.h + 26, 0x101820)
            screen.fill(x + 1, y + 1, w.w, 24, 0x3060a0 if active else 0x6a7686)
            title = w.app.title[:(w.w - 80) // 8]
            screen.write(x + 8, y + 5, title, 0xffffff if active else 0xd8dce0)
            ink = 0xffffff if active else 0xd8dce0
            screen.fill(x + w.w - 57, y + 17, 12, 2, ink)
            screen.box(x + w.w - 37, y + 7, 12, 12, ink)
            if w.normal:
                screen.box(x + w.w - 40, y + 10, 12, 12, ink)
            screen.fill(x + w.w - 19, y + 5, 16, 16, 0xc04040 if active else 0x8a8a96)
            screen.write(x + w.w - 14, y + 4, "x", 0xffffff)
            surface = w.app.surface(w.w, w.h)
            for row in range(w.h):
                for column in range(w.w):
                    screen.put(x + 1 + column, y + 25 + row, surface.pixels[row * w.w + column])
            for dy in range(12):
                for dx in range(12):
                    if dx + dy in (11, 15, 19):
                        screen.put(x + 1 + w.w - 12 + dx, y + 25 + w.h - 12 + dy, 0x707884)
        for dy in range(12):
            for dx in range(min(dy + 1, 9)):
                screen.put(self.x + dx, self.y + dy, cursor(dx, dy))
        return screen.pixels


class Card:
    """What the compositor may show while a client edits its staging area."""

    def __init__(self, title, area, color):
        self.title, self.area, self.color = title, area, color
        self.most = (360, 240) if title != "Resume" else area
        self.paused = False

    def surface(self, w, h):
        target = Canvas(w, h, PANEL)
        target.fill(0, 0, *(self.area if self.paused else (w, h)), self.color)
        target.fill(12, 12, 48, 16, 0xffffff)
        return target


class CheckDesktop(Compositor):
    def __init__(self):
        super().__init__()
        self.windows[1:] = [Window(Card("Left", (232, 144), 0x209b94), 420, 320),
                            Window(Card("Right", (208, 128), 0xe9a441), 216, 144)]
        self.order = [0, 1, 2]
        self.focus = 2
        self.cancel = True

    def gone(self, i, closed):
        if i in (1, 2) and closed:
            if self.cancel:
                self.printed += "close cancelled\n"
                self.cancel = False
                return
            self.printed += "one closed\n"
        super().gone(i, closed)

    def forward(self, i, x, y, buttons):
        if i == 0:
            super().forward(i, x, y, buttons)

    def deliver(self, i, kind, *values):
        if i == 0:
            return super().deliver(i, kind, *values)
        key = chr(values[0])
        if key == "s":
            self.windows[i].app.paused = True
            self.windows.append(Window(Card("Resume", (160, 80), 0x676181), 260, 180))
            self.order.append(3)
            self.focus = 3
            self.printed += "paused\n"
        elif key == "r" and i == 3:
            self.gone(3, False)
            self.windows[2].app.paused = False
            self.printed += "late frame released\n"
        elif key == "n" and i == 2:
            self.windows[2] = Window(self.windows[2].app, 216, 144)
            self.printed += "slot replaced\n"
        elif key == "x":
            self.status[1] = -1
            for j in (1, 2, 3):
                self.gone(j, False)


def services():
    """Compare every incremental path below to a clean composition."""
    return {
        "move past left edge": (Compositor, [*drag(300, 90, 38, 64), ("e",)]),
        "minimize and zoom": (Compositor, [("k", MINIMIZE), *keys("A"), ("k", RESTORE),
                                             ("k", MAXIMIZE), ("e",)]),
        "both hidden": (Compositor, [*click(648, 332), ("k", MINIMIZE), ("e",)]),
        "restore bounds": (Compositor, [*click(669, 332), *click(448, 12),
                                          ("k", SWITCH), *keys("A"), ("e",)]),
        "cancel and reuse": (CheckDesktop, [("k", CLOSE_WINDOW), *keys("nnn"), ("e",)]),
        "close one": (CheckDesktop, [("k", CLOSE_WINDOW), ("k", CLOSE_WINDOW), ("e",)]),
        "close all": (CheckDesktop, [("k", CLOSE_WINDOW)] * 4),
        **stall_sessions(),
    }


def stall_sessions():
    # No input on the first connection is consumed during this sequence.
    # More than two queues of consecutive moves fit by coalescing. Preserve
    # the release, drag the grip twice, switch to the form, then resume.
    paused = [*keys("s"), *drag(278, 190, 746, 62), ("p", 270, 220, 1),
              *(("p", 270 + i, 220, 1) for i in range(80)), ("p", 350, 220, 0),
              *drag(419, 291, 444, 308), *drag(444, 308, 472, 322), *click(144, 93), *keys("Amy")]
    resume = [*paused, *click(794, 62), *keys("r")]
    return {
        "private frame": (CheckDesktop, [*paused, *click(264, 154), ("e",)]),
        "late frame": (CheckDesktop, [*resume, *click(264, 154), ("e",)]),
        "crash while paused": (CheckDesktop, [*paused, *click(794, 62), *keys("xJo"), ("e",)]),
        "crash after release": (CheckDesktop, [*resume, *click(264, 154), *keys("xJo"), ("e",)]),
    }


def keys(text):
    return [("k", ord(c)) for c in text]


def click(x, y):
    return [("p", x, y, 0), ("p", x, y, 1), ("p", x, y, 0)]


def drag(x0, y0, x1, y1):
    return [("p", x0, y0, 0), ("p", x0, y0, 1), ("p", (x0 + x1) // 2, (y0 + y1) // 2, 1),
            ("p", x1, y1, 1), ("p", x1, y1, 0)]


# The tally starts on top and has the keys. A click on the form's title
# raises it and gives it the keys; a click in the tally gives them back.
FOCUS = [*keys("ab"), *click(200, 90), *keys("Zoe"), *click(600, 400), *keys("c"), ("e",)]
# Move the form by its title, resize the tally by its grip, then move it
# partly off the screen.
MOVE = [*drag(200, 90, 300, 150), *drag(695, 507, 760, 560), *drag(500, 330, 950, 330),
        *keys("q"), ("e",)]
# The tally crashes; the form goes on with the keys and the pointer.
CRASH = [*keys("x"), *click(600, 478), *keys("Ada"), *click(150, 260), *click(120, 309), ("e",)]
# The tally's close box closes it; the form orders and ends, and with no
# window left the compositor ends too.
CLOSE = [*click(689, 333), *keys("Ada"), ("k", ENTER)]
SESSIONS = {"focus": FOCUS, "move": MOVE, "crash": CRASH, "close": CLOSE}


def run(events):
    compositor = Compositor()
    for event in events:
        if event[0] == "e":
            compositor.end()
            break
        compositor.event(*event)
    return compositor


def script(events):
    return "".join(f"{kind} {' '.join(map(str, values))}".rstrip() + "\n" for kind, *values in events)


def expected(events):
    """What the programs and the shell print, and the hash of the last frame."""
    c = run(events)
    report = f"windows {c.result}, form {c.status[0]}, tally {c.status[1]}\n"
    return c.printed + report, frame_hash(c.frame())


if __name__ == "__main__":
    for session, events in SESSIONS.items():
        result, digest = expected(events)
        print(f"{session}: {result.strip()!r}, last frame {digest:08x}")
