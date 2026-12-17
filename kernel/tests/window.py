"""Check the screen in a real window: python window.py KERNEL.

The test picture must appear pixel for pixel, read back from the window
system, and the console must come back with its hash. Then the paint
program must follow pointer and key input sent to the window while the
ticker keeps running beside it. On Windows the client area is captured
with PrintWindow and input is posted as window messages; on Linux the
window is found by name over the X11 socket, read with GetImage and sent
synthetic events."""
from contextlib import contextmanager
from pathlib import Path
import os
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import form  # noqa: E402
import paint  # noqa: E402
import screen  # noqa: E402
import windows  # noqa: E402

TITLE = "SlurbOS screen"


# The console's codes for keys that are not characters, as Windows
# virtual keys and as X11 keysyms. 137 is Shift+Tab.
VIRTUAL = {2: 0x25, 16: 0x26, 6: 0x27, 14: 0x28, 127: 0x2e}
KEYSYMS = {8: 0xff08, 9: 0xff09, 13: 0xff0d, 27: 0xff1b, 127: 0xffff,
           2: 0xff51, 16: 0xff52, 6: 0xff53, 14: 0xff54}


class Windows:
    def __init__(self, pid, deadline):
        import ctypes as c
        import ctypes.wintypes
        from ctypes import wintypes as w
        self.c = c
        user = self.user = c.WinDLL("user32", use_last_error=True)
        gdi = self.gdi = c.WinDLL("gdi32", use_last_error=True)
        user.SetProcessDPIAware()
        user.FindWindowExW.restype = w.HWND
        user.FindWindowExW.argtypes = [w.HWND, w.HWND, w.LPCWSTR, w.LPCWSTR]
        user.GetWindowThreadProcessId.argtypes = [w.HWND, c.POINTER(w.DWORD)]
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
        # Another hosted session may have exactly the same class and
        # title. Never capture, move or post input to that session.
        owner = w.DWORD()
        window = None
        while time.monotonic() < deadline:
            window = user.FindWindowExW(None, window, "SlurbOSScreen", TITLE)
            if not window:
                time.sleep(0.05)
            elif user.GetWindowThreadProcessId(window, c.byref(owner)) and owner.value == pid:
                break
        else:
            raise TimeoutError(f"no screen window for child {pid}")
        self.window = window
        # A window just created may not have its size yet.
        rect = w.RECT()
        while user.GetClientRect(window, c.byref(rect)) and (rect.right, rect.bottom) != (screen.WIDTH, screen.HEIGHT):
            assert time.monotonic() < deadline, (rect.right, rect.bottom)
            time.sleep(0.05)
        assert (rect.right, rect.bottom) == (screen.WIDTH, screen.HEIGHT), (rect.right, rect.bottom)
        self.buttons = 0
        self.clear_of_pointer()

    def clear_of_pointer(self):
        """Windows makes up pointer moves from the real pointer, for one when
        the window lets go of the capture, so move the window off it."""
        c, w, user = self.c, self.c.wintypes, self.user
        user.GetWindowRect.argtypes = [w.HWND, c.POINTER(w.RECT)]
        user.SetWindowPos.argtypes = [w.HWND, w.HWND, c.c_int, c.c_int, c.c_int, c.c_int, w.UINT]
        point, rect = w.POINT(), w.RECT()
        user.GetCursorPos(c.byref(point))
        user.GetWindowRect(self.window, c.byref(rect))
        width, height = rect.right - rect.left, rect.bottom - rect.top
        # Stay on the window's monitor, where it can be captured.
        user.MonitorFromWindow.restype = w.HANDLE
        user.MonitorFromWindow.argtypes = [w.HWND, w.DWORD]
        info = (c.c_int32 * 10)(40)
        user.GetMonitorInfoW.argtypes = [w.HANDLE, c.c_void_p]
        assert user.GetMonitorInfoW(user.MonitorFromWindow(self.window, 2), info)
        left, top, right, bottom = info[5:9]  # the work area
        # PrintWindow can leave off-screen columns blank. Keep the window
        # visible even if there is no room beside the pointer. In that case
        # until() already repeats the model's pointer position.
        x = max(left, min(rect.left, right - width))
        y = max(top, min(rect.top, bottom - height))
        if x <= point.x < x + width and y <= point.y < y + height:
            for px, py in ((point.x - width - 1, y), (point.x + 1, y),
                           (x, point.y - height - 1), (x, point.y + 1)):
                if left <= px and px + width <= right and top <= py and py + height <= bottom:
                    x, y = px, py
                    break
        if (x, y) != (rect.left, rect.top):
            if not user.SetWindowPos(self.window, None, x, y, 0, 0, 0x15):  # NOSIZE NOZORDER NOACTIVATE
                raise c.WinError(c.get_last_error())

    def capture(self):
        c, user, gdi = self.c, self.user, self.gdi
        header = (c.c_int32 * 10)(40, screen.WIDTH, -screen.HEIGHT, 32 << 16 | 1)
        bits = c.c_void_p()
        desktop = user.GetDC(None)
        memory = gdi.CreateCompatibleDC(desktop)
        bitmap = gdi.CreateDIBSection(desktop, header, 0, c.byref(bits), None, 0)
        previous = gdi.SelectObject(memory, bitmap)
        try:
            assert user.PrintWindow(self.window, memory, 3)  # PW_CLIENTONLY | PW_RENDERFULLCONTENT
            return [p & 0xffffff for p in (c.c_uint32 * (screen.WIDTH * screen.HEIGHT)).from_address(bits.value)]
        finally:
            gdi.SelectObject(memory, previous)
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
        post = self.user.PostMessageW
        if code in VIRTUAL:
            assert post(self.window, 0x100, VIRTUAL[code], 1)  # WM_KEYDOWN
        elif code == 137:
            # The window tracks Shift from its own key messages.
            assert post(self.window, 0x100, 0x10, 1)
            assert post(self.window, 0x102, 9, 1)  # WM_CHAR
            assert post(self.window, 0x101, 0x10, 0xc0000001)  # WM_KEYUP
        else:
            assert post(self.window, 0x102, code, 1)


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
        # Each keysym's keycode and whether it needs Shift.
        self.codes = {}
        for i in range(high - self.low + 1):
            for column, sym in enumerate(syms[i * per:i * per + min(per, 2)]):
                self.codes.setdefault(sym, (self.low + i, column))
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
        shift = code == 137
        keycode, column = self.codes[KEYSYMS.get(9 if shift else code, code)]
        self.send(2, keycode, 0, 0, 1 if shift or column else 0)


