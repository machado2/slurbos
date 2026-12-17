"""Exercise Files, the trusted picker and Text on a fresh guest account."""
from time import monotonic, sleep

import screen
from vnc import Vnc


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
        return log.read_bytes()[before:].decode("ascii")

    def frame(name, ready):
        limit = monotonic() + 30
        dest = folder / f"desk-{name}.png"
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

    def click(x, y):
        for point in ((x, y), (x, y, 1), (x, y), (3, 3)):
            dev.pointer(*point)
            sleep(.13)

    def write(value):
        for key in value:
            dev.press(ord(key))
            sleep(.10)

    def keys(letter, shift=False):
        dev.control(letter, shift)
        sleep(.20)

    def active(p, x, y):
        return pixel(p, x + 4, y + 4) == 0x3060a0 and pixel(p, x + 4, y + 30) == 0xf7f8fa

    def files(p):
        return active(p, 80, 80)

    def editor(p):
        return active(p, 121, 85)

    def picker(p):
        return active(p, 216, 144)

    def marked(p):
        return any(0xffffff in p[y*1024+166:y*1024+188] for y in range(91, 106))

    def copy(name, dest):
        keys("s", True)
        frame(f"{name}-picker", picker)
        write(dest)
        dev.press(13)
        frame(name, lambda p: editor(p) and not marked(p))

    assert "enabled" in command("setowner op", "5930")
    command("write secret private")
    command("mkdir Apps")
    command("install reader Apps/reader")
    assert "added" in command("adduser ana", "6102")
    command("lock")
    assert "signed in as ana" in command("login ana", "6102")
    command("write first hello")
    command("write second next")
    command("write keyboard.cfg SLK1-00")
    free = command("pages")
    send("desktop")
    dev = Vnc(port)
    try:
        frame("start", menu)
        dev.press(ord("f"))
        frame("files", files)
        dev.press(13)
        frame("read", editor)
        keys("a")
        # The tiny installed reader knows only the letters a, d, e, l and s.
        write("salad")
        frame("dirty", lambda p: editor(p) and marked(p))
        keys("s")
        frame("saved", lambda p: editor(p) and not marked(p))
        keys("s", True)
        frame("save-as", picker)
        write("first")
        dev.press(13)
        sleep(.4)
        frame("keep-both", picker)
        keys("a")
        write("copy")
        dev.press(13)
        frame("published", editor)
        keys("o")
        frame("open", picker)
        dev.press(27)
        frame("cancel", editor)
        keys("g")
        frame("menu", menu)
        dev.press(ord("p"))
        frame("permissions", picker)
        click(787, 670)
        frame("revoked", lambda p: picker(p) and pixel(p, 245, 258) != 0xd2edea)

        def chosen(p):
            return picker(p) and pixel(p, 245, 258) == 0xd2edea

        def documents(p):
            return chosen(p) and pixel(p, 238, 630) == 0x0c6660

        click(275, 670)
        frame("installed", chosen)
        dev.press(13)
        frame("target", documents)
        dev.press(13)
        frame("review", lambda p: picker(p) and not chosen(p))
        dev.press(27)
        frame("canceled-access", documents)
        dev.press(13)
        frame("allow-read", lambda p: picker(p) and not chosen(p))
        click(773, 669)
        frame("approved", chosen)
        keys("w")
        frame("back", editor)
        keys("a")
        write("late")
        keys("s")
        sleep(.4)
        frame("refused", lambda p: editor(p) and marked(p))
        copy("recovered", "rescue")
        keys("a")
        keys("c")
        keys("t")
        frame("side", lambda p: pixel(p, 388, 5) == pixel(p, 775, 5) == 0xf7f8fa)
        for point in ((84, 144), (84, 144, 1), (301, 146, 1), (539, 210, 1),
                      (772, 276, 1), (772, 276), (3, 3)):
            dev.pointer(*point)
            sleep(.16)
        frame("drop", lambda p: pixel(p, 769, 18) == 0xf7f8fa and pixel(p, 525, 9) == 0xf7f8fa and
              pixel(p, 388, 5) == 0xf7f8fa)
        keys("v")
        keys("a")
        keys("x")
        keys("z")
        keys("s")
        keys("t")
        frame("pasted", lambda p: editor(p) and not marked(p))
        keys("w")
        frame("again", files)
        keys("w")
        frame("empty", empty)
        dev.press(27)
        wait_for(log, b"desktop 0\n> ", 30)
    finally:
        dev.close()
    for path, value in {"first": "salad", "second": "latenext", "copy": "salad", "rescue": "late"}.items():
        result = command(f"cat {path}")
        assert f"\n{value}\n" in result, result
    assert "not found" in command("cat secret")
    listed = command("permissions")
    assert "Apps/reader read Users/ana/first [session]" in listed, listed
    assert "access denied" in command("launch edit /Apps/reader first")
    assert "access denied" in command("launch read /Apps/reader second")
    assert "salad" in command("launch read /Apps/reader first")
    assert "access revoked" in command("revoke /Apps/reader first")
    assert "no session grants" in command("permissions")
    assert command("pages") == free
    # Review a whole folder with a separate, explicit edit decision.
    command("mkdir art")
    command("write art/one salad")
    before = log.stat().st_size
    send("desktop")
    wait_for(log, b"desktop\n", 20, after=before)
    dev = Vnc(port)
    try:
        frame("second-menu", menu)
        dev.press(ord("p"))
        frame("no-access", files)
        keys("n")
        frame("choose-again", lambda p: files(p) and pixel(p, 109, 194) == 0xd2edea)
        dev.press(13)
        frame("folder", lambda p: files(p) and pixel(p, 102, 566) == 0x0c6660)
        click(218, 566)
        frame("edit", lambda p: files(p) and pixel(p, 102, 566) == 0xffffff and
              pixel(p, 218, 566) == 0x0c6660)
        click(139, 606)
        frame("folder-review", lambda p: files(p) and pixel(p, 109, 194) != 0xd2edea)
        click(638, 606)
        frame("folder-grant", lambda p: files(p) and pixel(p, 109, 194) == 0xd2edea)
        keys("w")
        frame("folder-closed", empty)
        dev.press(27)
        wait_for(log, b"desktop 0\n> ", 30, after=before)
    finally:
        dev.close()
    listed = command("permissions")
    assert "Apps/reader edit Users/ana/art/ [session]" in listed, listed
    assert "access denied" in command("launch edit /Apps/reader first")
    assert "salad" in command("launch edit /Apps/reader art/one")
    command("write art/two lead")
    assert "lead" in command("launch read /Apps/reader art/two")
    assert "access revoked" in command("revoke /Apps/reader art")
    assert "access denied" in command("launch read /Apps/reader art/two")
    assert command("pages") == free
    send("halt")
    wait_for(log, b"halted\n", 10)
    print(f"Files, editing, Save As, drag and drop, clipboard, graphical approvals, cancellation, revocation and recovery passed in {folder}")
