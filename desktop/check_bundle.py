"""Drive two packaged Slurb Draw processes with the same disposable document."""
from contextlib import ExitStack
import os
from pathlib import Path
import subprocess
import sys
import time

import check_files


def until(check, description, details=None):
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        if check():
            return
        time.sleep(0.05)
    reason = f" ({details()})" if details else ""
    raise AssertionError(f"Timed out waiting for {description}{reason}")


def launch(stack, exe, page, title=None, **options):
    args = [exe, page] if title is None else [exe, title, page]
    p = stack.enter_context(subprocess.Popen(
        args, cwd=page.parent, stdout=subprocess.PIPE, stderr=subprocess.PIPE, **options))
    stack.callback(lambda: p.kill() if p.poll() is None else None)
    return p


def finished(p):
    output, error = p.communicate(timeout=10)
    if p.returncode or error:
        raise AssertionError((p.returncode, output, error))


if os.name == "nt":
    import ctypes as c
    from ctypes import wintypes as w

    user = c.WinDLL("user32", use_last_error=True)
    user.SetProcessDpiAwarenessContext(c.c_void_p(-4))
    user.FindWindowExW.argtypes = (w.HWND, w.HWND, w.LPCWSTR, w.LPCWSTR)
    user.FindWindowExW.restype = w.HWND
    user.GetWindowThreadProcessId.argtypes = (w.HWND, c.POINTER(w.DWORD))
    user.GetClientRect.argtypes = (w.HWND, c.POINTER(w.RECT))
    user.GetWindowTextW.argtypes = (w.HWND, w.LPWSTR, c.c_int)
    user.PostMessageW.argtypes = (w.HWND, w.UINT, w.WPARAM, w.LPARAM)
    user.GetDpiForWindow.argtypes = (w.HWND,)

    def owner(handle):
        pid = w.DWORD()
        user.GetWindowThreadProcessId(handle, c.byref(pid))
        return pid.value

    class App:
        def __init__(self, stack, exe, page, existing, title=None):
            startup = subprocess.STARTUPINFO()
            startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            startup.wShowWindow = subprocess.SW_HIDE
            self.process = launch(stack, exe, page, title, startupinfo=startup)

            def find():
                if self.process.poll() is not None:
                    raise AssertionError(self.process.communicate())
                self.handle = self.named(title)
                return self.handle and self.width > 0

            until(find, "the application window")

        @property
        def scale(self):
            assert owner(self.handle) == self.process.pid
            return user.GetDpiForWindow(self.handle) / 96

        @property
        def width(self):
            # The handle can appear before the final client area is set.
            # Resolve a right-aligned control against the current bounds.
            scale = self.scale
            rect = w.RECT()
            assert user.GetClientRect(self.handle, c.byref(rect))
            return rect.right / scale if scale else 0

        def named(self, title):
            handle = None
            while handle := user.FindWindowExW(None, handle, "Slurb.Client", title):
                if owner(handle) == self.process.pid:
                    return handle

        def title(self):
            assert owner(self.handle) == self.process.pid
            buf = c.create_unicode_buffer(256)
            user.GetWindowTextW(self.handle, buf, len(buf))
            return buf.value

        def post(self, message, a, b):
            assert owner(self.handle) == self.process.pid
            assert user.PostMessageW(self.handle, message, a, b)

        def click(self, x, y):
            scale = self.scale
            assert scale > 0
            point = round(x * scale) + (round(y * scale) << 16)
            self.post(513, 1, point)
            self.post(514, 0, point)

        def key(self, code):
            self.post(256, code, 1)

        def text(self, value):
            for ch in value:
                self.post(258, ord(ch), 1)

        def close(self):
            self.post(16, 0, 0)
            finished(self.process)
else:
    # Reuse the hosted test's X11 connection and synthetic input. Discover
    # only the randomly named test windows and target them individually.
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "kernel/tests"))
    from window import X11

    class App(X11):
        def __init__(self, stack, exe, page, existing, title=None):
            self.process = launch(stack, exe, page, title)
            self.expected = (title or "Slurb Draw - " + page.name).encode()
            self.existing = existing
            super().__init__(time.monotonic() + 15)
            stack.callback(self.socket.close)
            self.handle = self.window

        @property
        def width(self):
            geometry = self.request(self.struct.pack("<BxHI", 14, 2, self.window))
            return self.struct.unpack_from("<H", geometry, 16)[0]

        def named(self, title):
            return self.find(self.root, expected=title.encode())

        def find(self, window, depth=0, expected=None):
            if expected is None:
                expected = self.expected
            if self.process.poll() is not None:
                raise AssertionError(self.process.communicate())
            for child in self.children(window):
                if child not in self.existing and self.name(child) == expected:
                    return child
                if depth < 3 and (found := self.find(child, depth + 1, expected)):
                    return found
            return None

        def title(self):
            return self.name(self.handle).decode()

        def click(self, x, y):
            self.pointer(x, y, 1)
            self.pointer(x, y, 0)

        def text(self, value):
            for ch in value:
                self.key(ord(ch))

        def atom(self, name):
            size = (len(name) + 3) // 4
            request = self.struct.pack("<BBHHxx", 16, 1, 2 + size, len(name))
            reply = self.request(request + name.ljust(size * 4, b"\0"))
            return self.struct.unpack_from("<I", reply, 8)[0]

        def close(self):
            event = self.struct.pack("<BBHII5I", 33, 32, 0, self.handle, self.atom(b"WM_PROTOCOLS"),
                                     self.atom(b"WM_DELETE_WINDOW"), 0, 0, 0, 0)
            self.socket.sendall(self.struct.pack("<BBHII", 25, 0, 11, self.handle, 0) + event)
            finished(self.process)


