#!/usr/bin/env python3
"""Driver for the self-hosted compiler, NASM, the checked linker and Slurb libraries.

Linux targets are ELF executables and shared objects. Windows targets are
PE executables and DLLs, with the same metadata, checks and startup order."""
import argparse
from functools import lru_cache
import hashlib
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

# The repository root, from the installed copy in build/<host> or the source.
ROOT = next(folder for folder in Path(__file__).resolve().parents if (folder / "compiler/mvp").is_dir())
sys.path.insert(0, str(ROOT))
sys.dont_write_bytecode = True
import build
from compiler import metadata as slmd
from compiler.dwarf import DebugImage

WINDOWS = build.seed.WINDOWS
PROFILE = "windows-app" if WINDOWS else "linux-app"
# The section of a library image that holds its metadata. A PE section name
# of more than eight bytes would need the string table.
PROVIDED = ".slprov" if WINDOWS else ".slprovider"
RUNTIME = "slurbrt.dll"
KERNEL32 = ["LoadLibraryExA", "GetProcAddress", "ExitProcess", "ExitThread", "GetStdHandle", "WriteFile", "ReadFile", "CreateFileW", "CloseHandle",
            "GetLastError", "VirtualAlloc", "VirtualFree", "VirtualProtect", "VirtualQuery", "CreateThread",
            "ResumeThread", "GetCurrentThreadId", "SwitchToThread", "TlsAlloc", "TlsGetValue", "TlsSetValue",
            "GetProcessHeap", "HeapAlloc", "HeapFree", "QueryPerformanceCounter", "QueryPerformanceFrequency",
            "MultiByteToWideChar", "WideCharToMultiByte", "GetCommandLineW", "GetEnvironmentVariableA",
            "GetConsoleMode", "SetConsoleOutputCP"]
KERNELBASE = ["WaitOnAddress", "WakeByAddressSingle", "WakeByAddressAll"]


def library_file(name):
    return f"{name}.dll" if WINDOWS else f"lib{name}.so"


def library_name(file):
    return file[:-4] if WINDOWS else file[3:-3]


def linux_library(name):
    # Match the x86-64 glibc loader used for native entries. Runtime-only
    # distributions can lack the unversioned libc.so and libm.so scripts.
    if name in ("c", "m", "X11"):
        return f"-l:lib{name}.so.6"
    return f"-l{name}"


def manifest(path):
    try:
        import tomllib
    except ImportError:
        raise ValueError("package builds require Python 3.11 or newer")
    with (path / "slurb.toml").open("rb") as stream:
        package = tomllib.load(stream)
    if not package["package"]["name"] or not package["package"]["version"]:
        raise ValueError("package name and version are required")
    return package


def targets(path, selected, testing, package=None):
    if path.is_file() and path.suffix == ".slurb":
        if selected:
            raise ValueError("--target requires a package")
        yield path.stem, [path], None, "exe", ["c"]
        return
    if package is None:
        package = manifest(path)
    seen = set()
    for target in package["target"]:
        name = target["name"]
        if not re.fullmatch(r"[A-Za-z0-9_-]+", name) or name in seen:
            raise ValueError(f"invalid or duplicate target {name!r}")
        seen.add(name)
        kind = target["kind"]
        if kind not in ("exe", "test", "dll"):
            raise ValueError(f"{name}: unsupported target kind {kind}")
        if "windowed" in target and (kind != "exe" or not isinstance(target["windowed"], bool)):
            raise ValueError(f"{name}: expected windowed to be a boolean on an executable target")
        if kind == "dll" and "entry" in target:
            raise ValueError(f"{name}: a shared library omits entry")
        if selected and name != selected:
            continue
        if testing and kind != "test":
            continue
        # Add the host adapter to the shared sources before dependency
        # scanning. The unused adapter never enters the symbol table.
        platforms = target.get("platform", {})
        if not isinstance(platforms, dict) or platforms.keys() - {"windows", "linux"}:
            raise ValueError(f"{name}: expected windows or linux platform")
        host = "windows" if WINDOWS else "linux"
        sources, native = [], []
        for platform, part in [("", target), *platforms.items()]:
            if platform and (not isinstance(part, dict) or part.keys() - {"native", "sources"}):
                raise ValueError(f"{name}: expected platform sources and native libraries")
            paths = part.get("sources", [])
            if not isinstance(paths, list) or not all(
                    isinstance(p, str) and Path(p).suffix == ".slurb" for p in paths):
                raise ValueError(f"{name}: expected .slurb sources")
            libs = part.get("native", [])
            if not isinstance(libs, list) or not all(
                    isinstance(lib, str) and re.fullmatch(r"[A-Za-z0-9_.+-]+", lib) for lib in libs):
                raise ValueError(f"{name}: expected native library names")
            if not platform or platform == host:
                sources.extend(path / p for p in paths)
                native.extend(libs)
        if not sources:
            raise ValueError(f"{name}: expected source paths")
        yield name, sources, target.get("entry"), kind, native


def dependencies(path, directory, stage, built_targets, chain=(), closure=None, debug=False):
    # Build each local dependency's shared library target, after that
    # package's own dependencies, and place the whole graph beside the
    # package's binaries, where they load it from. Returns the libraries of
    # the direct dependencies: a package imports only from those.
    if not path.is_dir():
        return []
    package = manifest(path)
    name = package["package"]["name"]
    if name in chain:
        raise ValueError(f"dependency cycle through package {name}")
    closure = {} if closure is None else closure
    identities = {name: path}
    libraries = {}
    for key, spec in package.get("dependencies", {}).items():
        if not isinstance(spec, dict) or set(spec) - {"load"} != {"path", "target"}:
            raise ValueError(f"dependency {key}: expected path and target")
        mode = spec.get("load", "startup")
        if mode not in ("startup", "lazy"):
            raise ValueError(f"dependency {key}: load must be startup or lazy")
        root = (path / spec["path"]).resolve()
        other = manifest(root)
        identity = other["package"]["name"]
        if identity != key:
            raise ValueError(f"dependency {key}: the package at {spec['path']} is {identity!r}")
        if identity in identities:
            raise ValueError(f"conflicting providers of package {identity}")
        identities[identity] = root
        chosen = list(targets(root, spec["target"], False))
        if len(chosen) != 1 or chosen[0][3] != "dll":
            raise ValueError(f"dependency {key}: {spec['target']!r} is not a shared library target")
        target, sources, _, _, native = chosen[0]
        library = library_file(target)
        if (root, target) not in built_targets:
            built = Path(tempfile.mkdtemp(dir=stage))
            inner = {}
            needed = dependencies(root, built, stage, built_targets, chain + (name,), inner, debug)
            compile_target(target, sources, None, built, "dll", "dll", needed, native,
                           root / "build/slurb/.cache", identity, debug)
            inner[library] = (identity, built / library)
            built_targets[root, target] = inner
        inner = built_targets[root, target]
        if library in libraries:
            raise ValueError(f"two dependencies provide {library}")
        libraries[library] = mode
        for file, (owner, origin) in inner.items():
            # One file name names one package target in the whole graph.
            known = closure.setdefault(file, (owner, origin))
            if known[1] != origin:
                raise ValueError(f"packages {known[0]} and {owner} both provide {file}")
    directory.mkdir(parents=True, exist_ok=True)
    for file, (_, origin) in closure.items():
        temporary = directory / (file + ".tmp")
        temporary.write_bytes(origin.read_bytes())
        os.replace(temporary, directory / file)
    return libraries


