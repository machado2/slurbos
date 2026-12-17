"""Bootstrap the Slurb compiler and build SlurbOS for the local host and x64 UEFI."""
import argparse
from hashlib import sha256
import os
from pathlib import Path
import platform
import re
import struct
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from time import perf_counter

sys.dont_write_bytecode = True
from compiler.bootstrap import build as seed

ROOT = Path(__file__).resolve().parent
HOST = "windows" if seed.WINDOWS else "linux"
OUT = ROOT / "build" / HOST
EFI = ROOT / "build" / "uefi"
COMPILER = ROOT / "compiler/mvp/compiler.slurb"
PLATFORM = ROOT / "kernel/platform"
EXE = seed.EXE
SLURB = OUT / ("slurb" + EXE if seed.WINDOWS else "stage3")
SHELL = OUT / ("slurbos" + EXE)
# The boot volume in program order: name, entry (None for a machine-code
# probe), and the most stack and heap pages the program may come to hold.
PROGRAMS = (("hello", "Hello.Main", 4, 0), ("crash", None, 1, 0), ("malformed", None, 1, 0),
            ("guard", None, 16, 0), ("digest", "Digest.Compute", 4, 0), ("ping", "Ping.Main", 4, 0),
            ("adder", "Adder.Main", 4, 0), ("spin", "Spin.Main", 4, 0), ("wave", "Wave.Main", 4, 0),
            ("reader", "Reader.Main", 4, 0), ("keep", None, 1, 0), ("grow", "Grower.Main", 4, 2048),
            ("deep", "Deep.Main", 16, 0), ("counter", "Counter.Main", 4, 0),
            ("caller", "Caller.Main", 4, 0), ("transfer", "Transfer.Main", 4, 0),
            ("memcheck", "MemCheck.Main", 8, 128), ("waitcheck", "WaitCheck.Main", 4, 0),
            ("bank", "LedgerWorker.Main", 4, 0),
            ("shell", "Shell.Main", 16, 192), ("upper", "Upper.Main", 4, 0),
            ("iocheck", "IoCheck.Main", 4, 4), ("picture", "Picture.Main", 4, 800),
            ("paint", "Paint.Main", 4, 800), ("ticker", "Ticker.Main", 4, 0),
            ("form", "Form.Main", 4, 800), ("compositor", "Compositor.Main", 8, 4096),
            ("formwindow", "Form.Window", 4, 400), ("tally", "Tally.Window", 4, 300),
            ("layers", "Layers.Main", 4, 900), ("wincheck", "WinCheck.Main", 8, 320),
            ("sketch", "Sketch.Main", 8, 1152))
# Programs that start at another entry of a program's source.
SOURCES = {"formwindow": "form"}
# Programs built with the toolkit in programs/toolkit, and its font.
TOOLKIT = ("form", "compositor", "tally", "layers", "wincheck", "sketch")
CORE = ["console", "breaks", "memory", "virtual", "pager", "views", "storage", "components", "libraries", "applications", "access", "seals", "accounts", "vault", "settings", "releases", "portable", "loader", "waits", "queues", "processes", "jobs", "broker", "recovery", "preferences", "tty", "channel", "ledger", "assembler", "tools", "session", "startup", "kernel"]
HOSTED = ("ping", "adder", "spin", "wave", "reader", "grow", "deep", "counter", "caller", "transfer", "memcheck", "waitcheck", "bank", "shell", "upper", "iocheck", "picture", "paint", "ticker", "form", "compositor", "tally", "layers", "wincheck", "sketch")


# A quick check must finish within this many seconds. Longer ones belong
# to the full tier, which runs only on request.
QUICK_LIMIT = 30
# The hosted checks of the quick tier, by function of kernel/tests/hosted.py.
QUICK_HOSTED = ("graphics_sessions", "system_sessions", "application_sessions", "offline_applications", "window_service", "split_workspace", "desktop_session",
                "drawing", "interactive_slurb", "native_tools", "terminal", "firmware", "seals", "saved_accounts", "startup", "damaged_volume")


