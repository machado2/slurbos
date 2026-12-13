"""Bootstrap the Slurb compiler and build SlurbOS for the local host and x64 UEFI."""
import argparse
from hashlib import sha256
from pathlib import Path
import subprocess
import sys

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
            objects = [*objects, seed.OUT / "kernel32.a"]
    run(*args, *objects)


def translate(compiler, source, asm):
    result = subprocess.run([compiler], input=source.read_bytes(), capture_output=True, timeout=30)
    if result.returncode:
        sys.exit(f"{source}:{result.stderr.decode(errors='replace')} (exit {result.returncode})")
    asm.write_bytes(result.stdout)
    return asm


def bootstrap(test):
    run(sys.executable, seed.ROOT / "build.py", *(["--test"] if test else []))
    bridge = assemble(seed.ROOT / "src/seed.asm", "bridge", HOST, "-DBRIDGE")
    stage0 = OUT / ("stage0" + EXE)
    seed.link(stage0, [bridge], shell=True)
    runtime = assemble(PLATFORM / HOST / "entry.asm", "driver", HOST, "-DCOMPILER")
    previous = None
    for i in (1, 2, 3):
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
    if (OUT / "stage2.asm").read_bytes() != (OUT / "stage3.asm").read_bytes():
        sys.exit("compiler bootstrap did not converge")
    if (OUT / ("compiler2" + seed.OBJ)).read_bytes() != (OUT / ("compiler3" + seed.OBJ)).read_bytes():
        sys.exit("compiler objects did not converge")
    if HOST == "linux":
        driver = OUT / "slurb"
        driver.write_bytes((ROOT / "compiler/driver.py").read_bytes().replace(b"\r\n", b"\n"))
        driver.chmod(0o755)
    print(f"Slurb stages 2 and 3 agree ({HOST}).", flush=True)


def module(source, name, target):
    folder = EFI if target == "uefi" else OUT
    return assemble(translate(SLURB, source, folder / (name + ".asm")), name, target)


def system(target):
    guest = target == "uefi"
    adapter = PLATFORM / ("x86_64" if guest else target) / "entry.asm"
    hello = module(ROOT / "programs/hello.slurb", "hello", target)
    digest = module(ROOT / "programs/digest.slurb", "digest", target)
    if guest:
        for image, options in (("hello", []), ("digest", ["-DSERVICE"])):
            binary = EFI / (image + ".bin")
            run("nasm", "-Werror", "-f", "bin", "-I", str(ROOT / "compiler/mvp") + "/",
                "-DTARGET='user-x64'", *options, "-o", binary, adapter.parent / "user.asm", cwd=EFI)
            if binary.stat().st_size > 4096:
                raise ValueError(f"isolated {image} exceeds its code page")
    objects = [assemble(adapter, "platform", target)]
    if guest:
        objects.append(module(adapter.parent / "devices.slurb", "devices", target))
    for name in ("console", "memory", "storage", "processes", "channel", "ledger", "kernel"):
        objects.append(module(ROOT / "kernel/core" / (name + ".slurb"), name, target))
    objects.insert(-1, digest)
    objects.append(hello)
    output = EFI / "BOOTX64.EFI" if guest else SHELL
    link(output, objects, target)
    return objects


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--test", action="store_true")
    parser.add_argument("--host-only", action="store_true")
    parser.add_argument("--compiler-only", action="store_true")
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    bootstrap(args.test)
    if args.test:
        from compiler.tests import edition
        edition.test()
    if args.compiler_only:
        return
    objects = system(HOST)
    print(SHELL, sha256(SHELL.read_bytes()).hexdigest())
    if args.test:
        from kernel.tests import hosted
        hosted.test(objects)
    if not args.host_only:
        from kernel.image import iso
        EFI.mkdir(parents=True, exist_ok=True)
        system("uefi")
        image = iso.build(EFI)
        print(image, sha256(image.read_bytes()).hexdigest())


if __name__ == "__main__":
    main()
