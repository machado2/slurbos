"""Exercise the compiled desktop apps against local, disposable documents."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from hashlib import sha256
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile

import check_files
import check_png
import check_panels

ROOT = Path(__file__).resolve().parents[1]
APPS = ROOT / "desktop/apps"
OUTPUT = APPS / "build/slurb"
VIEWER = ROOT / "desktop/viewer"
HOST = "windows" if os.name == "nt" else "linux"
sys.path.insert(0, str(ROOT))
from kernel.tests import clients


def executable(target, output=OUTPUT):
    return output / (target + (".exe" if os.name == "nt" else ""))


def build(target, package=APPS):
    subprocess.run([sys.executable, ROOT / "compiler/driver.py", "build", package, "--target", target],
                   check=True, cwd=ROOT)


def limited_file():
    import resource
    signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
    resource.setrlimit(resource.RLIMIT_FSIZE, (32768, 32768))


@contextmanager
def paused(*args):
    with subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as child:
        with ThreadPoolExecutor(max_workers=1) as reader:
            try:
                if reader.submit(child.stdout.readline).result(timeout=12).strip() != b"ready":
                    raise AssertionError(f"storage probe failed to start: {args}")
                yield child
            finally:
                if child.poll() is None:
                    child.kill()


def release(child):
    child.stdin.write(b"!\n")
    child.stdin.flush()


def finish(child):
    data, _ = child.communicate(timeout=15)
    if child.returncode != 0:
        raise AssertionError(f"{child.args} exited with {child.returncode}")
    return data.strip()


def competing_saves(exe, directory):
    root = directory / "competing"
    root.mkdir()
    page = root / "shared.sdraw"
    left = root / "left.sdraw"
    right = root / "right.sdraw"
    original = check_files.fixture(300, 250, b"\xff" * (300 * 250 * 3))
    page.write_bytes(original)
    # Force the locked branch before a single byte of the original changes.
    with paused(exe, "--race", page, left, "left") as editor, paused(exe, "--hold", page) as holder:
        release(editor)
        if finish(editor) != b"kept" or page.read_bytes() != original:
            raise AssertionError("a busy drawing was replaced")
        release(holder)
        if finish(holder):
            raise AssertionError("unexpected output from held save")
    assert set(root.iterdir()) == {page, left}
    reference = check_files.read_drawing(left)[0]
    offset = (125 * 300 + 150) * 3
    assert reference[2][offset:offset + 3] == bytes([23, 126, 154])
    left.unlink()

    # Both copies have loaded the same source. Exactly one may replace it.
    with paused(exe, "--race", page, left, "left") as a, paused(exe, "--race", page, right, "right") as b:
        release(a)
        release(b)
        states = finish(a), finish(b)
    assert sorted(states) == [b"kept", b"saved"], states
    first, second = (left, page) if states[0] == b"kept" else (page, right)
    assert set(root.iterdir()) == {first, second}
    assert check_files.read_drawing(first)[0] == reference
    assert check_files.read_drawing(second)[0][2][offset:offset + 3] == bytes([189, 62, 22])
    print("Busy file and simultaneous saves both preserved the two drawings.")


def changed_destination(exe):
    # Make the original name disappear while the editor still has a
    # revision. A move must not recreate the file on Save.
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        page = root / "drawing.sdraw"
        moved = root / "moved.sdraw"
        copy = root / "copy.sdraw"
        original = check_files.fixture(300, 250, b"\xff" * (300 * 250 * 3))
        page.write_bytes(original)
        with paused(exe, "--race", page, copy, "left") as editor:
            page.rename(moved)
            release(editor)
            assert finish(editor) == b"kept"
        assert set(root.iterdir()) == {moved, copy} and moved.read_bytes() == original

        # A second editor sees the same bytes through a name whose
        # replacement must be refused, even though the comparison matches.
        other = root / "other.sdraw"
        if os.name == "nt":
            page.write_bytes(original)
            reserved = root / "drawing.sdraw.slurb-save.lock"
            reserved.write_bytes(b"user data")
        else:
            page.symlink_to(moved.name)
        before = set(root.iterdir())
        with paused(exe, "--race", page, other, "left") as editor:
            release(editor)
            assert finish(editor) == b"kept"
        assert set(root.iterdir()) == before | {other}
        assert moved.read_bytes() == page.read_bytes() == original
        assert other.read_bytes() == copy.read_bytes() != original
        if os.name == "nt":
            assert reserved.read_bytes() == b"user data"
        else:
            assert page.is_symlink() and page.resolve() == moved.resolve()
    print("Moved file and protected destination both preserved.")


def storage():
    build("storage")
    exe = executable("storage")
    with tempfile.TemporaryDirectory(dir=OUTPUT) as folder:
        root = Path(folder)
        page = root / "página.sdraw"
        subprocess.run([exe, page], check=True, timeout=15)
        check_files.verify_pair(page)
        published = {page, Path(str(page) + ".png")}
        if set(root.iterdir()) != published:
            raise AssertionError("a staging file survived a rejected save")
        original = root / "external.sdraw"
        alternate = root / "external.sdraw.copy.sdraw"
        subprocess.run([exe, "--conflict", original], check=True, timeout=15)
        a = check_files.read_drawing(original)[0]
        b = check_files.read_drawing(alternate)[0]
        assert a[:2] == b[:2] == (300, 250)
        assert len(original.read_bytes()) == len(alternate.read_bytes()) > 3 * 65536
        assert a[2][-1600:] != b[2][-1600:] and a[2][:65536] != b[2][:65536]
        published.update((original, alternate))
        if set(root.iterdir()) != published:
            raise AssertionError("a staging file survived a revision conflict")
        if os.name == "posix":
            # Limit only the child. A real short write occurs after its small
            # first save and partway through staging the second revision.
            limited = root / "limited.sdraw"
            subprocess.run([exe, "--limited", limited], check=True, timeout=15, preexec_fn=limited_file)
            if set(root.iterdir()) != published | {limited}:
                raise AssertionError("leak after a short write")
        competing_saves(exe, root)
        changed_destination(exe)
        check_files.conversions(exe, root)
        with tempfile.TemporaryDirectory(dir=root) as png_dir:
            check_png.run(exe, Path(png_dir))
        malformed = root / "invalid.ppm"
        with malformed.open("wb") as stream:
            stream.truncate(33629233)
        subprocess.run([exe, "--invalid", malformed], check=True, timeout=10)
        for data in (b"", b"P6\n100 100\n255\nxyz", b"P6\n1 1\n255\n1234",
                     b"P6\n99999999999999 1\n255\nabc", b"P6\n1 1\n127\nabc"):
            malformed.write_bytes(data)
            subprocess.run([exe, "--invalid", malformed], check=True, timeout=5)


def verify_pixels(path, expected):
    actual = sha256(path.read_bytes()).hexdigest()
    if actual != expected:
        raise AssertionError(f"{path} rendered {actual}, expected {expected}")
    print(path.name, actual)


def keyboard():
    package = ROOT / "desktop/keyboard"
    build("preview", package)
    program = executable("preview", package / "build/slurb")
    with tempfile.TemporaryDirectory(dir=ROOT / "build") as folder:
        subprocess.run([program], cwd=folder, timeout=30, check=True)
        clients.native_frame("keyboard", Path(folder) / "keyboard.ppm")
    print("ABNT2 input and keyboard layout match the SlurbOS client frame")


def preview():
    # Render the same source and the same padded frames on either host.
    # Keep failures on disk for inspection, independent of host settings.
    build("preview")
    drawing = OUTPUT / f"{HOST}-cove.ppm"
    light = OUTPUT / f"{HOST}-draw.ppm"
    contrast = OUTPUT / f"{HOST}-contrast.ppm"
    conflict = OUTPUT / f"{HOST}-save-as.ppm"
    large = OUTPUT / f"{HOST}-large.ppm"
    menu = OUTPUT / f"{HOST}-menu.ppm"
    layers = OUTPUT / f"{HOST}-layers.ppm"
    editable = OUTPUT / f"{HOST}-layers.sdraw"
    document = drawing.with_suffix(".sdraw")
    subprocess.run([executable("preview"), drawing, light, contrast, document, conflict, large, menu, layers, editable],
                   check=True, timeout=30)
    assert check_files.read_drawing(document) == (check_files.read_ppm(drawing), [])
    verify_pixels(drawing, check_files.RENDERS["Cove"])
    verify_pixels(light, check_files.RENDERS["Draw"])
    verify_pixels(contrast, check_files.RENDERS["Contrast"])
    verify_pixels(conflict, check_files.RENDERS["SaveAs"])
    verify_pixels(large, check_files.RENDERS["Enlarged"])
    verify_pixels(menu, check_files.RENDERS["Menu"])
    verify_pixels(layers, check_files.RENDERS["Layers"])
    assert len(check_files.read_layers(editable)[2]) == 3
    package = ROOT / "desktop/graphics"
    build("harbor", package)
    out = package / "build/slurb"
    with tempfile.TemporaryDirectory(dir=out) as work:
        subprocess.run([executable("harbor", out)], cwd=work, check=True, timeout=30)
        print_path = Path(work) / "harbor.ppm"
        verify_pixels(print_path, check_files.RENDERS["Harbor"])
        assert check_files.read_png(print_path.with_suffix(".png")) == check_files.read_ppm(print_path)
    build("viewer", VIEWER)
    folder = VIEWER / "build/slurb"
    cube = folder / f"{HOST}-cube.ppm"
    subprocess.run([executable("viewer", folder), document, cube], check=True, timeout=20)
    legacy = folder / f"{HOST}-legacy.ppm"
    subprocess.run([executable("viewer", folder), drawing, legacy], check=True, timeout=20)
    layered = folder / f"{HOST}-layered.ppm"
    subprocess.run([executable("viewer", folder), editable, layered], check=True, timeout=20)
    png = folder / f"{HOST}-input.png"
    w, h, rgb = check_files.read_ppm(drawing)
    packed, _ = check_png.packet(w, h, 2, 8, 1, [rgb[i:i + 3] for i in range(0, len(rgb), 3)])
    png.write_bytes(packed)
    imported = folder / f"{HOST}-imported.ppm"
    subprocess.run([executable("viewer", folder), png, imported], check=True, timeout=20)
    assert cube.read_bytes() == legacy.read_bytes() == layered.read_bytes() == imported.read_bytes()
    verify_pixels(cube, check_files.RENDERS["Texture"])
    build("references")
    subprocess.run([executable("references"), OUTPUT / HOST], check=True, timeout=20)
    # Normal and enlarged text at the smallest valid form and editor sizes.
    for sample, digest in {
        "tight-coffee": "0d8dce22a7baa0fe43ebb06859f0dd506229f07eeecb34317423ec6cf64a72cf",
        "tight-studio": "b40f6c5c85c2f0266fb326706dfd473102cb77abfabcbde44e3cdb1e9c31939b",
        "larger-coffee": "f4b4910eff381a63e27c05fd763cdc667cf1b6ad577787a57f98b5241f48bad3",
        "larger-studio": "50c7461210016eedf09faae97bbc7466412b8b6ced99a372fa809c0c819f255f",
    }.items():
        verify_pixels(OUTPUT / f"{HOST}-{sample}.ppm", digest)
    subprocess.run([executable("viewer", folder), "--sample", OUTPUT / f"{HOST}-model.ppm"],
                   check=True, timeout=20)
    for name in clients.FRAMES:
        if name == "keyboard":
            keyboard()  # this client has its own renderer and working directory
            continue
        clients.native_frame(name, OUTPUT / f"{HOST}-{name}.ppm")
    print("Shared guest and native client reference pixels passed.")


def lifetime():
    build("studio")

    def run(mode, rounds):
        result = subprocess.run([executable("studio"), str(rounds)], check=True, capture_output=True,
                                env=dict(os.environ, SLURB_HEAP=mode), timeout=90)
        return result.stderr.strip()

    # The runtime keeps process-wide registries. Compare with a warm registry
    # so that each additional open/edit/redraw/close cycle has to release its
    # own controls, handler captures, path masks and filename strings.
    once = run("count", 1)
    several = run("count", 4)
    if not once.startswith(b"heap live ") or not once[10:].isdigit() or once != several:
        raise AssertionError(f"Draw heap changed across runs: {once!r} -> {several!r}")
    run("poison", 2)
    print(f"Draw heap stayed at {once[10:].decode()} live blocks after one and four runs.")


EXAMPLES = ROOT / "desktop/examples"


def example(name, package):
    build(name, package)
    return executable(name, package / "build/slurb")


def panels():
    worker = example("worker", EXAMPLES / "events")
    render = example("snapshot", EXAMPLES / "offscreen")
    pair = example("paired", EXAMPLES / "offscreen")
    check_panels.offline(worker, render, pair)


def presentation():
    greeting = example("greeting", EXAMPLES)
    pair = example("placement-test", EXAMPLES)
    render = example("snapshot", EXAMPLES / "offscreen")
    check_panels.interactive(greeting, render, pair)


def measure():
    build("draw-probe")
    subprocess.run([executable("draw-probe"), "--measure"], check=True, timeout=60)


def text_input():
    build("input-probe")
    environment = dict(os.environ, SLURB_UI_SCALE="100")
    environment.pop("SLURB_OUTPUT_SCALES", None)
    if os.name != "nt":
        # Xlib's local compose engine. The rules apply only to this child
        # and the synthetic input is addressed to its own hidden windows.
        environment.update(LC_ALL="C.UTF-8", XMODIFIERS="@im=none",
                           XCOMPOSEFILE=str(APPS / "tests/compose.txt"))
    def check_scale(preference):
        run = subprocess.run([executable("input-probe")], env=dict(environment, SLURB_UI_SCALE=preference),
                             stdout=subprocess.PIPE, check=True, timeout=20)
        return int(run.stdout.split(b"Interface scale ")[1].split(b"%")[0])

    display = check_scale("100")
    for setting in ("99", "201", "1234", "invalid"):
        assert check_scale(setting) == display, setting
    for factor in (125, 150, 175, 200):
        assert check_scale(str(factor)) == min(400, (display * factor + 50) // 100), factor
    print(f"Whole interface scaling and keyboard input passed at {display}% display density.")
    if os.name != "nt":
        with tempfile.TemporaryDirectory(dir=ROOT / "build") as folder:
            resource = Path(folder) / "input.Xdefaults"
            environment["XENVIRONMENT"] = str(resource)
            for dpi, expected in (("96", 100), ("120.00", 125), ("192", 200), ("broken", 100)):
                resource.write_text(f"Xft.dpi: {dpi}\n", encoding="ascii")
                probe = subprocess.run([executable("input-probe")], env=environment,
                                       stdout=subprocess.PIPE, check=True, timeout=20)
                assert f"Interface scale {expected}%\n".encode() in probe.stdout, (dpi, probe.stdout)
            print("X11 native extents and keyboard input at 100%, 125%, 200% and invalid DPI passed")
            resource.write_text("Xft.dpi: 120\n", encoding="ascii")
            environment["SLURB_OUTPUT_SCALES"] = "*=175"
            mapped = check_scale("100")
            if mapped == 175:
                assert check_scale("125") == 219
                print("X11 named output sizing at 175% and 219% passed")
            elif mapped == 125:
                print("No active RandR 1.5 monitors, Xft.dpi fallback at 125% passed")
            else:
                raise AssertionError(f"Unexpected monitor scale {mapped}")
            for listing in ("*=450", "invalid", "absent-test-monitor=135"):
                environment["SLURB_OUTPUT_SCALES"] = listing
                assert check_scale("100") == 125


def accessibility():
    build("access-probe")
    client = APPS / "tests" / ("access_" + HOST + ".py")
    subprocess.run([sys.executable, client, executable("access-probe")], check=True, timeout=150)


def chooser():
    build("draw-probe")
    client = APPS / "tests" / ("chooser_" + HOST + ".py")
    subprocess.run([sys.executable, client, executable("draw-probe")], check=True, timeout=120)


def native():
    text_input()
    accessibility()
    build("draw")
    chooser()
    with tempfile.TemporaryDirectory(dir=OUTPUT) as folder:
        page = Path(folder) / "probe.sdraw"
        subprocess.run([executable("draw-probe"), page], check=True, timeout=60,
                       env=dict(os.environ, SLURB_UI_SCALE="100"))
        check_files.verify_pair(page)
        w, h, layers, _ = check_files.read_layers(Path(str(page) + ".multi.sdraw"))
        assert (w, h) == (320, 216) and len(layers) == 2 and layers[1][1:4] == ("Tinta azul", 1, 100)
        assert not Path(str(page) + ".lossy.ppm").exists()
        assert check_files.read_ppm(Path(str(page) + ".paper.ppm"))[2] == b"\xff" * (3 * w * h)
        merged = check_files.read_png(Path(str(page) + ".multi.png"))[2]
        index = (120 * w + 120) * 3
        assert merged[index:index + 3] == bytes((36, 61, 76))
        imported = check_files.read_layers(Path(str(page) + ".imported.sdraw"))
        assert imported[:2] == (w, h) and len(imported[2]) == 1
        samples = imported[2][0][-1]
        for x in (173, 211):
            at = 120 * w + x
            assert samples[at*4:at*4+4] == bytes((255, 24, 50, 66))
            assert merged[at*3:at*3+3] == bytes((255, 255, 255))
        original = check_files.read_drawing(page)[0]
        other = check_files.read_drawing(Path(str(page) + ".edit.sdraw"))[0]
        kept = check_files.read_drawing(Path(str(page) + ".kept.sdraw"))[0]
        twin = check_files.read_drawing(Path(str(page) + ".twins.sdraw"))[0]
        backup = check_files.read_drawing(Path(str(page) + ".twins copy.sdraw"))[0]
        assert original[:2] == twin[:2] == backup[:2] and len({original, twin, backup}) == 3
        assert other[:2] == (11, 5) and original[:2] == kept[:2] and original != kept
    build("coffee")
    reference = OUTPUT / f"{HOST}-coffee.ppm"
    subprocess.run([executable("coffee"), "--probe", reference], check=True, timeout=20)
    verify_pixels(reference, "7ee3451dfd0c8659c76738fd99a2c518cbb09562ae0d33e445a18d21ec5896cd")
    build("viewer-probe", VIEWER)
    probe = executable("viewer-probe", VIEWER / "build/slurb")
    subprocess.run([probe, "--native"], check=True, timeout=60)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    suites = {"chooser": chooser, "storage": storage, "preview": preview, "lifetime": lifetime,
              "native": native, "input": text_input, "access": accessibility,
              "measure": measure, "keyboard": keyboard,
              "panels": panels, "presentation": presentation}
    parser.add_argument("suite", choices=suites)
    args = parser.parse_args()
    suites[args.suite]()
