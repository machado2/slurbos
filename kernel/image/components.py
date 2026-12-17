"""Build relocatable, synchronous x64 SlurbOS modules from Slurb sources.

No ELF or host loader is present on the guest. Each cross-module call
uses one checked rel32 jump slot. The compiler supplies both the callable
signature and the suspension effect that the caller compiled against.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import re
import struct
import subprocess
import tempfile

import build


HEADER = struct.Struct("<4s5IHH4s32s4I")
SYMBOL = struct.Struct("<32s32s16s4I")
OS = {"Platform", "User", "Channel", "Console"}
SOURCES = build.ROOT / "programs/offline"


def ident(name):
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,30}", name):
        raise ValueError(f"unsupported SlurbOS component identifier {name!r}")
    return name.encode("ascii")


def symbol(name, args, effect, where, release, offset):
    module, function = name.split(".")
    if not re.fullmatch(r"(0|[123]{1,8})(>[235])?", args):
        raise ValueError(f"{name} requires unsupported stack16 types {args}")
    return SYMBOL.pack(ident(module), ident(function), args.encode(), effect, where, release, offset)


def checksum(data):
    # Same two transport sums as SLX1 with the ABI and records included.
    a, b = 1, 0
    for c in data[4:24] + data[28:]:
        a = (a + c) % 65521
        b = (b + a) % 65521
    return struct.pack("<HH", a, b)


def package(module, code, exports, imports, entry=None, init=None, stack=0, heap=0):
    if not code or not exports or len(exports) + len(imports) > 384:
        raise ValueError("empty module or too many contracts")
    table = b"".join(exports + imports)
    total = HEADER.size + len(table) + len(code)
    if total > 4194304:
        raise ValueError("module exceeds 4 MiB")
    header = HEADER.pack(b"SLL1" if entry is None else b"SLX2", total,
                         0xffffffff if entry is None else entry, 0xffffffff if init is None else init,
                         stack, heap, 0, 0, b"S641", ident(module), len(exports), len(imports), len(code), 0)
    data = header + table + code
    return data[:24] + checksum(data) + data[28:]


def origin(value):
    if value.startswith("shared/"):
        release = int(value[7:])
        if 1 <= release <= 2147483647:
            return 3, release
    if value in ("ordinary", "private", "system"):
        return ("ordinary", "private", "system").index(value), 0
    raise ValueError(f"unknown library origin {value!r}")


def module(source, work, *, application=False, origins=None, stack=8, heap=64, effects=()):
    work.mkdir(parents=True, exist_ok=True)
    declarations = b"".join(f"#effect {name}\n".encode("ascii") for name in effects)
    result = subprocess.run([build.SLURB], input=declarations + source.read_bytes(),
                            capture_output=True, timeout=30)
    if result.returncode:
        raise ValueError(f"{source}: {result.stderr.decode(errors='replace')}")
    code = result.stdout.decode("ascii")
    unit, = re.findall(r"^sl_header (\w+)$", code, re.M)
    if unit in OS:
        raise ValueError(f"reserved module {unit}")
    ident(unit)
    if re.search(r"^sl_(?:static|layout|native|init)\b", code, re.M):
        raise ValueError("the read-only module profile does not support writable statics or native imports")
    nodes = dict(re.findall(r"^; md function (\S+) (\d+) ", code, re.M))
    suspend = dict(re.findall(r"^; md effect (\d+) ([01])$", code, re.M))
    used = dict(re.findall(r"^sl_uses ([^,]+),([01])$", code, re.M))
    exports, imports = {}, {}
    for line in code.splitlines():
        if not line.startswith(("sl_export ", "sl_import ")):
            continue
        kind, fields = line.split(" ", 1)
        name, params, *return_type = fields.split(",")
        signature = params + (">" + return_type[0] if return_type and return_type != ["1"] else "")
        if kind == "sl_export":
            if name in exports or not name.startswith(unit + "."):
                raise ValueError(f"invalid export {name}")
            exports[name] = signature, int(suspend[nodes[name]])
        else:
            effect = int(used[name]) if name != "Console.Print" else 0
            contract = signature, effect
            if imports.setdefault(name, contract) != contract:
                raise ValueError(f"conflicting imports of {name}")
    origins = origins or {}
    modules = {key.split(".")[0] for key in imports}
    if origins.keys() - modules or origins.keys() & OS:
        raise ValueError("origin hint for an absent or protected import")
    # Place one thunk per distinct imported symbol. Keep the offset
    # directory out of the actual file. NASM resolves all local labels.
    names = [*exports, *imports]
    body = ["bits 64", "default rel", "section .text", "component_start:", code,
            "section .text", "sl_Platform.Abort: ud2"]
    for name in imports:
        body.extend([f"sl_{name}: db 0xe9", "dd 0"])
    body += ["section .offsets align=1", 'db "SOFF"']
    body += [f"dd sl_{name} - component_start" for name in names]
    asm = work / "unit.asm"
    asm.write_bytes(("\n".join(body) + "\n").encode("ascii"))
    binary = work / "unit.bin"
    build.run("nasm", "-Werror", "-f", "bin", "-I", str(build.ROOT / "compiler/mvp") + "/",
              "-DTARGET='user-x64'", "-o", binary, asm)
    image = binary.read_bytes()
    limit = len(image) - 4 * (1 + len(names))
    if limit <= 0 or image[limit:limit + 4] != b"SOFF":
        raise ValueError("missing offset directory")
    table = dict(zip(names, struct.unpack_from(f"<{len(names)}I", image, limit + 4)))
    if any(i >= limit for i in table.values()):
        raise ValueError("export or import outside module")
    for name in imports:
        if image[table[name]:table[name] + 5] != b"\xe9\0\0\0\0":
            raise ValueError(f"invalid call slot {name}")

    def function(key):
        name = unit + "." + key
        if exports.get(name) != ("0", 0):
            raise ValueError(f"expected synchronous int {name}()")
        return table[name]

    entry = function("Main") if application else None
    init = function("Init") if unit + ".Init" in exports else None
    public = [symbol(name, sig, effect, 0, 0, table[name]) for name, (sig, effect) in exports.items()]
    required = []
    for name, (sig, effect) in imports.items():
        library = name.split(".")[0]
        hint = (2, 0) if library in OS else origin(origins.get(library, "ordinary"))
        required.append(symbol(name, sig, effect, *hint, table[name]))
    return package(unit, image[:limit], public, required, entry, init,
                   stack if application else 0, heap if application else 0)


def system(kit):
    """Publish the exact immutable syscall stubs built for the guest compiler."""
    directory, _ = struct.unpack_from("<II", kit, len(kit) - 8)
    exports = {"Console": [], "User": []}
    pos = directory
    while kit[pos]:
        end = kit.index(0, pos)
        name, args = kit[pos:end].decode("ascii").split(",")
        offset, = struct.unpack_from("<I", kit, end + 1)
        if not 0 < offset < directory:
            raise ValueError(f"system call {name} outside the tool image")
        exports[name.split(".")[0]].append(symbol(name, args, 0, 0, 0, offset))
        pos = end + 5
    return {name: package(name, kit[:directory], records, []) for name, records in exports.items()}


def examples(folder):
    work = folder / "components"
    files = system((folder / "userkit.bin").read_bytes())
    apps = ("swatch", "picker", "settings", "legacy", "modern", "reject", "timeout")
    for name in (*apps, "ink", "copper", "tone", "contrast", "system", "cycle", "delayed"):
        # The delayed test module was compiled against an operation
        # allowed to suspend. Even with the same parameters this is
        # incompatible with Ink's synchronous Tone.Level contract.
        files[name] = module(SOURCES / (name + ".slurb"), work / name,
                             application=name in apps,
                             effects=["User.Yield"] if name == "delayed" else [])
    for name, hint in (("private", "private"), ("shared", "shared/12"), ("syscolor", "system")):
        files[name] = module(SOURCES / "swatch.slurb", work / name, application=True, origins={"Ink": hint})
    from desktop.guest import modules
    built = modules.palette(build.OUT / "desktop-port" / "modules")
    for name, package in built.items():
        files[name] = package.encode({}, display=bool(package.main))
    files["localpalette"] = built["Palette"].encode({"Toolkit": "private"}, display=True)
    files["syspalette"] = built["Palette"].encode({"Toolkit": "system"}, display=True)
    # A separate archive after the fixed boot program directory keeps
    # library objects out of the executable list and built-in job IDs.
    offset = 8 + 24 * len(files)
    result = b"SLCP" + struct.pack("<I", len(files))
    for name, data in files.items():
        (work / name).mkdir(parents=True, exist_ok=True)
        (work / name / "component").write_bytes(data)
        result += struct.pack("<16sII", name.encode(), offset, len(data))
        offset += len(data)
    return result + b"".join(files.values())


def main():
    parser = argparse.ArgumentParser(description="Build one SlurbOS stack16 component")
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--app", action="store_true", help="require Main and produce an executable")
    parser.add_argument("--origin", action="append", default=[], metavar="MODULE=private|system|shared/N")
    args = parser.parse_args()
    hints = dict(item.split("=", 1) for item in args.origin)
    if len(hints) != len(args.origin):
        parser.error("duplicate module hint")
    with tempfile.TemporaryDirectory(dir=build.OUT) as temp:
        data = module(args.source, Path(temp), application=args.app, origins=hints)
    args.output.write_bytes(data)


if __name__ == "__main__":
    main()
