"""Drive the actual UEFI launcher with keyboard and pointer input."""
from time import monotonic, sleep

import clients
import screen
from vnc import Vnc


def exercise(folder, send, capture, port, wait_for, mark, second=False, system=False):
    """A system disk opens the desktop by itself until the operator chooses the shell."""
    log = folder / "COM1.log"
    opened = system and not second
    wait_for(log, mark if opened else mark + b"> ", 120)

    def command(text):
        start = log.stat().st_size
        send(text)
        wait_for(log, b"\n> ", 25, after=start + len(text))
        return log.read_bytes()[start:].replace(b"\r\n", b"\n")

    def frame(name, ready):
        deadline = monotonic() + 30
        dest = folder / f"desktop-{name}.png"
        while True:
            capture(dest)
            image = screen.centred(*screen.read_png(dest))[0]
            if ready(image):
                return image
            if monotonic() >= deadline or log.read_bytes().endswith(b"> "):
                raise AssertionError(f"{name}: {dest}, {log.read_bytes()[-300:]!r}")
            sleep(0.3)

    def at(p, x, y):
        return p[y * 1024 + x]

    def move(*points):
        for point in points:
            device.pointer(*point)
            sleep(0.2)

    def click(x, y):
        move((x, y), (x, y, 1), (x, y), (3, 3))

    def menu(p):
        return at(p, 311, 204) == 0x08766c and at(p, 725, 224) == 0xf5f8fb

    def empty(p):
        return at(p, 12, 748) == 0x0d6a65 and at(p, 865, 752) == 0x33455a and at(p, 512, 400) == 0x2f4f6f

    def floating(p):
        return at(p, 984, 17) == 0x3060a0 and at(p, 12, 748) == 0x0d6a65

    def pair(p, divider, first):
        return (at(p, divider, 360) == 0xb4c6d5 and
                at(p, 12, 0) == (0x28b9a4 if first else 0x647a8f) and
                at(p, 902, 0) == (0x647a8f if first else 0x28b9a4))

    def cube(p):
        return [p[y * 1024 + 652:y * 1024 + 952] for y in range(188, 515)]

    def keymap(p, index):
        return (at(p, 105, 105 + 146 + 41 * index + 6) == 0xd2edea and
                at(p, 790, 665) == 0x0c6660 and at(p, 88, 110) == 0xf7f8fa)

    def preference(value):
        reply = command("cat keyboard.cfg")
        assert reply == b"cat keyboard.cfg\n" + value + b"\n> ", reply

    def opening(line, reply):
        assert command(line) == line.encode() + b"\nstarts in the " + reply + b"\n> "

    if not opened:
        free = command("pages")
        preference(b"SLK1-02" if second else b"not found")
    if second and system:
        opening("startup", b"shell")
    start = log.stat().st_size
    if not opened:
        send("desktop")
    device = Vnc(port)
    try:
        move((511, 383), (512, 384), (3, 3))
        if second:
            # A configured system skips the picker. Its menu still lets
            # the user change the default or back out without applying.
            frame("return", menu)
            device.press(ord("k"))
            frame("remembered", lambda p: keymap(p, 2))
            device.press(16)
            frame("temporary", lambda p: keymap(p, 1))
            device.press(27)
            frame("cancelled", menu)
            device.press(27)
            frame("finished", empty)
            device.press(27)
            wait_for(log, b"desktop 0\n> ", 35, after=start)
            preference(b"SLK1-02")
            assert command("pages") == free
            send("halt")
            wait_for(log, b"halted\n", 10)
            print(f"Keyboard selection survived a reboot and cancellation in {folder}")
            return
        frame("setup", lambda p: keymap(p, 0))
        device.press(14)
        device.press(14)
        frame("abnt2", lambda p: keymap(p, 2))
        device.press(9)
        for k in b"P'ao de a;[ucar":
            device.press(k)
            sleep(0.14)
        # Compare with the very same form rendered off screen by Slurb.
        typed = frame("keyboard", lambda p: at(p, 81 + 476, 105 + 272) == 0x0c6660)
        clients.check(typed, "keyboard")
        device.press(13)
        frame("launcher", menu)
        click(360, 524)
        frame("keyboard-menu", lambda p: keymap(p, 2))
        device.press(27)
        frame("launcher-again", menu)
        device.press(ord("1"))
        wait_for(log, b"studio ready\n", 40, after=start)
        frame("drawing", floating)
        device.control("g")
        frame("second", menu)
        click(376, 479)
        frame("beside", lambda p: menu(p) and at(p, 315, 476) == 0x0b756d)
        click(519, 344)
        image = frame("pair", lambda p: pair(p, 512, False) and len(set(cube(p)[125])) > 3)
        home = cube(image)
        move((740, 355), (740, 355, 1), (825, 420, 1), (825, 420), (3, 3))
        frame("turned", lambda p: pair(p, 512, False) and
              sum(row != prior for row, prior in zip(cube(p), home)) > 90)
        # Both programs retain their first positions and sizes.
        device.control("t")
        frame("floating", lambda p: at(p, 984, 17) == 0x6a7686 and at(p, 166, 106) == 0x3060a0)
        # Drag the foremost title to the right edge to snap it back.
        move((320, 116), (320, 116, 1), (800, 140, 1), (1023, 170, 1), (1023, 170), (3, 3))
        frame("snapped", lambda p: pair(p, 512, False))
        device.control("k")
        frame("switch", lambda p: pair(p, 512, True))
        device.control("k")
        device.control("w")
        frame("survivor", floating)
        device.control("w")
        frame("empty", empty)
        # The desktop survives its last view. Start a new two-window process.
        click(44, 751)
        frame("reopen", menu)
        device.press(ord("3"))
        frame("coffee", lambda p: at(p, 85, 83) == 0x6a7686 and at(p, 426, 323) == 0x3060a0)
        device.control("w")
        frame("one", lambda p: at(p, 85, 83) == 0x3060a0)
        device.control("w")
        frame("ready", empty)
        device.press(27)
        wait_for(log, b"desktop 0\n> ", 35, after=start)
    finally:
        device.close()
    preference(b"SLK1-02")
    if opened:
        # No prompt came before the desktop, so there is no earlier page
        # count to compare. The next start must wait at the shell.
        out = log.read_bytes()
        assert b"> " not in out[out.index(mark):out.index(b"desktop 0\n")], out[:400]
        opening("startup", b"desktop")
        opening("startup shell", b"shell")
    else:
        assert command("pages") == free
    send("halt")
    wait_for(log, b"halted\n", 10)
    print(f"VMware desktop launch, split, float, edge snap, close, relaunch and page recovery passed. Evidence in {folder}")