class Unit:
    """The files of one module, compiled together. Each file keeps its module
    statement and imports; diagnostics name the file a line came from."""

    def __init__(self, files, inputs):
        self.files = files
        self.name = files[0].name
        # All passes, diagnostics and line programs must use the bytes
        # the module scanner saw, even if an editor saves during a build.
        self.parts = [inputs[file] for file in files]
        if len(files) == 1:
            self.text = self.parts[0]
        else:
            parts = []
            for index, text in enumerate(self.parts):
                if index and text.startswith(b"\xef\xbb\xbf"):
                    text = text[3:]
                parts.append(text if text.endswith(b"\n") else text + b"\n")
            self.text = b"".join(parts)

    def __str__(self):
        return str(self.files[0])

    def read_bytes(self):
        return self.text

    def locate(self, message):
        # The primary diagnostic and related declarations can come from
        # different files. Use the scanner's newline rules for every site.
        return "\n".join(self._location(line) for line in message.split("\n"))

    def _location(self, message):
        match = re.match(r"(\d+):(\d+):", message)
        if not match:
            return f"{self}:{message}"
        line = int(match.group(1))
        for file, text in zip(self.files, self.parts):
            count = (text.count(b"\n") + text.count(b"\r") - text.count(b"\r\n")
                     + int(not text.endswith((b"\n", b"\r"))))
            if line <= count or file is self.files[-1]:
                return f"{file}:{line}{message[len(match.group(1)):]}"
            line -= count


def module_units(sources):
    """Group the listed files by the module each declares, in listing order."""
    inputs = {source: source.read_bytes() for source in sources}
    if len(sources) == 1:
        return [Unit(sources, inputs)]
    modules = {}
    for source in sources:
        result = subprocess.run([build.SLURB], input=b"#texts\n" + inputs[source], capture_output=True)
        if result.returncode:
            raise ValueError(Unit([source], inputs).locate(result.stderr.decode(errors="replace").strip()))
        module = result.stdout.decode("ascii").splitlines()[0].split()[1]
        modules.setdefault(module, []).append(source)
    return [Unit(files, inputs) for files in modules.values()]


