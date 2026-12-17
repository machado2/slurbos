"""Build guest applications and replaceable class libraries.

The compiler's own contract records are compared again by SlurbOS. The
guest never has to parse an object file, load a host DLL or run a linker
from the application directory.
"""
import argparse
from collections import defaultdict
from pathlib import Path
import re
import struct

import build
from compiler import driver, metadata as slmd
from desktop.guest import link
from kernel.image.components import checksum, ident, origin, SYMBOL
from kernel.image.objects import Group, aligned

HEADER = struct.Struct("<4sIiiIIHH4s32s10Iii")
RECORD = struct.Struct("<Ii")
PATCH = struct.Struct("<III")
RUNTIME = "Runtime"
SYSTEM = {"User", "Console", "Platform", "Channel", RUNTIME}


def table(entries):
    result = bytearray()
    for key, value in sorted(entries.items()):
        label = key.encode("ascii")
        if not 1 <= len(label) <= 65535 or not key.isprintable():
            raise ValueError(f"invalid guest record {key[:80]}")
        result += RECORD.pack(len(label), value)
        result += label
    return bytes(result)


def toolkit(work):
    return [*link.library("graphics"), *link.library("gui"), *link.ports(work),
            link.DESKTOP / "application/view.slurb", link.DESKTOP / "application/application.slurb"]


def runtime(work):
    stubs, api = link.system_calls(work, None)
    obj = link.assemble(build.ROOT / "compiler/runtime/linux.asm", work / "runtime.o", "-DENTRY=sl_loaded_main")
    entry = link.assemble(link.GUEST / "entry.asm", work / "entry.o", "-DLOADED_MODULES")
    start = link.assemble(link.GUEST / "modules.asm", work / "modules.o")
    return [start, obj, stubs, entry], api


def user_api(records):
    # The reference entry macro also publishes the asynchronous spelling
    # for the stack16 ABI. The guest profile itself runs synchronously.
    lines = []
    for line in records:
        if not line.startswith("+") or "/" in line:
            continue
        name, args = line[1:].split()
        types = args.replace("0", "")
        index = len(lines)
        lines += [f"; public {name}", f"; md function {name} {index} 1 0 " + " ".join(types),
                  f"; md signature {index} g0_{types}", f"; md effect {index} 0",
                  f"sl_reference_enter {name}"]
    return slmd.unit("slurbos", "Runtime", "\n".join(lines).encode(), records)


class Interface:
    """Compiler input only. These records are never installed on the guest."""

    def __init__(self, path):
        self.path = path
        units = driver.slmd.decode(path.read_bytes(), "slurbos")
        self.name, = {unit["package"] for unit in units.values()}
        ident(self.name)
        if self.name in SYSTEM or SYSTEM & units.keys():
            raise ValueError(f"{path}: protected package or module")
        self.offers = {}
        classes, public, records = defaultdict(list), set(), []
        for unit in units.values():
            for line in unit["contracts"]:
                if line.startswith("="):
                    name, declaration = line[1:].split()
                    classes[name].append(bytes.fromhex(declaration))
                if line.startswith(("SLM1 ", "+")):
                    records.append(line)
                if line.startswith("+"):
                    self.offers[line[1:]] = -1
            for fn in unit["functions"]:
                if fn["public"]:
                    public.add(fn["name"])
                    for symbol in fn["native"]:
                        self.offers["@" + symbol] = 0
            for data in unit["data"]:
                if data["public"]:
                    public.add(data["name"])
                    self.offers["&" + data["native"]] = 0
            for kind in unit["types"]:
                if kind["public"] and kind["kind"] == "enum":
                    self.offers["@sl_names." + kind["name"]] = 0
        self.provider = dict(classes=classes, units=units, records=records, public=public)


