"""Drive a disposable guest through its serial console and visible screen."""
from time import monotonic, sleep

import screen
from vnc import Vnc


def pixel(pixels, x, y):
    return pixels[y * 1024 + x]


class Guest:
    def __init__(self, folder, send, capture, port, wait_for, mark, name):
        self.log = folder / "COM1.log"
        self.send = send
        self.capture = capture
        self.port = port
        self.wait_for = wait_for
        self.name = name
        self.dev = None
        wait_for(self.log, mark + b"> ", 120)

    def command(self, line, code=None):
        before = self.log.stat().st_size
        self.send(line)
        if code:
            self.wait_for(self.log, b"Temporary code: ", 10, after=before)
            self.send(code)
            if not line.startswith("login "):
                self.wait_for(self.log, b"Repeat code: ", 10, after=before)
                self.send(code)
        self.wait_for(self.log, b"\n> ", 30, after=before)
        return self.log.read_bytes()[before:].decode("utf-8")

    def account(self):
        assert "enabled" in self.command("setowner op", "5930")
        assert "added" in self.command("adduser ana", "6102")
        self.command("lock")
        assert "signed in as ana" in self.command("login ana", "6102")

    def desktop(self):
        self.before = self.log.stat().st_size
        self.send("desktop")
        self.dev = Vnc(self.port)
        return self

    def __enter__(self):
        return self

    def __exit__(self, kind, error, traceback):
        self.dev.close()
        self.dev = None
        if kind is None:
            self.wait_for(self.log, b"desktop 0\n> ", 30, after=self.before)

    def frame(self, name, ready, seconds=25):
        dest = self.log.parent / f"{self.name}-{name}.png"
        end = monotonic() + seconds
        while True:
            self.capture(dest)
            image = screen.centred(*screen.read_png(dest))[0]
            if ready(image):
                return image
            if monotonic() >= end or self.log.read_bytes().endswith(b"> "):
                raise AssertionError((dest, self.log.read_bytes()[-180:]))
            sleep(.18)

    def press(self, key):
        self.dev.press(ord(key) if isinstance(key, str) else key)
        sleep(.19)

    def ctrl(self, key, shift=False):
        self.dev.control(key, shift)
        sleep(.25)

    def click(self, x, y):
        for point in ((x, y), (x, y, 1), (x, y), (3, 3)):
            self.dev.pointer(*point)
            sleep(.13)

    def type(self, text):
        for key in text:
            self.dev.press(13 if key == "\n" else ord(key))
            sleep(.11)

    def halt(self):
        self.send("halt")
        self.wait_for(self.log, b"halted\n", 10)