def compile_target(name, sources, entry, directory, action, kind="exe", libraries=(), native=(), cache=None,
                   package=None, debug=False, windowed=False, quick_assembly=False):
    # Direct dependency file names and their startup or first-use policy.
    # Never publish partial binaries. Classify the entry and imports using
    # compiler records, not by scanning comments or strings in user source.
    directory.mkdir(parents=True, exist_ok=True)
    cache = cache or directory / ".cache"
    shared = kind == "dll"
    with tempfile.TemporaryDirectory(dir=directory, prefix=".slurb-") as temp:
        work = Path(temp)
        objects = []
        entries = {}
        handlers = []
        public = set()
        imports = []
        natives = set()
        exported = set()
        inits = []
        layouts = set()
        slots = set()
        units = {}
        providers = []
        for filename in libraries:
            provider = load_provider(directory / filename, work)
            provider["lazy"] = isinstance(libraries, dict) and libraries[filename] == "lazy"
            providers.append(provider)
        sources = module_units(sources)
        prefix, effects, loans, transfers, imports_of = records(sources, providers)
        outputs = translate_all(sources, prefix, effects, loans, transfers, imports_of, cache)
        debug_image = DebugImage(WINDOWS) if debug else None
        for index, source in enumerate(sources):
            asm = work / f"unit{index}.asm"
            code = deferred_references(outputs[index], providers)
            asm.write_bytes(debug_image.annotate(source, code) if debug_image else code)
            module = None
            for line in outputs[index].decode("ascii").splitlines():
                if line.startswith("sl_header "):
                    module = line.split()[1]
                    units.setdefault(module, set())
                if line.startswith(("sl_import ", "sl_startasync ")) and module:
                    units[module].add(line.split()[1].split(".")[0])
                if line.startswith("; handler "):
                    symbol, *entry_kind = line.split()[2:]
                    if symbol in entries:
                        raise ValueError(f"{source}: duplicate handler {symbol}")
                    entries[symbol] = entry_kind
                if line.startswith("sl_unhandled "):
                    handlers.append(line.split()[1])
                if line.startswith("; public "):
                    public.add(line.split()[2])
                if line.startswith("sl_import "):
                    imports.append((source, line[10:].split(",")[0]))
                if line.startswith(("sl_bind ", "sl_startasync ")):
                    imports.append((source, line.split()[1].split(",")[0]))
                if line.startswith("; init "):
                    inits.append(line.split()[2])
                if line.startswith("sl_layout -"):
                    layouts.add(line[11:].split(",")[0])
                if line.startswith("; native "):
                    natives.add(line.split()[2])
                if line.startswith("; native-export "):
                    exported.add(line.split()[2])
                if line.startswith("sl_dataref "):
                    slots.add(line.split(",")[1])
                if line.startswith("sl_nameref "):
                    slots.add("sl_names." + line.split(",")[1])
                if line.startswith("sl_nametable "):
                    exported.add("sl_names." + line.split()[1])
                if line.startswith("sl_reference_enter "):
                    exported.update(entry + line.split()[1] for entry in ("sl_ref.", "sl_async."))
            defines = ["-DAPPLICATION"] + (["-DSHARED"] if shared else [])
            if quick_assembly:
                # Keep the private check build out of NASM's repeated
                # branch-shortening passes. Options enter the object key.
                defines.append("-O1")
            objects.append(cached_object(cache, asm, work / f"unit{index}.o", *defines))
        own = set(public)
        for provider in providers:
            if public & provider["public"]:
                raise ValueError(f"{provider['file']}: duplicate public identity")
            if set(units) & set(provider["headers"]):
                raise ValueError(f"{provider['file']}: duplicate module identity")
            public |= provider["public"]
        # Load only the libraries this target imports from.
        used = {symbol for _, symbol in imports}
        providers = [provider for provider in providers if provider["public"] & used
                     or any(c.partition(".")[0] in provider["headers"] for c in layouts)]
        if shared:
            if entries:
                raise ValueError(f"{name}: a library cannot select Main")
        elif len(entries) != 1 or (entry is not None and entry not in entries):
            raise ValueError(f"{name}: expected one [OnUnhandled(Std.ReportUnhandled)] on {entry or 'Main'}")
        for source, symbol in imports:
            if symbol != "Console.Print" and symbol not in public:
                raise ValueError(f"{source}: missing or private provider for {symbol}")
        # The entry's result type and whether it takes the program arguments.
        symbol, entry_kind = next(iter(entries.items())) if entries else ("Platform.Abort", ["1"])
        if WINDOWS:
            runtime = cached_object(cache, ROOT / "compiler/runtime/windows.asm", work / "runtime.o")
        else:
            runtime = cached_object(cache, ROOT / "compiler/runtime/linux.asm", work / "runtime.o",
                                    "-DENTRY=sl_" + symbol, *(["-DVOID_MAIN"] if entry_kind[0] == "5" else []),
                                    *(["-DMAIN_ARGS"] if "args" in entry_kind else []))
        build.contracts(objects + [runtime], PROFILE,
                        [(provider["path"], provider["records"]) for provider in providers])
        # The linker has checked the compact projection extracted by
        # build.contracts. Retain the complete aligned unit in the image.
        typed = [slmd.unit(build.HOST, package or name, assembly,
                           metadata(obj).decode("ascii").splitlines())
                 for obj, assembly in zip(objects, outputs)]
        slmd.bind(typed, [unit for provider in providers for unit in provider["units"].values()])
        for obj, record in zip(objects, typed):
            obj.with_suffix(".slmeta").write_bytes(("\n".join(record["contracts"]) + "\n").encode("ascii"))
            payload = obj.with_suffix(".slmd")
            payload.write_bytes(slmd.encode(record, build.HOST))
            build.run("objcopy", "--update-section", f".slmeta={payload}",
                      "--set-section-alignment", ".slmeta=8", obj)
        order = ordered(inits, units)
        if natives and not native:
            raise ValueError(f"{name}: native functions need native libraries in the target")
        foreign = [linux_library(lib) for lib in native] if natives and not WINDOWS else []
        delayed = [provider for provider in providers if provider["lazy"]]
        if delayed:
            if shared:
                raise ValueError("lazy dependencies require an executable or test target")
            objects.append(deferred_object(work, delayed, imports, layouts, objects))
        eager = [provider for provider in providers if not provider["lazy"]]
        if WINDOWS:
            foreign = native_imports(cache, work, system_libraries(name, native), natives) if natives else []
            # Storage and name tables of this image's own modules are
            # reached through address slots defined with the image.
            remote = {module for provider in providers for module in provider["headers"]}
            local = sorted(slot for slot in slots if slot.split(".")[1 if slot.startswith("sl_names.") else 0]
                           .removeprefix("sl_") not in remote)
            return windows_target(name, objects, own, order, directory, work, action, foreign, exported,
                                  providers, imports, layouts, shared, runtime, local, symbol, entry_kind,
                                  bool(handlers), cache, windowed)
        if shared:
            return library(name, objects, own, order, directory, work, action, foreign, exported,
                           providers, imports, layouts)
        objects.append(runtime_object(runtime, work))
        objects.append(startup(work, order, eager, imports, layouts, bool(handlers)))
        if action == "check":
            return 0
        image = work / "program"
        links = ["-z", "noexecstack", "--eh-frame-hdr", "-o", image, "-e", "_start"]
        if providers:
            # The system loader maps the providers. The runtime checks them
            # before running any Slurb code in them.
            links += ["--export-dynamic", "-dynamic-linker", "/lib64/ld-linux-x86-64.so.2",
                      "-rpath", "$ORIGIN", "-rpath-link", directory, "-L", directory]
        elif foreign or exported:
            # Native libraries are bound by the system loader. The runtime
            # does not initialize libc beyond what the loader runs.
            links += ["-dynamic-linker", "/lib64/ld-linux-x86-64.so.2"]
        if exported:
            links += [f"--export-dynamic-symbol={symbol}" for symbol in sorted(exported)]
        if delayed:
            links += ["-z", "now", "-z", "origin"]
            foreign += [linux_library("c")]
        build.run("ld", *links, *objects, *(f"-l{provider['name']}" for provider in eager), *foreign)
        destination = directory / name
        os.replace(image, destination)
        if action == "test":
            return subprocess.run([destination]).returncode
        return 0


def deferred_references(assembly, providers):
    """Calls and address-taken functions can use a trampoline. A variable
    or error name needs the actual address, even on its first use."""
    by_module = {module: provider["name"] for provider in providers if provider["lazy"]
                 for module in provider["headers"]}
    if not by_module:
        return assembly

    def reference(match):
        kind, reg, symbol = match.groups()
        if kind == "nameref":
            symbol = "sl_names." + symbol
        module = symbol.removeprefix("sl_names.").removeprefix("sl_").partition(".")[0]
        if module not in by_module:
            return match[0]
        gate = "sl_demand." + by_module[module]
        return (f"extern {gate}, __imp_{symbol}\ncall {gate}\n"
                f"mov {reg},[rel __imp_{symbol}]")

    return re.sub(r"^sl_(dataref|nameref) (\w+),(\S+)$", reference,
                  assembly.decode("ascii"), flags=re.M).encode("ascii")


def undefined_symbols(objects):
    listing = subprocess.run(["nm", "-u", *objects], check=True, capture_output=True).stdout.decode("ascii")
    return {line.split()[-1] for line in listing.splitlines() if line.strip() and not line.endswith(":")}


