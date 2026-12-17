"""Exercise two independent clients in one SlurbOS workspace."""
from time import monotonic, sleep

import screen


# Reconstruct complete frames from final client states, independently of
# the compositor's damage tracking, event routing and buffer exchanges.
def expected(name="", typed="", focused=0, split=512, expanded=False, pointer=(512, 384),
             live=(0, 1), clear_focus=False):
    from windows import FormWindow, Tally, Canvas, cursor, frame_hash

    form, tally = FormWindow(), Tally()
    for ch in name:
        form.event("k", ord(ch))
    for ch in typed:
        tally.press(ord(ch))
    if clear_focus:
        tally.focus = 0
    surface = Canvas(1024, 768, 0x354659)
    surface.fill(0, 736, 1024, 32, 0x1a2939)
    pair = len(live) == 2
    for tab, i in enumerate(live):
        app = (form, tally)[i]
        active = i == focused
        x = 6 + 232 * tab
        if active:
            surface.fill(x, 740, 228, 24, 0x0d6a65)
        surface.write(x + 10, 744, app.title, 0xffffff if active else 0xb4c6d5)
        if expanded and not active:
            continue
        left, right = (0, 1024)
        if pair and not expanded:
            left, right = (0, split - 3) if i == 0 else (split + 3, 1024)
        w = right - left - 4
        surface.fill(left, 0, w + 4, 736, 0x28b9a4 if active else 0x647a8f)
        content = app.surface(w, 732).pixels
        for row in range(732):
            start = (row + 2) * 1024 + left + 2
            surface.pixels[start:start + w] = content[row*w:(row+1)*w]
    if pair and not expanded:
        surface.fill(split - 2, 340, 4, 56, 0xb4c6d5)
    for x, width, key, action, active in (
        (488, 128, "K", "Switch", pair), (620, 120, "U", "Width", pair),
        (744, 140, "L", "Restore" if expanded else "Expand", pair),
        (888, 130, "W", "Close", bool(live)),
    ):
        if active:
            surface.fill(x, 740, width, 24, 0x33455a)
        surface.write(x + 10, 744, f"Ctrl+{key} {action}", 0xf4f7fa if active else 0x92a4b8)
    for y in range(12):
        for x in range(min(y + 1, 9)):
            surface.put(pointer[0] + x, pointer[1] + y, cursor(x, y))
    return frame_hash(surface.pixels)


def scenarios():
    from windows import click, drag, keys, ENTER

    switch, expand, width, close = (("k", key) for key in (11, 12, 21, 23))
    end = [("e",)]
    yield "initial split", end, expected(), "closed", -5, 0
    yield ("mouse focus", keys("Ana") + click(672, 225) + keys("abc") + end,
           expected("Ana", "abc", 1, pointer=(672, 225)), "closed", -5, 0)
    yield ("keyboard widths", [width, width] + keys("Leo") + end,
           expected("Leo", split=407), "closed", -5, 0)
    yield ("drag and restore", drag(512, 351, 637, 334) + [switch, expand, expand] + end,
           expected(focused=1, split=637, pointer=(637, 334)), "closed", -5, 0)
    yield ("client capture crosses divider", [switch] + keys("xy") + drag(560, 135, 300, 138) + end,
           expected(typed="xy", focused=1, pointer=(300, 138), clear_focus=True), "closed", -5, 0)
    yield ("focus switch while expanded", keys("Ana") + [expand, switch] + keys("x") + end,
           expected("Ana", "x", 1, expanded=True), "closed", -5, 0)
    yield ("click strip controls", click(311, 748) + click(803, 748) + click(100, 748) + end,
           expected(expanded=True, pointer=(100, 748)), "closed", -5, 0)
    yield ("crash and survive", drag(512, 332, 680, 316) + keys("Lou") + click(834, 134) + end,
           expected("Lou", live=(0,), pointer=(834, 134)), "closed", -5, -1)
    yield ("close and finish", [switch] + click(965, 748) + keys("Ben") + [("k", ENTER)],
           expected(live=(), pointer=(965, 748)), "order: Ben, medium, no milk", 0, 0)
    yield ("order then close", keys("Ada") + [("k", ENTER), close],
           expected(live=()), "order: Ada, medium, no milk", 0, 0)
    yield ("surviving form accepts input", click(675, 135) + keys("Zoe") + [("k", ENTER)],
           expected(live=(), pointer=(675, 135)), "order: Zoe, medium, no milk", 0, -1)


