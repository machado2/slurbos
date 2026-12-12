"""Test real console input records in a private, hidden Windows console."""
import ctypes as c
from ctypes import wintypes as w
from pathlib import Path
import subprocess
import sys
from time import monotonic, sleep

api = c.WinDLL("kernel32", use_last_error=True)
api.GetStdHandle.restype = w.HANDLE
stdin = w.HANDLE(api.GetStdHandle(-10))
stdout = w.HANDLE(api.GetStdHandle(-11))
log = Path(sys.argv[2])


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


original = mode()
with subprocess.Popen([sys.argv[1]]) as process:
    try:
        deadline = monotonic() + 4
        while mode() & 7 or "SlurbOS kernel" not in screen():
            if monotonic() > deadline:
                raise TimeoutError("console was not initialized")
            sleep(0.03)
        text = "hellx\bo\r?\r" + "echo text\r" * 30 + "halt\r"
        records = (Record * (len(text) * 2))()
        for i, ch in enumerate(text):
            for j in (0, 1):
                records[2*i+j] = Record(1, 1-j, 1, ord(ch.upper()), 0, ch, 0)
        count = w.DWORD()
        check(api.WriteConsoleInputW(stdin, records, len(records), c.byref(count)))
        assert count.value == len(records)
        assert process.wait(timeout=4) == 0
        assert mode() == original
        output = screen()
        log.write_text(output, encoding="utf-8")
        assert "> hello\nHello, world!\n> ?\nunknown command" in output
        assert output.count("> echo text\ntext") == 30 and output.endswith("> halt\nhalted")
    except Exception:
        import traceback
        log.write_text(traceback.format_exc() + "\n" + screen(), encoding="utf-8")
        raise
    finally:
        if process.poll() is None:
            process.kill()