def run(*args, **options):
    return subprocess.run(args, check=True, **options)


def assemble(source, name, target=HOST, *defines):
    output = (EFI if target == "uefi" else OUT) / (name + (".o" if target == "linux" else ".obj"))
    folders = [seed.ROOT / "src", ROOT / "compiler/mvp", PLATFORM, source.parent, output.parent]
    run("nasm", "-Werror", "--reproducible", "-f", "elf64" if target == "linux" else "win64",
        *["-I" + str(folder) + "/" for folder in folders],
        "-DTARGET=" + "'" + target + "-x64'", *defines, "-o", output, source.name, cwd=source.parent)
    return output


def contracts(objects, target, extra=()):
    # Check every import against exactly one provider. Extra metadata comes
    # from Slurb libraries as (path, record lines).
    providers = {}
    imports = []
    header = ("SLM1 " + target + "-x64 stack16 i32 b32 str64 sync ").encode()
    sources = []
    for obj in objects:
        section = obj.with_suffix(".slmeta")
        run("objcopy", "-O", "binary", "-j", ".slmeta", obj, section)
        sources.append((obj, section.read_bytes().rstrip(b"\0")))
    sources += [(path, "\n".join(records).encode()) for path, records in extra]
    for obj, data in sources:
        if not data.startswith(header):
            raise ValueError(f"{obj}: incompatible Slurb ABI or target, expected {target}")
        module = None
        for record in data.splitlines():
            if record.startswith(b"SLM1 "):
                if not record.startswith(header):
                    raise ValueError(f"{obj}: incompatible Slurb ABI or target, expected {target}")
                module = record[len(header):].decode("ascii")
                if not module or " " in module:
                    raise ValueError(f"{obj}: invalid module")
                continue
            entry = record.decode("ascii")
            if entry.startswith("="):
                continue                    # a public class declaration
            name, signature = entry[1:].split()
            if entry[0] == "-":
                imports.append((obj, name, signature))
            elif entry[0] != "+" or not name.startswith(module + ".") or name in providers:
                raise ValueError(f"{obj}: invalid or duplicate provider for {name}")
            else:
                providers[name] = signature
    for obj, name, expected in imports:
        if providers.get(name) != expected:
            raise ValueError(f"{obj}: {name} expects {expected}, got {providers.get(name)}")


def link(output, objects, target=HOST, validate=True):
    if validate:
        contracts(objects, target)
    args = ["ld", "-o", output, "-Map", output.with_suffix(".map")]
    if target == "uefi":
        args += ["-mi386pep", "-e", "efi_main", "--subsystem", "10",
                 "--image-base", "0x400000", "--enable-reloc-section", "--disable-auto-import",
                 "--no-insert-timestamp", "--dynamicbase", "--high-entropy-va", "--nxcompat", "-s"]
    else:
        args += ["-e", "_start"]
        if target == "windows":
            args += ["--subsystem", "console", "--no-insert-timestamp"]
            objects = [*objects, *(seed.OUT / (name + ".a") for name in ("kernel32", "user32", "gdi32"))]
    run(*args, *objects)


def translate(compiler, source, asm):
    result = subprocess.run([compiler], input=source.read_bytes(), capture_output=True, timeout=30)
    if result.returncode:
        sys.exit(f"{source}:{result.stderr.decode(errors='replace')} (exit {result.returncode})")
    asm.write_bytes(result.stdout)
    return asm


def refresh_driver():
    """The Linux package driver can change without a compiler stage changing."""
    if HOST == "linux":
        driver = OUT / "slurb"
        content = (ROOT / "compiler/driver.py").read_bytes().replace(b"\r\n", b"\n")
        if not driver.exists() or driver.read_bytes() != content:
            temporary = OUT / "slurb.tmp"
            temporary.write_bytes(content)
            temporary.chmod(0o755)
            temporary.replace(driver)
        elif not os.access(driver, os.X_OK):
            driver.chmod(0o755)