class Package:
    def __init__(self, name, paths, texts, objects):
        self.name = name
        self.units = []
        self.group = Group(objects)
        self.offers = {}
        self.needs = defaultdict(dict)
        self.code = "\n".join(texts)
        self.main = re.findall(r"^; handler (.+)", self.code, re.M)
        self.public = set(re.findall(r"^; public (\S+)", self.code, re.M))
        self.records = [line for path in paths for line in driver.metadata(path).decode("ascii").splitlines()]

    def describe(self, api=()):
        for line in [*self.records, *api]:
            if line.startswith("+"):
                key = line[1:]
                self.offers[key] = -1
        for symbol, (part, _) in self.group.symbols.items():
            if self.name != RUNTIME:
                value = re.sub(r"^sl_(?:ref\.|async\.|names\.)?", "", symbol)
                if value not in self.public and not symbol.startswith("sl_names."):
                    continue
            if not symbol.startswith("sl_"):
                continue
            section = "&" if part.name in (".data", ".bss") else "@"
            self.offers[section + symbol] = 0

    def bind(self, contracts, symbols):
        # One sorted table per dependency. Include all shape, layout and
        # effect records associated with each imported public declaration.
        for line in self.records:
            if not line.startswith("-"):
                continue
            key = line[1:]
            provider = contracts[key]
            if provider is self:
                continue
            name = key.partition(" ")[0].partition("/")[0]
            for related in provider.related[name]:
                self.needs[provider.name][related] = -1
        for symbol in sorted(self.group.imports):
            if symbol not in symbols:
                raise ValueError(f"{self.name}: no public SlurbOS provider of {symbol}")
            package, key = symbols[symbol]
            self.needs[package][key] = 0
        if self.name != RUNTIME:
            # Every application has one protected allocator, exception
            # dispatcher and set of OS call stubs, even a trivial Main.
            self.needs[RUNTIME]["!stack16-x64-1"] = -1
        calls = []
        for _, records in sorted(self.needs.items()):
            for key in sorted(records):
                if key[0] in "&@":
                    records[key] = len(calls)
                    calls.append(key[1:])
        self.group.layout(calls)
        for key in self.offers:
            if key[0] in "&@":
                self.offers[key] = self.group.location(key[1:])[1]

    def encode(self, origins, *, display=False):
        group = self.group
        exports = table(self.offers)
        metadata = bytearray(exports)
        for dep, records in sorted(self.needs.items()):
            data = table(records)
            where, release = origin("system" if dep == RUNTIME else origins.get(dep, "ordinary"))
            metadata += SYMBOL.pack(ident(dep), b"ABI", b"0", 0, where, release, len(data))
            metadata += data
        for patch in group.patches:
            metadata += PATCH.pack(*patch)
        offset = aligned(HEADER.size + len(metadata))
        size = offset + len(group.payload)
        if len(self.needs) > 15 or size > 4194304:
            raise ValueError(f"{self.name}: module exceeds guest limits")
        entry = init = migrate = handler = -1
        if self.main:
            symbol, = self.main
            entry = group.function("sl_" + symbol.split()[0])
            if any(line == f"+{self.name}.Import 0" for line in self.records):
                migrate = group.function(f"sl_{self.name}.Import")
            if "sl_unhandled_handler" in group.symbols:
                handler = group.location("sl_unhandled_handler")[1]
        elif self.name == RUNTIME:
            entry = group.function("guest_entry")
        if "sl_initialize" in group.symbols:
            init = group.function("sl_initialize")
        header = HEADER.pack(b"SLX3" if self.main else b"SLL2", size, entry, init,
                             16 if self.main else 0, 24576 if self.main else 0, 0, 0, b"S642", ident(self.name),
                             len(self.needs), len(exports), len(group.patches), offset, group.code_size,
                             len(group.payload) - group.code_size, group.state_size,
                             group.trace, group.trace_size, int(display), migrate, handler)
        result = (header + metadata).ljust(offset, b"\0") + group.payload
        return result[:24] + checksum(result) + result[28:]


