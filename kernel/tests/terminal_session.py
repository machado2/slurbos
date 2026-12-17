"""Run the U02 shell in a graphical terminal in a protected account."""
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
            wait_for(log, b"Temporary code: ", 10, after=before)
            send(code)
            if not line.startswith("login "):
                wait_for(log, b"Repeat code: ", 10, after=before)
                send(code)
        wait_for(log, b"\n> ", 30, after=before)
        return log.read_bytes()[before:].decode("ascii")

    def frame(name, ready):
        limit = monotonic() + 30
        dest = folder / f"terminal-{name}.png"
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

    def empty(p):
        return pixel(p, 865, 752) == 0x33455a and pixel(p, 512, 400) == 0x2f4f6f

    def write(value):
        for key in value:
            dev.press(ord(key))
            sleep(.10)

    def keys(letter, shift=False):
        dev.control(letter, shift)
        sleep(.20)

    def active(p, x, y):
        return pixel(p, x + 4, y + 4) == 0x3060a0 and pixel(p, x + 4, y + 30) == 0xf7f8fa

    def terminal(p):
        return active(p, 80, 80) and pixel(p, 105, 160) == 0xffffff

    def output(p):
        return hash(tuple(p[160 * 1024:526 * 1024]))

    def enter(name, value):
        write(value)
        initial = frame("command", terminal)
        dev.press(13)
        sleep(.4)
        return frame(name, lambda p: terminal(p) and output(p) != output(initial))

    assert "enabled" in command("setowner op", "5930")
    command("write secret private")
    assert "added" in command("adduser ana", "6102")
    command("lock")
    assert "signed in as ana" in command("login ana", "6102")
    command("write keyboard.cfg SLK1-00")
    command("mkdir docs")
    command("cd docs")
    command("let mut n = 6;")
    free = command("pages")
    send("desktop")
    dev = Vnc(port)
    try:
        frame("start", menu)
        dev.press(ord("t"))
        frame("ready", terminal)
        enter("folder", "pwd")
        enter("file", "write page hello")
        enter("read", "cat page")
        dev.press(16)
        sleep(.3)
        enter("recall", "")
        enter("value", "n *= 7;")
        enter("eval", "n")
        enter("user", "whoami")
        enter("deny", "cat /secret")
        enter("more", "{")
        keys("c")
        sleep(.5)
        enter("alive", "append page world")
        keys("g")
        frame("again", menu)
        dev.press(ord("t"))
        frame("raised", terminal)
        keys("w")
        frame("empty", empty)
        dev.press(27)
        wait_for(log, b"desktop 0\n> ", 30)
    finally:
        dev.close()
    assert b"write page" not in log.read_bytes() and b"cat /secret" not in log.read_bytes()
    assert "\n/docs\n" in command("pwd")
    assert "\n42\n" in command("n")
    result = command("cat page")
    assert "\nhelloworld\n" in result, result
    assert "not found" in command("cat /secret")
    assert command("pages") == free
    send("halt")
    wait_for(log, b"halted\n", 10)
    print(f"Terminal session, user boundaries, Slurb evaluation, history and cancellation passed in {folder}")