def bootstrap(test, reuse=False):
    began = perf_counter()
    run(sys.executable, seed.ROOT / "build.py", *(["--test"] if test else []))
    bridge = assemble(seed.ROOT / "src/seed.asm", "bridge", HOST, "-DBRIDGE")
    stage0 = OUT / ("stage0" + EXE)
    seed.link(stage0, [bridge], shell=True)
    runtime = assemble(PLATFORM / HOST / "entry.asm", "driver", HOST, "-DCOMPILER")
    # The stages depend only on the bridge, the driver and the compiler
    # source. A quick build keeps the last stages while those are the same.
    key = sha256()
    for path in (bridge, runtime, *sorted((ROOT / "compiler/mvp").iterdir())):
        if path.is_file():
            key.update(path.name.encode() + b"\0" + path.read_bytes())
    stamp = OUT / "stages.sha256"
    if reuse and SLURB.is_file() and stamp.is_file() and stamp.read_text() == key.hexdigest():
        refresh_driver()
        print(f"Slurb stages unchanged ({HOST}).", flush=True)
        return
    stamp.unlink(missing_ok=True)
    timings = [("seed", stage0, perf_counter() - began)]
    previous = None
    for i in (1, 2, 3):
        began = perf_counter()
        asm = OUT / f"stage{i}.asm"
        if i == 1:
            run(stage0, "emit", COMPILER, asm)
        else:
            translate(previous, COMPILER, asm)
        canonical = OUT / "compiler.asm"
        canonical.write_bytes(asm.read_bytes())
        obj = assemble(canonical, f"compiler{i}")
        previous = SLURB if i == 3 else OUT / (f"stage{i}" + EXE)
        link(previous, [runtime, obj], validate=i > 1)
        timings.append((f"stage{i}", previous, perf_counter() - began))
    if (OUT / "stage2.asm").read_bytes() != (OUT / "stage3.asm").read_bytes():
        sys.exit("compiler bootstrap did not converge")
    if (OUT / ("compiler2" + seed.OBJ)).read_bytes() != (OUT / ("compiler3" + seed.OBJ)).read_bytes():
        sys.exit("compiler objects did not converge")
    refresh_driver()
    if test:
        cpu = platform.processor() or platform.machine()
        if HOST == "linux" and Path("/proc/cpuinfo").exists():
            cpu = next((line.partition(":")[2].strip() for line in Path("/proc/cpuinfo").read_text().splitlines()
                        if line.startswith("model name")), cpu)
        report = [f"Slurb 0.1 {HOST}-x64, {platform.system()} {platform.release()}",
                  f"{cpu}, {os.cpu_count()} logical processors", f"Python {platform.python_version()}"]
        for tool in (["nasm", "-v"], ["ld", "-v"]):
            report.append(subprocess.check_output(tool, text=True).splitlines()[0])
        report += [f"compiler source {sha256(COMPILER.read_bytes()).hexdigest()}",
                   "# stage wall-seconds executable-sha256 object-sha256"]
        for name, image, seconds in timings:
            obj = bridge if name == "seed" else OUT / ("compiler" + name[-1] + seed.OBJ)
            report.append(f"{name} {seconds:.3f} {sha256(image.read_bytes()).hexdigest()} "
                          f"{sha256(obj.read_bytes()).hexdigest()}")
        (OUT / "bootstrap.txt").write_bytes(("\n".join(report) + "\n").encode("utf-8"))
    # conformance: stages
    stamp.write_text(key.hexdigest())
    print(f"Slurb stages 2 and 3 agree ({HOST}).", flush=True)


def font():
    """The toolkit's font as the string it reads: two hex digits for each
    of the sixteen rows of each printable ASCII character, the leftmost
    pixel in the high bit. See programs/toolkit/font.txt."""
    glyphs, code = {}, None
    for line in (ROOT / "programs/toolkit/font.txt").read_text(encoding="ascii").splitlines():
        if line.startswith(";"):
            continue
        if line.startswith("="):
            code = int(line.split()[1])
            glyphs[code] = []
            continue
        if code is None or len(line) > 8 or not set(line) <= set("#."):
            raise ValueError(f"font: bad row {line!r}")
        glyphs[code].append(sum(128 >> i for i, c in enumerate(line) if c == "#"))
    if sorted(glyphs) != list(range(32, 127)) or any(len(rows) != 13 for rows in glyphs.values()):
        raise ValueError("font: every printable character needs thirteen rows")
    return "".join(f"{row:02x}" for c in range(32, 127) for row in [0, 0, *glyphs[c], 0])