def dots(path):
    (w, h, rgb), _ = check_files.read_drawing(path)
    assert (w, h) == (300, 250)
    return {(i % w, i // w) for i in range(w * h) if rgb[3*i:3*i+3] != b"\xff"*3}


def two_editors(exe, folder):
    conflicting_save(exe, folder, occupied=False)
    conflicting_save(exe, folder.with_name(folder.name + " occupied"), occupied=True)


def conflicting_save(exe, folder, occupied):
    folder.mkdir()
    page = folder / f"Duas versões {folder.parent.name}.sdraw"
    suggested = page.with_name(page.stem + " copy.sdraw")
    copy = folder / "mine.sdraw" if occupied else suggested
    previous = check_files.fixture(2, 1, b"\x21\x83\xbe" * 2)
    if occupied:
        suggested.write_bytes(previous)
    original = check_files.fixture(300, 250, b"\xff" * (300 * 250 * 3))
    page.write_bytes(original)
    with ExitStack() as stack:
        a = App(stack, exe, page, set())
        b = App(stack, exe, page, {a.handle})
        base = "Slurb Draw - " + page.name
        other = "Slurb Draw - " + copy.name

        def state():
            files = sorted((f.name, f.stat().st_size) for f in folder.iterdir())
            return f"first={a.title()!r} width={a.width}, second={b.title()!r} width={b.width}, files={files}"

        assert a.title() == b.title() == base
        a.click(555, 360)
        b.click(640, 320)
        # Wait for the editor's clean state after publication. A mounted
        # filesystem may briefly hide the name during a replacement.
        until(lambda: a.title() == b.title() == "* " + base, "both dirty indicators", state)
        a.click(a.width - 56, 30)  # Save
        until(lambda: a.title() == base, "the first save", state)
        first = page.read_bytes()
        assert first != original
        changed = "* " + base + " [File changed]"
        b.click(b.width - 56, 30)
        until(lambda: b.title() == changed, "the conflict prompt", state)
        b.key(27)
        until(lambda: b.title() == "* " + base, "dismissing the conflict", state)
        assert not copy.exists() and b.title() == "* " + base and a.title() == base
        # The next mark proves that Escape really returned to the canvas.
        # If the dialog still owned focus this click would do nothing.
        b.click(615, 395)
        b.click(b.width - 56, 30)
        until(lambda: b.title() == changed, "the second conflict", state)
        b.key(13)
        if occupied:
            # Reject the existing name, keep the suggested stem selected
            # and accept replacement text in the same dialog.
            until(lambda: b.title() == "* " + base + " [Save As]", "the occupied name", state)
            b.text("mine")
            b.key(13)
        until(lambda: b.title() == other, "a completed Save As with the new title", state)
        assert a.title() == base
        second = copy.read_bytes()
        assert second != first and second != original
        before = dots(copy)
        b.click(575, 375)
        until(lambda: b.title() == "* " + other, "the unsaved edit in the copy", state)
        b.click(b.width - 56, 30)
        until(lambda: b.title() == other, "saving an edit in the copy", state)
        assert copy.read_bytes() != second
        a.close()
        b.close()
    assert page.read_bytes() == first
    left, right = dots(page), dots(copy)
    assert left and len(before) == 2 * len(left) and before < right, (len(left), len(before), len(right))
    assert len(right) == 3 * len(left) and left.isdisjoint(right)
    assert all(x < 150 for x, y in left) and all(x > 150 for x, y in before)
    assert all(x < 150 for x, y in right - before)
    assert set(folder.iterdir()) == {page, copy, suggested}
    if occupied:
        assert suggested.read_bytes() == previous
        print("Packaged Draw kept the existing copy and accepted a typed alternative.")
    else:
        print("Packaged Draw preserved both edits, updated its title and saved to the copy.")
