"""Check the screen in a real window: python window.py KERNEL.

The test picture must appear pixel for pixel, read back from the window
system, and the console must come back with its hash. Then the paint
program must follow pointer and key input sent to the window while the
ticker keeps running beside it. On Windows the client area is captured
with PrintWindow and input is posted as window messages; on Linux the
window is found by name over the X11 socket, read with GetImage and sent
synthetic events."""
from pathlib import Path
import os
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import paint  # noqa: E402
import screen  # noqa: E402

TITLE = "SlurbOS screen"


class Windows:
    def __init__(self, deadline):
        import ctypes as c
        from ctypes import wintypes as w
        self.c = c
        user = self.user = c.WinDLL("user32", use_last_error=True)
        gdi = self.gdi = c.WinDLL("gdi32", use_last_error=True)
        user.SetProcessDPIAware()
        user.FindWindowW.restype = w.HWND
        user.GetDC.restype = w.HDC
        gdi.CreateCompatibleDC.restype = w.HDC
        gdi.CreateDIBSection.restype = w.HBITMAP
        gdi.SelectObject.restype = w.HGDIOBJ
        for name, args in (("GetDC", [w.HWND]), ("ReleaseDC", [w.HWND, w.HDC]),
                           ("PrintWindow", [w.HWND, w.HDC, w.UINT]),
                           ("GetClientRect", [w.HWND, c.POINTER(w.RECT)]),
                           ("PostMessageW", [w.HWND, w.UINT, w.WPARAM, w.LPARAM])):
            getattr(user, name).argtypes = args
        gdi.CreateCompatibleDC.argtypes = [w.HDC]
        gdi.CreateDIBSection.argtypes = [w.HDC, c.c_void_p, w.UINT, c.POINTER(c.c_void_p), w.HANDLE, w.DWORD]
        gdi.SelectObject.argtypes = [w.HDC, w.HGDIOBJ]
        gdi.DeleteObject.argtypes = [w.HGDIOBJ]
        gdi.DeleteDC.argtypes = [w.HDC]
        while not (window := user.FindWindowW("SlurbOSScreen", TITLE)):
            if time.monotonic() > deadline:
                raise TimeoutError("no window")
            time.sleep(0.05)
        self.window = window
        rect = w.RECT()
        user.GetClientRect(window, c.byref(rect))
        assert (rect.right, rect.bottom) == (screen.WIDTH, screen.HEIGHT), (rect.right, rect.bottom)
        self.buttons = 0

    def capture(self):
        c, user, gdi = self.c, self.user, self.gdi
        header = (c.c_int32 * 10)(40, screen.WIDTH, -screen.HEIGHT, 32 << 16 | 1)
        bits = c.c_void_p()
        desktop = user.GetDC(None)
        memory = gdi.CreateCompatibleDC(desktop)
        bitmap = gdi.CreateDIBSection(desktop, header, 0, c.byref(bits), None, 0)
        gdi.SelectObject(memory, bitmap)
        try:
            assert user.PrintWindow(self.window, memory, 3)  # PW_CLIENTONLY | PW_RENDERFULLCONTENT
            return [p & 0xffffff for p in (c.c_uint32 * (screen.WIDTH * screen.HEIGHT)).from_address(bits.value)]
        finally:
            gdi.DeleteObject(bitmap)
            gdi.DeleteDC(memory)
            user.ReleaseDC(None, desktop)

    def pointer(self, x, y, buttons):
        flags = (buttons & 1) | (buttons & 2) | (0x10 if buttons & 4 else 0)
        changed = buttons ^ self.buttons
        message = 0x200
        for bit, down in ((1, 0x201), (2, 0x204), (4, 0x207)):
            if changed & bit:
                message = down if buttons & bit else down + 1
        self.buttons = buttons
        assert self.user.PostMessageW(self.window, message, flags, y << 16 | x)

    def key(self, code):
        assert self.user.PostMessageW(self.window, 0x102, code, 1)  # WM_CHAR