def provider_bindings(index, provider, imports, layouts, undefined):
    """Private address slots for PE providers and deferred ELF providers.
    Hidden ELF trampolines cannot interpose on the library's own exports."""
    exports = provider["exports"]
    name, delayed = provider["name"], provider["lazy"]
    entries = [f"sl_{part}.{name}" for part in ("provider", "verify", "init")]
    if not set(entries) <= exports:
        raise ValueError(f"{provider['file']}: not a Slurb library")
    called = sorted((undefined & exports) | set(entries[1:]))
    bound = sorted(set(called) | {symbol[6:] for symbol in undefined
                                  if symbol.startswith("__imp_") and symbol[6:] in exports})
    gate = f"sl_demand.{name}"
    visibility = "" if WINDOWS else ":function hidden"
    path = provider["file"] if WINDOWS else "$ORIGIN/" + provider["file"]
    lines = ["section .rdata" if WINDOWS else "section .rodata", f"expect{index}:"]
    lines += [f"    db {quote(line)},0" for line in expected(provider, imports, layouts)]
    lines += ["    db 0", f"file{index}: db {quote(path)},0", f"entry{index}: db {quote(entries[0])},0"]
    lines += [f"name{index}_{number}: db {quote(symbol)},0" for number, symbol in enumerate(bound)]
    lines += ["align 8", f"bind{index}:"]
    lines += [f"    dq name{index}_{number},__imp_{symbol}" for number, symbol in enumerate(bound)]
    lines += ["    dq 0", "section .data", "align 8"]
    for symbol in bound:
        lines += [f"global __imp_{symbol}" + ("" if WINDOWS else ":data hidden"),
                  f"__imp_{symbol}: dq 0"]
    lines += ["section .text"]
    for symbol in called:
        if delayed and symbol in entries:
            continue
        lines += [f"global {symbol}{visibility}", f"{symbol}:"]
        if delayed:
            lines += [f"    call {gate}"]
        lines += [f"    jmp [rel __imp_{symbol}]"]
    check = [f"    lea rsi,[rel file{index}]", f"    lea rdi,[rel expect{index}]",
             f"    lea rdx,[rel bind{index}]", f"    lea rcx,[rel entry{index}]",
             "    call sl_attach_provider"]
    if delayed:
        # The flag opens only after the actual provider's entire graph
        # passed validation and its initializers returned. Verification and
        # initialization bypass the guard and are private to this object.
        lines += ["section .data", "align 8", f"ready{index}: dq 0,load{index}",
                  "section .text", f"global {gate}{visibility}", f"{gate}:",
                  "    pushfq", f"    cmp byte [rel ready{index}],0", "    jne .done",
                  "    push rax", f"    lea rax,[rel ready{index}]", "    call demand",
                  "    pop rax", ".done:", "    popfq", "    ret",
                  f"load{index}:", "    sub rsp,8", *check,
                  f"    call [rel __imp_{entries[1]}]", f"    call [rel __imp_{entries[2]}]",
                  "    add rsp,8", "    ret"]
        check = []
    return lines, check


def deferred_object(work, providers, imports, layouts, objects):
    lines = ["bits 64", "default rel", '%include "deferred.inc"']
    undefined = undefined_symbols(objects)
    for index, provider in enumerate(providers):
        code, _ = provider_bindings(index, provider, imports, layouts, undefined)
        lines += code
    source = work / "deferred.asm"
    source.write_text("\n".join(lines) + "\n", encoding="ascii")
    return assemble(source, work / "deferred.o")


def windows_target(name, objects, public, inits, directory, work, action, foreign, exported, providers,
                   imports, layouts, shared, runtime, slots, entry, entry_kind, custom, cache, windowed):
    """Link a PE executable or DLL. An image that uses libraries, and every
    library, shares the runtime in slurbrt.dll beside it; an executable on
    its own contains the runtime.

    The image does not name its Slurb libraries in its import table, where
    the system would bind them before any check could run and refuse the
    process for a missing symbol. It calls them through address slots of its
    own instead. At startup the runtime loads each library from the
    program's directory, checks its metadata against the contracts recorded
    here, and only then fills the slots; no library image runs code when it
    loads. Every library is checked before any is initialized, as on
    Linux."""
    lines = ["bits 64", "default rel", "extern sl_attach_provider",
             "section .rdata$sltrace1 rdata align=8", "sltrace_start:",
             "section .rdata$sltrace3 rdata align=8", "sltrace_stop:"]
    lines += [f"extern sl_{module}.init" for module in inits]
    undefined = undefined_symbols(objects)
    checks = []
    use_runtime_dll = shared or bool(providers)
    providers = [provider for provider in providers if not provider["lazy"]]
    for index, provider in enumerate(providers):
        code, check = provider_bindings(index, provider, imports, layouts, undefined)
        lines += code
        checks += check
    lines += ["section .data"]
    for slot in slots:
        lines += [f"extern {slot}", f"global __imp_{slot}", f"__imp_{slot}: dq {slot}"]
    checks += [f"    call sl_verify.{provider['name']}" for provider in providers]
    starts = [f"    call sl_init.{provider['name']}" for provider in providers]
    starts += [f"    call sl_{module}.init" for module in inits]
    if shared:
        blob = b"".join(metadata(obj) for obj in objects)
        blob += b"".join(f"public {symbol}\n".encode() for symbol in sorted(public))
        lines += [f"section {PROVIDED} rdata align=8", "provided:"]
        lines += ["    db " + ",".join(str(b) for b in blob[i:i + 64]) for i in range(0, len(blob), 64)]
        lines += ["    db 0", "section .data", "verified: db 0", "started: db 0", "section .text"]
        lines += [f"global sl_{part}.{name}" for part in ("provider", "verify", "init")]
        lines += [f"sl_provider.{name}:", "    lea rax,[rel provided]", "    lea rdx,[rel sltrace_start]",
                  "    lea rcx,[rel sltrace_stop]", "    ret",
                  f"sl_verify.{name}:", "    cmp byte [rel verified],0", "    jne .done",
                  "    mov byte [rel verified],1", "    sub rsp,8", *checks, "    add rsp,8", ".done:", "    ret",
                  f"sl_init.{name}:", "    cmp byte [rel started],0", "    jne .done",
                  "    mov byte [rel started],1", "    sub rsp,8", *starts, "    add rsp,8", ".done:", "    ret", ""]
    else:
        if not custom:
            lines += ["global sl_unhandled_handler", "sl_unhandled_handler: dq 0"]
        else:
            lines += ["extern sl_unhandled_handler"]
        flags = (1 if entry_kind[0] == "5" else 0) | (2 if "args" in entry_kind else 0)
        if windowed:
            flags |= 4  # os_write accepts absent standard output streams in GUI processes
        lines += ["section .text", "global _start", "extern sl_run", f"extern sl_{entry}",
                  "_start:", "    sub rsp,56", f"    lea rcx,[rel sl_{entry}]", "    lea rdx,[rel startup]",
                  "    mov r8,[rel sl_unhandled_handler]", f"    mov r9d,{flags}",
                  "    lea rax,[rel sltrace_start]", "    mov [rsp+32],rax",
                  "    lea rax,[rel sltrace_stop]", "    mov [rsp+40],rax", "    call sl_run",
                  "startup:", "    sub rsp,8", *checks, *starts, "    add rsp,8", "    ret", ""]
    source = work / "image.asm"
    source.write_text("\n".join(lines), encoding="ascii")
    objects = objects + [assemble(source, work / "image.o")]
    if action == "check":
        return 0
    systems = windows_imports(cache, work)
    if use_runtime_dll:
        base = runtime_library(directory, work, runtime, systems, cache)
    else:
        base = [runtime_object(runtime, work), *systems]
    if shared:
        exports = [f"sl_{symbol}" for symbol in sorted(public)]
        exports += [f"sl_{part}.{name}" for part in ("provider", "verify", "init")]
        exports += sorted(exported)
        image = work / "library.dll"
        build.run("ld", "-shared", "--no-insert-timestamp", "-e", "0", "-o", image, *objects,
                  definition(work, library_file(name), exports), *base, *foreign)
        destination = directory / library_file(name)
        os.replace(image, destination)
        return 0
    image = work / "program.exe"
    # Native entries marked public are exported from the executable too.
    public_entries = [definition(work, name + ".exe", sorted(exported), "NAME")] if exported else []
    subsystem = "windows" if windowed else "console"
    build.run("ld", "-e", "_start", "--subsystem", subsystem, "--no-insert-timestamp", "--stack", "8388608",
              "-o", image, *objects, *public_entries, *base, *foreign)
    destination = directory / (name + ".exe")
    os.replace(image, destination)
    if action == "test":
        return subprocess.run([destination]).returncode
    return 0