def module(source, name, target):
    folder = EFI if target == "uefi" else OUT
    # The freestanding linker accepts a single Slurb unit per program, so
    # the parts of a program go into one file with their imports first.
    parts = []
    if name in ("shell", "compositor", "sketch"):
        parts = sorted((source.parent / name).glob("*.slurb"))
    if name == "sketch":
        parts.append(ROOT / "desktop/shared/brush.slurb")
    if name in TOOLKIT:
        parts += sorted((ROOT / "programs/toolkit").glob("*.slurb"))
    if parts:
        lines = [line for part in [source, *parts] for line in part.read_text(encoding="ascii").split("\n")]
        if name in TOOLKIT:
            lines.append(f'string UiFont() => "{font()}";')
        imports = list(dict.fromkeys(line for line in lines if line.startswith("import ")))
        rest = [line for line in lines if not line.startswith(("import ", "module "))]
        source = folder / (name + ".slurb")
        source.write_bytes("\n".join([lines[0], *imports, *rest, ""]).encode("ascii"))
    return assemble(translate(SLURB, source, folder / (name + ".asm")), name, target)


def executable(image, stack, heap):
    """A flat image behind the header the kernel's loader checks: the
    magic, the total length, the entry, the image length, the page limits,
    two 16-bit sums over all of that and the image, and a reserved word."""
    if not 0 < len(image) <= 4194304 - 32:
        raise ValueError("SLX image and header must fit a 4 MiB file")
    fields = struct.pack("<5I", 32 + len(image), 0, len(image), stack, heap)
    a, b = 1, 0
    for byte in fields + image:
        a = (a + byte) % 65521
        b = (b + a) % 65521
    return b"SLX1" + fields + struct.pack("<HHI", a, b, 0) + image


def native_compiler():
    """Build one position-independent compiler image shared by both kernels."""
    adapter = PLATFORM / "x86_64/compiler.asm"
    source = OUT / "stage3.asm"
    # The flat adapter holds its private workspace base in r12 across
    # generated calls. Reject an incompatible backend before boot.
    if re.search(rb"\br12(?:b|w|d)?\b", source.read_bytes()):
        raise ValueError("the compiler image requires r12 for its workspace")
    cache = OUT / "compiler.bin"
    stamp = cache.with_suffix(".sha256")
    digest = sha256()
    for path in (source, adapter, ROOT / "compiler/mvp/profile.inc", seed.ROOT / "src/decimal.inc",
                 seed.ROOT / "src/diagnostic.inc"):
        digest.update(path.read_bytes())
    if not cache.exists() or not stamp.exists() or stamp.read_text() != digest.hexdigest():
        temporary = cache.with_suffix(".tmp")
        run("nasm", "-Werror", "-f", "bin", "-I", str(ROOT / "compiler/mvp") + "/",
            "-I", str(seed.ROOT / "src") + "/", "-I", str(OUT) + "/",
            "-DTARGET='user-x64'", "-o", temporary, adapter)
        temporary.replace(cache)
        stamp.write_text(digest.hexdigest(), encoding="ascii")
    return cache.read_bytes()


