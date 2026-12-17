"""Build a local, self-contained set of native Slurb desktop examples."""
import argparse
import gzip
from hashlib import sha256
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile
import zipfile

import check_files
import check_panels

DESKTOP = Path(__file__).resolve().parent
sys.path.insert(0, str(DESKTOP.parent))
import build
from compiler import driver

WINDOWS = build.HOST == "windows"
PROGRAMS = (
    ("apps", "Apps", "draw"),
    ("apps", "Apps", "coffee"),
    ("viewer", "Viewer", "viewer"),
    ("examples/events", "Worker", "worker"),
    ("examples/offscreen", "Panels", "snapshot"),
    ("examples/offscreen", "Panels", "paired"),
    ("examples", "Greeting", "greeting"),
)
EXECUTABLES = {name for _, _, name in PROGRAMS}


def compile_app(package, name, output, work, built):
    root = DESKTOP / package
    spec = driver.manifest(root)
    (_, sources, entry, kind, native), = driver.targets(root, name, False, spec)
    windowed = next(t.get("windowed", False) for t in spec["target"] if t["name"] == name)
    libraries = driver.dependencies(root, output, work, built)
    status = driver.compile_target(name, sources, entry, output, "build", kind, libraries, native,
                                   root / "build/slurb/.cache", spec["package"]["name"], windowed=windowed)
    if status:
        raise RuntimeError(f"Could not build {name}")
    return output / (name + build.EXE)


def guide():
    display = "Windows x64" if WINDOWS else "Linux x86-64 (interactive apps use libX11 and a 24-bit TrueColor X11 display)"
    lines = [f"Slurb Desktop     {display}", "",
             "Extract the whole folder before launching. Keep the libraries beside the apps.",
             "From this folder run these commands in " + ("PowerShell" if WINDOWS else "a terminal"), ""]
    for app, options in (("Apps/draw", " Examples/Cove.sdraw"), ("Apps/coffee", ""),
                         ("Viewer/viewer", " Examples/Cove.sdraw"), ("Worker/worker", ""),
                         ("Panels/snapshot", " Ana greeting.png"), ("Panels/paired", " Bia Ana paired.png"),
                         ("Greeting/greeting", "")):
        command = "./" + app + build.EXE + options
        lines.append("    " + command.replace("/", os.sep))
    return "\n".join(lines) + """

Draw
    Use Ctrl+Shift+S to save your own copy of Cove before editing.
    Omit the file name for a blank page. Add --contrast for high contrast.
    Ctrl+Shift+I enlarges the interface. Ctrl+Shift+L shows the Layers panel.
    Try Examples/Cove-Layers.sdraw to edit the lighthouse, sea and sky.
    Use the eye to hide a layer. Drag its opacity slider to preview changes.
    Release to apply, press Escape to cancel or click the percent to type it.
    Choose Pencil (P), Line (L), Eraser (E) or Pan (H). Drag on the page.
    Scroll to zoom. F fits the page and 0 returns to 100%.
    Ctrl+Z undoes a stroke and Ctrl+Y redoes it.
    Ctrl+S saves the current revision. Newer edits stay marked unsaved.
    Ctrl+E exports the visible layers to an unused PNG path.
    Opening a PNG imports one editable layer. Save creates a new Slurb drawing.
    Ctrl+N and Ctrl+O each open a separate window.
    Type a path or click Browse, then confirm the name in Draw.
    Cancel the file chooser to keep your typed name.
    If another window has changed the file, Save As offers a new name.
    Press Escape to keep editing or Enter to create the new copy.
    Further saves in that window follow the copy.

Coffee
    Tab moves between controls. Enter places an order.
    The counter has its own window and can stay open after the form closes.

Viewer
    Drag or use the arrow keys to rotate the cube. Reset restores the view.
    Pass your own .sdraw, .png or .ppm file to use it as the texture.
    The button beside Render 3D selects Automatic, a graphics card or CPU only.
    If a card fails, the viewer stays on the CPU. Choose Retry graphics to
    run the image checks again. Clearing Render 3D hides the scene.

Programs and panels
    Worker waits for a timer event on a pipe and prints ready.
    Snapshot and Paired fill and paint forms without connecting to a display.
    Choose unused PNG names. These small examples write the paths you supply.
    Greeting presents the same form interactively. Type a name and press Enter.
    Closing that view returns control to the program.

Examples
    Cove.sdraw is an editable pixel drawing. Draw.png and Contrast.png show
    both themes. SaveAs.png shows the prompt after a conflicting save.
    Enlarged.png and Menu.png show the 200% interface. Layers.png shows the
    three editable layers in Cove-Layers.sdraw.
    Texture.png shows Cove on the cube. Harbor.png uses Slurb's software
    curves, strokes, affine transforms and gradients.
"""


