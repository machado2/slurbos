"""Build an isolated single-CPU UEFI measurement image after a normal build."""
from hashlib import sha256
import json
from pathlib import Path
import re
import shutil
import struct
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT))

import build
from results import signature
from desktop.guest import link
from kernel.image import iso


def one(text, old, new):
    if text.count(old) != 1:
        raise ValueError(f"expected one test insertion point at {old!r}")
    return text.replace(old, new)


def instrument(name, folder):
    # Keep every hook out of ordinary builds. Fail loudly on source drift.
    source = (ROOT / "kernel/core" / f"{name}.slurb").read_text(encoding="ascii")
    if name == "processes":
        source = one(source, "import Platform.Input;", "import Response.Input;\nimport Response.Visible;")
        source = one(source, "import Queues.TakeReady;", "import Response.Select;\nimport TrialOrder.Slice;")
        source = one(source, "import Storage.Scrub;", "import TrialOrder.CheckFiles;")
        source = one(source, "{ Scrub(); }", "{ CheckFiles(); }")
        source = one(source, "Enter(chosen, 2);", "Enter(chosen, Slice());")
        source = one(source, "let chosen = TakeReady(0);", "let chosen = Select(0);")
        source = one(source, "let other = TakeReady(cpu);", "let other = Select(cpu);")
        source = one(source, "    ScreenShow(x, y, w, h);",
                     "    if (ScreenShow(x, y, w, h) == 0) { Visible(p, buffer, stride, x, y, w, h); }")
        source = one(source, "=> RunWithin(job, background, 0, 0);",
                     "=> RunWithin(job, background, 4500, 0);")
    elif name == "pager":
        source = one(source, "module Pager;", "module Pager;\nimport Response.Flags;")
        source = one(source, "let n = id <= 256 ? Pack(page, id) : 0;",
                     "let n = id <= 256 && (Flags() & 128) == 0 ? Pack(page, id) : 0;")
        source = one(source, "int Balance(int p) {", """int Balance(int p) {
    if ((Flags() & 1024) != 0 && Pressure() == 1 && SwapLimit() == 0) { return 0; }""")
    elif name == "kernel":
        source = one(source, "module Kernel;", "module Kernel;\nimport Response.Measure;")
        source = one(source, "int KernelMain() {", """int KernelMain() {
    if (Boot() != 0) { return 1; }
    return Measure();
}
int RegularBoot() {""")
    else:
        raise ValueError(name)
    path = folder / f"{name}.slurb"
    path.write_bytes(source.encode("ascii"))
    return build.module(path, name, "uefi")


def workload(folder):
    build.module(HERE / "workload.slurb", "workload", "uefi")
    source = (folder / "workload.asm").read_text(encoding="ascii")
    calls = sorted(set(re.findall(r"\b(?:User|Console|Channel)\.(\w+)", source)))
    path = folder / "workload.bin"
    build.run("nasm", "-Werror", "-f", "bin", "-I", str(ROOT / "compiler/mvp") + "/",
              "-I", str(build.PLATFORM) + "/", "-DTARGET='user-x64'", "-DENTRY=sl_Workload.Main",
              "-DSOURCE='workload.asm'", *("-DUSE_" + call for call in calls),
              "-o", path, build.PLATFORM / "x86_64/user.asm", cwd=folder)
    return path.read_bytes()


def heap_probe(folder):
    work = folder / "heap"
    work.mkdir(exist_ok=True)
    objects = [
        link.assemble(HERE / "heap.asm", work / "probe.o"),
        link.assemble(link.GUEST / "entry.asm", work / "entry.o"),
        link.assemble(ROOT / "compiler/runtime/linux.asm", work / "runtime.o", "-DENTRY=reuse_probe"),
    ]
    return link.flat_image(work, objects)


def package(base, folder):
    # Reuse two client slots only in this copy.
    # The compositor, Draw, the compiler and all their images are unchanged.
    data = bytearray((base / "programs.pak").read_bytes())
    if data[:4] != b"SLPK":
        raise ValueError("missing boot archive")
    for index, expected, image, heap in ((33, b"coffee", workload(folder), 320),
                                         (35, b"snapshot", heap_probe(folder), 4096)):
        name, start, size = struct.unpack_from("<16sII", data, 8 + index * 24)
        if name.rstrip(b"\0") != expected or not 65568 < size <= 4194304 or len(image) > size - 32:
            raise ValueError("unexpected client directory")
        data[start:start + size] = build.executable(image.ljust(size - 32, b"\0"), 8, heap)
    (folder / "programs.pak").write_bytes(data)
    for part in ("kit.bin", "userkit.bin"):
        shutil.copyfile(base / part, folder / part)


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def main():
    base = build.EFI
    folder = base.parent / "response"
    folder.mkdir(exist_ok=True)
    try:
        build.EFI = folder
        response = build.module(HERE / "timing.slurb", "timing", "uefi")
        policy = build.module(HERE / "policy.slurb", "policy", "uefi")
        storage = build.module(ROOT / "kernel/core/storage.slurb", "storage", "uefi")
        processes = instrument("processes", folder)
        kernel = instrument("kernel", folder)
        package(base, folder)
        adapter = build.assemble(build.PLATFORM / "x86_64/entry.asm", "platform", "uefi")
        pager = instrument("pager", folder)
        changed = {"processes": processes, "storage": storage, "pager": pager}
        units = [changed.get(name, base / (name + ".obj"))
                 for name in ["devices", *build.CORE[:-1], "digest"]]
        build.link(folder / "BOOTX64.EFI", [adapter, *units, response, policy, kernel], "uefi")
        image = iso.build(folder)
        paths = [base / "programs.pak", *units, response, policy, kernel, adapter, image,
                 folder / "programs.pak", HERE / "heap.asm", HERE / "workload.slurb",
                 HERE / "timing.slurb", HERE / "policy.slurb", Path(__file__)]
        data = {path.relative_to(ROOT).as_posix(): digest(path) for path in paths}
        (folder / "image.json").write_text(json.dumps(data, sort_keys=True, indent=2) + "\n",
                                           encoding="ascii")
        assembly = (build.OUT / "stage3.asm").read_bytes()
        (folder / "compiler.json").write_text(json.dumps(signature(assembly)) + "\n", encoding="ascii")
        print(image, digest(image))
    finally:
        build.EFI = base


if __name__ == "__main__":
    main()
