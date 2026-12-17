"""Whole-frame checks for the freestanding drawing client and the tally."""
import windows
from windows import Canvas, Compositor, Window, PANEL, click, drag, keys

FOCUS = click(142, 91)
STROKE = drag(211, 235, 541, 415)
CRASH = [("k", windows.SWITCH), *click(600, 478)]
CLOSE = [("k", windows.CLOSE_WINDOW)]
SETUP = b"touch page\ntouch temp\n"


def command(events, granted=True):
    return (("draw page temp\n" if granted else "draw\n") + windows.script(events)).encode()


def ink():
    # The page is at screen (181, 205) at 300%. Round the ideal segment at
    # each document column. A three-pixel pencil covers the eight neighbors.
    line = {(x, 10 + ((x - 10) * 6 + 5) // 11) for x in range(10, 121)}
    return {(x + i, y + j) for x, y in line for i in range(-1, 2) for j in range(-1, 2)}


class Sketch:
    title, area, most = "Slurb Draw", (680, 476), (896, 640)

    def __init__(self, pixels, mode="Pencil", status=""):
        self.pixels, self.mode, self.status = pixels, mode, status

    def surface(self, w, h):
        image = Canvas(w, h, PANEL)
        for x, width, text in [(8, 74, "Pencil"), (90, 60, "Line"), (158, 76, "Eraser"),
                               (242, 54, "Pan"), (306, 60, "Undo"), (374, 60, "Redo"),
                               (446, 40, "-"), (494, 40, "+"), (546, 70, "Save")]:
            image.fill(x, 8, width, 28, 0xe0e0e0)
            image.box(x, 8, width, 28, 0x707070)
            image.write(x + (width - len(text) * 8) // 2, 14, text, 0x101010)
        image.write(8, 44, self.mode, 0x096660)
        image.write(90, 44, self.status, 0x096660 if self.status == "Saved" else 0x98420c)
        image.write(214, 44, "P L E H   Z Y   - +   [ ] size   F center", 0x445566)
        image.write(564, 44, "Zoom % 300", 0x203848)
        image.fill(8, 68, w - 16, h - 76, 0xdce4e9)
        image.fill(100, 100, 480, 336, 0xffffff)
        for x, y in self.pixels:
            image.fill(100 + 3 * x, 100 + 3 * y, 3, 3, 0x183242)
        return image


def reference(pixels, mode="Pencil", status="", neighbor=False, pointer=(600, 478)):
    scene = Compositor()
    scene.windows[0] = Window(Sketch(pixels, mode, status), 80, 80)
    scene.order = [1, 0] if neighbor else [0]
    scene.focus = 0
    scene.x, scene.y = pointer
    return scene.frame()