def stage(work):
    root = work / "SlurbDesktop"
    examples = root / "Examples"
    examples.mkdir(parents=True)
    built = {}
    programs = {name: compile_app(package, name, root / directory, work, built)
                for package, directory, name in PROGRAMS}
    viewer = programs["viewer"]
    preview = compile_app("apps", "preview", work / "preview", work, built)
    harbor = compile_app("graphics", "harbor", work / "harbor-bin", work, built)
    page = examples / "Cove.sdraw"
    subprocess.run([preview, work / "page.ppm", examples / "Draw.png", examples / "Contrast.png", page,
                    examples / "SaveAs.png", examples / "Enlarged.png", examples / "Menu.png",
                    examples / "Layers.png", examples / "Cove-Layers.sdraw"],
                   cwd=work, timeout=45, check=True)
    subprocess.run([viewer, page, examples / "Texture.png"], cwd=work, timeout=45, check=True)
    subprocess.run([harbor], cwd=work, timeout=45, check=True)
    (work / "harbor.png").rename(examples / "Harbor.png")
    shutil.copyfile(build.ROOT / "LICENSE", root / "LICENSE")
    (root / "README.txt").write_text(guide(), encoding="utf-8")
    return root


def pack(root, name):
    # Do not inherit timestamps, owner IDs or the all-executable permissions
    # of a Windows volume mounted in Linux. Only executable targets need +x.
    files = [(p.relative_to(root.parent).as_posix(), p) for p in sorted(root.rglob("*")) if p.is_file()]
    dest = root.parent / (name + (".zip" if WINDOWS else ".tar.gz"))
    if WINDOWS:
        with zipfile.ZipFile(dest, "w") as archive:
            for relative, path in files:
                info = zipfile.ZipInfo(relative)
                info.external_attr = 0o100644 << 16
                archive.writestr(info, path.read_bytes(), compress_type=zipfile.ZIP_DEFLATED)
    else:
        with dest.open("wb") as stream, gzip.GzipFile(filename="", mode="wb", fileobj=stream, mtime=0) as gz:
            with tarfile.open(mode="w", fileobj=gz) as archive:
                for relative, path in files:
                    info = tarfile.TarInfo(relative)
                    info.size = path.stat().st_size
                    info.mode = 0o755 if path.name in EXECUTABLES else 0o644
                    with path.open("rb") as source:
                        archive.addfile(info, source)
    return dest


def verify(archive, work, native):
    # Only unpack the archive just built in our private directory. Launch
    # from an unrelated working directory so sibling library lookup matters.
    unpacked = work / "Extracted copy"
    shutil.unpack_archive(archive, unpacked)
    root = unpacked / "SlurbDesktop"
    programs = {name: root / directory / (name + build.EXE) for _, directory, name in PROGRAMS}
    viewer = programs["viewer"]
    check_panels.offline(programs["worker"], programs["snapshot"], programs["paired"])
    for name in ("draw", "coffee", "viewer"):
        exe = programs[name]
        help_text = subprocess.check_output([exe, "--help"], cwd=work, timeout=15)
        if not help_text.startswith(f"Usage  {exe.stem}".encode()):
            raise RuntimeError(f"Unexpected usage from {exe.name}")
    examples = root / "Examples"
    page = examples / "Cove.sdraw"
    # Render a second time from the extracted executable and document.
    viewed = work / "Extracted.PnG"
    subprocess.run([viewer, page, viewed], cwd=work, timeout=45, check=True)
    if viewed.read_bytes() != (examples / "Texture.png").read_bytes():
        raise ValueError("Extracted viewer changed the drawing")
    layers = examples / "Cove-Layers.sdraw"
    assert len(check_files.read_layers(layers)[2]) == 3
    layered = work / "Layered.png"
    subprocess.run([viewer, layers, layered], cwd=work, timeout=45, check=True)
    if layered.read_bytes() != viewed.read_bytes():
        raise ValueError("Compositing the editable layers changed the texture")
    for name, digest in check_files.RENDERS.items():
        w, h, rgb = (check_files.read_drawing(page)[0] if name == "Cove"
                     else check_files.read_png(examples / (name + ".png")))
        if sha256(f"P6\n{w} {h}\n255\n".encode() + rgb).hexdigest() != digest:
            raise ValueError(f"Unexpected pixels in {name}")
    if native:
        from check_bundle import two_editors
        check_panels.interactive(programs["greeting"], programs["snapshot"])
        two_editors(programs["draw"], work / "Save As")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--native", action="store_true",
                        help="test the packaged greeting form and Save As in two real Draw processes")
    args = parser.parse_args()
    if not build.SLURB.is_file():
        sys.exit("Build the compiler with build.py --compiler-only first.")
    name = f"slurb-desktop-{build.HOST}-x86_64"
    with tempfile.TemporaryDirectory(dir=build.OUT, prefix="bundle-") as temp:
        work = Path(temp)
        root = stage(work)
        archive = pack(root, name)
        verify(archive, work, args.native)
        dest = build.OUT / archive.name
        os.replace(archive, dest)
        count = sum(1 for _ in (root / "Examples").glob("*.png"))
        print(f"Verified three apps, four program examples, two drawings and {count} PNGs in {dest}")


if __name__ == "__main__":
    main()