def volume(folder):
    """Assemble every program as a flat image for the process address space
    and pack the executables, with a directory of names, into the boot
    volume the kernel embeds."""
    native = PLATFORM / "x86_64"
    run("nasm", "-Werror", "-f", "bin", "-DTOOLKIT", "-I", str(seed.ROOT / "src") + "/",
        "-o", folder / "kit.bin", native / "compiler.asm")
    run("nasm", "-Werror", "-f", "bin", "-DTOOLKIT", "-I", str(PLATFORM) + "/",
        "-o", folder / "userkit.bin", native / "user.asm")
    files = []
    for name, entry, stack, heap in PROGRAMS:
        binary = folder / (name + ".bin")
        if entry:
            # An image carries the stubs of the calls its module makes.
            unit = SOURCES.get(name, name)
            source = (folder / (unit + ".asm")).read_text(encoding="ascii")
            calls = sorted(set(re.findall(r"\b(?:User|Console|Channel)\.(\w+)", source)))
            run("nasm", "-Werror", "-f", "bin", "-I", str(ROOT / "compiler/mvp") + "/",
                "-I", str(PLATFORM) + "/", "-DTARGET='user-x64'", "-DENTRY=sl_" + entry, f"-DSOURCE='{unit}.asm'",
                *("-DUSE_" + call for call in calls), "-o", binary, native / "user.asm", cwd=folder)
        else:
            run("nasm", "-Werror", "-f", "bin", "-DPROBE=" + name, "-o", binary, native / "probes.asm",
                cwd=folder)
        files.append((name.encode("ascii"), executable(binary.read_bytes(), stack, heap)))
    finish_volume(folder, files)


def finish_volume(folder, files):
    if folder == EFI:
        # The guest runs this checked multi-module image directly. Hosted
        # kernels only run their linked twins. Their desktop clients have
        # separate native launchers.
        from desktop.guest import link
        for name, image in link.guest_apps(OUT / "desktop-port"):
            files.append((name, executable(image, 16, 24576)))
    # The compiler is the same program on both targets. The hosted
    # adapter has an immutable twin and never executes bytes from disk.
    files.append((b"slc", executable(native_compiler(), 16, 0)))
    offset = 8 + 24 * len(files)
    directory = b"SLPK" + struct.pack("<I", len(files))
    for name, data in files:
        directory += name.ljust(16, b"\0") + struct.pack("<2I", offset, len(data))
        offset += len(data)
    from kernel.image import components
    (folder / "programs.pak").write_bytes(directory + b"".join(data for name, data in files) + components.examples(folder))


def hosted_order():
    """Link order shared by the normal and diagnostic hosted adapters."""
    return ["platform", CORE[0], "hostproc", *HOSTED, "twinend", *CORE[1:-1], "digest", CORE[-1], "hello"]


def system(target):
    guest = target == "uefi"
    adapter = PLATFORM / ("x86_64" if guest else target) / "entry.asm"
    # User programs. Every kernel embeds them as executables in its boot
    # volume and loads them the same way. The guest runs what it loaded in
    # ring 3. A host has no such boundary: it links each program too and
    # runs that twin as a coroutine, except the machine-code probes, which
    # only a fault can stop.
    programs = {name: module(ROOT / "programs" / (name + ".slurb"), name, target)
                for name, entry, stack, heap in PROGRAMS if entry and name not in SOURCES}
    volume(EFI if guest else OUT)
    # Hosted order: platform, console, the core with its process support,
    # the shell and last the greeting, which link tests replace.
    objects = [assemble(adapter, "platform", target)]
    if guest:
        objects.append(module(adapter.parent / "devices.slurb", "devices", target))
    objects += [module(ROOT / "kernel/core" / (name + ".slurb"), name, target) for name in CORE]
    objects.insert(-1, programs["digest"])
    if not guest:
        units = {obj.stem: obj for obj in objects}
        units.update(programs)
        for unit in ("hostproc", "twinend"):
            units[unit] = assemble(PLATFORM / (unit + ".asm"), unit, target)
        objects = [units[name] for name in hosted_order()]
    output = EFI / "BOOTX64.EFI" if guest else SHELL
    link(output, objects, target)
    return objects


def quick_tests():
    from desktop import quick
    with tempfile.TemporaryDirectory(dir=OUT, prefix="desktop-") as stage:
        desktop = list(quick.commands(Path(stage)))
        quick_checks(desktop)


