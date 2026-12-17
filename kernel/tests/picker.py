"""Exercise the trusted drawing picker, exact saved revisions and conflict copies."""
from binascii import crc_hqx
from contextlib import closing
from pathlib import Path
import struct
import sys

from vnc import Vnc
from guest_ui import Guest, pixel
from windows import Canvas

INK = 0x183242
PAPER = 0xffffff


def title(p, name, dirty=False, suffix=""):
    expected = Canvas(324, 16, 0x3060a0)
    expected.write(0, 0, ("* " if dirty else "") + "Slurb Draw - " + name + suffix, PAPER)
    return expected.pixels == [v for y in range(20, 36) for v in p[y*1024 + 19:y*1024 + 343]]


def menu(p):
    return pixel(p, 311, 204) == 0x08766c


def empty(p):
    return pixel(p, 865, 752) == 0x33455a and pixel(p, 512, 400) == 0x2f4f6f


def picker(p):
    # When a second Draw instance gets its own chooser, the desktop
    # offsets it from the first. Check the active title and client area.
    return any(pixel(p, x + 8, y + 3) == 0x3060a0 and pixel(p, x + 6, y + 39) == 0xf7f8fa
               for x, y in ((146, 91), (216, 144)))


def marks(p, y=401):
    return [pixel(p, x, y) for x in (363, 480, 582)]


def reopen(g):
    # Temporary accounts expire at power-off. The operator can still read
    # the old home but cannot assign it to a new user with a matching name.
    assert "development console" in g.command("whoami")
    assert "lake.sdraw" in g.command("ls Users/ana/Drawings")
    g.command("cd Users/ana/Drawings")
    free = g.command("pages")
    with closing(Vnc(g.port)) as g.dev:
        for name, expected in (("lake.sdraw", [INK, PAPER, INK]), ("bank.sdraw", [INK, INK, PAPER]),
                               ("coast.png", [INK, INK, PAPER]), ("coast.sdraw", [INK, INK, INK])):
            before = g.log.stat().st_size
            g.send("studio " + name)
            g.wait_for(g.log, b"studio opened drawing\nstudio ready\n", 60, after=before)
            # A standalone client uses the full height, including the
            # 32 pixels otherwise reserved for the desktop panel.
            g.frame("after-boot-" + name, lambda p: marks(p, 417) == expected)
            g.ctrl("w")
            g.wait_for(g.log, b"windows 0, studio 0\n> ", 30, after=before)
            assert g.command("pages") == free
    g.halt()
    print(f"Three Draw documents and their PNG reopened on a second boot in {g.log.parent}")


def exercise(folder, send, capture, port, wait_for, mark, second=False):
    g = Guest(folder, send, capture, port, wait_for, mark, "picker")
    if second:
        return reopen(g)
    g.account()
    g.command("write keyboard.cfg SLK1-00")
    free = g.command("pages")
    frame, press, ctrl, click = g.frame, g.press, g.ctrl, g.click

    def confirm(name, output):
        ctrl("a")
        g.type(name)
        frame(output, picker)
        press(13)

    def start(key):
        frame(key + "-menu", menu)
        press("1")
        frame(key + "-page", lambda p: title(p, "Untitled") and marks(p) == [PAPER]*3, 45)

    with g.desktop():
        start("cancel")
        ctrl("s")
        frame("initial", picker)
        press(27)
        frame("cancelled", lambda p: title(p, "Untitled"))
        ctrl("o")
        frame("cancel-open", picker)
        ctrl("k")
        frame("cancel-focused", lambda p: title(p, "Untitled"))
        press(27)
        ctrl("w")
        frame("cancel-end", empty)
        press(27)
    assert "Drawings" not in g.command("ls")
    assert free == g.command("pages")
    with g.desktop():
        start("save")
        click(363, 401)
        frame("stroke", lambda p: title(p, "Untitled", True) and marks(p) == [INK, PAPER, PAPER])
        ctrl("s")
        frame("ask", picker)
        g.type("lake")
        # The picker is still open. Make the document newer than the
        # sealed first revision, then agree to save in Drawings.
        ctrl("k")
        frame("back", lambda p: title(p, "Untitled", True))
        click(480, 401)
        frame("newer", lambda p: marks(p) == [INK, INK, PAPER])
        ctrl("k")
        frame("return", picker)
        press(13)
        frame("saved-older", lambda p: title(p, "lake.sdraw", True) and marks(p) == [INK, INK, PAPER], 45)
        ctrl("o")
        frame("open", picker)
        press(13)
        frame("snapshot", lambda p: title(p, "lake.sdraw") and marks(p) == [INK, PAPER, PAPER], 45)
        click(582, 401)
        frame("other", lambda p: title(p, "lake.sdraw", True) and marks(p) == [INK, PAPER, INK])
        ctrl("s")
        frame("published", lambda p: title(p, "lake.sdraw") and marks(p) == [INK, PAPER, INK], 45)
        ctrl("w")
        frame("first", lambda p: title(p, "lake.sdraw", True) and marks(p) == [INK, INK, PAPER])
        ctrl("s")
        frame("conflict", lambda p: title(p, "lake.sdraw", True, " [File changed]"), 45)
        press(27)
        frame("keep", lambda p: title(p, "lake.sdraw", True))
        ctrl("s")
        frame("again", lambda p: title(p, "lake.sdraw", True, " [File changed]"), 45)
        press(13)
        frame("copy", picker)
        confirm("lake", "collision")
        frame("refused", picker)
        confirm("bank", "fresh")
        frame("saved-copy", lambda p: title(p, "bank.sdraw") and marks(p) == [INK, INK, PAPER], 45)
        ctrl("e")
        frame("export", picker)
        before = g.log.stat().st_size
        confirm("coast", "output")
        wait_for(g.log, b"studio exported png\n", 50, after=before)
        frame("png", lambda p: title(p, "bank.sdraw"))
        ctrl("o")
        frame("reopen", picker)
        press(13)
        frame("original", lambda p: title(p, "lake.sdraw") and marks(p) == [INK, PAPER, INK], 45)
        ctrl("w")
        frame("preserved", lambda p: title(p, "bank.sdraw") and marks(p) == [INK, INK, PAPER])
        # Import that PNG through the trusted picker. Save must choose a
        # fresh drawing, even if the user left Read only unticked.
        ctrl("o")
        frame("import-picker", picker)
        press(14)
        press(14)
        press(13)
        frame("imported", lambda p: title(p, "coast.png") and marks(p) == [INK, INK, PAPER], 50)
        click(582, 401)
        frame("import-edit", lambda p: title(p, "coast.png", True) and marks(p) == [INK] * 3)
        ctrl("s")
        frame("import-destination", picker, 45)
        press(13)
        frame("import-saved", lambda p: title(p, "coast.sdraw") and marks(p) == [INK] * 3, 50)
        ctrl("w")
        frame("returned", lambda p: title(p, "bank.sdraw") and marks(p) == [INK, INK, PAPER])
        ctrl("w")
        frame("quit", empty)
        press(27)
    assert "\nlake.sdraw\nbank.sdraw\ncoast.png\ncoast.sdraw\n" in g.command("ls Drawings")
    assert "no session grants" in g.command("permissions")
    assert g.command("pages") == free
    g.halt()
    print(f"Draw picker, save-time snapshot, conflict, Save As, PNG, reopening and reclamation passed in {folder}")


