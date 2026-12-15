"""A model of programs/form.slurb and the toolkit it is built with: what
it prints and the frame it leaves after a sequence of input events. The
font comes from programs/toolkit/font.txt, read here on its own."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from screen import WIDTH, HEIGHT, frame_hash  # noqa: E402
from paint import cursor  # noqa: E402

FONT_FILE = Path(__file__).resolve().parents[2] / "programs/toolkit/font.txt"
PANEL, ACCENT = 0xf0f0f0, 0x3070d0
LABEL, FIELD, LIST, CHECK, BUTTON = 1, 2, 3, 4, 5
TAB, BACK, ENTER, ESCAPE, SPACE = 9, 137, 13, 27, 32
HINT = "Tab: next  Enter: order  Esc: cancel"


def font():
    glyphs, code = {}, None
    for line in FONT_FILE.read_text(encoding="ascii").splitlines():
        if line.startswith(";"):
            continue
        if line.startswith("="):
            code = int(line.split()[1])
            glyphs[code] = [0, 0]
            continue
        glyphs[code].append(sum(128 >> i for i, c in enumerate(line) if c == "#"))
    for rows in glyphs.values():
        rows.append(0)
    return glyphs


GLYPHS = font()


class Widget:
    def __init__(self, kind, x, y, w, h, text="", value=0, limit=0):
        self.kind, self.x, self.y, self.w, self.h = kind, x, y, w, h
        self.text, self.value, self.limit = text, value, limit


class Form:
    def __init__(self):
        self.x, self.y, self.buttons = 512, 384, 0
        self.pressed = self.result = None
        self.widgets = [
            Widget(LABEL, 336, 240, 64, 16, "Name", 0x202020),
            Widget(FIELD, 336, 260, 352, 24, limit=40),
            Widget(LABEL, 336, 304, 64, 16, "Size", 0x202020),
            Widget(LIST, 336, 324, 160, 64, "Small\nMedium\nLarge", 1),
            Widget(CHECK, 336, 408, 56, 24, "Milk", 0),
            Widget(LABEL, 336, 470, 352, 16, HINT, 0x606060),
            Widget(BUTTON, 488, 528, 96, 28, "Order"),
            Widget(BUTTON, 600, 528, 96, 28, "Cancel"),
        ]
        self.name, self.size, self.milk, self.status, self.order, self.cancel = 1, 3, 4, 5, 6, 7
        self.focus = self.name

    # Input, as the toolkit and the program handle it.
    def at(self, x, y):
        for i, w in enumerate(self.widgets):
            if w.kind >= FIELD and w.x <= x < w.x + w.w and w.y <= y < w.y + w.h:
                return i
        return None

    def step(self, step):
        n = len(self.widgets)
        i = self.focus
        for _ in range(n):
            i = (i + step) % n
            if self.widgets[i].kind >= FIELD:
                self.focus = i
                return

    def pointer(self, x, y, buttons):
        was, self.buttons = self.buttons, buttons
        self.x, self.y = x, y
        if buttons & 1 and not was & 1:
            i = self.at(x, y)
            if i is None:
                return None
            w = self.widgets[i]
            if w.kind == FIELD:
                w.value = min((x - w.x) // 8, len(w.text))
            elif w.kind == LIST:
                down = y - w.y
                if down >= 2 and (down - 2) // 20 < w.text.count("\n") + 1:
                    w.value = (down - 2) // 20
            elif w.kind == CHECK:
                w.value = 1 - w.value
            else:
                self.pressed = i
            self.focus = i
        elif not buttons & 1 and was & 1 and self.pressed is not None:
            pressed, self.pressed = self.pressed, None
            if self.at(x, y) == pressed:
                return pressed
        return None

    def press(self, key):
        if key == TAB:
            return self.step(1)
        if key == BACK:
            return self.step(-1)
        w = self.widgets[self.focus]
        if w.kind == BUTTON:
            return self.focus if key in (ENTER, SPACE) else None
        if key == ENTER:
            return self.order
        if w.kind == FIELD:
            text, caret = w.text, w.value
            if 32 <= key <= 126 and len(text) < w.limit:
                w.text, w.value = text[:caret] + chr(key) + text[caret:], caret + 1
            elif key in (8, 127):
                gone = caret - 1 if key == 8 else caret
                if 0 <= gone < len(text):
                    w.text, w.value = text[:gone] + text[gone + 1:], gone
            elif key == 2 and caret > 0:
                w.value -= 1
            elif key == 6 and caret < len(text):
                w.value += 1
        elif w.kind == LIST:
            if key == 16 and w.value > 0:
                w.value -= 1
            if key == 14 and w.value < w.text.count("\n"):
                w.value += 1
        elif w.kind == CHECK and key == SPACE:
            w.value = 1 - w.value
        return None

    def event(self, kind, *values):
        if self.result is not None:
            raise ValueError("the form has already ended")
        if kind == "k" and values[0] == ESCAPE:
            chosen = self.cancel
        elif kind == "k":
            chosen = self.press(values[0])
        else:
            chosen = self.pointer(*values)
        if chosen == self.order and not self.widgets[self.name].text:
            status = self.widgets[self.status]
            status.text, status.value = "Please enter a name.", 0xc02020
            self.focus = self.name
        elif chosen == self.cancel:
            self.result = "cancelled\n"
        elif chosen == self.order:
            sizes = ("small", "medium", "large")
            milk = "milk" if self.widgets[self.milk].value else "no milk"
            self.result = (f"order: {self.widgets[self.name].text}, "
                           f"{sizes[self.widgets[self.size].value]}, {milk}\n")

    # The frame.
    def frame(self):
        self.pixels = [0x2f3b4a] * (WIDTH * HEIGHT)
        self.box(311, 183, 402, 402, 0x101820)
        self.fill(312, 184, 400, 400, PANEL)
        self.fill(312, 184, 400, 32, 0x3060a0)
        self.write(324, 192, "Coffee order", 0xffffff)
        for i, w in enumerate(self.widgets):
            self.draw(i, w)
        for dy in range(12):
            for dx in range(min(dy + 1, 9)):
                if 0 <= self.x + dx < WIDTH and 0 <= self.y + dy < HEIGHT:
                    self.pixels[(self.y + dy) * WIDTH + self.x + dx] = cursor(dx, dy)
        return self.pixels

    def fill(self, x, y, w, h, colour):
        for row in range(max(y, 0), min(y + h, HEIGHT)):
            left, right = max(x, 0), min(x + w, WIDTH)
            self.pixels[row * WIDTH + left:row * WIDTH + right] = [colour] * (right - left)

    def box(self, x, y, w, h, colour):
        self.fill(x, y, w, 1, colour)
        self.fill(x, y + h - 1, w, 1, colour)
        self.fill(x, y, 1, h, colour)
        self.fill(x + w - 1, y, 1, h, colour)

    def write(self, x, y, text, colour):
        for i, c in enumerate(text):
            for row, bits in enumerate(GLYPHS[ord(c)]):
                for column in range(8):
                    if bits & (128 >> column):
                        self.pixels[(y + row) * WIDTH + x + i * 8 + column] = colour

    def draw(self, i, w):
        x, y = w.x, w.y
        if w.kind == LABEL:
            self.write(x, y, w.text, w.value)
            return
        if w.kind == FIELD:
            self.fill(x, y, w.w, w.h, 0xffffff)
            self.box(x, y, w.w, w.h, 0x808080)
            self.write(x + 4, y + 4, w.text, 0x101010)
            if self.focus == i:
                self.fill(x + 3 + w.value * 8, y + 4, 1, 16, 0x000000)
        elif w.kind == LIST:
            self.fill(x, y, w.w, w.h, 0xffffff)
            self.box(x, y, w.w, w.h, 0x808080)
            for row, item in enumerate(w.text.split("\n")):
                top = y + 2 + row * 20
                colour = 0x101010
                if row == w.value:
                    self.fill(x + 2, top, w.w - 4, 20, ACCENT)
                    colour = 0xffffff
                self.write(x + 6, top + 2, item, colour)
        elif w.kind == CHECK:
            self.fill(x, y + 4, 16, 16, 0xffffff)
            self.box(x, y + 4, 16, 16, 0x606060)
            if w.value:
                self.fill(x + 4, y + 8, 8, 8, ACCENT)
            self.write(x + 24, y + 4, w.text, 0x202020)
        else:
            self.fill(x, y, w.w, w.h, 0xb8c0cc if self.pressed == i else 0xe0e0e0)
            self.box(x, y, w.w, w.h, 0x707070)
            self.write(x + (w.w - len(w.text) * 8) // 2, y + 6, w.text, 0x101010)
        if self.focus == i:
            self.box(x - 3, y - 3, w.w + 6, w.h + 6, ACCENT)
            self.box(x - 2, y - 2, w.w + 4, w.h + 4, ACCENT)


def keys(text):
    return [("k", ord(c)) for c in text]


def click(x, y):
    return [("p", x, y, 0), ("p", x, y, 1), ("p", x, y, 0)]


# The pointer does everything but type the name. A press on Cancel that
# leaves the button before the release cancels nothing.
MOUSE = [*click(400, 272), *keys("Ada"), *click(380, 376), ("p", 648, 542, 0), ("p", 648, 542, 1),
         ("p", 660, 610, 1), ("p", 660, 610, 0), *click(344, 418), *click(536, 542)]
# The keyboard alone: an order without a name, editing, the list, the box
# ticked and unticked, Tab and Shift+Tab, and Enter on the Order button.
KEYBOARD = [("k", ENTER), *keys("Zox"), ("k", 8), *keys("e"), ("k", 2), ("k", 2), ("k", 2), ("k", 127),
            *keys("Z"), ("k", TAB), ("k", 14), ("k", 16), ("k", 16), ("k", TAB), ("k", SPACE),
            ("k", SPACE), ("k", BACK), ("k", TAB), ("k", TAB), ("k", TAB), ("k", BACK), ("k", ENTER)]
CANCEL = [("p", 100, 700, 0), ("k", ESCAPE)]
SESSIONS = {"mouse": MOUSE, "keyboard": KEYBOARD, "cancel": CANCEL}


def run(events):
    form = Form()
    for event in events:
        form.event(*event)
    return form


def script(events):
    return "".join(f"{kind} {' '.join(map(str, values))}\n" for kind, *values in events)


def expected(events):
    """What the form prints and the hash of the frame it leaves."""
    form = run(events)
    return form.result, frame_hash(form.frame())


if __name__ == "__main__":
    for session, events in SESSIONS.items():
        result, digest = expected(events)
        print(f"{session}: {result.strip()}, last frame {digest:08x}")
