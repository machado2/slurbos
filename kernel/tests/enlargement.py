"""Operate Draw and a separate software 3D app in a 200% split."""
from guest_ui import Guest, pixel


def exercise(folder, send, capture, port, wait_for, mark):
    g = Guest(folder, send, capture, port, wait_for, mark, "scale")
    g.command("write keyboard.cfg SLK1-00")
    free = g.command("pages")
    frame, press, ctrl, click = g.frame, g.press, g.ctrl, g.click

    def enlarged(p):
        return pixel(p, 74, 70) == 0x08766c

    def page(p):
        return p[330*1024+235:330*1024+273]

    def model(p):
        return [p[y*1024+600:y*1024+942] for y in range(144, 529, 2)]

    def half(p):
        return pixel(p, 512, 360) == 0xb4c6d5 and pixel(p, 42, 103) == 0xd2edea

    def bare(p):
        return pixel(p, 462, 298) == 0x2f4f6f and pixel(p, 12, 726) == 0x0d6a65

    with g.desktop():
        frame("boot", lambda p: pixel(p, 311, 204) == 0x08766c)
        press("s")
        frame("settings", lambda p: pixel(p, 84, 84) == 0x3060a0)
        press("d")
        press(2)
        ctrl("s")
        frame("larger", lambda p: pixel(p, 85, 124) == 0x3060a0 and pixel(p, 12, 726) == 0x0d6a65)
        ctrl("w")
        frame("empty", bare)
        click(70, 734)
        frame("menu", enlarged)
        click(240, 142)
        frame("draw", lambda p: pixel(p, 16, 44) == 0x3060a0 and pixel(p, 38, 192) == 0xd2edea)
        ctrl("g")
        frame("apps", enlarged)
        click(290, 312)
        frame("beside", lambda p: pixel(p, 82, 300) == 0xd6efeb)
        click(252, 199)
        pair = frame("pair", lambda p: half(p) and len(set(model(p)[96])) > 3)
        before = page(pair)
        click(452, 119)
        frame("brush", lambda p: pixel(p, 301, 318) == 0x3671d9)
        click(114, 401)
        frame("coral", lambda p: pixel(p, 398, 122) == 0xdd4c51)
        click(254, 330)
        painted = frame("stroke", lambda p: pixel(p, 254, 330) == 0xdd4c51)
        assert model(painted) == model(pair)

        def stroke(p):
            return sum(pixel(p, x, y) == 0xdd4c51 for y in range(224, 402) for x in range(145, 371))

        def menu_area(p):
            return [p[y*1024+110:y*1024+339] for y in range(451, 555, 3)]

        ink = stroke(painted)
        assert ink > 0
        menu_before = menu_area(painted)
        click(296, 657)
        choices = frame("zoom", lambda p: menu_area(p) != menu_before)
        press(14)
        frame("zoom-match", lambda p: menu_area(p) != menu_area(choices))
        press(13)
        matched = frame("matched", lambda p: stroke(p) == 4 * ink and menu_area(p) == menu_before)
        assert model(matched) == model(pair)
        press("0")
        restored = frame("actual", lambda p: stroke(p) == ink and page(p) == page(painted))
        assert model(restored) == model(pair)
        click(77, 657)
        frame("layers", lambda p: pixel(p, 26, 215) == 0xd2edea)
        click(267, 137)
        frame("added", lambda p: any(0x1a2736 in p[y*1024+20:y*1024+80] for y in range(318, 380)))
        press(27)
        frame("canvas", lambda p: half(p) and page(p) == page(painted))
        ctrl("z")
        ctrl("z")
        frame("undo", lambda p: page(p) == before)
        ctrl("k")
        press(6)
        frame("rotated", lambda p: half(p) and model(p) != model(pair) and len(set(model(p)[96])) > 3)
        ctrl("w")
        frame("single", lambda p: pixel(p, 16, 44) == 0x3060a0 and pixel(p, 38, 192) == 0xd2edea)
        ctrl("w")
        frame("finished", bare)
        press(27)
    assert free == g.command("pages")
    g.halt()
    print(f"Large desktop, half-screen Draw tools, zoom modes, layers, undo and 3D rotation passed in {folder}")
