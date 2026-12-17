"""Drive only Slurb's Common Item Dialog, on a disposable noninteractive desktop."""
import ctypes as C
from ctypes import wintypes as W
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import uuid

user = C.WinDLL("user32", use_last_error=True)
kernel = C.WinDLL("kernel32", use_last_error=True)
callback = C.WINFUNCTYPE(W.BOOL, W.HWND, W.LPARAM)
handle = W.HANDLE
ptr = C.c_void_p


class Startup(C.Structure):
    _fields_ = [("size", W.DWORD), ("reserved", W.LPWSTR), ("desktop", W.LPWSTR),
                ("title", W.LPWSTR), ("position", W.DWORD * 8), ("show", W.WORD),
                ("count", W.WORD), ("bytes", ptr), ("handles", handle * 3)]


class Process(C.Structure):
    _fields_ = [("process", handle), ("thread", handle), ("pid", W.DWORD), ("tid", W.DWORD)]


def bind(lib, method, result, *args):
    fn = getattr(lib, method)
    fn.restype, fn.argtypes = result, args
    return fn


create = bind(user, "CreateDesktopW", handle, W.LPCWSTR, ptr, ptr, W.DWORD, W.DWORD, ptr)
close = bind(user, "CloseDesktop", W.BOOL, handle)
enumerate_windows = bind(user, "EnumDesktopWindows", W.BOOL, handle, callback, W.LPARAM)
enumerate_children = bind(user, "EnumChildWindows", W.BOOL, W.HWND, callback, W.LPARAM)
class_name = bind(user, "GetClassNameW", C.c_int, W.HWND, W.LPWSTR, C.c_int)
window_text = bind(user, "GetWindowTextW", C.c_int, W.HWND, W.LPWSTR, C.c_int)
owner = bind(user, "GetWindowThreadProcessId", W.DWORD, W.HWND, C.POINTER(W.DWORD))
parent = bind(user, "GetParent", W.HWND, W.HWND)
visible = bind(user, "IsWindowVisible", W.BOOL, W.HWND)
control = bind(user, "GetDlgItem", W.HWND, W.HWND, C.c_int)
post = bind(user, "PostMessageW", W.BOOL, W.HWND, W.UINT, W.WPARAM, W.LPARAM)
send = bind(user, "SendMessageTimeoutW", W.LPARAM, W.HWND, W.UINT, W.WPARAM, W.LPCWSTR,
            W.UINT, W.UINT, C.POINTER(W.LPARAM))
launch = bind(kernel, "CreateProcessW", W.BOOL, W.LPCWSTR, W.LPWSTR, ptr, ptr, W.BOOL,
              W.DWORD, ptr, W.LPCWSTR, C.POINTER(Startup), C.POINTER(Process))
release = bind(kernel, "CloseHandle", W.BOOL, handle)
wait = bind(kernel, "WaitForSingleObject", W.DWORD, handle, W.DWORD)
status = bind(kernel, "GetExitCodeProcess", W.BOOL, handle, C.POINTER(W.DWORD))
stop = bind(kernel, "TerminateProcess", W.BOOL, handle, W.UINT)


def windows(api, scope, pid):
    found = []

    @callback
    def collect(hwnd, _):
        actual = W.DWORD()
        owner(hwnd, C.byref(actual))
        if actual.value == pid and visible(hwnd):
            found.append(hwnd)
        return True

    api(scope, collect, 0)
    return found


def label(hwnd, fn=class_name):
    text = C.create_unicode_buffer(160)
    fn(hwnd, text, len(text))
    return text.value


def exercise(program, desktop, name, mode, path):
    info = Startup(size=C.sizeof(Startup), desktop=name)
    child = Process()
    caption = {"save": "Save drawing", "export": "Export PNG"}.get(mode, "Open drawing")
    initial = path.with_name("unselected.png") if mode == "open" else path
    command = C.create_unicode_buffer(subprocess.list2cmdline([str(program), "--chooser", mode, str(initial), str(path)]))
    if not launch(str(program), command, None, None, False, 0x08000000, None, str(path.parent),
                  C.byref(info), C.byref(child)):
        raise C.WinError(C.get_last_error())
    release(child.thread)
    try:
        deadline = time.monotonic() + 18
        submitted = False
        while wait(child.process, 50) == 258:
            top = windows(enumerate_windows, desktop, child.pid)
            if time.monotonic() > deadline:
                raise AssertionError((mode, submitted, [(label(h), label(h, window_text)) for h in top]))
            if submitted:
                continue
            for dlg in top:
                if label(dlg) != "#32770" or label(dlg, window_text) != caption:
                    continue
                command_id = 2 if mode == "cancel" else 1
                button = control(dlg, command_id)
                if not button:
                    continue
                if mode == "open":
                    edits = [h for h in windows(enumerate_children, dlg, child.pid)
                             if label(h) == "Edit" and label(parent(h)) == "ComboBox"]
                    if len(edits) != 1:
                        continue
                    value = W.LPARAM()
                    assert send(edits[0], 0x000c, 0, str(path), 2, 2000, C.byref(value)) and value.value
                # For Save accept the suggested folder and leaf verbatim.
                assert post(dlg, 0x0111, command_id, button)
                submitted = True
                break
        code = W.DWORD()
        assert status(child.process, C.byref(code))
        assert submitted and code.value == 0, (mode, submitted, code.value)
    finally:
        if wait(child.process, 0) == 258:
            stop(child.process, 1)
            wait(child.process, 3000)
        release(child.process)


def run(program):
    name = "SlurbChooser_" + uuid.uuid4().hex
    # No switch to this desktop or input simulation on the active desktop.
    desktop = create(name, None, None, 0, 0x00c3, None)
    if not desktop:
        raise C.WinError(C.get_last_error())
    try:
        with tempfile.TemporaryDirectory(prefix="Slurb picker ") as directory:
            root = Path(directory)
            source = root / "Ação 1.png"
            source.write_bytes(b"unchanged")
            exercise(program, desktop, name, "open", source)
            exercise(program, desktop, name, "save", root / "São Paulo.sdraw")
            exercise(program, desktop, name, "export", root / "Maré.png")
            exercise(program, desktop, name, "cancel", source)
            assert set(root.iterdir()) == {source} and source.read_bytes() == b"unchanged"
    finally:
        close(desktop)
    print("Windows Open, Save and Cancel returned paths without creating or replacing any document.")


if __name__ == "__main__":
    run(Path(sys.argv[1]).resolve())