def until(window, want, deadline, rows=range(screen.HEIGHT), model=None):
    """Capture until the rows match want; the last capture and its errors.
    The window system makes up pointer moves from the real pointer when it
    is over the window, as when the window appears, so first tell the
    window again where the model has the pointer: a move to the same place
    with the same buttons changes nothing."""
    while True:
        if model is not None:
            window.pointer(model.x, model.y, model.buttons)
            time.sleep(0.05)
        pixels = window.capture()
        wrong = [(i % screen.WIDTH, i // screen.WIDTH) for y in rows
                 for i in range(y * screen.WIDTH, (y + 1) * screen.WIDTH) if pixels[i] != want[i]]
        if not wrong or time.monotonic() > deadline:
            return pixels, wrong
        time.sleep(0.1)


def describe(pixels, want, wrong):
    x, y = wrong[0]
    return f"{len(wrong)} pixels differ, first at {x},{y}: {pixels[y * screen.WIDTH + x]:06x} for {want[y * screen.WIDTH + x]:06x}"


@contextmanager
def start(kernel, command):
    environment = {k: v for k, v in os.environ.items() if k != "SLURB_SCREEN"}
    with subprocess.Popen([kernel], stdin=subprocess.PIPE, stdout=subprocess.PIPE, env=environment) as process:
        try:
            process.stdin.write(command + b"\n")
            process.stdin.flush()
            yield process
        finally:
            # Popen.__exit__ otherwise waits forever after a failed
            # assertion or a timeout in communicate().
            if process.poll() is None:
                process.kill()


def driver(process, deadline):
    return Windows(process.pid, deadline) if os.name == "nt" else X11(deadline)


def picture(kernel):
    started = time.monotonic()
    with start(kernel, b"run picture") as process:
        want = screen.picture()
        pixels, wrong = until(driver(process, time.monotonic() + 8), want, time.monotonic() + 8)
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
        followed = drive(process)
        output, _ = process.communicate(b"screen\nhalt\n", timeout=30)
    text = output.decode()
    assert "paint 0, ticker kept running\n" in text, text
    assert f"last frame {paint.expected():08x}" in text, text
    print(f"paint followed {len(paint.EVENTS)} events in {followed:.1f} s while the ticker ran")


def drive(process):
    window = driver(process, time.monotonic() + 8)
    model = paint.Paint()
    # A pointer that happens to be over the new window moves the cursor:
    # put it where the model has it. Moving the real pointer over the
    # window during the test would disturb it the same way.
    window.pointer(512, 384, 0)
    pixels, wrong = until(window, model.frame(), time.monotonic() + 8, range(paint.TOP, screen.HEIGHT), model)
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
    pixels, wrong = until(window, want, time.monotonic() + 10, range(paint.TOP, screen.HEIGHT), model)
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


def filling(kernel, session):
    events = form.SESSIONS[session]
    result, digest = form.expected(events)
    with start(kernel, b"run form") as process:
        window = driver(process, time.monotonic() + 8)
        model = form.Form()
        window.pointer(512, 384, 0)
        pixels, wrong = until(window, model.frame(), time.monotonic() + 8, model=model)
        assert not wrong, "first frame: " + describe(pixels, model.frame(), wrong)
        started = time.monotonic()
        # Every event but the last, which ends the form.
        for kind, *values in events[:-1]:
            (window.pointer if kind == "p" else window.key)(*values)
            model.event(kind, *values)
        want = model.frame()
        pixels, wrong = until(window, want, time.monotonic() + 10, model=model)
        assert not wrong, f"{session}: " + describe(pixels, want, wrong)
        followed = time.monotonic() - started
        kind, *values = events[-1]
        (window.pointer if kind == "p" else window.key)(*values)
        output, _ = process.communicate(b"screen\nhalt\n", timeout=30)
    text = output.decode()
    assert result in text, text
    assert f"last frame {digest:08x}" in text, text
    print(f"the form followed {len(events)} events by {session} in {followed:.1f} s: {result.strip()}")


def windowing(kernel):
    """The form and the tally in the compositor's windows: focus moves with
    clicks, keys reach only the focused window, the tally crashes and the
    form goes on until its close box ends it, and the compositor with it.
    A crash reaches the compositor after the click, so the frame is checked
    before the next keys."""
    focus = [e for e in windows.FOCUS if e[0] != "e"]
    steps = [focus, windows.click(600, 478), [*windows.keys("Al"), *windows.click(150, 260)]]
    with start(kernel, b"windows") as process:
        window = driver(process, time.monotonic() + 8)
        model = windows.Compositor()
        window.pointer(512, 384, 0)
        pixels, wrong = until(window, model.frame(), time.monotonic() + 8, model=model)
        assert not wrong, "first frame: " + describe(pixels, model.frame(), wrong)
        started = time.monotonic()
        for n, events in enumerate(steps):
            for kind, *values in events:
                (window.pointer if kind == "p" else window.key)(*values)
                model.event(kind, *values)
            want = model.frame()
            pixels, wrong = until(window, want, time.monotonic() + 10, model=model)
            assert not wrong, f"step {n + 1}: " + describe(pixels, want, wrong)
        followed = time.monotonic() - started
        for kind, *values in windows.click(469, 93):
            window.pointer(*values)
            if model.result is None:
                model.event(kind, *values)
        output, _ = process.communicate(b"screen\nhalt\n", timeout=30)
    text = output.decode()
    result = model.printed + f"windows {model.result}, form {model.status[0]}, tally {model.status[1]}\n"
    assert result in text, text
    assert f"last frame {windows.frame_hash(model.frame()):08x}" in text, text
    print(f"two windows followed {sum(map(len, steps)) + 3} events in {followed:.1f} s; the tally crashed and the form went on")


def main():
    kernel = sys.argv[1]
    picture(kernel)
    painting(kernel)
    filling(kernel, "mouse")
    filling(kernel, "keyboard")
    windowing(kernel)


if __name__ == "__main__":
    main()
