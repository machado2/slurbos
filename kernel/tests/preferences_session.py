"""Settings, magnification, live theme change and retained profiles."""
from time import monotonic, sleep

import screen
from vnc import Vnc
from form import GLYPHS


def read_clock(pixels, twelve):
    # Decode the actual cells from the reference Slurb font so a static
    # placeholder, a covered digit or an incorrect 12 h conversion fails.
    left = 780 if twelve else 792
    result = ""
    for cell in range(8 if twelve else 5):
        x = left + 8 * cell
        bits = [sum((128 >> i) for i in range(8)
                    if pixels[(744 + row) * 1024 + x + i] != 0x1a2939)
                for row in range(16)]
        result += next((ch for ch in "0123456789: APM" if GLYPHS[ord(ch)] == bits), "?")
    try:
        hour, minute = map(int, result[:5].split(":"))
        if twelve:
            if not 1 <= hour <= 12 or result[5:] not in (" AM", " PM"):
                return None
            hour = hour % 12 + (12 if result.endswith("PM") else 0)
        if hour < 24 and minute < 60:
            return hour * 60 + minute
    except ValueError:
        pass
    return None


def exercise(folder, send, capture, port, wait_for, mark, again, disk):
    log = folder / "COM1.log"
    wait_for(log, mark + b"> ", 120)

    def command(line):
        before = log.stat().st_size
        send(line)
        wait_for(log, b"\n> ", 30, after=before)
        return log.read_bytes()[before:].decode("utf-8")

    def frame(name, ready):
        limit = monotonic() + 30
        dest = folder / f"settings-{int(again)}-{name}.png"
        while True:
            capture(dest)
            image = screen.centred(*screen.read_png(dest))[0]
            if ready(image):
                return image
            if monotonic() > limit or log.read_bytes().endswith(b"> "):
                raise AssertionError((dest, log.read_bytes()[-180:]))
            sleep(.25)

    def pixel(image, x, y):
        return image[y * 1024 + x]


    def menu(p):
        return pixel(p, 311, 204) == 0x08766c and pixel(p, 775, 195) == 0xe2f2ef

    def yellow(p):
        return pixel(p, 85, 84) == 0xffea50 and pixel(p, 85, 118) == 0

    def keys(c, shift=False):
        dev.control(c, shift)
        sleep(.30)

    def press(c):
        dev.press(ord(c) if isinstance(c, str) else c)
        sleep(.26)

    def point(x, y):
        dev.pointer(x - 1, y - 1)
        sleep(.18)
        dev.pointer(x, y)
        sleep(.42)

    def magnified(p, zoom, x, y):
        top = 568 if y < 384 else 24
        if pixel(p, 612, top) != 0x071d34 or pixel(p, 613, top + 1) != 0xffea50:
            return False
        width, height = 384 // zoom, 144 // zoom
        left = min(max(x - width // 2, 0), 1024 - width)
        origin = min(max(y - height // 2, 0), 768 - height)
        for row in range(144):
            base = (origin + row // zoom) * 1024 + left
            expanded = [c for c in p[base:base + width] for _ in range(zoom)]
            first = (top + 2 + row) * 1024 + 614
            if any(a != b for a, b in zip(expanded, p[first:first+384])):
                return False
        return True

    dev = Vnc(port)
    try:
        if not again:
            command("write keyboard.cfg SLK1-00")
        free = command("pages")
        send("desktop")
        if again:
            frame("return", lambda p: pixel(p, 775, 195) == 0 and pixel(p, 612, 24) == 0x071d34)
            press("s")
            frame("reopened", yellow)
            point(380, 196)
            frame("retained", lambda p: yellow(p) and magnified(p, 2, 380, 196))
            # Reloaded values can be reset with ordinary keyboard input.
            press("d")
            press(2)
            press(9)
            press(13)
            press(9)
            press(2)
            press("i")
            press(9)
            press(13)
            keys("s")
            frame("reset", lambda p: pixel(p, 85, 84) == 0x3060a0 and pixel(p, 85, 112) == 0xf7f8fa
                  and read_clock(p, True) is not None)
            press("d")
            press(2)  # 200% from 100%
            keys("s")
            sleep(.6)
            press("i")
            press(13)
            frame("keyboard", lambda p: pixel(p, 85, 68) == 0x3060a0 and pixel(p, 115, 198) == 0xd2edea
                  and pixel(p, 700, 597) == 0x0c6660)
            press(27)
            frame("compact", lambda p: pixel(p, 85, 84) == 0x3060a0)
        else:
            start = read_clock(frame("menu", menu), False)
            assert start is not None, "firmware time unavailable or unreadable"
            point(512, 384)
            point(4, 4)
            press("s")
            frame("display", lambda p: pixel(p, 85, 84) == 0x3060a0 and pixel(p, 85, 112) == 0xf7f8fa)
            press("l")
            press(13)  # Portuguese
            press(9)
            press(13)  # 12 hour
            press(9)
            press(6)   # add 15 minutes
            keys("s")
            frame("clock", lambda p: read_clock(p, True) in ((start + 15) % 1440, (start + 16) % 1440))
            press("d")
            press(13)  # 125 percent
            press(9)
            press(13)  # high contrast
            press(9)
            press(13)  # 2x magnifier
            press("i")
            press(9)
            press(13)  # larger pointer
            press("d")
            frame("pending", lambda p: pixel(p, 85, 84) == 0x3060a0)
            keys("s")
            frame("access", yellow)
            point(360, 205)
            p = frame("zoom2", lambda p: yellow(p) and magnified(p, 2, 360, 205))
            assert pixel(p, 364, 221) == 0xffffff, "large pointer"
            keys("m", True)
            frame("zoom3", lambda p: magnified(p, 3, 360, 205))
            point(1018, 761)
            frame("corner", lambda p: magnified(p, 3, 1018, 761))
            keys("m", True)
            frame("normal", lambda p: yellow(p) and pixel(p, 612, 24) != 0x071d34)
            keys("g")
            press("e")
            frame("text", lambda p: pixel(p, 125, 89) == 0xffea50 and pixel(p, 125, 120) == 0)
            keys("w")
            frame("back", yellow)
        keys("w")
        frame("empty", lambda p: pixel(p, 85, 84) in (0xffffff, 0x2f4f6f))
        press(27)
        wait_for(log, b"desktop 0\n> ", 30)
        assert command("pages") == free
    finally:
        dev.close()
    send("halt")
    wait_for(log, b"halted\n", 10)
    print(f"Settings, live scaling, contrast and lens checks passed, restart={again} in {folder}")
