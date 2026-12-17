"""Build a separate boot image containing a client that ignores Close.

The standard desktop and ISO are not modified. The test substitutes
Coffee in an independent copy of the boot directory before linking it.
"""
from pathlib import Path
from time import monotonic, sleep


def fixture():
    import shutil
    import struct
    import sys

    here = Path(__file__).resolve().parent
    sys.path.insert(0, str(here.parents[1]))
    import build
    from desktop.guest import link
    from kernel.image import iso

    base = build.EFI
    package = bytearray((base / "programs.pak").read_bytes())
    assert package[:4] == b"SLPK"
    slot = 8 + 33 * 24
    assert package[slot:slot + 16].rstrip(b"\0") == b"coffee"
    pos, size = struct.unpack_from("<II", package, slot + 16)
    out = base.parent / "recovery"
    out.mkdir(exist_ok=True)
    work = build.OUT / "test-stalled"
    image = link.application(work, [*link.ports(work), here / "stalled.slurb"], "Stalled.Main")
    assert len(image) <= size - 32
    package[pos:pos + size] = build.executable(image.ljust(size - 32, b"\0"), 16, 24576)
    (out / "programs.pak").write_bytes(package)
    for part in ("kit.bin", "userkit.bin"):
        shutil.copyfile(base / part, out / part)
    try:
        build.EFI = out
        adapter = build.assemble(build.PLATFORM / "x86_64/entry.asm", "platform", "uefi")
        units = ["devices", *build.CORE[:-1], "digest", build.CORE[-1]]
        build.link(out / "BOOTX64.EFI", [adapter, *(base / (name + ".obj") for name in units)], "uefi")
        print(iso.build(out))
    finally:
        build.EFI = base


def exercise(folder, send, capture, port, wait_for, mark):
    import screen
    from vnc import Vnc

    log = folder / "COM1.log"
    wait_for(log, mark + b"> ", 120)

    def command(line):
        before = log.stat().st_size
        send(line)
        wait_for(log, b"\n> ", 30, after=before)
        return log.read_bytes()[before:].decode("ascii")

    def frame(name, ready):
        limit = monotonic() + 30
        dest = folder / f"tasks-{name}.png"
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

    def panel(p):
        return pixel(p, 209, 193) == 0x08766c

    def warning(p):
        return 0x455b70 in p[506*1024:522*1024]

    command("write keyboard.cfg SLK1-00")
    free = command("pages")
    send("desktop")
    dev = Vnc(port)
    try:
        frame("menu", menu)
        dev.press(ord("3"))
        frame("stalled", lambda p: pixel(p, 220, 150) == 0x4b3066)
        keys("g")
        frame("first", menu)
        dev.press(ord("e"))
        frame("text", editor)
        write("keep")
        keys("g")
        frame("second", menu)
        dev.press(ord("f"))
        frame("third", lambda p: active(p, 216, 144))
        keys("g")
        frame("more", menu)
        dev.press(ord("p"))
        frame("four", lambda p: active(p, 260, 180))
        keys("g")
        frame("full", menu)
        dev.press(ord("a"))
        frame("list", lambda p: panel(p) and pixel(p, 215, 425) == 0xffffff)
        dev.press(13)
        frame("no-reply", lambda p: panel(p) and pixel(p, 642, 554) == 0x9e3521)
        dev.press(13)
        frame("warning", lambda p: panel(p) and warning(p))
        dev.press(27)
        frame("cancel", lambda p: panel(p) and not warning(p) and pixel(p, 642, 554) == 0x9e3521)
        click(730, 562)
        frame("again", lambda p: panel(p) and warning(p))
        dev.press(ord("f"))
        frame("stopped", lambda p: panel(p) and pixel(p, 215, 425) == 0xf5f8fb)
        dev.press(27)
        frame("foreground", lambda p: active(p, 260, 180))
        keys("w")
        frame("remaining", lambda p: active(p, 216, 144))
        keys("w")
        frame("alive", editor)
        write("ing")
        keys("s")
        frame("save", files)
        write("result")
        dev.press(13)
        frame("done", editor)
        keys("w")
        frame("empty", empty)
        dev.press(27)
        wait_for(log, b"desktop 0\n> ", 30)
    finally:
        dev.close()
    assert "\nkeeping\n" in command("cat result")
    assert command("pages") == free
    send("halt")
    wait_for(log, b"halted\n", 10)
    print(f"Tasks with four clients, ignored close, cancel, forced stop and live editor passed in {folder}")


if __name__ == "__main__":
    fixture()
