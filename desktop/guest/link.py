"""Link a synchronous Slurb desktop application for the SLX process loader.

Both hosts use ELF objects as link inputs. Only the linked text and the
initial bytes of writable state enter the SLX file. A PE or ELF container
is an intermediate used by the host binutils, never a guest dependency.
"""
import re

import build
from compiler import driver

DESKTOP = build.ROOT / "desktop"
GUEST = DESKTOP / "guest"
ABI = "slurbos-app"


def assemble(source, obj, *options):
    includes = [build.ROOT / "compiler/mvp", build.seed.ROOT / "src",
                build.ROOT / "compiler/runtime", build.PLATFORM]
    build.run("nasm", "-Werror", "--reproducible", "-f", "elf64",
              *["-I" + str(folder) + "/" for folder in includes],
              "-DSLURBOS", f"-DTARGET='{ABI}-x64'", *options, "-o", obj, source)
    return obj


def library(name):
    target, = driver.targets(DESKTOP / name, name, False)
    return target[1]


def system_calls(work, used):
    # Read the ABI of the very same stubs the on-guest linker uses.
    adapter = build.PLATFORM / "x86_64/user.asm"
    signatures = dict(re.findall(r'db "User\.(\w+),(\d+)",0', adapter.read_text("ascii")))
    lines = ['%include "profile.inc"', "%define CALLS_ONLY"]
    wrappers = []
    records = [f"SLM1 {ABI}-x64 stack16 i32 b32 str64 sync User"]
    for name in sorted(signatures if used is None else used):
        if name not in signatures:
            raise ValueError(f"unknown SlurbOS call User.{name}")
        lines += [f"%define USE_{name}", f"global sl_User.{name}"]
        # Ordinary imports use checked reference calls. The kernel stubs
        # read a private 16-byte slot per value and return int in eax.
        args = signatures[name].replace("0", "")
        wrappers.append(f"sl_reference_enter User.{name}")
        for i, kind in enumerate(args):
            value = {"1": "eax", "3": "rax"}[kind]
            wrappers += [f"mov rax,[rbx+{i * 8}]", f"mov {value},[rax]", "push rax", "push rax"]
        wrappers += [f"call sl_User.{name}", f"add rsp,{16 * len(args)}", "sl_reference_leave 4"]
        records += [f"+User.{name} {signatures[name]}", f"+User.{name}/effect 0"]
    source = work / "calls.asm"
    source.write_text("\n".join([*lines, '%include "x86_64/user.asm"', *wrappers, ""]), "ascii")
    return assemble(source, work / "calls.o"), (adapter, records)


def application(work, app, entry, *, display=False):
    cache = work / "cache"
    work = work / entry.split(".")[0]
    work.mkdir(parents=True, exist_ok=True)
    sources = driver.module_units([*library("graphics"), *library("gui"), *app])
    outputs = driver.translate_all(sources, *driver.records(sources, []), cache)
    units, inits, calls, objects, entries = {}, [], set(), [], []
    handler = False
    for output in outputs:
        code = output.decode("ascii")
        module = re.search(r"^sl_header (\w+)", code, re.M)[1]
        units[module] = set(re.findall(r"^sl_import (\w+)\.", code, re.M))
        calls.update(re.findall(r"^sl_import User\.(\w+),", code, re.M))
        inits.extend(re.findall(r"^; init (\w+)", code, re.M))
        entries.extend(re.findall(r"^; handler (.+)", code, re.M))
        handler |= "\nsl_unhandled " in code
        source = work / f"{module}.asm"
        source.write_bytes(output)
        objects.append(driver.cached_object(cache, source, source.with_suffix(".o"),
                                            "-DAPPLICATION", backend=assemble, target=ABI))
    if entries not in ([entry + " 1"], [entry + " 1 args"]):
        raise ValueError(f"expected a single int entry {entry}, got {entries}")
    args = ["-DMAIN_ARGS"] if entries[0].endswith(" args") else []
    runtime = assemble(build.ROOT / "compiler/runtime/linux.asm", work / "runtime.o", "-DENTRY=sl_" + entry, *args)
    stubs, api = system_calls(work, calls)
    build.contracts([*objects, runtime], ABI, [api])
    startup = work / "startup.asm"
    startup.write_text(driver.startup_source(driver.ordered(inits, units), custom=handler), "ascii")
    flags = ["-DDESKTOP_ENTRY"] if display else []
    objects += [runtime, stubs, assemble(startup, work / "startup.o"),
                assemble(GUEST / "entry.asm", work / "entry.o", *flags)]
    image = flat_image(work, objects)
    if display and not image.startswith(b"\xeb\x06SLUI\x01\x00"):
        raise ValueError("missing SlurbOS desktop entry")
    if not 65536 < len(image) <= 4194272:
        raise ValueError("desktop application must fit the large SLX image area")
    return image


