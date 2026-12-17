"""Run one editing script on the console and in Terminal, then compare files."""
from time import monotonic, sleep

import screen
from vnc import Vnc


def exercise(folder, send, capture, port, wait_for, mark, again, disk):
    log = folder / "COM1.log"
    wait_for(log, mark + b"> ", 120)

    def command(line):
        before = log.stat().st_size
        send(line)
        wait_for(log, b"\n> ", 30, after=before)
        return log.read_bytes()[before:].decode("ascii")

    def frame(name, ready):
        limit = monotonic() + 30
        dest = folder / f"modal-{int(again)}-{name}.png"
        while True:
            capture(dest)
            image = screen.centred(*screen.read_png(dest))[0]
            if ready(image):
                return image
            if monotonic() > limit or log.read_bytes().endswith(b"> "):
                raise AssertionError((dest, log.read_bytes()[-180:]))
            sleep(.25)

    def pixel(image, x, y):
        return image[y * 1024 + x]

    def menu(p):
        return pixel(p, 311, 204) == 0x08766c and pixel(p, 775, 195) == 0xe2f2ef

    def empty(p):
        return pixel(p, 865, 752) == 0x33455a and pixel(p, 512, 400) == 0x2f4f6f

    def active(p, x, y):
        return pixel(p, x + 4, y + 4) == 0x3060a0 and pixel(p, x + 4, y + 30) == 0xf7f8fa

    def console(p):
        return pixel(p, 5, 5) == 0xd2edea and pixel(p, 4, 758) == 0x0c6660

    def files(p):
        return active(p, 80, 80)

    def text(p):
        return active(p, 121, 85)

    def terminal(p):
        return active(p, 216, 144) and pixel(p, 237, 224) == 0xffffff

    def editor(p):
        return pixel(p, 221, 178) == 0xd2edea and pixel(p, 221, 645) == 0x0c6660

    def marked(p):
        return any(0xffffff in p[y*1024+166:y*1024+188] for y in range(91, 106))

    def preview(p):
        return pixel(p, 1, 1) == 0x0c6660 and pixel(p, 4, 758) == 0xf7f8fa

    def drafted(p, left, top):
        return any(pixel(p, x, top) == 0x0c6660 for x in range(left, left + 5))

    def start_text():
        send("desktop")
        frame("menu", menu)
        dev.press(ord("f"))
        frame("files", files)
        dev.press(13)
        frame("text", text)

    def type_in(value):
        for c in value:
            dev.press(13 if c == "\n" else ord(c))
            sleep(.11)
        sleep(.25)

    def keys(letter, shift=False):
        dev.control(letter, shift)
        sleep(.24)

    def script(name, shown):
        type_in("ilet ")
        dev.press(27)
        type_in("/red\n")
        type_in("cwblue")
        dev.press(27)
        type_in("w.u")
        frame(f"{name}-edited", shown)
        type_in(":wq\n")

    def enter(line):
        before = log.stat().st_size
        send(line)
        frame("console-" + line.split()[0], console)
        return before

    def closed(before):
        wait_for(log, b"editor closed\n> ", 30, after=before)

    def check(name, expected):
        reply = command("cat " + name)
        assert f"\n{expected}\n" in reply, reply

    saved = "let blue red"
    dev = Vnc(port)
    try:
        if again:
            listing = command("drafts")
            assert "  /gui\n" in listing and "  /cli\n" in listing, listing
            check("cli", saved)
            check("gui", saved)
            check("ours", "later")
            pos = enter("view gui")
            type_in("iXX")
            dev.press(27)
            type_in(":w\n")
            frame("read-only", console)
            type_in(":q!\n")
            closed(pos)
            check("gui", saved)
            # A read-only handle must not consume a private draft.
            pos = enter("view cli")
            type_in(":q\n")
            closed(pos)
            for decision in ("later", "restore"):
                pos = log.stat().st_size
                send("edit cli")
                frame("offer-" + decision, preview)
                if decision == "later":
                    dev.press(27)
                    frame("unchanged", console)
                    type_in(":q\n")
                else:
                    type_in("y")
                    frame("restored", lambda p: console(p) and drafted(p, 0, 10))
                    type_in(":wq\n")
                closed(pos)
                check("cli", saved if decision == "later" else "draft " + saved)
            pos = enter("edit cli")
            type_in(":q\n")
            closed(pos)
            # A changed base must not be replaced by a restored draft.
            command("write gui outside")
            start_text()
            frame("changed", lambda p: drafted(p, 121, 112) and not marked(p))
            for point in ((293, 559), (293, 559, 1), (293, 559), (3, 3)):
                dev.pointer(*point)
                sleep(.13)
            frame("restored-text", lambda p: text(p) and marked(p))
            keys("s")
            sleep(.6)
            frame("protected", lambda p: text(p) and marked(p))
            keys("s", True)
            frame("restore-as", lambda p: active(p, 216, 144))
            type_in("kept\n")
            frame("new-file", lambda p: text(p) and not marked(p))
            keys("w")
            frame("previous", files)
            keys("w")
            frame("done", empty)
            dev.press(27)
            wait_for(log, b"desktop 0\n> ", 30)
            check("gui", "outside")
            check("kept", "recovered")
            assert "No drafts\n" in command("drafts")
            pos = enter("edit gui")
            type_in(":q\n")
            closed(pos)
        else:
            command("write gui red red")
            command("write cli red red")
            command("write keyboard.cfg SLK1-00")
            free = command("pages")
            pos = enter("edit cli")
            script("console", console)
            closed(pos)
            check("cli", saved)
            pos = enter("edit cli")
            type_in("iscratch")
            dev.press(27)
            type_in(":q!\n")
            closed(pos)
            check("cli", saved)
            assert command("pages") == free
            start_text()
            keys("g")
            frame("tools", menu)
            dev.press(ord("t"))
            frame("terminal", terminal)
            type_in("edit gui\n")
            frame("open", editor)
            script("guest", editor)
            frame("saved", terminal)
            keys("w")
            frame("original", text)
            keys("a")
            type_in("later")
            keys("s")
            sleep(.6)
            frame("conflict", lambda p: text(p) and marked(p))
            keys("s", True)
            frame("copy", lambda p: active(p, 216, 144))
            type_in("ours\n")
            frame("separate", lambda p: text(p) and not marked(p))
            keys("w")
            frame("back", files)
            keys("w")
            frame("empty", empty)
            dev.press(27)
            wait_for(log, b"desktop 0\n> ", 30)
            check("gui", saved)
            check("ours", "later")
            assert command("pages") == free
            if disk:
                start_text()
                keys("a")
                type_in("recovered")
                frame("text-draft", lambda p: marked(p) and drafted(p, 121, 635))
                keys("g")
                frame("tools", menu)
                dev.press(ord("t"))
                frame("recover-terminal", terminal)
                type_in("edit cli\n")
                frame("recover-open", editor)
                type_in("idraft ")
                frame("two-drafts", lambda p: editor(p) and drafted(p, 216, 184))
                print(f"Both private drafts reached disk, cutting power in {folder}")
                return
    finally:
        dev.close()
    send("halt")
    wait_for(log, b"halted\n", 10)
    print(f"Modal editing, comparison and conflict checks passed, restart={again} in {folder}")