def pe_exports(path):
    """The names a PE image exports."""
    data = path.read_bytes()
    header = int.from_bytes(data[0x3c:0x40], "little")
    if data[header:header + 4] != b"PE\0\0" or data[header + 24:header + 26] != b"\x0b\x02":
        raise ValueError(f"{path.name}: not a 64-bit PE image")
    count = int.from_bytes(data[header + 6:header + 8], "little")
    table = header + 24 + int.from_bytes(data[header + 20:header + 22], "little")
    sections = [tuple(int.from_bytes(data[table + 40 * i + at:table + 40 * i + at + 4], "little") for at in (12, 8, 20))
                for i in range(count)]
    def offset(address):
        for start, size, raw in sections:
            if start <= address < start + size:
                return address - start + raw
        raise ValueError(f"{path.name}: invalid export table")
    directory = int.from_bytes(data[header + 136:header + 140], "little")
    if not directory:
        return set()
    directory = offset(directory)
    names = offset(int.from_bytes(data[directory + 32:directory + 36], "little"))
    found = set()
    for i in range(int.from_bytes(data[directory + 24:directory + 28], "little")):
        start = offset(int.from_bytes(data[names + 4 * i:names + 4 * i + 4], "little"))
        found.add(data[start:data.index(b"\0", start)].decode("ascii"))
    return found


def system_libraries(name, native):
    # A native library is a DLL of the system directory, bound by the
    # system loader. The C library and its mathematics are msvcrt.dll.
    files = []
    for lib in native:
        file = Path(os.environ["SystemRoot"]) / "System32" / ({"c": "msvcrt", "m": "msvcrt"}.get(lib, lib) + ".dll")
        if not file.exists():
            raise ValueError(f"{name}: no system library {file.name}")
        if file not in files:
            files.append(file)
    return files


def definition(work, file, exports, kind="LIBRARY"):
    path = work / (file + ".def")
    path.write_text(f"{kind} {file}\nEXPORTS\n" + "".join(f'"{name}"\n' for name in exports), encoding="ascii")
    return path


@lru_cache(maxsize=None)
def tool_identity(program):
    path = shutil.which(program)
    if not path:
        raise FileNotFoundError(program)
    return hashlib.sha256(Path(path).read_bytes()).digest()


def windows_archive(cache, work, name, exports, *, tag=""):
    """Make an import library for named functions, including DLL forwarders."""
    tools = tool_identity("dlltool") + tool_identity("as")
    source = definition(work, name + ".dll", exports)
    key = hashlib.sha256(b"win64-import-1\0" + tools + source.read_bytes())
    entry = cache / "objects" / (tag + name + "-" + key.hexdigest())
    library = work / (tag + name + ".a")
    data = cache_read(entry)
    if data is None:
        build.run("dlltool", "-m", "i386:x86-64", "-D", name + ".dll", "-d", source, "-l", library)
        cache_write(entry, library.read_bytes())
    else:
        library.write_bytes(data)
    return library


def windows_imports(cache, work):
    """Materialize verified private inputs, including for a shared runtime."""
    return [windows_archive(cache, work, name, exports)
            for name, exports in (("kernel32", KERNEL32), ("KERNELBASE", KERNELBASE))]


def native_imports(cache, work, files, symbols):
    # ld can mistake a forwarded function in a DLL for imported data.
    # Keep the public DLL name and leave forwarding to the Windows loader.
    # Resolve each declared name once, in manifest order.
    pending = set(symbols)
    libraries = []
    for path in files:
        needed = pending.intersection(pe_exports(path))
        if needed:
            libraries.append(windows_archive(cache, work, path.stem, sorted(needed), tag="native-"))
            pending.difference_update(needed)
    return libraries


def runtime_library(directory, work, runtime, systems, cache):
    # The runtime every image of the process shares, placed beside them.
    key = hashlib.sha256(b"win64-runtime-1\0" + tool_identity("nm") + tool_identity("ld"))
    for path in (runtime, *systems):
        key.update(hashlib.sha256(path.read_bytes()).digest())
    cached = cache / "objects" / (RUNTIME + "-" + key.hexdigest())
    data = cache_read(cached)
    if data is None:
        names = subprocess.run(["nm", "-g", "--defined-only", runtime], check=True, capture_output=True)
        exports = sorted(line.split()[-1] for line in names.stdout.decode("ascii").splitlines()
                         if line.split()[-1].startswith("sl_"))
        image = work / RUNTIME
        build.run("ld", "-shared", "--no-insert-timestamp", "-e", "0", "-o", image, runtime,
                  definition(work, RUNTIME, exports), *systems)
        data = image.read_bytes()
        cache_write(cached, data)
    destination = directory / RUNTIME
    cache_bytes(destination, data)
    return [destination]


def runtime_object(runtime, work):
    # The assembly adapter carries private link checks, never a Slurb unit.
    output = work / "adapter.o"
    build.run("objcopy", "--rename-section", ".slmeta=.slrt", runtime, output)
    return output


def metadata(obj):
    # Reuse the exact projection already validated by build.contracts.
    return obj.with_suffix(".slmeta").read_bytes().rstrip(b"\0")