def packages(work, app, libraries, *, interfaces=(), as_library=None):
    """Build one complete set. Replacing a library does not relink clients."""
    work.mkdir(parents=True, exist_ok=True)
    supplied = [Interface(path) for path in interfaces]
    if as_library:
        if as_library in libraries:
            raise ValueError(f"duplicate library {as_library}")
        libraries = {**libraries, as_library: app}
        app = []
    for name in libraries:
        ident(name)
    known = {item.name for item in supplied}
    if known & libraries.keys() or len(known) != len(supplied):
        raise ValueError("duplicate library")
    paths = {file: name for name, files in libraries.items() for file in files}
    if len(paths) != sum(map(len, libraries.values())) or set(app) & set(paths) or SYSTEM & libraries.keys():
        raise ValueError("invalid source ownership or reserved library name")
    sources = driver.module_units([*paths, *app])
    cache = work.parent / "cache"
    providers = [item.provider for item in supplied]
    outputs = driver.translate_all(sources, *driver.records(sources, providers), cache)
    modules, texts, handlers = defaultdict(list), defaultdict(list), []
    for source, output in zip(sources, outputs, strict=True):
        code = output.decode("ascii")
        module = re.search(r"^sl_header (\w+)", code, re.M)[1]
        package, = {paths.get(file) for file in source.files}
        entries = re.findall(r"^; handler (.+)", code, re.M)
        if any(module in item["units"] for item in providers):
            raise ValueError(f"duplicate module {module}")
        if module in SYSTEM or (package and (entries or "\nsl_unhandled " in code)):
            raise ValueError(f"{module}: reserved module or library entry")
        handlers.extend(entries)
        asm = work / f"{module}.asm"
        asm.write_bytes(output)
        obj = driver.cached_object(cache, asm, asm.with_suffix(".o"), "-DAPPLICATION",
                                   backend=link.assemble, target=link.ABI)
        modules[package].append(obj)
        texts[package].append(code)
    if not as_library and (len(handlers) != 1 or not re.fullmatch(r"\w+\.Main 1", handlers[0])):
        raise ValueError(f"expected one [OnUnhandled] int Main(), found {handlers}")
    application = None if as_library else handlers[0].split(".")[0]
    if application in libraries or application in known:
        raise ValueError(f"{application}: app and library have the same name")
    objects, api = runtime(work)
    extras = [api, *((item.path, item.provider["records"]) for item in supplied)]
    build.contracts([objects[1], *(obj for group in modules.values() for obj in group)], link.ABI, extras)
    core = Package(RUNTIME, [objects[1]], [], objects)
    core.offers["!stack16-x64-1"] = -1
    api_unit = user_api(api[1])
    core.describe(api_unit["contracts"])
    built = {RUNTIME: core}
    for key, inputs in modules.items():
        name = key or application
        binaries = list(inputs)
        units, inits = {}, []
        for code in texts[key]:
            module = re.search(r"^sl_header (\w+)", code, re.M)[1]
            units[module] = set(re.findall(r"^sl_import (\w+)\.", code, re.M))
            inits.extend(re.findall(r"^; init (\w+)", code, re.M))
        if inits:
            src = work / f"startup-{name}.asm"
            body = driver.startup_source(driver.ordered(inits, units), custom=True)
            src.write_text(body.replace("sl_startup", "sl_initialize"), "ascii")
            binaries.append(link.assemble(src, src.with_suffix(".o")))
        built[name] = Package(name, inputs, texts[key], binaries)
        for obj, code in zip(inputs, texts[key], strict=True):
            lines = driver.metadata(obj).decode("ascii").splitlines()
            built[name].units.append(slmd.unit("slurbos", name, code.encode("ascii"), lines))
    # Match the full contracts that the Windows and Linux driver checks,
    # including nested field layouts, effects, loan origins and transfers.
    slmd.bind([unit for package in built.values() for unit in package.units],
              [api_unit, *(unit for provider in providers for unit in provider["units"].values())])
    for package in built.values():
        if package is not core:
            package.records = [line for unit in package.units for line in unit["contracts"]]
            package.describe()
    contracts, symbols = {}, {}
    for package in [*built.values(), *supplied]:
        package.related = defaultdict(list)
        for key in package.offers:
            if key[0] in "&@":
                symbols[key[1:]] = package.name, key
            else:
                package.related[key.partition(" ")[0].partition("/")[0]].append(key)
                contracts[key] = package
    for package in built.values():
        package.bind(contracts, symbols)
    return built


def palette(work):
    source = link.DESKTOP / "examples/palette"
    return packages(work, [source / "palette.slurb"], {
        "Toolkit": toolkit(work), "Swatches": [source / "swatches.slurb"]})


def write(directory, built, origins, display):
    needed = {dep for package in built.values() for dep in package.needs if dep != RUNTIME}
    if origins.keys() - needed:
        raise ValueError("unknown library name")
    directory.mkdir(parents=True, exist_ok=True)
    for name, module in built.items():
        if name == RUNTIME:
            continue  # A system-only service with a fixed ABI.
        if not module.main:
            interface = b"".join(slmd.encode(unit, "slurbos") for unit in module.units)
            (directory / (name + ".slmd")).write_bytes(interface)
        binary = module.encode(origins, display=display and bool(module.main))
        (directory / name).write_bytes(binary)
        print(f"{name} {len(binary)} bytes")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("source", type=Path, nargs="*")
    parser.add_argument("--make-library", metavar="NAME", help="build only a class library and its interface")
    parser.add_argument("--use", metavar="FILE.slmd", type=Path, action="append", default=[],
                        help="compile against a library's published interface")
    parser.add_argument("--library", metavar="NAME=SOURCE", action="append", default=[])
    parser.add_argument("--origin", metavar="NAME=POLICY", action="append", default=[])
    parser.add_argument("--console", action="store_true", help="omit the display declaration and toolkit")
    args = parser.parse_args()
    work = build.OUT / "desktop-port" / "modules"
    if args.source:
        libraries = defaultdict(list)
        if not args.console and not args.make_library and not args.use:
            libraries["Toolkit"] = toolkit(work)
        for item in args.library:
            name, path = item.split("=", 1)
            libraries[name].append(Path(path))
        built = packages(work, args.source, libraries, interfaces=args.use, as_library=args.make_library)
    elif not (args.library or args.console or args.make_library or args.use):
        built = palette(work)
    else:
        parser.error("provide the application source")
    write(args.directory, built, dict(item.split("=", 1) for item in args.origin), not args.console)


if __name__ == "__main__":
    main()