def flat_image(work, objects):
    """Link guest objects and extract their initialized bytes for the SLX loader."""
    output = work / "program"
    options = (["-mi386pep", "--image-base", "0x8000000000", "--disable-reloc-section", "--no-insert-timestamp"]
               if build.seed.WINDOWS else ["-melf_x86_64", "--build-id=none"])
    build.run("ld", *options, "-Map", work / "program.map", "-T", GUEST / "program.ld",
              "-e", "guest_entry", "-o", output, *objects)

    def section(name):
        dest = work / f"{name}.bin"
        build.run("objcopy", "-O", "binary", "-j", "." + name, output, dest)
        return dest.read_bytes()

    return section("text") + section("data")


def ports(work, *, keyboard=False):
    work.mkdir(parents=True, exist_ok=True)
    extra = []
    for name in ("state", "window"):
        part = work / f"{name}.slurb"
        part.write_bytes(b"module Port;\n" + (build.ROOT / f"programs/toolkit/{name}.slurb").read_bytes())
        extra.append(part)
    keymap = DESKTOP / "keyboard"
    adapter = GUEST / ("keys-raw.slurb" if keyboard else "keys.slurb")
    return [DESKTOP / "native/host.slurb", GUEST / "port.slurb", *extra, adapter,
            keymap / "catalog.slurb", keymap / "map.slurb", DESKTOP / "desk/index.slurb",
            DESKTOP / "desk/reader.slurb", GUEST / "access.slurb"]


def studio(work):
    shared = [DESKTOP / "apps" / (name + ".slurb") for name in
              ("state", "picture", "book", "files", "actions", "tools", "dock", "symbols", "art", "appearance", "client", "prompt", "session")]
    return application(work, [*ports(work), *shared, DESKTOP / "shared/brush.slurb",
                              DESKTOP / "desk/text.slurb", GUEST / "selection.slurb",
                              GUEST / "commit.slurb", GUEST / "storage.slurb", GUEST / "mail.slurb",
                              GUEST / "writer.slurb", GUEST / "preview.slurb",
                              GUEST / "studio.slurb"], "Studio.Main", display=True)


def desk(work):
    shared = [DESKTOP / "desk" / (name + ".slurb")
              for name in ("text", "page", "editor", "restore", "directory", "browser", "terminal",
                           "buffer", "commands", "ex", "workspace", "screen", "profile", "settings")]
    return application(work, [*ports(work), *shared, GUEST / "commit.slurb",
                              GUEST / "drafts.slurb", GUEST / "configure.slurb", GUEST / "modal.slurb",
                              GUEST / "terminal.slurb", GUEST / "desk.slurb"], "Desk.Main")


def guest_apps(work):
    adapters = ports(work)
    yield b"studio", studio(work)
    yield b"coffee", application(work, [*adapters, DESKTOP / "apps/forms.slurb",
                                        DESKTOP / "application/view.slurb", DESKTOP / "application/application.slurb",
                                        DESKTOP / "apps/coffee.slurb", GUEST / "coffee.slurb"], "RunForms.Main", display=True)
    viewer = [DESKTOP / "viewer" / (name + ".slurb") for name in ("box", "view", "controls", "interactive")]
    yield b"viewer", application(work, [*library("scene"), *adapters, *viewer, GUEST / "preview.slurb",
                                         GUEST / "viewer.slurb"], "Viewer.Main", display=True)
    # Deliberately link no display adapter or window protocol.
    yield b"snapshot", application(work, [DESKTOP / "examples/greeting.slurb", GUEST / "commit.slurb",
                                          GUEST / "snapshot.slurb"], "Greeting.Main")
    keymap = DESKTOP / "keyboard"
    yield b"keyboard", application(work, [*ports(work, keyboard=True), keymap / "diagram.slurb",
                                          keymap / "chooser.slurb", GUEST / "keyboard.slurb"], "Keyboard.Main")
    yield b"desk", desk(work)
