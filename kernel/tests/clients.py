"""Shared checks for client surfaces rendered by Windows, Linux and SlurbOS."""
from hashlib import sha256
from time import monotonic, sleep

# x and y are the guest coordinates of the client origin. Hash RGB rows,
# omitting only the 12 x 12 resize grip owned by the compositor.
FRAMES = {
    "order200": (81, 105, 400, 360, "c6e8a0cdbfe976535e3286a167a19dbdd1c1c85208383eaf213369dcdfb8d383"),
    "tally200": (421, 345, 300, 200, "4f1f292cef1b88e48f2c3554188bf6bdfbcd3467f6c1c769b3901513f2e84055"),
    "export200": (12, 56, 1000, 680, "04b8176e60804f69cc3859dcf98465f28d62d79b8b7a7aa5fb6722593fc1fcd9"),
    "keyboard": (81, 105, 864, 600, "e153a0ddd02a8cfd23b705e289d47c3ca1c68c2202d276855aeb133c1c5280b5"),
    "model": (81, 105, 708, 504, "88fe6d87d861f6441fe6fcc2a5a250a6d8b326fb6abd1131480c2dc104fd2d51"),
    "initial": (421, 345, 300, 200, "ed6497fe7c4d0b47fc4c3bfef62629a3b70e37450d528ad32a57c6a9c5d47656"),
    "tally": (421, 345, 300, 200, "829621419b05537062d40c78170ab05f6deede96843acc10fd8e1b4dff20f16d"),
    "order": (81, 105, 400, 360, "620af2970c49a31ece9588f10f34be6a459d058507f37c3747b7e3bf8bcaf354"),
    "blank": (12, 56, 1000, 680, "2fa253a5ed0616add20f05c2885c429c4e4ba342fc4983ae5d6f0381924166f2"),
    "export": (12, 56, 1000, 680, "0c0e672a5dec73ec8dccf0d4fcc68aa9ec7ba5ec90afa435966db0f2f35d5db3"),
}


def digest(rgb, width, height):
    if len(rgb) != width * height * 3:
        raise AssertionError("unexpected frame size")
    result = sha256()
    for y in range(height):
        count = width - 12 if y >= height - 12 else width
        result.update(rgb[y * width * 3:(y * width + count) * 3])
    return result.hexdigest()


def native_frame(name, path):
    _, _, width, height, expected = FRAMES[name]
    kind, size, maximum, rgb = path.read_bytes().split(b"\n", 3)
    assert (kind, size, maximum) == (b"P6", f"{width} {height}".encode(), b"255")
    found = digest(rgb, width, height)
    if found != expected:
        raise AssertionError(f"{path}: expected {expected}, got {found}")


def client(pixels, name):
    x, y, w, h, _ = FRAMES[name]
    return b"".join(color.to_bytes(3, "big") for row in range(y, y + h)
                    for color in pixels[row * 1024 + x:row * 1024 + x + w])


def check(pixels, name):
    _, _, w, h, expected = FRAMES[name]
    found = digest(client(pixels, name), w, h)
    if found != expected:
        raise AssertionError(f"{name} pixels: {found} != {expected}")


def exercise(folder, send, capture, port, wait_for, mark):
    import screen
    from vnc import Vnc

    log = folder / "COM1.log"
    wait_for(log, mark + b"> ", 120)

    def command(text):
        start = log.stat().st_size
        send(text)
        wait_for(log, b"\n> ", 30, after=start + len(text))
        return log.read_bytes()[start:].replace(b"\r\n", b"\n")

    def snap(name):
        path = folder / f"client-{name}.png"
        capture(path)
        return screen.centred(*screen.read_png(path))[0]

    def shown(name):
        deadline = monotonic() + 30
        while True:
            pixels = snap(name)
            try:
                check(pixels, name)
                return pixels
            except AssertionError:
                if monotonic() > deadline or log.read_bytes().endswith(b"> "):
                    print(folder, log.read_bytes()[-250:])
                    raise
                # Some guests consume the first absolute report when the
                # pointing device starts up. Keep the cursor off the client.
                move(17, 17)
                move(18, 18)

    def move(x, y, buttons=0):
        device.pointer(x, y, buttons)
        sleep(0.18)

    def click(x, y):
        move(x, y)
        move(x, y, 1)
        move(x, y)
        move(18, 18)

    def close(start, name):
        device.control("w")
        wait_for(log, b"\n> ", 30, after=start + len(name))
        report = log.read_bytes()[start:].replace(b"\r\n", b"\n")
        assert report == f"{name}\nwindows 0, {name} 0\n> ".encode(), report
        assert command("pages") == free

    def model_area(name, predicate):
        deadline = monotonic() + 25
        while True:
            pixels = snap(name)
            crop = [pixels[y * 1024 + 150:y * 1024 + 710] for y in range(190, 543)]
            if predicate(crop):
                return crop
            if monotonic() > deadline:
                raise AssertionError(f"{folder}: unexpected 3D view in {name}")
            sleep(0.25)

    # The first class-based form runs as a regular shell job. No
    # compositor, display or input connection may be required.
    receipt = b"Hello, ana! PNG 11091 bytes CRC32 2682182259\n"
    assert command("screen") == b"screen\nno frame shown\n> "
    before = command("pages")
    result = command("run snapshot")
    assert result == b"run snapshot\n" + receipt + b"> ", result
    assert command("pages") == before
    for name in ("first", "second"):
        assert command(f"touch {name}") == f"touch {name}\n> ".encode()
        text = f"runrw snapshot {name}"
        actual = command(text)
        assert actual == (text + "\n").encode() + receipt + b"> ", actual
    assert command("runrw snapshot first") == (
        b"runrw snapshot first\nsnapshot requires an empty file\nexit 1\n> ")
    assert command("cmp first second") == b"cmp first second\nequal\n> "
    assert command("screen") == b"screen\nno frame shown\n> "
    free = command("pages")
    device = Vnc(port)
    try:
        start = log.stat().st_size
        send("coffee")
        sleep(1)
        move(514, 382)
        move(18, 18)
        shown("initial")
        device.press(ord("7"))
        shown("tally")
        device.control("k")
        for key in b"ada\r":
            device.press(key)
            sleep(0.15)
        shown("order")
        for _ in range(4):
            device.control("I", shift=True)
            sleep(.18)
        shown("order200")
        device.control("w")
        shown("tally200")
        device.control("I", shift=True)
        shown("tally")
        close(start, "coffee")

        start = log.stat().st_size
        send("viewer")
        sleep(1)
        move(17, 17)
        move(18, 18)
        shown("model")
        home = model_area("home", lambda _: True)
        move(383, 304)
        move(383, 304, 1)
        move(493, 380, 1)
        move(493, 380)
        move(18, 18)
        model_area("turned", lambda sample: sum(a != b for a, b in zip(home, sample)) > 90)
        click(732, 135)
        model_area("reset", lambda sample: sample == home)
        click(107, 135)
        model_area("off", lambda sample: len(set(sample[0])) == 1 and sample[0] != home[0]
                   and len(set(sample[len(sample)//2])) <= 2)
        click(107, 135)
        model_area("restored", lambda sample: sample == home)
        close(start, "viewer")
    finally:
        device.close()
    send("halt")
    wait_for(log, b"halted\n", 10)
    print(f"VMware class-based form and 3D viewer passed. Evidence in {folder}")