class X11:
    def __init__(self, deadline):
        import socket
        import struct
        self.struct = struct
        number = os.environ["DISPLAY"][1:].split(".")[0]
        self.socket = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.socket.connect(f"/tmp/.X11-unix/X{number}")
        self.socket.sendall(struct.pack("<BxHHHHxx", 0x6c, 11, 0, 0, 0))
        head = self.read(8)
        assert head[0] == 1, "X server refused the connection"
        body = self.read(struct.unpack("<H", head[6:8])[0] * 4)
        vendor = struct.unpack("<H", body[16:18])[0]
        self.low, high = body[26], body[27]
        at = 32 + (vendor + 3) // 4 * 4 + body[21] * 8
        self.root = struct.unpack("<I", body[at:at+4])[0]
        reply = self.request(struct.pack("<BxHBBxx", 101, 2, self.low, high - self.low + 1))
        per = reply[1]
        syms = struct.unpack(f"<{(len(reply) - 32) // 4}I", reply[32:])
        self.codes = {}
        for i in range(high - self.low + 1):
            for sym in syms[i * per:i * per + min(per, 2)]:
                self.codes.setdefault(sym, self.low + i)
        while not (window := self.find(self.root)):
            if time.monotonic() > deadline:
                raise TimeoutError("no window")
            time.sleep(0.05)
        self.window = window
        self.buttons = 0

    def read(self, n):
        data = b""
        while len(data) < n:
            part = self.socket.recv(n - len(data))
            assert part, "X server closed the connection"
            data += part
        return data

    def request(self, data):
        self.socket.sendall(data)
        while True:
            head = self.read(32)
            if head[0] == 0:
                return None
            if head[0] == 1:
                return head + self.read(self.struct.unpack("<I", head[4:8])[0] * 4)

    def children(self, window):
        reply = self.request(self.struct.pack("<BxHI", 15, 2, window))
        count = self.struct.unpack("<H", reply[16:18])[0]
        return self.struct.unpack(f"<{count}I", reply[32:32+4*count])

    def name(self, window):
        reply = self.request(self.struct.pack("<BBHIIIII", 20, 0, 6, window, 39, 31, 0, 64))
        if reply is None:
            return b""
        return reply[32:32 + self.struct.unpack("<I", reply[16:20])[0]]

    def find(self, window, depth=0):
        for child in self.children(window):
            if self.name(child) == TITLE.encode():
                return child
            if depth < 3 and (found := self.find(child, depth + 1)):
                return found
        return None

    def capture(self):
        pixels = []
        for y in range(0, screen.HEIGHT, 64):
            reply = self.request(self.struct.pack("<BBHIhhHHI", 73, 2, 5, self.window, 0, y,
                                                  screen.WIDTH, 64, 0xffffffff))
            assert reply is not None, "GetImage failed"
            pixels += [p & 0xffffff for p in
                       self.struct.unpack(f"<{screen.WIDTH * 64}I", reply[32:32 + screen.WIDTH * 256])]
        return pixels

    def send(self, kind, detail, x, y, state):
        event = self.struct.pack("<BBHIIIIhhhhHBx", kind, detail, 0, 0, self.root, self.window, 0,
                                 x, y, x, y, state, 1)
        # SendEvent to the window's creator, then a round trip.
        self.socket.sendall(self.struct.pack("<BBHII", 25, 0, 11, self.window, 0) + event)
        self.request(self.struct.pack("<BxH", 43, 1))

    def pointer(self, x, y, buttons):
        changed = buttons ^ self.buttons
        state = (0x100 if self.buttons & 1 else 0) | (0x400 if self.buttons & 2 else 0)
        for bit, button in ((1, 1), (2, 3), (4, 2)):
            if changed & bit:
                self.send(4 if buttons & bit else 5, button, x, y, state)
        if not changed:
            self.send(6, 0, x, y, state)
        self.buttons = buttons

    def key(self, code):
        self.send(2, self.codes[code], 0, 0, 0)


