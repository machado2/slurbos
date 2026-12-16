"""Test real console input records in a private, hidden Windows console."""
import ctypes as c
from ctypes import wintypes as w
import os
from pathlib import Path
import subprocess
import sys
from time import monotonic, sleep

api = c.WinDLL("kernel32", use_last_error=True)
api.CreateFileW.restype = w.HANDLE
api.CreateFileW.argtypes = [w.LPCWSTR, w.DWORD, w.DWORD, w.LPVOID, w.DWORD, w.DWORD, w.HANDLE]
# The console itself, whatever this process inherited as standard handles.
console_in = open("CONIN$", "rb", buffering=0)
console_out = open("CONOUT$", "wb", buffering=0)
stdin = w.HANDLE(api.CreateFileW("CONIN$", 0xC0000000, 3, None, 3, 0, None))
stdout = w.HANDLE(api.CreateFileW("CONOUT$", 0xC0000000, 3, None, 3, 0, None))
log = Path(sys.argv[2])
# Without a window the picture's clock does not wait, so it ends at once.
STOPS = [("run spin", 0.3), ("selfhost", 1.0), ("while (true) { }", 0.3), ("run spin", 0.05)]
if os.environ.get("SLURB_SCREEN") != "none":
    STOPS.append(("run picture", 0.5))


def check(ok):
    if not ok:
        raise c.WinError(c.get_last_error())


def mode():
    current = w.DWORD()
    check(api.GetConsoleMode(stdin, c.byref(current)))
    return current.value


class Record(c.Structure):
    _fields_ = [("event", w.WORD), ("down", w.BOOL), ("repeat", w.WORD), ("key", w.WORD),
                ("scan", w.WORD), ("char", w.WCHAR), ("modifiers", w.DWORD)]


def screen():
    info = (c.c_short * 11)()
    check(api.GetConsoleScreenBufferInfo(stdout, c.byref(info)))
    width, height = info[:2]
    data = c.create_unicode_buffer(width * height)
    n = w.DWORD()
    check(api.ReadConsoleOutputCharacterW(stdout, data, len(data), 0, c.byref(n)))
    return "\n".join(data[i:i+width].rstrip() for i in range(0, n.value, width)).rstrip()


def send(records):
    count = w.DWORD()
    check(api.WriteConsoleInputW(stdin, records, len(records), c.byref(count)))
    assert count.value == len(records)


def type_text(text):
    records = (Record * (len(text) * 2))()
    for i, ch in enumerate(text):
        # Letters, digits, space, Enter and Backspace have virtual-key codes
        # equal to their characters. Others would read as arrows or function
        # keys in VT input mode, so they carry only the character.
        key = ord(ch.upper()) if ch.isalnum() or ch in " \r\b" else 0
        for j in (0, 1):
            records[2*i+j] = Record(1, 1-j, 1, key, 0, ch, 0)
    send(records)


def ctrl_c_key():
    # Key C with the left Ctrl key held, as the keyboard delivers it. The
    # console places it in the input like any other key.
    send((Record * 2)(Record(1, 1, 1, ord("C"), 0, "\x03", 8), Record(1, 0, 1, ord("C"), 0, "\x03", 8)))


def ctrl_c():
    # With processed input on, the console turns that key into this event
    # instead. Injected records never become events, so raise it directly.
    assert mode() & 1, "processed input is off while a command runs"
    check(api.GenerateConsoleCtrlEvent(0, 0))


def await_screen(ending, timeout=10):
    deadline = monotonic() + timeout
    while not screen().endswith(ending):
        if monotonic() > deadline:
            raise TimeoutError(f"expected {ending!r}")
        sleep(0.03)


original = mode()
with subprocess.Popen([sys.argv[1]], stdin=console_in, stdout=console_out, stderr=console_out) as process:
    # The event reaches every process of the console. This one ignores it,
    # after the kernel was started so that it does not inherit that.
    check(api.SetConsoleCtrlHandler(None, True))
    try:
        deadline = monotonic() + 4
        while mode() & 7 or "SlurbOS kernel" not in screen():
            if monotonic() > deadline:
                raise TimeoutError("console was not initialized")
            sleep(0.03)
        type_text("hellx\bo\r?\r" + "echo text\r" * 30)
        await_screen("> echo text\ntext\n>")
        type_text("let mut k = 7\r")
        await_screen("> let mut k = 7\n>")
        # Ctrl+C stops a process that never calls the kernel, the compiler,
        # which runs for seconds, and a Slurb cell that never ends, with
        # nothing more printed, and a shown picture, which gives back the
        # screen. The session keeps k.
        for command, delay in STOPS:
            type_text(command + "\r")
            await_screen("> " + command)
            sleep(delay)
            ctrl_c()
            await_screen("> " + command + "\n^C\n>")
        # Keys typed before Ctrl+C are dropped, keys typed after it kept.
        type_text("run spin\recho lost")
        sleep(0.3)
        ctrl_c()
        await_screen("> run spin\n^C\n>")
        type_text("k\r")
        await_screen("> k\n7\n>")
        type_text("echo kept\r")
        await_screen("> echo kept\nkept\n>")
        # A command that ends by itself leaves what was typed meanwhile.
        # The loop takes a fraction of a second.
        type_text("while (k < 100000) { k += 1; }\r")
        await_screen("> while (k < 100000) { k += 1; }")
        type_text("echo after\r")
        await_screen("> while (k < 100000) { k += 1; }\n> echo after\nafter\n>")
        # At the prompt Ctrl+C is a key: it discards the line.
        type_text("abc")
        await_screen("> abc")
        assert not mode() & 1
        ctrl_c_key()
        await_screen("> abc^C\n>")
        type_text("hello\rhalt\r")
        assert process.wait(timeout=4) == 0
        assert mode() == original
        output = screen()
        log.write_text(output, encoding="utf-8")
        assert "> hello\nHello, world!\n> ?\nunknown command" in output
        assert output.count("> echo text\ntext") == 30 and output.endswith("> hello\nHello, world!\n> halt\nhalted")
        assert "lost" not in output and output.count("^C") == len(STOPS) + 2
    except Exception:
        import traceback
        log.write_text(traceback.format_exc() + "\n" + screen(), encoding="utf-8")
        raise
    finally:
        if process.poll() is None:
            process.kill()
