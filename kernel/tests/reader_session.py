"""Keyboard-only desktop, captions, protected input and a two-editor conflict."""
from time import monotonic, sleep

import screen
from form import GLYPHS
from vnc import Vnc

ALPHABET = {tuple(bits): chr(code) for code, bits in GLYPHS.items()}


def caption(p):
    """Read the pixels of the caption, not an application or a debug log."""
    if p[680 * 1024 + 36] != 0x81e6d9:
        return ""
    def row(y):
        letters = []
        for x in range(54, 54 + 115 * 8, 8):
            glyph = tuple(sum(128 >> i for i in range(8) if p[(y + r) * 1024 + x + i] == 0xffffff)
                          for r in range(16))
            letters.append(ALPHABET.get(glyph, "?"))
        return "".join(letters).rstrip()
    # With 100% sizing the text is centred for one line or wrapped in two.
    return " ".join((row(678), row(698))).strip() if any(
        0xffffff in p[r*1024+54:r*1024+974] for r in range(678, 687)) else row(689)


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
        return log.read_bytes()[before:].decode("utf-8")

    def frame(name, ready):
        limit = monotonic() + 24
        dest = folder / f"reader-{name}.png"
        while True:
            capture(dest)
            p = screen.centred(*screen.read_png(dest))[0]
            actual = caption(p)
            if ready(p, actual):
                return actual
            if monotonic() > limit or log.read_bytes().endswith(b"> "):
                raise AssertionError((dest, actual, log.read_bytes()[-180:]))
            sleep(.18)

    def hear(name, fragment):
        return frame(name, lambda p, text: fragment in text)

    def type_in(value):
        for ch in value:
            dev.press(13 if ch == "\n" else ord(ch))
            sleep(.11)
        sleep(.18)

    def key(ch, shift=False):
        dev.control(ch, shift)
        sleep(.22)

    def review(ch):
        key(ch, True)

    assert "enabled" in command("setowner op", "5930")
    command("write secret private")
    assert "added" in command("adduser ana", "6102")
    command("lock")
    assert "signed in as ana" in command("login ana", "6102")
    command("write first hello")
    command("write keyboard.cfg SLK1-00")
    free = command("pages")
    send("desktop")
    dev = Vnc(port)
    try:
        frame("off", lambda p, text: p[204 * 1024 + 311] == 0x08766c and not text)
        review("r")
        hear("menu", "F Files")
        type_in("f")
        hear("files", "first")
        dev.press(13)
        hear("open", "Document, editor")
        review("j")
        hear("line", "hello")
        key("a")
        review("a")
        hear("selected", "Selected hello")
        type_in("green ")
        sleep(.9)  # a routine draft must not interrupt the spoken word
        hear("word", "green")
        review("u")
        hear("draft", "Draft kept")
        type_in("fox")
        review("p")
        hear("position", "Line 1, column 10")
        key("s")
        hear("saved", "Saved first")

        key("g")
        hear("again", "T Terminal")
        type_in("t")
        hear("term", "Shell command")
        type_in("edit first\n")
        hear("normal", "Normal")
        review("j")
        hear("reload", "green fox")
        type_in("iother ")
        dev.press(27)
        type_in(":wq\n")
        hear("written", "Editor closed")
        key("w")
        hear("return", "Document, editor")
        key("a")
        type_in("orange")
        key("s")
        hear("conflict", "Changed elsewhere")
        review("u")
        hear("status", "Use Save as")
        review("s")
        hear("picker", "New name")
        type_in("copy\n")
        hear("kept", "Saved copy")

        key("g")
        hear("apps", "F Files")
        type_in("l")
        frame("lock", lambda p, text: p[220*1024+318] == 0x09675f and not text)
        review("r")
        protected = hear("protected", "Protected field")
        type_in("6102")
        review("b")
        assert hear("redacted", "Protected field") == protected
        dev.press(13)
        frame("resume", lambda p, text: p[220*1024+318] != 0x09675f and not text)
        review("r")
        hear("focused", "Document, editor")
        key("w")
        hear("closed", "Files.")
        key("w")
        hear("empty", "Control G")
        review("r")
        frame("quiet", lambda p, text: not text)
        dev.press(27)
        wait_for(log, b"desktop 0\n> ", 30)
    finally:
        dev.close()
    assert "\nother green fox\n" in command("cat first")
    assert "\norange\n" in command("cat copy")
    assert "not found" in command("cat secret")
    assert command("pages") == free
    assert all(code not in log.read_bytes() for code in (b"6102", b"5930"))
    send("halt")
    wait_for(log, b"halted\n", 10)
    print(f"Keyboard reading, protected input, terminal conflict and both versions passed in {folder}")