def until(window, want, deadline, rows=range(screen.HEIGHT)):
    """Capture until the rows match want; the last capture and its errors."""
    while True:
        pixels = window.capture()
        wrong = [(i % screen.WIDTH, i // screen.WIDTH) for y in rows
                 for i in range(y * screen.WIDTH, (y + 1) * screen.WIDTH) if pixels[i] != want[i]]
        if not wrong or time.monotonic() > deadline:
            return pixels, wrong
        time.sleep(0.1)


def describe(pixels, want, wrong):
    x, y = wrong[0]
    return f"{len(wrong)} pixels differ, first at {x},{y}: {pixels[y * screen.WIDTH + x]:06x} for {want[y * screen.WIDTH + x]:06x}"


def start(kernel, command):
    environment = {k: v for k, v in os.environ.items() if k != "SLURB_SCREEN"}
    process = subprocess.Popen([kernel], stdin=subprocess.PIPE, stdout=subprocess.PIPE, env=environment)
    process.stdin.write(command + b"\n")
    process.stdin.flush()
    return process


def driver(deadline):
    return Windows(deadline) if os.name == "nt" else X11(deadline)


def picture(kernel):
    started = time.monotonic()
    with start(kernel, b"run picture") as process:
        want = screen.picture()
        pixels, wrong = until(driver(time.monotonic() + 8), want, time.monotonic() + 8)
        assert not wrong, describe(pixels, want, wrong)
        shown = time.monotonic() - started
        # The program keeps the screen for 1000 ticks of the real-time clock.
        output, _ = process.communicate(b"screen\nhalt\n", timeout=30)
    took = time.monotonic() - started
    text = output.decode()
    assert f"last frame {screen.expected():08x}" in text, text
    assert text.rstrip().endswith("halted"), text
    assert 9 < took < 20, f"the picture stayed {took:.1f} s instead of about 10"
    print(f"window matches the picture after {shown:.1f} s and closed after {took:.1f} s")


def painting(kernel):
    with start(kernel, b"paint") as process:
        try:
            followed = drive(process)
        except BaseException:
            process.kill()
            raise
        output, _ = process.communicate(b"screen\nhalt\n", timeout=30)
    text = output.decode()
    assert "paint 0, ticker kept running\n" in text, text
    assert f"last frame {paint.expected():08x}" in text, text
    print(f"paint followed {len(paint.EVENTS)} events in {followed:.1f} s while the ticker ran")


def drive(process):
    window = driver(time.monotonic() + 8)
    model = paint.Paint()
    # A pointer that happens to be over the new window moves the cursor:
    # put it where the model has it. Moving the real pointer over the
    # window during the test would disturb it the same way.
    window.pointer(512, 384, 0)
    pixels, wrong = until(window, model.frame(), time.monotonic() + 8, range(paint.TOP, screen.HEIGHT))
    assert not wrong, "first frame: " + describe(pixels, model.frame(), wrong)
    started = time.monotonic()
    for kind, *values in paint.EVENTS:
        if kind == "p":
            window.pointer(*values)
            model.pointer(*values)
        else:
            window.key(values[0])
            model.key(values[0])
    want = model.frame()
    pixels, wrong = until(window, want, time.monotonic() + 10, range(paint.TOP, screen.HEIGHT))
    assert not wrong, describe(pixels, want, wrong)
    followed = time.monotonic() - started
    # The ticker moves the bar while paint waits for input.
    bars = {tuple(window.capture()[:screen.WIDTH * paint.TOP])}
    deadline = time.monotonic() + 5
    while len(bars) < 3 and time.monotonic() < deadline:
        time.sleep(0.2)
        bars.add(tuple(window.capture()[:screen.WIDTH * paint.TOP]))
    assert len(bars) >= 3, "the ticker's bar did not move"
    window.key(ord("q"))
    return followed


def main():
    kernel = sys.argv[1]
    picture(kernel)
    painting(kernel)


if __name__ == "__main__":
    main()