def library(name, objects, public, inits, directory, work, action, foreign=(), exported=(),
            providers=(), imports=(), layouts=()):
    # A Slurb library exports its public functions, one metadata query, one
    # verification entry and one initialization entry. Its ELF image runs no
    # code when loaded. Verification checks the libraries this one imports
    # from against the contracts recorded here and then verifies those
    # libraries in turn, so the executable checks the whole graph before it
    # initializes any of it. Initialization runs once, dependencies first.
    blob = b"".join(metadata(obj) for obj in objects)
    blob += b"".join(f"public {symbol}\n".encode() for symbol in sorted(public))
    lines = ["bits 64", "default rel", "section .note.GNU-stack noalloc noexec nowrite progbits",
             "extern __start_sltrace, __stop_sltrace", "extern sl_check_provider"]
    lines += [f"extern sl_{module}.init" for module in inits]
    for provider in providers:
        lines += [f"extern sl_{entry}.{provider['name']}" for entry in ("provider", "verify", "init")]
    lines += ["section .slprovider progbits alloc noexec nowrite align=8", "provided:"]
    lines += ["    db " + ",".join(str(b) for b in blob[i:i + 64]) for i in range(0, len(blob), 64)]
    lines += ["    db 0", "section .rodata"]
    for index, provider in enumerate(providers):
        lines += [f"expect{index}:"] + [f"    db {quote(line)},0" for line in expected(provider, imports, layouts)]
        lines += ["    db 0", f"file{index}: db {quote(provider['file'])},0"]
    lines += ["section .data", "verified: db 0", "started: db 0", "section .text"]
    lines += [f"global sl_{entry}.{name}:function" for entry in ("provider", "verify", "init")]
    lines += [f"sl_provider.{name}:", "    lea rax,[rel provided]", "    lea rdx,[rel __start_sltrace]",
              "    lea rcx,[rel __stop_sltrace]", "    ret",
              f"sl_verify.{name}:", "    cmp byte [rel verified],0", "    jne .done",
              "    mov byte [rel verified],1", "    sub rsp,8"]
    for index, provider in enumerate(providers):
        lines += [f"    call sl_provider.{provider['name']} wrt ..plt", f"    lea rdi,[rel expect{index}]",
                  f"    lea rsi,[rel file{index}]", "    call sl_check_provider wrt ..plt"]
    lines += [f"    call sl_verify.{provider['name']} wrt ..plt" for provider in providers]
    lines += ["    add rsp,8", ".done:", "    ret",
              f"sl_init.{name}:", "    cmp byte [rel started],0", "    jne .done",
              "    mov byte [rel started],1", "    sub rsp,8"]
    lines += [f"    call sl_init.{provider['name']} wrt ..plt" for provider in providers]
    lines += [f"    call sl_{module}.init" for module in inits]
    lines += ["    add rsp,8", ".done:", "    ret", ""]
    source = work / "provider.asm"
    source.write_text("\n".join(lines), encoding="ascii")
    objects = objects + [assemble(source, work / "provider.o")]
    if action == "check":
        return 0
    exports = [f"sl_{symbol}" for symbol in sorted(public)]
    exports += [f"sl_{entry}.{name}" for entry in ("provider", "verify", "init")]
    exports += sorted(exported)
    script = work / "exports.map"
    script.write_text("{ global: " + " ".join(f"{e};" for e in exports) + " local: *; };\n", encoding="ascii")
    image = work / "library.so"
    # Bind the runtime imports at load time: the private ABI passes values in
    # r10 and r11, which a lazy PLT resolver may clobber. A library finds the
    # libraries it imports from beside itself.
    needs = ["-rpath", "$ORIGIN", "-L", directory] if providers else []
    needs += [f"-l{provider['name']}" for provider in providers]
    build.run("ld", "-shared", "-z", "noexecstack", "-z", "text", "-z", "now", "--eh-frame-hdr", "--hash-style=gnu",
              "-soname", f"lib{name}.so", "--version-script", script, "-o", image, *objects, *needs, *foreign)
    destination = directory / f"lib{name}.so"
    os.replace(image, destination)
    return 0


def loan_mask(origin, method=False):
    """Absent summaries retain the signature's full set of possible lenders."""
    if origin in ("0", "all"):
        return 0
    return sum(1 if position == "receiver" else 1 << (int(position) - 1 + int(method))
               for position in origin.split(","))


def cache_bytes(path, data):
    """Never expose half an entry or share a temporary between concurrent builds."""
    fd, temporary = tempfile.mkstemp(dir=path.parent, prefix=".cache-")
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def cache_read(path):
    try:
        stored = path.read_bytes()
    except FileNotFoundError:
        return None
    data = stored[32:]
    return data if data and cache_digest(path, data) == stored[:32] else None


def cache_digest(path, data):
    # A complete entry copied to a different slot is also a cache miss.
    return hashlib.sha256(path.name.encode("ascii") + b"\0" + data).digest()


def cache_write(path, data):
    cache_bytes(path, cache_digest(path, data) + data)


def translate_all(sources, prefix, effects, loans, transfers, imports_of, cache):
    """Compile every module. A module learns which of its imports may
    suspend from "#effect" records. Sibling effects start as synchronous
    and grow until no module reports a new suspending public function, so
    recursion across modules reaches the least fixed point. A returned
    loan starts with all eligible sources. As other bodies resolve, supply
    their precise sets via #loans and retry any provisional diagnostics.

    Checked output is cached per module. The key covers the compiler, the
    module source and only the contracts of the functions it imports, so a
    change elsewhere that keeps those contracts reuses the cached result.
    cache.log records a hit or miss per module for the last compilation."""
    cache.mkdir(parents=True, exist_ok=True)
    compiler = hashlib.sha256(Path(build.SLURB).read_bytes()).digest()
    missed = set()
    while True:
        outputs = []
        found = dict(effects)
        learned = dict(loans)
        required = dict(transfers)
        failures = []
        for source in sources:
            text = source.read_bytes()
            wanted = imports_of.get(source)
            records = [record for name, record in prefix if wanted is None or name in wanted]
            records += [f"#effect {name}\n".encode() for name, value in sorted(effects.items())
                        if value and (wanted is None or name.partition("$")[0] in wanted)]
            records += [f"#loans {name} {mask}\n".encode() for name, mask in sorted(loans.items())
                        if mask and (wanted is None or ".".join(name.partition("$")[0].split(".")[:2]) in wanted)]
            records += [f"#send {name} {mask % (1 << 26)} {mask >> 26}\n".encode() for name, mask in sorted(transfers.items())
                        if mask and (wanted is None or ".".join(name.partition("$")[0].split(".")[:2]) in wanted)]
            data = b"".join(records) + text
            key = hashlib.sha256(b"slurb-cache-2\0" + compiler + data).hexdigest()
            entry = cache / key
            output = cache_read(entry)
            if output is None:
                result = subprocess.run([build.SLURB], input=data, capture_output=True)
                if result.returncode:
                    failures.append(source.locate(result.stderr.decode(errors="replace").strip()))
                    continue
                output = result.stdout
                cache_write(entry, output)
                missed.add(source)
            outputs.append(output)
            lines = output.decode("ascii").splitlines()
            masks = {row[2]: slmd.transfer_mask(row[3:]) for line in lines if line.startswith("; md transfer ")
                     for row in [line[2:].split()]}
            for line in lines:
                if line.startswith("sl_effect "):
                    name, value = line[10:].split(",")
                    found[name] = found.get(name, False) or value == "1"
                if line.startswith("; md function "):
                    name, node, _, origin, *_ = line[14:].split()
                    if "$p" not in name:
                        if node in masks:
                            required[name] = masks[node]
                        mask = loan_mask(origin, name.count(".") == 2)
                        if mask:
                            learned[name] = mask
                        else:
                            learned.pop(name, None)
        if (found == effects and learned == loans and required == transfers) or len(sources) == 1:
            if failures:
                raise ValueError(failures[0])
            log = "".join(f"{'miss' if source in missed else 'hit'} {source.name}\n" for source in sources)
            cache_bytes(cache / "cache.log", log.encode("utf-8"))
            return outputs
        effects, loans, transfers = found, learned, required