def verify_disk(folder, mib):
    """Verify sector links and actual RGB samples without using Slurb's filesystem or image readers."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    try:
        from desktop.check_files import read_drawing, read_layers, read_png
    finally:
        sys.path.pop(0)
    headers = min(4096, mib * 16)
    magic = b"SFS3" if mib == 16 else b"SFS4"
    prefix = "Users/ana/Drawings/"
    files = {}
    used = set()
    with (folder / "scratch-flat.vmdk").open("rb") as disk:
        def sector(i):
            disk.seek(i * 512)
            data = disk.read(512)
            assert len(data) == 512, i
            return data

        def checked(data):
            assert crc_hqx(data[:510], 65535) == struct.unpack_from("<H", data, 510)[0]

        for slot in range(0, headers, 2):
            block, record = max(((i, sector(1 + i)) for i in (slot, slot + 1)),
                                key=lambda item: struct.unpack_from("<I", item[1], 4)[0])
            if not record[12]:
                continue
            name = record[16:16+record[12]].decode("utf-8")
            if not name.startswith(prefix):
                continue
            checked(record)
            assert record[:4] == magic and record[15] == 0
            generation, birth = struct.unpack_from("<II", record, 4)
            assert generation > birth > 0
            size, link = struct.unpack_from("<II", record, 500)
            assert 0 < size <= 1024 * 1024
            content = bytearray(record[48 if mib == 16 else 144:500])
            part = 0
            while len(content) < size:
                assert 0 < link < mib * 2048 - headers and link not in used
                used.add(link)
                chunk = sector(headers + link)
                checked(chunk)
                seq, ordinal, link = struct.unpack_from("<III", chunk)
                assert (seq, ordinal) == (generation, part * headers + block)
                content.extend(chunk[12:510])
                part += 1
            assert link == 0 and name not in files
            files[name] = bytes(content[:size])
    names = ("lake.sdraw", "bank.sdraw", "coast.png", "coast.sdraw")
    assert set(files) == {prefix + name for name in names}, list(files)
    for name in names:
        (folder / name).write_bytes(files[prefix + name])
    lake, bank = (read_drawing(folder / name)[0] for name in names[:2])
    assert read_png(folder / names[2]) == bank
    w, h, layers, notes = read_layers(folder / names[3])
    assert not notes and len(layers) == 1 and layers[0][:4] == (1, "Image", 1, 100)
    words = layers[0][4]
    assert min(words[::4]) == 255
    rgb = bytearray(3 * w * h)
    for i in range(3):
        rgb[i::3] = words[i + 1::4]
    imported = w, h, rgb
    for (w, h, rgb), xs in ((lake, (363, 582)), (bank, (363, 480)), (imported, (363, 480, 582))):
        assert (w, h) == (640, 432)
        expected = bytearray(b"\xff" * (w * h * 3))
        for x in xs:
            for y in range(400, 403):
                i = ((y - 168) * w + x - 286 - 1) * 3
                expected[i:i+9] = INK.to_bytes(3, "big") * 3
        assert expected == rgb
    print("Verified three Slurb drawings and every source PNG pixel on the scratch disk")
