"""Show the test picture in a real window and read it back from the window
system: python window.py KERNEL. On Windows the client area is captured
with PrintWindow; on Linux the window is found by name over the X11 socket
and read with GetImage. Both then check that the console comes back, with
the frame's hash, after the program ends."""
from pathlib import Path
import os
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import screen  # noqa: E402

TITLE = "SlurbOS screen"


def windows_capture(deadline):
    import ctypes as c
    from ctypes import wintypes as w
    user = c.WinDLL("user32", use_last_error=True)
    gdi = c.WinDLL("gdi32", use_last_error=True)
    user.SetProcessDPIAware()
    user.FindWindowW.restype = w.HWND
    user.GetDC.restype = w.HDC
    gdi.CreateCompatibleDC.restype = w.HDC
    gdi.CreateDIBSection.restype = w.HBITMAP
    gdi.SelectObject.restype = w.HGDIOBJ
    for name, args in (("GetDC", [w.HWND]), ("ReleaseDC", [w.HWND, w.HDC]),
                       ("PrintWindow", [w.HWND, w.HDC, w.UINT]),
                       ("GetClientRect", [w.HWND, c.POINTER(w.RECT)])):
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
    rect = w.RECT()
    user.GetClientRect(window, c.byref(rect))
    assert (rect.right, rect.bottom) == (screen.WIDTH, screen.HEIGHT), (rect.right, rect.bottom)
    header = (c.c_int32 * 10)(40, screen.WIDTH, -screen.HEIGHT, 32 << 16 | 1)
    bits = c.c_void_p()
    desktop = user.GetDC(None)
    memory = gdi.CreateCompatibleDC(desktop)
    bitmap = gdi.CreateDIBSection(desktop, header, 0, c.byref(bits), None, 0)
    gdi.SelectObject(memory, bitmap)
    try:
        while True:
            # PW_CLIENTONLY | PW_RENDERFULLCONTENT
            assert user.PrintWindow(window, memory, 3)
            pixels = list((c.c_uint32 * (screen.WIDTH * screen.HEIGHT)).from_address(bits.value))
            if not screen.mismatches(pixels) or time.monotonic() > deadline:
                return pixels
            time.sleep(0.1)
    finally:
        gdi.DeleteObject(bitmap)
        gdi.DeleteDC(memory)
        user.ReleaseDC(None, desktop)


class X11:
    def __init__(self):
        import socket
        import struct
        self.struct = struct
        display = os.environ["DISPLAY"]
        number = display[1:].split(".")[0]
        self.socket = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.socket.connect(f"/tmp/.X11-unix/X{number}")
        self.socket.sendall(struct.pack("<BxHHHHxx", 0x6c, 11, 0, 0, 0))
        head = self.read(8)
        assert head[0] == 1, "X server refused the connection"
        body = self.read(struct.unpack("<H", head[6:8])[0] * 4)
        vendor = struct.unpack("<H", body[16:18])[0]
        formats = body[21]
        at = 32 + (vendor + 3) // 4 * 4 + formats * 8
        self.root = struct.unpack("<I", body[at:at+4])[0]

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
                extra = self.struct.unpack("<I", head[4:8])[0] * 4
                return head + self.read(extra)

    def children(self, window):
        reply = self.request(self.struct.pack("<BxHI", 15, 2, window))
        count = self.struct.unpack("<H", reply[16:18])[0]
        return self.struct.unpack(f"<{count}I", reply[32:32+4*count])

    def name(self, window):
        reply = self.request(self.struct.pack("<BBHIIIII", 20, 0, 6, window, 39, 31, 0, 64))
        if reply is None:
            return b""
        length = self.struct.unpack("<I", reply[16:20])[0]
        return reply[32:32+length]

    def find(self, window, depth=0):
        for child in self.children(window):
            if self.name(child) == TITLE.encode():
                return child
            if depth < 3 and (found := self.find(child, depth + 1)):
                return found
        return None

    def image(self, window):
        pixels = []
        for y in range(0, screen.HEIGHT, 64):
            reply = self.request(self.struct.pack("<BBHIhhHHI", 73, 2, 5, window, 0, y,
                                                  screen.WIDTH, 64, 0xffffffff))
            assert reply is not None, "GetImage failed"
            pixels += self.struct.unpack(f"<{screen.WIDTH * 64}I", reply[32:32 + screen.WIDTH * 256])
        return pixels


def linux_capture(deadline):
    x = X11()
    while not (window := x.find(x.root)):
        if time.monotonic() > deadline:
            raise TimeoutError("no window")
        time.sleep(0.05)
    while True:
        pixels = x.image(window)
        if not screen.mismatches(pixels) or time.monotonic() > deadline:
            return pixels
        time.sleep(0.1)


def main():
    kernel = sys.argv[1]
    environment = {k: v for k, v in os.environ.items() if k != "SLURB_SCREEN"}
    started = time.monotonic()
    with subprocess.Popen([kernel], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          env=environment) as process:
        process.stdin.write(b"run picture\n")
        process.stdin.flush()
        capture = windows_capture if os.name == "nt" else linux_capture
        pixels = capture(time.monotonic() + 8)
        wrong = screen.mismatches(pixels)
        assert not wrong, f"{len(wrong)} pixels differ, first at {wrong[0]}: {pixels[wrong[0][1] * screen.WIDTH + wrong[0][0]]:06x} for {screen.pixel(*wrong[0]):06x}"
        shown = time.monotonic() - started
        # The program keeps the screen for 1000 ticks of the real-time clock.
        output, _ = process.communicate(b"screen\nhalt\n", timeout=30)
    took = time.monotonic() - started
    text = output.decode()
    assert f"last frame {screen.expected():08x}" in text, text
    assert text.rstrip().endswith("halted"), text
    assert 9 < took < 20, f"the picture stayed {took:.1f} s instead of about 10"
    print(f"window matches the picture after {shown:.1f} s and closed after {took:.1f} s")


if __name__ == "__main__":
    main()
