"""Exercise the local opt-in reader connection without playing audio."""
from pathlib import Path
from queue import Queue, Empty
from threading import Thread
from time import sleep, monotonic
import os
import sys

import screen
from reader_session import caption
from vnc import Vnc

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from desktop.reader.speech import connect, frames, pipe_path


def configure(folder):
    name = "slurb-reader-" + folder.name
    if os.name != "nt":
        name = str(folder / "reader.sock")
    path = pipe_path(name) if os.name == "nt" else name
    config = ('serial1.present = "TRUE"\nserial1.fileType = "pipe"\n'
              'serial1.pipe.endPoint = "server"\nserial1.pipe.clientApp = "TRUE"\n'
              'serial1.startConnected = "TRUE"\nserial1.yieldOnMsrRead = "TRUE"\n'
              f'serial1.fileName = "{path}"\n')
    return name, config


def exercise(folder, send, capture, port, wait_for, mark, pipe):
    log = folder / "COM1.log"
    wait_for(log, mark + b"> ", 120)
    incoming = Queue()
    channel = connect(pipe)

    def receive():
        try:
            for phrase in frames(channel):
                incoming.put(phrase)
        except OSError:
            pass
        finally:
            channel.close()

    def frame(label, test):
        until = monotonic() + 25
        dest = folder / f"speech-{label}.png"
        last = ""
        while True:
            capture(dest)
            image = screen.centred(*screen.read_png(dest))[0]
            words = caption(image)
            if words:
                last = words
            if test(image, words):
                return
            if monotonic() >= until or log.read_bytes().endswith(b"> "):
                raise AssertionError((dest, last, log.read_bytes()[-160:]))
            sleep(.25)

    def hear(label, phrase):
        frame(label, lambda image, text: phrase in text)
        spoken(phrase)

    def spoken(expected):
        until = monotonic() + 7
        while True:
            try:
                phrase = incoming.get(timeout=max(0, until - monotonic()))
            except Empty:
                raise AssertionError(f"Missing COM2 speech for {expected!r}") from None
            if expected in phrase:
                return

    def silence():
        sleep(.5)
        assert incoming.empty(), "Unexpected speech outside the opted-in period"

    def ctrl(k):
        dev.control(k, True)
        sleep(.3)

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

    Thread(target=receive, daemon=True).start()
    assert "enabled" in command("setowner op", "5930")
    assert "added" in command("adduser ana", "6102")
    command("lock")
    assert "signed in as ana" in command("login ana", "6102")
    command("write doc hello")
    command("write keyboard.cfg SLK1-00")
    send("desktop")
    dev = Vnc(port)
    try:
        frame("menu", lambda p, text: p[204*1024+311] == 0x08766c)
        ctrl("r")
        frame("captions", lambda p, text: "Apps." in text)
        ctrl("d")
        frame("allow", lambda p, text: "to allow" in text)
        dev.press(27)
        frame("cancel", lambda p, text: "cancelled" in text)
        silence()
        ctrl("d")
        frame("offer", lambda p, text: "to allow" in text)
        dev.press(ord("y"))
        hear("on", "Speech enabled")
        dev.press(ord("f"))
        hear("files", "doc")
        dev.press(13)
        hear("text", "Document, editor")
        ctrl("j")
        hear("line", "hello")
        ctrl("b")
        hear("repeat", "hello")
        ctrl("d")
        frame("off", lambda p, text: "disconnected" in text)
        assert incoming.get(timeout=3) == "", "stop frame"
        ctrl("j")
        frame("silent", lambda p, text: "hello" in text)
        silence()
        ctrl("d")
        frame("again", lambda p, text: "to allow" in text)
        dev.press(ord("y"))
        hear("reconnected", "Speech enabled")
        dev.control("g")
        hear("apps", "F Files")
        dev.press(ord("l"))
        frame("locked", lambda p, text: p[220*1024+318] == 0x09675f and not text)
        assert incoming.get(timeout=3) == "", "lock must stop speech"
        ctrl("r")
        frame("protected", lambda p, text: "Protected field" in text)
        ctrl("d")
        for char in "6102":
            dev.press(ord(char))
            sleep(.13)
        ctrl("b")
        frame("masked", lambda p, text: "Protected field" in text)
        silence()
        dev.press(13)
        frame("unlocked", lambda p, text: p[220*1024+318] != 0x09675f and not text)
        ctrl("r")
        frame("focus", lambda p, text: "Document, editor" in text)
        ctrl("j")
        frame("still-silent", lambda p, text: "hello" in text)
        silence()
        dev.control("w")
        frame("back", lambda p, text: "Files." in text)
        dev.control("w")
        frame("empty", lambda p, text: "Control G" in text)
        dev.press(27)
        wait_for(log, b"desktop 0\n> ", 30)
    finally:
        dev.close()
    send("halt")
    wait_for(log, b"halted\n", 10)
    assert all(value not in log.read_bytes() for value in (b"6102", b"5930", b"Document, editor", b"SLR1"))
    print(f"Separate opt-in local speech connection, cancellation and disconnect passed in {folder}")
