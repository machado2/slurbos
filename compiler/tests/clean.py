"""Repeat a source-only Linux build twice with different absolute paths."""
import hashlib
import platform
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from time import monotonic

ROOT = Path(__file__).resolve().parents[2]
REPORT = ROOT / "build/verification"


def record(*args, cwd, output):
    result = subprocess.run(args, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    output.write(result.stdout)
    output.flush()
    result.check_returncode()


def check(tree, attempt):
    """Stream milestones from a long offline build and keep partial results."""
    before = monotonic()
    command = [sys.executable, "-u", "build.py", "--full-test"]
    try:
        with (REPORT / f"run-{attempt}.log").open("wb") as output, subprocess.Popen(
                command, cwd=tree, stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as child:
            for line in child.stdout:
                output.write(line)
                if line.startswith((b"Built ", b"Checked ", b"Slurb stages", b"Passed ", b"0 of ")):
                    output.flush()
                    print(f"Build {attempt}: {line.decode(errors='replace').strip()}", flush=True)
            if child.wait():
                raise subprocess.CalledProcessError(child.returncode, command)
    finally:
        elapsed = monotonic() - before
        (REPORT / f"time-{attempt}.txt").write_text(f"python3 -u build.py --full-test  {elapsed:.3f} s\n")
        for report in ("bootstrap", "incremental", "conformance", "conformance-debug"):
            path = tree / f"build/linux/{report}.txt"
            if path.is_file():
                shutil.copyfile(path, REPORT / f"{report}-{attempt}.txt")
    print(f"Clean build and tests {attempt} passed in {elapsed:.2f}s", flush=True)


def main():
    if sys.platform != "linux" or platform.machine() != "x86_64":
        sys.exit("This check requires Linux x86-64.")
    REPORT.mkdir(exist_ok=True, parents=True)
    with (REPORT / "versions.txt").open("wb") as output:
        for tool, option in (("uname", "-a"), ("nasm", "-v"), ("ld", "-v"),
                             ("objcopy", "--version"), (sys.executable, "-V")):
            record(tool, option, cwd=ROOT, output=output)

    hashes = {}
    for attempt in (1, 2):
        with tempfile.TemporaryDirectory(prefix=f"slurb-{attempt}-") as folder:
            tree = Path(folder)
            shutil.copy2(ROOT / "build.py", tree)
            shutil.copy2(ROOT / "LICENSE", tree)
            for part in ("compiler", "kernel", "programs", "language"):
                shutil.copytree(ROOT / part, tree / part,
                                ignore=shutil.ignore_patterns("build", "__pycache__", "evidence"))
            check(tree, attempt)
            host = tree / "build/linux"
            seed = tree / "compiler/bootstrap/build/linux/program.o"
            with (REPORT / f"elf-{attempt}.txt").open("wb") as output:
                record("readelf", "-hSWrs", seed, cwd=tree, output=output)
                record("readelf", "--debug-dump=frames", seed, cwd=tree, output=output)
                record("readelf", "-lW", seed.with_name("program"), cwd=tree, output=output)
                record("readelf", "-SW", host / "compiler3.o", cwd=tree, output=output)
            for path in (seed, host / "compiler2.o", host / "compiler3.o", host / "stage2", host / "stage3",
                         host / "slurb-0.1-linux-x86_64.tar.gz", host / "slurbos", host / "programs.pak",
                         tree / "build/uefi/BOOTX64.EFI", tree / "build/uefi/SlurbOS.iso"):
                name = path.relative_to(tree)
                digest = hashlib.sha256(path.read_bytes()).hexdigest()
                if hashes.setdefault(name, digest) != digest:
                    # conformance: clean
                    raise SystemExit(f"non-reproducible artifact {name}")
    (REPORT / "sha256.txt").write_text("".join(f"{v}  {k}\n" for k, v in hashes.items()))
    print(f"Seed, compiler, hosted kernel and ISO match. Evidence in {REPORT}")


if __name__ == "__main__":
    main()
