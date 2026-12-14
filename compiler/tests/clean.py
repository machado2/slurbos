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
            for part in ("compiler", "kernel", "programs", "language"):
                shutil.copytree(ROOT / part, tree / part,
                                ignore=shutil.ignore_patterns("build", "__pycache__", "evidence"))
            before = monotonic()
            with (REPORT / f"run-{attempt}.log").open("wb") as output:
                record(sys.executable, "build.py", "--test", cwd=tree, output=output)
            elapsed = monotonic() - before
            print(f"Clean build and tests {attempt} passed in {elapsed:.2f}s")
            seed = tree / "compiler/bootstrap/build/linux/program.o"
            with (REPORT / f"elf-{attempt}.txt").open("wb") as output:
                record("readelf", "-hSWrs", seed, cwd=tree, output=output)
                record("readelf", "--debug-dump=frames", seed, cwd=tree, output=output)
                record("readelf", "-lW", seed.with_name("program"), cwd=tree, output=output)
            for path in (seed, tree / "build/linux/compiler3.o", tree / "build/linux/slurbos",
                         tree / "build/uefi/SlurbOS.iso"):
                name = path.relative_to(tree)
                digest = hashlib.sha256(path.read_bytes()).hexdigest()
                if hashes.setdefault(name, digest) != digest:
                    # conformance: clean
                    raise SystemExit(f"non-reproducible artifact {name}")
    (REPORT / "sha256.txt").write_text("".join(f"{v}  {k}\n" for k, v in hashes.items()))
    print(f"Seed, compiler, hosted kernel and ISO match. Evidence in {REPORT}")


if __name__ == "__main__":
    main()
