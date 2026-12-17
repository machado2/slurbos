"""Exercise sign-in and lock inside the real UEFI desktop compositor."""
from time import monotonic, sleep

import screen
from vnc import Vnc


def exercise(folder, send, capture, port, wait_for, mark):
    log = folder / "COM1.log"
    wait_for(log, mark + b"> ", 120)

    def command(line, code=None):
        before = log.stat().st_size
        send(line)
        if code:
            wait_for(log, b"Code: ", 10, after=before)
            send(code)
            if not line.startswith("login "):
                wait_for(log, b"Repeat code: ", 10, after=before)
                send(code)
        wait_for(log, b"\n> ", 30, after=before)
        return log.read_bytes()[before:].decode("ascii")

    def frame(name, ready):
        limit = monotonic() + 30
        dest = folder / f"signin-{name}.png"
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

    def gate(image):
        return pixel(image, 318, 220) == 0x09675f and pixel(image, 320, 531) == 0x0a7167

    def menu(image):
        return pixel(image, 311, 204) == 0x08766c and pixel(image, 772, 487) == 0xe2f2ef

    def empty(image):
        return pixel(image, 865, 752) == 0x33455a and pixel(image, 512, 400) == 0x2f4f6f

    def click(x, y):
        for point in ((x, y), (x, y, 1), (x, y), (3, 3)):
            dev.pointer(*point)
            sleep(.15)

    def code(value):
        for key in value:
            dev.press(ord(key))
            sleep(.12)

    assert "enabled" in command("setowner op", "3952")
    assert "added" in command("adduser ana", "7168")
    assert "locked" in command("lock")
    assert "signed in as ana" in command("login ana", "7168")
    command("write keyboard.cfg SLK1-00")
    command("logout")
    command("login op", "3952")
    command("write keyboard.cfg SLK1-00")
    command("mkdir Apps")
    command("install reader Apps/r")
    command("touch secret")
    assert "read access" in command("allow read Apps/r secret")
    free = command("pages")
    command("lock")
    send("desktop")
    dev = Vnc(port)
    try:
        frame("welcome", gate)
        code("1234")
        dev.press(13)
        frame("retry", lambda p: gate(p) and 0x9e3521 in p[466*1024:482*1024])
        code("3952")
        click(392, 524)
        frame("desktop", menu)
        dev.press(ord("3"))
        def coffee(p):
            return pixel(p, 85, 83) == 0x6a7686 and pixel(p, 426, 323) == 0x3060a0
        before = frame("work", coffee)
        dev.control("g")
        frame("apps", menu)
        dev.press(ord("q"))
        frame("protected", lambda p: menu(p) and 0x9e3521 in p[526*1024:542*1024])
        click(848, 490)
        frame("locked", gate)
        dev.press(9)
        code("7168")
        dev.press(13)
        frame("wrong-user", lambda p: gate(p) and 0x9e3521 in p[466*1024:482*1024])
        dev.control("w")
        code("3952")
        dev.press(13)
        # No credential keystrokes or Ctrl+W reached either client. A
        # capture can land halfway through the repaint, so wait for it.
        frame("resume", lambda p: before[80*1024:630*1024] == p[80*1024:630*1024])
        dev.control("w")
        frame("first", lambda p: pixel(p, 85, 83) == 0x3060a0)
        dev.control("w")
        frame("empty", empty)
        dev.control("g")
        frame("finish", menu)
        dev.press(ord("s"))
        frame("settings", lambda p: pixel(p, 85, 84) == 0x3060a0 and pixel(p, 85, 112) == 0xf7f8fa)
        # Only the operator can edit sign-in preferences. Do not change
        # either user's desktop. Left from 100% selects 200%.
        for k in (ord("p"), ord("d"), 2):
            dev.press(k)
            sleep(.35)
        dev.control("s")
        sleep(.6)
        dev.control("w")
        frame("finish-settings", empty)
        dev.control("g")
        frame("sign-out", menu)
        dev.press(ord("q"))
        frame("logout", lambda p: pixel(p, 140, 112) == 0x09675f and pixel(p, 158, 605) == 0x0a7167)
        click(862, 310)  # next account at 200%
        code("7168")
        click(186, 625)  # expanded Sign in target
        frame("ana", menu)
        dev.press(27)
        frame("ready", empty)
        dev.press(27)
        wait_for(log, b"desktop 0\n> ", 30)
    finally:
        dev.close()
    assert command("whoami") == "whoami\nana\n> "
    assert command("pwd") == "pwd\n/\n> "
    assert "not found" in command("cat secret")
    assert command("pages") == free
    command("logout")
    command("login op", "3952")
    # The approval outlasts both the lock and the desktop sign-out.
    assert "Apps/r read secret [session]" in command("permissions")
    assert all(value not in log.read_bytes() for value in (b"3952", b"7168", b"1234"))
    send("halt")
    wait_for(log, b"halted\n", 10)
    print(f"Graphical login, retained windows, protected input and sign-out passed in {folder}")
