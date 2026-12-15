"""A model of programs/paint.slurb: the frame it leaves after a sequence of
input events, to check the kernel's frame hash and the pixels a window or
a guest screenshot shows."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from screen import WIDTH, HEIGHT, frame_hash  # noqa: E402

TOP, BOTTOM, PAPER = 16, 728, 0xf0f0f0
SWATCHES = (0x000000, 0xffffff, 0xe03030, 0x30b040, 0x3060e0, 0xf0d020, 0xc040c0, 0x30c0c0)


def cursor(dx, dy):
    if dx < 0 or dy < 0 or dy >= 12 or dx > dy or dx >= 9:
        return -1
    return 0x000000 if dx == 0 or dx == dy or dy == 11 or dx == 8 else 0xffffff


class Paint:
    def __init__(self):
        self.canvas = [0] * (WIDTH * HEIGHT)
        self.x, self.y, self.colour, self.buttons = 512, 384, SWATCHES[0], 0
        self.last = (512, 384)
        self.clear()

    def clear(self):
        for y in range(TOP, HEIGHT):
            row = y * WIDTH
            self.canvas[row:row + WIDTH] = [PAPER if y < BOTTOM else 0xc8c8c8] * WIDTH
        for i, colour in enumerate(SWATCHES):
            for y in range(736, 760):
                self.canvas[y * WIDTH + 8 + i * 32:y * WIDTH + 32 + i * 32] = [colour] * 24

    def dab(self, x, y, colour):
        for row in range(max(y - 3, TOP), min(y + 4, BOTTOM)):
            for column in range(max(x - 3, 0), min(x + 4, WIDTH)):
                self.canvas[row * WIDTH + column] = colour

    def line(self, x0, y0, x1, y1, colour):
        dx, dy = abs(x1 - x0), abs(y1 - y0)
        sx, sy = (1 if x1 > x0 else -1), (1 if y1 > y0 else -1)
        x, y, error = x0, y0, dx - dy
        while True:
            self.dab(x, y, colour)
            if (x, y) == (x1, y1):
                return
            twice = error * 2
            if twice > -dy:
                error -= dy
                x += sx
            if twice < dx:
                error += dx
                y += sy

    def pointer(self, x, y, buttons):
        was = self.buttons
        self.x, self.y = x, y
        if 736 <= y < 760 and x >= 8 and (x - 8) % 32 < 24 and (x - 8) // 32 < 8:
            if buttons & 1 and not was & 1:
                self.colour = SWATCHES[(x - 8) // 32]
        elif buttons & 3:
            colour = self.colour if buttons & 1 else PAPER
            if was & buttons & 3:
                self.line(*self.last, x, y, colour)
            else:
                self.line(x, y, x, y, colour)
        self.last = (x, y)
        self.buttons = buttons

    def key(self, code):
        if code == ord("c"):
            self.clear()
        elif ord("1") <= code <= ord("8"):
            self.colour = SWATCHES[code - ord("1")]

    def frame(self, rounds=0):
        """What the screen shows, with the bar for the ticker's rounds."""
        pixels = self.canvas[:]
        marker = rounds * 2 % 992
        for y in range(TOP):
            for x in range(WIDTH):
                bar = 0x505050 if y == 15 else (0x40c0ff if rounds and marker <= x < marker + 32 else 0x303030)
                pixels[y * WIDTH + x] = bar
        for dy in range(12):
            for dx in range(9):
                c = cursor(dx, dy)
                if c >= 0 and self.x + dx < WIDTH and self.y + dy < HEIGHT:
                    pixels[(self.y + dy) * WIDTH + self.x + dx] = c
        return pixels


# A stroke, a colour from the palette, a second stroke, an erased spot,
# a colour from the keyboard and a last stroke, then quit.
EVENTS = [("p", 100, 100, 0), ("p", 100, 100, 1), ("p", 300, 200, 1), ("p", 300, 200, 0),
          ("p", 82, 745, 0), ("p", 82, 745, 1), ("p", 82, 745, 0),
          ("p", 400, 400, 1), ("p", 600, 410, 1), ("p", 650, 500, 1), ("p", 650, 500, 0),
          ("p", 610, 420, 2), ("p", 615, 430, 2), ("p", 615, 430, 0),
          ("k", ord("5")), ("p", 200, 600, 1), ("p", 900, 650, 1), ("p", 900, 650, 0),
          ("p", 1000, 20, 0)]


def run(events=EVENTS):
    model = Paint()
    for event in events:
        if event[0] == "p":
            model.pointer(*event[1:])
        else:
            model.key(event[1])
    return model


def script(events=EVENTS):
    """The console lines a hosted kernel without a window reads."""
    lines = [f"p {x} {y} {b}" if kind == "p" else f"k {x}" for kind, x, *rest in events
             for y, b in [(rest + [0, 0])[:2]]]
    return "\n".join(lines + ["k 113"]) + "\n"


def expected(events=EVENTS):
    return frame_hash(run(events).frame())


if __name__ == "__main__":
    print(f"{expected():08x}")
