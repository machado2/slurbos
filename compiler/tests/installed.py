"""Check a trusted Slurb release archive in a fresh directory off the source tree."""
import argparse
from hashlib import sha256
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory

WINDOWS = sys.platform == "win32"
HOST = "windows" if WINDOWS else "linux"
EXE = ".exe" if WINDOWS else ""
LIBRARY = "coords.dll" if WINDOWS else "libcoords.so"
NAME = f"slurb-0.1-{HOST}-x86_64"
DEFAULT = Path(__file__).resolve().parents[2] / "build" / HOST / (NAME + ".tar.gz")


def run(folder, *args, status=0):
    result = subprocess.run(args, cwd=folder, capture_output=True, timeout=90)
    if result.returncode != status:
        raise AssertionError((args, result.returncode, result.stdout, result.stderr))
    return result


def examples(home, driver):
    version = run(home, driver, "--version").stdout.decode().strip()
    assert version == f"Slurb 0.1 ({HOST}-x86_64)"
    print(version)
    source = "compiler/examples/inventory.slurb"
    output = home / "compiler/examples/build/slurb" / ("inventory" + EXE)
    run(home, driver, "check", source)
    assert not output.exists()
    run(home, driver, "test", "compiler/examples/recovery.slurb")
    run(home, driver, "build", "--debug", source)
    assert run(home, output).stdout == b""
    assert b"DW_TAG_subprogram" in run(home, "objdump", "--dwarf=info", output).stdout
    run(home, driver, "build", "--release", source)
    assert run(home, output).stdout == b""
    assert b".debug_line" not in run(home, "objdump", "-h", output).stdout
    print("Examples passed in check, test, debug and release modes.")


def replacements(work, home, driver):
    # The original client must observe the same fields with a compatible
    # replacement. An incompatible replacement must not run its initializer.
    provider = work / "coords"
    consumer = work / "old client"
    for folder in provider, consumer:
        folder.mkdir()
    (provider / "slurb.toml").write_text(
        '[package]\nname="coords"\nversion="1"\n[[target]]\nname="coords"\nkind="dll"\nsources=["pair.slurb"]\n')
    (consumer / "slurb.toml").write_text(
        '[package]\nname="app"\nversion="1"\n[dependencies]\ncoords={path="../coords",target="coords"}\n'
        '[[target]]\nname="app"\nkind="exe"\nsources=["main.slurb"]\nentry="App.Main"\n')
    (consumer / "main.slurb").write_text(
        'module App; import Coords.Pair;\n[OnUnhandled(Std.ReportUnhandled)]\n'
        'int Main() { let p = Pair(11, 22); Print($"{p.Left} {p.Right}\\n"); return 0; }\n')
    text = ('module Coords;\nstatic let Init: int = Ready();\n'
            'int Ready() { File.WriteText("initialized", "ok"); return 1; }\n'
            'public class Pair { public int Left; public int Right;\n'
            '    public Pair(int a, int b) { Left = a; Right = b; } }\n')
    source = provider / "pair.slurb"
    source.write_text(text)
    run(consumer, driver, "build")
    image = consumer / "build/slurb" / ("app" + EXE)
    library = image.parent / LIBRARY
    old = work / ("original-" + LIBRARY)
    shutil.copyfile(library, old)
    marker = consumer / "initialized"

    def accepted():
        result = run(consumer, image)
        assert result.stdout == b"11 22\n" and marker.read_bytes() == b"ok"
        marker.unlink()

    accepted()
    for label, replacement, status in (
            ("Unused export", text + "public int Extra() => 9;\n", 0),
            ("Reordered fields", text.replace("Left; public int Right;", "Right; public int Left;"), 1)):
        source.write_text(replacement)
        run(provider, driver, "build")
        new = provider / "build/slurb" / LIBRARY
        report = run(work, sys.executable, home / "compiler/tools/abi.py", old, new, status=status)
        print(f"\n{label}\n" + report.stdout.decode().rstrip())
        shutil.copyfile(new, library)
        if status == 0:
            assert b"verdict  compatible" in report.stdout
            accepted()
            print("The original client printed 11 22.")
        else:
            assert b"verdict  incompatible" in report.stdout
            rejected = run(consumer, image, status=1)
            assert b"incompatible provider" in rejected.stderr and not rejected.stdout and not marker.exists()
            run(consumer, driver, "build")
            accepted()
            print("The original client rejected the provider before initialization. The rebuilt client printed 11 22.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", nargs="?", default=DEFAULT, type=Path)
    archive = parser.parse_args().archive.resolve()
    print(f"{sha256(archive.read_bytes()).hexdigest()}  {archive.name}")
    with TemporaryDirectory(prefix="Slurb installation ") as directory:
        work = Path(directory)
        with tarfile.open(archive) as package:
            package.extractall(work, filter="data")
        home = work / NAME
        assert (home / "README.md").is_file() and (home / "LICENSE").is_file()
        driver = home / ("bin/slurb.cmd" if WINDOWS else "bin/slurb")
        examples(home, driver)
        replacements(work, home, driver)


if __name__ == "__main__":
    main()
