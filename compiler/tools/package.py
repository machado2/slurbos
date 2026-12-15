"""Collect the built toolchain into one installable archive.

    python compiler/tools/package.py [DIRECTORY]

Run it after build.py. It writes slurb-0.1-<host>-x86_64.tar.gz into
DIRECTORY, by default build/<host>, and prints the archive's path and
SHA-256. The archive unpacks to one folder that holds the self-hosted
compiler, the driver in bin, the runtime and profile sources the driver
assembles for each program, and the examples. The folder works from any
place: bin/slurb on Linux, or python bin/slurb.py on Windows, takes the
same commands as the driver in the source tree. A machine that uses it
needs Python 3.11, NASM and GNU binutils on the path, as the build does.
The same inputs give the same archive.
"""
import gzip
from hashlib import sha256
import io
from pathlib import Path
import sys
import tarfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.dont_write_bytecode = True
import build

NAME = f"slurb-0.1-{build.HOST}-x86_64"
# The driver imports the build script for its paths and its contract check.
SOURCES = ["LICENSE", "build.py", "compiler/bootstrap/build.py", "compiler/driver.py", "compiler/metadata.py",
           "compiler/mvp/profile.inc", "compiler/dwarf.py",
           "language/docs/specification.md", "language/docs/language.md", "language/docs/compiler.md"]
FOLDERS = [("compiler/runtime", "*.asm"), ("compiler/runtime", "*.inc"), ("compiler/bootstrap/src", "*.inc"),
           ("compiler/examples", "*.slurb"), ("compiler/tools", "abi.py")]


def members():
    """Pairs of the path inside the archive and the file it comes from."""
    files = [(path, ROOT / path) for path in SOURCES]
    for folder, pattern in FOLDERS:
        files += [(f"{folder}/{path.name}", path) for path in sorted((ROOT / folder).glob(pattern))]
    compiler = build.SLURB
    files.append((compiler.relative_to(ROOT).as_posix(), compiler))
    files.append(("README.md", ROOT / "compiler/tools/INSTALL.md"))
    files.append(("bin/slurb.py" if build.seed.WINDOWS else "bin/slurb", ROOT / "compiler/driver.py"))
    if build.seed.WINDOWS:
        files.append(("bin/slurb.cmd", ROOT / "compiler/tools/slurb.cmd"))
    return sorted(files)


def archive(folder):
    data = io.BytesIO()
    with tarfile.open(fileobj=data, mode="w", format=tarfile.PAX_FORMAT) as tar:
        for name, source in members():
            content = source.read_bytes()
            if name == "LICENSE" or source.suffix in (".py", ".inc", ".asm", ".slurb", ".md"):
                content = content.replace(b"\r\n", b"\n")
            if name == "README.md":
                # The installation guide moves from compiler/tools to the archive root.
                content = content.replace(b"](../../", b"](")
            if source.suffix == ".cmd":
                content = content.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
            info = tarfile.TarInfo(f"{NAME}/{name}")
            info.size = len(content)
            info.mode = 0o755 if name.startswith(("bin/", "build/")) else 0o644
            tar.addfile(info, io.BytesIO(content))
    path = folder / (NAME + ".tar.gz")
    folder.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as stream:
        # No name or time in the header: the archive depends on its content only.
        with gzip.GzipFile(filename="", mode="wb", fileobj=stream, mtime=0) as packed:
            packed.write(data.getvalue())
    return path


def main():
    if not build.SLURB.exists():
        sys.exit("package: build the compiler first with build.py")
    path = archive(Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else build.OUT)
    sys.stdout.buffer.write(f"{path} {sha256(path.read_bytes()).hexdigest()}\n".encode())


if __name__ == "__main__":
    main()
