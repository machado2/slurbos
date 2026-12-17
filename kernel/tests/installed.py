"""Launch an installed graphical program without granting it a file."""
from hashlib import sha256

from vnc import Vnc
from guest_ui import Guest, pixel
from picker import empty, menu, title


def toolbar(p):
    # Title bar, pointer and the page itself lie outside this crop.
    return sha256(b"".join(p[1024*y+x].to_bytes(3, "big")
                           for y in range(48, 316) for x in range(19, 181))).digest()


def catalog(p):
    return (pixel(p, 84, 84) == 0x3060a0 and pixel(p, 84, 110) == 0xf7f8fa and
            pixel(p, 109, 194) == 0xd2edea)


def palette(g):
    # This is a separately installed class-based application. It has
    # no twin in the boot program list and uses a private class library.
    for command in ("mkdir Apps/Colors", "mkdir Apps/Colors/Libraries", "install Palette Apps/Colors/Run"):
        g.command(command)
    assert "missing library" in g.command("libraries Apps/Colors")
    g.command("install Swatches Apps/Colors/Libraries/Swatches")
    listing = g.command("libraries Apps/Colors")
    assert "Palette -> /Apps/Colors/Run" in listing, listing
    assert "Runtime -> SlurbOS/Runtime" in listing, listing
    assert "Swatches -> /Apps/Colors/Libraries/Swatches" in listing, listing
    assert "Toolkit -> SlurbOS/Toolkit" in listing, listing
    free = g.command("pages")
    with g.desktop():
        g.frame("palette-menu", menu)
        g.press("i")
        g.frame("palette-catalog", catalog)
        g.press(13)
        original = g.frame("palette-teal", lambda p: p.count(0x0c7e77) > 26000, 45)
        g.press(14)
        changed = g.frame("palette-coral", lambda p: p.count(0xe15744) == original.count(0x0c7e77))
        assert changed.count(0x0c7e77) == 0
        g.press(14)
        g.frame("palette-indigo", lambda p: p.count(0x504fb5) == changed.count(0xe15744))
        g.ctrl("w")
        g.frame("palette-closed", empty)
        g.press(27)
    assert g.command("pages") == free
    # The same application can pin a private copy. A missing one must
    # never be repaired behind its back by the system fallback.
    g.command("install localpalette Apps/Colors/Run")
    assert "missing library" in g.command("libraries Apps/Colors")
    g.command("install Toolkit Apps/Colors/Libraries/Toolkit")
    listing = g.command("libraries Apps/Colors")
    assert "Toolkit -> /Apps/Colors/Libraries/Toolkit" in listing, listing
    free = g.command("pages")
    at = g.log.stat().st_size
    g.send("run Apps/Colors")
    g.dev = Vnc(g.port)
    try:
        g.frame("local-teal", lambda p: p.count(0x0c7e77) == original.count(0x0c7e77), 45)
        g.click(109, 216)
        g.frame("local-coral", lambda p: p.count(0xe15744) == changed.count(0xe15744))
        g.ctrl("w")
        g.wait_for(g.log, b"\n> ", 30, after=at)
    finally:
        g.dev.close()
        g.dev = None
    assert "exit " not in g.log.read_bytes()[at:].decode("utf-8")
    assert g.command("pages") == free
    g.command("install Swatches Apps/Colors/Libraries/Toolkit")
    assert "wrong module" in g.command("libraries Apps/Colors")
    g.command("install Palette Apps/Colors/Run")
    assert "wrong module" in g.command("libraries Apps/Colors")
    g.command("rm Apps/Colors/Libraries/Toolkit")
    assert "Toolkit -> SlurbOS/Toolkit" in g.command("libraries Apps/Colors")
    assert "application removed" in g.command("removeapp Apps/Colors")


def exercise(folder, send, capture, port, wait_for, mark):
    g = Guest(folder, send, capture, port, wait_for, mark, "installed")
    g.command("mkdir Apps")
    g.command("write keyboard.cfg SLK1-00")
    palette(g)
    g.command("mkdir Apps/Paint")
    g.command("install reader Apps/reader")
    g.command("install studio Apps/Paint/Run")
    g.account()
    g.command("write keyboard.cfg SLK1-00")
    g.command("write secret private")
    free = g.command("pages")

    def ready(p, large):
        return (title(p, "Untitled") and pixel(p, 994, 708) == 0xf7f8fa and
                pixel(p, 142, 205 if large else 155) == 0xd2edea)

    def start(label, pointer=False):
        g.frame(label + "-menu", menu)
        if pointer:
            g.click(855, 398)
        else:
            g.press("i")
        p = g.frame(label + "-catalog", catalog)
        # The console reader is excluded. Only Paint has a display entry.
        assert pixel(p, 109, 242) == 0xf7f8fa
        g.press(13)
        return g.frame(label + "-window", lambda p: ready(p, label == "again"), 45)

    def close(label):
        g.ctrl("w")
        g.frame(label + "-closed", empty)
        g.press(27)

    with g.desktop():
        original = toolbar(start("first", True))
        for _ in range(4):
            g.ctrl("I", True)
        enlarged = toolbar(g.frame("enlarged", lambda p: ready(p, True) and pixel(p, 287, 532) == 0xffffff))
        close("first")
    assert original != enlarged
    assert g.command("pages") == free
    assert "no session grants" in g.command("permissions")
    assert "access denied" in g.command("launch read /Apps/Paint secret")
    assert "index cleared" in g.command("apps clear")
    with g.desktop():
        assert toolbar(start("again")) == enlarged
        close("again")
    assert g.command("pages") == free
    assert "no session grants" in g.command("permissions")
    assert "private" in g.command("cat secret")
    g.halt()
    print("Shared and private toolkits, installed desktop launch, private settings, access boundaries and page recovery passed in", folder)