def quick_checks(desktop):
    """Run the quick tier: independent checks in parallel, each in its own
    process and each stopped as a failure after QUICK_LIMIT seconds."""
    from compiler.tests import regressions
    checks = [(f"hosted {name}", [sys.executable, ROOT / "build.py", "--check", name]) for name in QUICK_HOSTED]
    checks += desktop
    checks += [(f"regressions {probe.__name__}",
                [sys.executable, ROOT / "compiler/tests/regressions.py", probe.__name__])
               for probe in regressions.PROBES if probe.__name__ not in regressions.SLOW]

    def check(item):
        name, command = item
        began = perf_counter()
        try:
            result = subprocess.run(command, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                    timeout=QUICK_LIMIT)
            problem = None if result.returncode == 0 else result.stdout.decode(errors="replace")
        except subprocess.TimeoutExpired:
            problem = f"took longer than {QUICK_LIMIT} s; make it faster or move it to --full-test\n"
        return name, perf_counter() - began, problem

    began = perf_counter()
    failed = []
    # Each check can launch several tools. At six concurrent builds, compiler
    # probes repeatedly hit QUICK_LIMIT on the 12-thread development host.
    workers = min(3, max(1, (os.cpu_count() or 2) // 2))
    with ThreadPoolExecutor(workers) as pool:
        for name, seconds, problem in pool.map(check, checks):
            print(f"{'FAIL' if problem else 'ok  '} {seconds:5.1f} s  {name}", flush=True)
            if problem:
                failed.append(name)
                # Windows test consoles may use a legacy code page.
                # Preserve a failure even if it contains non-native text.
                encoding = sys.stdout.encoding or "utf-8"
                print(problem.rstrip()[-4000:].encode(encoding, "backslashreplace").decode(encoding), flush=True)
    print(f"{len(checks) - len(failed)} of {len(checks)} quick checks passed in "
          f"{perf_counter() - began:.0f} s. --full-test runs every check.", flush=True)
    if failed:
        sys.exit(1)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--test", action="store_true",
                        help="quick checks of the hosted build, each under 30 seconds")
    parser.add_argument("--full-test", action="store_true",
                        help="every check, the stages rebuilt from the seed and the ISO")
    parser.add_argument("--host-only", action="store_true")
    parser.add_argument("--compiler-only", action="store_true")
    parser.add_argument("--check", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.check:
        from kernel.tests import hosted
        getattr(hosted, args.check)()
        return
    OUT.mkdir(parents=True, exist_ok=True)
    if args.test and not args.full_test:
        bootstrap(True, reuse=True)
        if args.compiler_only:
            return
        system(HOST)
        print(SHELL, sha256(SHELL.read_bytes()).hexdigest(), flush=True)
        quick_tests()
        return
    args.test = args.full_test
    bootstrap(args.test)
    if args.test:
        from compiler.tests import edition
        edition.test()
        from compiler.tools import package
        archive = package.archive(OUT)
        print(archive, sha256(archive.read_bytes()).hexdigest(), flush=True)
    if args.compiler_only:
        return
    objects = system(HOST)
    print(SHELL, sha256(SHELL.read_bytes()).hexdigest())
    if args.test:
        from kernel.tests import hosted
        hosted.test(objects)
        for package in ("graphics", "gui", "keyboard", "desk", "apps", "scene", "vulkan", "viewer"):
            run(sys.executable, ROOT / "compiler/driver.py", "test", ROOT / "desktop" / package)
        for suite in ("storage", "preview", "lifetime", "panels", "native", "presentation"):
            run(sys.executable, ROOT / "desktop/tests.py", suite)
        run(sys.executable, ROOT / "desktop/check_guides.py")
        run(sys.executable, ROOT / "compiler/tests/regressions.py", cwd=ROOT)
    if not args.host_only:
        from kernel.image import iso
        EFI.mkdir(parents=True, exist_ok=True)
        system("uefi")
        image = iso.build(EFI)
        print(image, sha256(image.read_bytes()).hexdigest())


if __name__ == "__main__":
    main()