def records(sources, providers):
    """Driver records giving the compiler the result type of each public
    function that other modules may import, when it is not int, and the
    suspension effects of library functions. Sibling modules report their
    contracts in an exports pass."""
    results = {}
    effects = {}
    loans = {}
    transfers = {}
    imports_of = {}
    classes = {}
    for provider in providers:
        classes.update(provider["classes"])
        for unit in provider["units"].values():
            for fn in unit["functions"]:
                if fn["public"] and (mask := loan_mask(fn["origin"], bool(fn["receiver"]))):
                    loans[fn["name"]] = mask
                if fn["public"] and fn["transfer"]:
                    transfers[fn["name"]] = fn["transfer"]
        for line in provider["records"]:
            if line.startswith("+"):
                name, signature = line[1:].split()
                if name.endswith("/shape"):
                    continue
                if name.endswith("/effect"):
                    effects[name[:-7]] = signature == "1"
                else:
                    results[name] = signature.partition(">")[2] or "1"
    def ask(record, source):
        result = subprocess.run([build.SLURB], input=record + source.read_bytes(), capture_output=True)
        if result.returncode:
            raise ValueError(source.locate(result.stderr.decode(errors="replace").strip()))
        return result.stdout.decode("ascii").splitlines()

    if len(sources) > 1:
        # The texts pass resolves no names, so every module's public
        # declarations are known before any module's signatures are read.
        for source in sources:
            for line in ask(b"#texts\n", source):
                if line.startswith("class "):
                    _, name, text = line.split()
                    classes.setdefault(name, []).append(bytes.fromhex(text))
        declared = b"".join(f"#class {name} {len(text)}\n".encode() + text
                            for name, group in sorted(classes.items()) for text in group)
        for source in sources:
            imports_of[source] = set()
            for line in ask(declared + b"#exports\n", source):
                if line.startswith("import "):
                    imports_of[source].add(line[7:])
                elif not line.startswith("class "):
                    _, name, _, result_type = line.split()
                    results[name] = result_type
    # Records for translate_all: (imported name, bytes). A public class
    # arrives as its declaration text, which the importer reads like a local
    # declaration without compiling its method bodies.
    prefix = [(name, f"#import {name} {kind}\n".encode())
              for name, kind in sorted(results.items()) if kind != "1" and name not in classes and "$" not in name]
    prefix += [(name, f"#class {name} {len(text)}\n".encode() + text) for name, group in sorted(classes.items()) for text in group]
    return prefix, effects, loans, transfers, imports_of


def load_provider(path, work):
    # Read the metadata a library was built with; the executable records the
    # parts it depends on and checks them again when it starts.
    if not path.exists():
        raise ValueError(f"missing library {path.name}")
    section = work / (path.name + ".provider")
    build.run("objcopy", "-O", "binary", "-j", PROVIDED, path, section)
    text = section.read_bytes().rstrip(b"\0").decode("ascii")
    build.run("objcopy", "-O", "binary", "-j", ".slmeta", path, section)
    units = slmd.decode(section.read_bytes(), build.HOST)
    projection = [line for line in text.splitlines() if not line.startswith("public ")]
    if sorted(projection) != sorted(line for unit in units.values() for line in unit["contracts"]):
        raise ValueError(f"{path.name}: inconsistent startup contracts")
    records, public, headers, classes = [], set(), {}, {}
    module = None
    for line in text.splitlines():
        if line.startswith("="):
            name, _, declaration = line[1:].partition(" ")
            classes.setdefault(name, []).append(bytes.fromhex(declaration))
        elif line.startswith("SLM1 "):
            module = line.split()[-1]
            headers[module] = line
            records.append(line)
        elif line.startswith("public "):
            public.add(line[7:])
        elif line.startswith("+"):
            records.append(line)
        elif line.startswith("-"):
            # This library's own imports are retained in its SLMD units
            # and checked by its verification entry. They are not imports
            # of the next client, which sees only direct dependencies.
            continue
        else:
            raise ValueError(f"{path.name}: invalid library metadata")
    if WINDOWS:
        exports = pe_exports(path)
    else:
        listing = subprocess.run(["nm", "-D", "--defined-only", path], check=True, capture_output=True)
        exports = {line.split()[-1] for line in listing.stdout.decode("ascii").splitlines() if line.strip()}
    declared = {item["name"] for unit in units.values() for table in ("functions", "data")
                for item in unit[table] if item["public"]}
    if public != declared:
        raise ValueError(f"{path.name}: public symbols disagree with SLMD")
    for unit in units.values():
        for function in unit["functions"]:
            if function["public"]:
                for native in function["native"]:
                    if native not in exports:
                        raise ValueError(f"{path.name}: missing native definition of {native}")
    for symbol in public:
        if "sl_" + symbol not in exports:
            raise ValueError(f"{path.name}: missing native definition of {symbol}")
    return {"path": path, "name": library_name(path.name), "records": records, "public": public,
            "headers": headers, "file": path.name, "classes": classes, "units": units, "exports": exports}


def ordered(inits, units):
    # Initialize a module after the modules it imports.
    done = []
    def visit(module, path):
        if module in done or module not in units:
            return
        if module in path:
            # Calls may form cycles; initialization order may not.
            if any(member in inits for member in path[path.index(module):]):
                raise ValueError(f"module initialization cycle through {module}")
            return
        for provider in sorted(units[module]):
            visit(provider, path + [module])
        done.append(module)
    for module in units:
        visit(module, [])
    return [module for module in done if module in inits]