def exercise(folder, send, capture, port, wait_for, mark, linked=False):
    from vnc import Vnc

    log = folder / "COM1.log"
    wait_for(log, mark + b"> ", 120)

    def command(text):
        start = log.stat().st_size
        send(text)
        wait_for(log, b"\n> ", 25, after=start + len(text))
        return log.read_bytes()[start:].replace(b"\r\n", b"\n")

    def frame(name, predicate):
        deadline = monotonic() + 35
        path = folder / f"workspace-{name}.png"
        while True:
            capture(path)
            pixels = screen.centred(*screen.read_png(path))[0]
            if predicate(pixels):
                return pixels
            if monotonic() > deadline or log.read_bytes().endswith(b"> "):
                raise AssertionError(f"{name}: {path}, {log.read_bytes()[-300:]!r}")
            sleep(0.3)

    def at(pixels, x, y):
        return pixels[1024 * y + x]

    def move(*points):
        for point in points:
            device.pointer(*point)
            sleep(0.2)

    def click(x, y):
        move((x, y), (x, y, 1), (x, y), (3, 3))

    def pair(pixels, split, left):
        return (at(pixels, split, 360) == 0xb4c6d5 and
                at(pixels, 12, 0) == (0x28b9a4 if left else 0x647a8f) and
                at(pixels, 902, 0) == (0x647a8f if left else 0x28b9a4))

    def preview(pixels):
        return [pixels[1024*y+650:1024*y+952] for y in range(185, 520)]

    def finish(start, launch):
        wait_for(log, b"\n> ", 35, after=start + len(launch))
        report = log.read_bytes()[start:].replace(b"\r\n", b"\n")
        assert report.endswith(b"workspace 0, studio 0, viewer 0\n> "), report
        assert command("pages") == free

    def prepare_brush():
        click(519, 711)  # Fit the entire page in the narrow pane.
        click(36, 510)   # Coral.
        for _ in range(15):
            device.press(ord("]"))
            sleep(0.07)
        sleep(0.5)

    def turn_cube():
        move((740, 355), (740, 355, 1), (798, 386, 1), (798, 386), (3, 3))

    def last_two_dots(name, ready):
        click(290, 330)
        click(466, 454)
        return frame(name, lambda p: pair(p, 572, True) and
                     all(at(p, x, y) == 0xdd4c51 for x, y in ((290, 330), (378, 392), (466, 454)))
                     and ready(p))

    def separate_session():
        # Repeat the live example without an image channel. The viewer must
        # keep its own pattern through all three edits and an explicit save.
        def title(pixels):
            return [pixels[1024*y+200:1024*y+385] for y in range(17, 48)]

        start = log.stat().st_size
        launch = "workspace studio sample output copy"
        send(launch)
        wait_for(log, b"studio ready\n", 30, after=start)
        move((511, 383), (512, 384), (3, 3))
        initial = frame("pattern", lambda p: pair(p, 572, True) and at(p, 12, 101) == 0xa7b3c0
                        and len(set(preview(p)[125])) > 3)
        home = preview(initial)
        prepare_brush()
        click(378, 392)
        frame("pattern-one", lambda p: at(p, 378, 392) == 0xdd4c51 and preview(p) == home)
        turn_cube()
        turned = frame("pattern-turned", lambda p: pair(p, 572, False) and
                       sum(row != prior for row, prior in zip(preview(p), home)) > 90)
        pattern = preview(turned)
        page = last_two_dots("independent", lambda p: preview(p) == pattern)
        assert title(page) != title(initial)
        device.control("s")
        wait_for(log, b"studio saved drawing\n", 30, after=start)
        frame("pattern-saved", lambda p: preview(p) == pattern and at(p, 466, 454) == 0xdd4c51
              and title(p) == title(initial))
        device.control("w")
        frame("pattern-survivor", lambda p: at(p, 902, 0) == 0x28b9a4 and at(p, 12, 101) == 0xe4eaf0)
        device.control("w")
        finish(start, launch)
        return page

    def linked_session():
        # Start with an empty file. An edit reaches the other process without
        # saving, and a held pointer changes only the editor's preview.
        def ink(pixels):
            return sum(row.count(0xdd4c51) for row in preview(pixels))

        def spots(pixels):
            # The test dots occupy three separate row bands on the front
            # face at this angle. Pixel count alone overweights closer dots.
            rows = [0xdd4c51 in row for row in preview(pixels)]
            return sum(mark and not last for mark, last in zip(rows, [False] + rows))

        def white(pixels):
            return sum(row.count(0xffffff) for row in preview(pixels))

        separate = separate_session()
        start = log.stat().st_size
        launch = "workspace preview page output copy"
        send(launch)
        wait_for(log, b"studio ready\n", 30, after=start)
        move((511, 383), (512, 384), (3, 3))
        initial = frame("blank", lambda p: pair(p, 572, True) and at(p, 12, 101) == 0xa7b3c0 and white(p) > 20000)
        blank = preview(initial)
        prepare_brush()
        move((378, 392), (378, 392, 1))
        frame("before-release", lambda p: at(p, 380, 387) == 0xdd4c51 and preview(p) == blank)
        move((378, 392), (3, 3))
        dotted = frame("live", lambda p: pair(p, 572, True) and at(p, 378, 392) == 0xdd4c51 and ink(p) > 60)
        assert b"studio saved" not in log.read_bytes()[start:]
        device.control("z")
        frame("undone", lambda p: at(p, 378, 392) == 0xffffff and preview(p) == blank)
        device.control("y")
        frame("redone", lambda p: at(p, 378, 392) == 0xdd4c51 and preview(p) == preview(dotted))
        turn_cube()
        rotated = frame("turned", lambda p: pair(p, 572, False) and ink(p) > 20 and
                        sum(a != b for a, b in zip(preview(p), preview(dotted))) > 90)
        more = last_two_dots("three", lambda p: spots(p) == 3)
        # The left panes match exactly. Only the connected viewer shows the dots.
        assert all(more[i:i+569] == separate[i:i+569] for i in range(0, 1024*736, 1024))
        assert spots(separate) == 0
        device.control("z")
        device.control("z")
        frame("same-angle", lambda p: at(p, 290, 330) == 0xffffff and preview(p) == preview(rotated))
        device.control("y")
        device.control("y")
        frame("replayed", lambda p: preview(p) == preview(more))
        assert b"studio saved" not in log.read_bytes()[start:]
        device.control("s")
        wait_for(log, b"studio saved drawing\n", 30, after=start)
        device.control("w")
        frame("viewer-alone", lambda p: at(p, 902, 0) == 0x28b9a4 and at(p, 12, 101) == 0xe4eaf0 and
              p.count(0xdd4c51) > 400)
        device.control("w")
        finish(start, launch)

        # The last launch has no file grants. Closing the viewer must
        # wake the sender, release the channel and leave Draw interactive.
        launch = "workspace preview"
        start = log.stat().st_size
        send(launch)
        wait_for(log, b"studio ready\n", 30, after=start)
        frame("scratch", lambda p: pair(p, 572, True) and white(p) > 20000)
        device.control("k")
        device.control("w")
        frame("draw-alone", lambda p: at(p, 12, 61) == 0xa7b3c0 and at(p, 902, 0) == 0x28b9a4)
        click(556, 380)
        frame("unlinked-edit", lambda p: at(p, 556, 380) == 0x183242)
        device.control("z")
        frame("unlinked-undo", lambda p: at(p, 556, 380) == 0xffffff)
        device.control("w")
        finish(start, launch)

    names = ["page", "output", "copy"]
    if linked:
        names.append("sample")
    for name in names:
        assert command(f"touch {name}") == f"touch {name}\n> ".encode()
    program = "preview" if linked else "studio"
    for invalid in (f"workspace {program} page page", f"workspace {program} page output page"):
        assert command(invalid) == f"{invalid}\ninvalid file grant\n> ".encode()
    free = command("pages")
    device = Vnc(port)
    if linked:
        try:
            linked_session()
        finally:
            device.close()
        send("halt")
        wait_for(log, b"halted\n", 10)
        print(f"VMware live drawing, undo, rotation and both close orders passed. Evidence in {folder}")
        return
    try:
        start = log.stat().st_size
        launch = "workspace studio page output copy"
        send(launch)
        wait_for(log, b"studio ready\n", 30, after=start)
        move((511, 383), (512, 384), (3, 3))
        initial = frame("split", lambda p: pair(p, 572, True) and at(p, 12, 101) == 0xa7b3c0
                        and len(set(preview(p)[125])) > 3)
        home = preview(initial)
        move((740, 355), (740, 355, 1), (825, 420, 1), (825, 420), (3, 3))
        frame("rotated", lambda p: pair(p, 572, False) and
              sum(row != prior for row, prior in zip(preview(p), home)) > 90)
        click(955, 32)
        frame("reset", lambda p: pair(p, 572, False) and preview(p) == home)
        move((572, 361), (572, 361, 1), (535, 361, 1), (498, 361, 1), (498, 361), (3, 3))
        frame("moved", lambda p: pair(p, 498, False) and at(p, 12, 101) == 0xa7b3c0)
        device.control("k")
        frame("focused", lambda p: pair(p, 498, True))
        device.control("l")
        frame("expanded", lambda p: at(p, 12, 61) == 0xa7b3c0 and at(p, 902, 0) == 0x28b9a4)
        device.control("l")
        frame("restored", lambda p: pair(p, 498, True) and at(p, 12, 101) == 0xa7b3c0)
        move((339, 388), (339, 388, 1), (384, 416, 1), (384, 416), (3, 3))
        frame("mark", lambda p: at(p, 339, 388) == 0x183242)
        device.control("s")
        wait_for(log, b"studio saved drawing\n", 30, after=start)
        device.control("e")
        wait_for(log, b"studio exported png\n", 30, after=start)
        device.control("k")
        device.control("w")
        frame("survivor", lambda p: at(p, 12, 61) == 0xa7b3c0 and at(p, 902, 0) == 0x28b9a4)
        device.control("w")
        finish(start, launch)
    finally:
        device.close()
    send("halt")
    wait_for(log, b"halted\n", 10)
    print(f"VMware workspace, split, 3D, drawing, save, export and close passed. Evidence in {folder}")
