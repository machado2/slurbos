"""Run the same panel checks against a local build or extracted programs."""
from contextlib import ExitStack
from hashlib import sha256
import os
from pathlib import Path
import subprocess
import tempfile

import check_files


def verify_headless(exe):
    # Inspect the actual runtime and provider copies shipped alongside
    # this executable as well as the program's own direct dependencies.
    suffix = ".dll" if os.name == "nt" else ".so"
    for path in exe.parent.iterdir():
        if path != exe and path.suffix != suffix:
            continue
        dump = subprocess.check_output(["objdump", "-p", path]).lower()
        for name in (b"user32.dll", b"gdi32.dll", b"libx11.", b"libwayland-client.", b"application.dll",
                     b"libapplication.so"):
            if name in dump:
                raise AssertionError(f"{path.name} has a display dependency on {name!r}")


def no_screen():
    return {k: v for k, v in os.environ.items() if k not in ("DISPLAY", "WAYLAND_DISPLAY", "XAUTHORITY")}


def snapshot(exe, path):
    result = subprocess.run([exe, "ana", path], capture_output=True, check=True, env=no_screen(), timeout=15)
    assert result.stdout.strip() == b"Hello, ana!" and not result.stderr
    # Preserve the exact reference pixels across compression strategies.
    w, h, pixels = check_files.read_png(path)
    assert (w, h) == (360, 100)
    assert sha256(pixels).hexdigest() == "fc553e0896b760ab316d5549ba6456acccfd4d3ba461434f238db5ac2673f386"


def offline(worker, render, pair):
    verify_headless(worker)
    result = subprocess.run([worker], capture_output=True, check=True, env=no_screen(), timeout=15)
    assert result.stdout.strip() == b"ready" and not result.stderr
    verify_headless(render)
    verify_headless(pair)
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "panel.png"
        combined = Path(folder) / "paired.png"
        snapshot(render, path)
        result = subprocess.run([pair, "bia", "ana", combined], capture_output=True, check=True,
                                env=no_screen(), timeout=15)
        assert result.stdout.strip() == b"Hello, bia! Hello, ana!" and not result.stderr
        w, h, pixels = check_files.read_png(path)
        width, height, both = check_files.read_png(combined)
        assert (width, height) == (2 * w, h)
        for row in range(h):
            offset = row * w * 3
            start = row * width * 3 + w * 3
            assert both[start:start + w * 3] == pixels[offset:offset + w * 3]
    print("A worker received a timer event and single and paired panels rendered with no display dependencies.")


def interactive(greeting, render, pair=None):
    from check_bundle import App, until
    if pair:
        subprocess.run([pair], check=True, env=no_screen(), timeout=15)
    with tempfile.TemporaryDirectory() as folder, ExitStack() as stack:
        expected = Path(folder) / "direct.png"
        actual = Path(folder) / "after.png"
        snapshot(render, expected)
        title = f"Greeting {Path(folder).name}"
        app = App(stack, greeting, actual, set(), title)
        assert app.title() == title
        app.text("ana")
        app.key(13)
        until(lambda: app.title() == "Hello, ana!", "the default button's handler")
        assert not actual.exists()
        app.close()
        assert actual.read_bytes() == expected.read_bytes()
        if pair is None:
            print("The extracted form matched the standalone snapshot after closing.")
            return
        mirror = Path(folder) / "peer.png"
        main = App(stack, pair, mirror, set(), title)
        until(lambda: main.named("Peer " + title), "the second presentation")
        main.text("ana")
        main.key(13)
        until(lambda: main.named(title + " Hello, ana!"), "a handler on the second panel")
        assert not mirror.exists()
        main.close()
        assert mirror.read_bytes() == expected.read_bytes()
    print("Main retained both panels after native close and reproduced the headless pixels.")