def expected(provider, imports, layouts):
    # The metadata lines an importer requires of a library: the ABI header
    # of each module it imports from, the contract of each imported
    # function, the layout of each imported type and each public identity.
    used = sorted({symbol for _, symbol in imports if symbol in provider["public"]})
    types = {name for name in layouts if name.partition(".")[0] in provider["headers"]}
    lines = sorted({provider["headers"][symbol.split(".")[0]] for symbol in set(used) | types})
    lines += [record for record in provider["records"]
              if record[:1] == "+" and (record[1:].split()[0].partition("/")[0] in used
                                        or record[1:].split()[0].partition("/")[0] in types)]
    return lines + [f"public {symbol}" for symbol in used]


def startup_source(inits, providers=(), imports=(), layouts=(), custom=False):
    # The runtime calls sl_startup once before Main. It checks every
    # library against the contracts recorded here, has each library verify
    # the libraries it imports from, then initializes the libraries and
    # finally the executable's own modules.
    lines = ["bits 64", "default rel", "section .note.GNU-stack noalloc noexec nowrite progbits",
             "section .text", "global sl_startup", "extern sl_check_provider"]
    lines += [f"extern sl_{module}.init" for module in inits]
    data = ["section .rodata"]
    body = ["sl_startup:", "    sub rsp,8"]
    for index, provider in enumerate(providers):
        name = provider["name"]
        lines += [f"extern sl_provider.{name}", f"extern sl_verify.{name}", f"extern sl_init.{name}"]
        data += [f"expect{index}:"] + [f"    db {quote(line)},0" for line in expected(provider, imports, layouts)]
        data += ["    db 0", f"file{index}: db {quote(provider['file'])},0"]
        body += [f"    call sl_provider.{name}", f"    lea rdi,[rel expect{index}]",
                 f"    lea rsi,[rel file{index}]", "    call sl_check_provider"]
    body += [f"    call sl_verify.{provider['name']}" for provider in providers]
    body += [f"    call sl_init.{provider['name']}" for provider in providers]
    body += [f"    call sl_{module}.init" for module in inits]
    body += ["    add rsp,8", "    ret", ""]
    if not custom:
        # No handler was selected: the runtime prints the standard report.
        body += ["global sl_unhandled_handler", "section .data", "sl_unhandled_handler: dq 0", ""]
    return "\n".join(lines + data + ["section .text"] + body)


def startup(work, inits, providers=(), imports=(), layouts=(), custom=False):
    source = work / "startup.asm"
    source.write_text(startup_source(inits, providers, imports, layouts, custom), encoding="ascii")
    return assemble(source, work / "startup.o")


def quote(text):
    return '"' + text + '"' if '"' not in text else ",".join(str(b) for b in text.encode())


@lru_cache(maxsize=1)
def assembler_identity():
    """One fingerprint per driver invocation for the assembler and all includes."""
    key = hashlib.sha256(b"slurb-object-1\0" + PROFILE.encode() + b"\0")
    key.update(subprocess.check_output(["nasm", "-v"]))
    key.update(os.fsencode(os.environ.get("NASMENV", "")) + b"\0")
    for folder in ("compiler/runtime", "compiler/mvp", "compiler/bootstrap/src"):
        for source in sorted((ROOT / folder).glob("*.[ai][sn][mc]")):
            key.update(source.relative_to(ROOT).as_posix().encode() + b"\0")
            key.update(hashlib.sha256(source.read_bytes()).digest())
    return key.digest()


def cached_object(cache, source, output, *defines, backend=None, target=PROFILE):
    """Keep the linker's working objects private to the current build.

    The key includes the exact assembly, including selected providers
    and any debug paths. Metadata and imports are rechecked on every link.
    """
    key = hashlib.sha256(assembler_identity())
    key.update(("\0".join((target, source.name, *defines)) + "\0").encode())
    key.update(source.read_bytes())
    folder = cache / "objects"
    folder.mkdir(exist_ok=True)
    entry = folder / key.hexdigest()
    data = cache_read(entry)
    if data is None:
        (backend or assemble)(source, output, *defines)
        cache_write(entry, output.read_bytes())
    else:
        output.write_bytes(data)
    return output


def assemble(source, output, *defines):
    build.run("nasm", "-Werror", "--reproducible", "-f", "win64" if WINDOWS else "elf64",
              "-I", str(ROOT / "compiler/mvp") + "/", "-I", str(build.seed.ROOT / "src") + "/",
              "-I", str(ROOT / "compiler/runtime") + "/",
              f"-DTARGET='{PROFILE}-x64'", *defines, "-o", output, source.name, cwd=source.parent)
    return output


def publish(output, directory):
    # Nothing in the previous installation changes until every target has
    # succeeded. Keep backups for rollback if a destination is locked.
    changed = []
    backup = output.parent / "backup"
    backup.mkdir()
    try:
        for source in sorted(output.iterdir()):
            destination = directory / source.name
            old = backup / source.name
            if destination.exists():
                shutil.copy2(destination, old)
            os.replace(source, destination)
            changed.append((destination, old))
    except OSError:
        for destination, old in reversed(changed):
            if old.exists():
                os.replace(old, destination)
            else:
                destination.unlink()
        raise


def main():
    if len(sys.argv) == 1 and not sys.stdin.isatty():
        if WINDOWS:
            return subprocess.run([build.SLURB]).returncode
        os.execv(build.SLURB, [str(build.SLURB)])
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", action="version", version=f"Slurb 0.1 ({build.HOST}-x86_64)")
    parser.add_argument("command", choices=["check", "build", "test"])
    parser.add_argument("path", nargs="?", type=Path, default=Path.cwd())
    parser.add_argument("--target")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--debug", action="store_true", help="include DWARF source line tables")
    modes.add_argument("--release", action="store_true", help="omit source line tables (default)")
    args = parser.parse_args()
    path = args.path.resolve()
    directory = (path if path.is_dir() else path.parent) / "build" / "slurb"
    try:
        spec = manifest(path) if path.is_dir() else None
        units = list(targets(path, args.target, args.command == "test", spec))
        package = spec["package"]["name"] if spec else path.stem
        windowed = {t["name"] for t in spec["target"] if t.get("windowed")} if spec else set()
        if not units:
            raise ValueError("no matching target")
        directory.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=directory, prefix=".build-") as temp:
            stage = Path(temp)
            output = stage / "output"
            libraries = dependencies(path, output, stage, {}, debug=args.debug)
            for name, sources, entry, kind, native in units:
                status = compile_target(name, sources, entry, output, args.command, kind,
                                        libraries, native, directory / ".cache", package, args.debug,
                                        windowed=name in windowed)
                if status:
                    print(f"{name}: test exited with {status}", file=sys.stderr)
                    return 1
            if args.command != "check":
                publish(output, directory)
            if args.command == "build":
                for name, _, _, kind, _ in units:
                    print(directory / (library_file(name) if kind == "dll" else name + build.EXE))
    except (OSError, ValueError, KeyError, TypeError, subprocess.CalledProcessError) as error:
        print(f"slurb: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
