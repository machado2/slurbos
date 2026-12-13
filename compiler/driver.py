#!/usr/bin/env python3
"""Linux driver for the self-hosted compiler, NASM, the checked linker and Slurb libraries."""
import argparse
import hashlib
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.dont_write_bytecode = True
import build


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


def targets(path, selected, testing):
    if path.is_file() and path.suffix == ".slurb":
        if selected:
            raise ValueError("--target requires a package")
        yield path.stem, [path], None, "exe", ["c"]
        return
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
        if kind == "dll" and "entry" in target:
            raise ValueError(f"{name}: a shared library omits entry")
        if selected and name != selected:
            continue
        if testing and kind != "test":
            continue
        if not isinstance(target["sources"], list) or not target["sources"]:
            raise ValueError(f"{name}: expected source paths")
        sources = [path / source for source in target["sources"]]
        if any(source.suffix != ".slurb" for source in sources):
            raise ValueError(f"{name}: expected .slurb sources")
        native = target.get("native", [])
        if not isinstance(native, list) or not all(
                isinstance(lib, str) and re.fullmatch(r"[A-Za-z0-9_.+-]+", lib) for lib in native):
            raise ValueError(f"{name}: expected native library names")
        yield name, sources, target.get("entry"), kind, native


def dependencies(path, directory):
    # Build each local dependency's shared library target and place it
    # beside the package's executables, where they load it from.
    if not path.is_dir():
        return []
    package = manifest(path)
    identities = {package["package"]["name"]: path}
    libraries = []
    for key, spec in package.get("dependencies", {}).items():
        if not isinstance(spec, dict) or set(spec) != {"path", "target"}:
            raise ValueError(f"dependency {key}: expected path and target")
        root = (path / spec["path"]).resolve()
        other = manifest(root)
        identity = other["package"]["name"]
        if identity != key:
            raise ValueError(f"dependency {key}: the package at {spec['path']} is {identity!r}")
        if identity in identities:
            raise ValueError(f"conflicting providers of package {identity}")
        identities[identity] = root
        if other.get("dependencies"):
            raise ValueError(f"dependency {key}: nested dependencies are unavailable in this profile")
        chosen = [t for t in other["target"] if t["name"] == spec["target"]]
        if len(chosen) != 1 or chosen[0]["kind"] != "dll":
            raise ValueError(f"dependency {key}: {spec['target']!r} is not a shared library target")
        sources = [root / source for source in chosen[0]["sources"]]
        built = root / "build" / "slurb"
        compile_target(spec["target"], sources, None, built, "dll", "dll", native=chosen[0].get("native", []))
        name = f"lib{spec['target']}.so"
        if any(library == name for library in libraries):
            raise ValueError(f"two dependencies provide {name}")
        directory.mkdir(parents=True, exist_ok=True)
        temporary = directory / (name + ".tmp")
        temporary.write_bytes((built / name).read_bytes())
        os.replace(temporary, directory / name)
        libraries.append(name)
    return libraries


def compile_target(name, sources, entry, directory, action, kind="exe", libraries=(), native=()):
    # libraries lists the dependency file names, such as libreports.so.
    # Never publish partial binaries. Classify the entry and imports using
    # compiler records, not by scanning comments or strings in user source.
    directory.mkdir(parents=True, exist_ok=True)
    shared = kind == "dll"
    with tempfile.TemporaryDirectory(dir=directory, prefix=".slurb-") as temp:
        work = Path(temp)
        objects = []
        entries = {}
        public = set()
        imports = []
        natives = set()
        exported = set()
        inits = []
        layouts = set()
        units = {}
        providers = [load_provider(directory / library, work) for library in libraries]
        prefix, effects, imports_of = records(sources, providers)
        outputs = translate_all(sources, prefix, effects, imports_of, directory / ".cache")
        for index, source in enumerate(sources):
            asm = work / f"unit{index}.asm"
            asm.write_bytes(outputs[index])
            module = None
            for line in outputs[index].decode("ascii").splitlines():
                if line.startswith("sl_header "):
                    module = line.split()[1]
                    units.setdefault(module, set())
                if line.startswith("sl_import ") and module:
                    units[module].add(line[10:].split(".")[0])
                if line.startswith("; handler "):
                    _, _, symbol, entry_kind = line.split()
                    if symbol in entries:
                        raise ValueError(f"{source}: duplicate handler {symbol}")
                    entries[symbol] = entry_kind
                if line.startswith("; public "):
                    public.add(line.split()[2])
                if line.startswith("sl_import "):
                    imports.append((source, line[10:].split(",")[0]))
                if line.startswith("; init "):
                    inits.append(line.split()[2])
                if line.startswith("sl_layout -"):
                    layouts.add(line[11:].split(",")[0])
                if line.startswith("; native "):
                    natives.add(line.split()[2])
                if line.startswith("; native-export "):
                    exported.add(line.split()[2])
                if line.startswith("sl_reference_enter "):
                    exported.add("sl_ref." + line.split()[1])
            defines = ["-DAPPLICATION"] + (["-DSHARED"] if shared else [])
            objects.append(assemble(asm, work / f"unit{index}.o", *defines))
        for provider in providers:
            if public & provider["public"]:
                raise ValueError(f"{provider['file']}: duplicate public identity")
            public |= provider["public"]
        # Load only the libraries this target imports from.
        used = {symbol for _, symbol in imports}
        providers = [provider for provider in providers if provider["public"] & used]
        if shared:
            if entries:
                raise ValueError(f"{name}: a library cannot select Main")
        elif len(entries) != 1 or (entry is not None and entry not in entries):
            raise ValueError(f"{name}: expected one [OnUnhandled(Std.ReportUnhandled)] on {entry or 'Main'}")
        for source, symbol in imports:
            if symbol != "Console.Print" and symbol not in public:
                raise ValueError(f"{source}: missing or private provider for {symbol}")
        symbol, entry_kind = next(iter(entries.items())) if entries else ("Platform.Abort", "1")
        runtime = assemble(ROOT / "compiler/runtime/linux.asm", work / "runtime.o",
                           "-DENTRY=sl_" + symbol, *(["-DVOID_MAIN"] if entry_kind == "5" else []))
        build.contracts(objects + [runtime], "linux-app",
                        [(provider["path"], provider["records"]) for provider in providers])
        order = ordered(inits, units)
        if natives and not native:
            raise ValueError(f"{name}: native functions need native libraries in the target")
        foreign = [f"-l{lib}" for lib in native] if natives else []
        if shared:
            return library(name, objects, public, order, directory, work, action, foreign, exported)
        objects.append(runtime)
        objects.append(startup(work, order, providers, imports, layouts))
        if action == "check":
            return 0
        image = work / "program"
        links = ["-z", "noexecstack", "-o", image, "-e", "_start"]
        if providers:
            # The system loader maps the providers. The runtime checks them
            # before running any Slurb code in them.
            links += ["--export-dynamic", "-dynamic-linker", "/lib64/ld-linux-x86-64.so.2",
                      "-rpath", "$ORIGIN", "-L", directory]
        elif foreign or exported:
            # Native libraries are bound by the system loader. The runtime
            # does not initialize libc beyond what the loader runs.
            links += ["-dynamic-linker", "/lib64/ld-linux-x86-64.so.2"]
        if exported:
            links += [f"--export-dynamic-symbol={symbol}" for symbol in sorted(exported)]
        build.run("ld", *links, *objects, *(f"-l{provider['name']}" for provider in providers), *foreign)
        destination = directory / name
        os.replace(image, destination)
        if action == "test":
            return subprocess.run([destination]).returncode
        print(destination)
        return 0


def metadata(obj, work):
    section = work / (obj.name + ".slmeta")
    build.run("objcopy", "-O", "binary", "-j", ".slmeta", obj, section)
    return section.read_bytes().rstrip(b"\0")


def library(name, objects, public, inits, directory, work, action, foreign=(), exported=()):
    # A Slurb library exports its public functions, one metadata query and
    # one initialization entry. Its ELF image runs no code when loaded.
    blob = b"".join(metadata(obj, work) for obj in objects)
    blob += b"".join(f"public {symbol}\n".encode() for symbol in sorted(public))
    lines = ["bits 64", "default rel", "section .note.GNU-stack noalloc noexec nowrite progbits",
             "extern __start_sltrace, __stop_sltrace"]
    lines += [f"extern sl_{module}.init" for module in inits]
    lines += ["section .slprovider progbits alloc noexec nowrite align=8", "provided:"]
    lines += ["    db " + ",".join(str(b) for b in blob[i:i + 64]) for i in range(0, len(blob), 64)]
    lines += ["    db 0", "section .text", f"global sl_provider.{name}:function", f"global sl_init.{name}:function",
              f"sl_provider.{name}:", "    lea rax,[rel provided]", "    lea rdx,[rel __start_sltrace]",
              "    lea rcx,[rel __stop_sltrace]", "    ret", f"sl_init.{name}:", "    sub rsp,8"]
    lines += [f"    call sl_{module}.init" for module in inits]
    lines += ["    add rsp,8", "    ret", ""]
    source = work / "provider.asm"
    source.write_text("\n".join(lines), encoding="ascii")
    objects = objects + [assemble(source, work / "provider.o")]
    if action == "check":
        return 0
    exports = [f"sl_{symbol}" for symbol in sorted(public)] + [f"sl_provider.{name}", f"sl_init.{name}"]
    exports += sorted(exported)
    script = work / "exports.map"
    script.write_text("{ global: " + " ".join(f"{e};" for e in exports) + " local: *; };\n", encoding="ascii")
    image = work / "library.so"
    # Bind the runtime imports at load time: the private ABI passes values in
    # r10 and r11, which a lazy PLT resolver may clobber.
    build.run("ld", "-shared", "-z", "noexecstack", "-z", "text", "-z", "now", "--hash-style=gnu",
              "-soname", f"lib{name}.so", "--version-script", script, "-o", image, *objects, *foreign)
    destination = directory / f"lib{name}.so"
    os.replace(image, destination)
    if action == "build":
        print(destination)
    return 0


def translate_all(sources, prefix, effects, imports_of, cache):
    """Compile every module. A module learns which of its imports may
    suspend from "#effect" records. Sibling effects start as synchronous
    and grow until no module reports a new suspending public function, so
    recursion across modules reaches the least fixed point.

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
        for source in sources:
            text = source.read_bytes()
            wanted = imports_of.get(source)
            records = [record for name, record in prefix if wanted is None or name in wanted]
            records += [f"#effect {name}\n".encode() for name, value in sorted(effects.items())
                        if value and (wanted is None or name in wanted)]
            data = b"".join(records) + text
            key = hashlib.sha256(b"slurb-cache-1\0" + compiler + data).hexdigest()
            entry = cache / key
            if entry.exists():
                output = entry.read_bytes()
            else:
                result = subprocess.run([build.SLURB], input=data, capture_output=True)
                if result.returncode:
                    raise ValueError(f"{source}:{result.stderr.decode(errors='replace').strip()}")
                output = result.stdout
                temporary = cache / (key + ".tmp")
                temporary.write_bytes(output)
                os.replace(temporary, entry)
                missed.add(source)
            outputs.append(output)
            for line in output.decode("ascii").splitlines():
                if line.startswith("sl_effect "):
                    name, value = line[10:].split(",")
                    found[name] = found.get(name, False) or value == "1"
        if found == effects or len(sources) == 1:
            log = "".join(f"{'miss' if source in missed else 'hit'} {source.name}\n" for source in sources)
            (cache / "cache.log").write_text(log, encoding="ascii")
            return outputs
        effects = found


def records(sources, providers):
    """Driver records giving the compiler the result type of each public
    function that other modules may import, when it is not int, and the
    suspension effects of library functions. Sibling modules report their
    contracts in an exports pass."""
    results = {}
    effects = {}
    imports_of = {}
    classes = {}
    for provider in providers:
        classes.update(provider["classes"])
        for line in provider["records"]:
            if line.startswith("+"):
                name, signature = line[1:].split()
                if name.endswith("/effect"):
                    effects[name[:-7]] = signature == "1"
                else:
                    results[name] = signature.partition(">")[2] or "1"
    if len(sources) > 1:
        for source in sources:
            result = subprocess.run([build.SLURB], input=b"#exports\n" + source.read_bytes(),
                                    capture_output=True)
            if result.returncode:
                raise ValueError(f"{source}:{result.stderr.decode(errors='replace').strip()}")
            imports_of[source] = set()
            for line in result.stdout.decode("ascii").splitlines():
                if line.startswith("import "):
                    imports_of[source].add(line[7:])
                    continue
                if line.startswith("class "):
                    _, name, text = line.split()
                    classes[name] = bytes.fromhex(text)
                    continue
                _, name, _, result_type = line.split()
                results[name] = result_type
    # Records for translate_all: (imported name, bytes). A public class
    # arrives as its declaration text, which the importer reads like a local
    # declaration without compiling its method bodies.
    prefix = [(name, f"#import {name} {kind}\n".encode())
              for name, kind in sorted(results.items()) if kind != "1"]
    prefix += [(name, f"#class {name} {len(text)}\n".encode() + text) for name, text in sorted(classes.items())]
    return prefix, effects, imports_of


def load_provider(path, work):
    # Read the metadata a library was built with; the executable records the
    # parts it depends on and checks them again when it starts.
    if not path.exists():
        raise ValueError(f"missing library {path.name}")
    section = work / (path.name + ".provider")
    build.run("objcopy", "-O", "binary", "-j", ".slprovider", path, section)
    text = section.read_bytes().rstrip(b"\0").decode("ascii")
    records, public, headers, classes = [], set(), {}, {}
    module = None
    for line in text.splitlines():
        if line.startswith("="):
            name, _, declaration = line[1:].partition(" ")
            classes[name] = bytes.fromhex(declaration)
        elif line.startswith("SLM1 "):
            module = line.split()[-1]
            headers[module] = line
            records.append(line)
        elif line.startswith("public "):
            public.add(line[7:])
        elif line[:1] in "+-":
            records.append(line)
        else:
            raise ValueError(f"{path.name}: invalid library metadata")
    return {"path": path, "name": path.name[3:-3], "records": records, "public": public,
            "headers": headers, "file": path.name, "classes": classes}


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


def startup(work, inits, providers=(), imports=(), layouts=()):
    # The runtime calls sl_startup once before Main. It checks every
    # library against the contracts recorded here, then initializes the
    # libraries and finally the executable's own modules.
    lines = ["bits 64", "default rel", "section .note.GNU-stack noalloc noexec nowrite progbits",
             "section .text", "global sl_startup", "extern sl_check_provider"]
    lines += [f"extern sl_{module}.init" for module in inits]
    data = ["section .rodata"]
    body = ["sl_startup:", "    sub rsp,8"]
    for index, provider in enumerate(providers):
        name = provider["name"]
        used = sorted({symbol for _, symbol in imports if symbol in provider["public"]})
        expected = sorted({provider["headers"][symbol.split(".")[0]] for symbol in used})
        expected += [record for record in provider["records"]
                     if record[:1] == "+" and (record[1:].split()[0].partition("/")[0] in used
                                               or record[1:].split()[0] in {f"{c}/layout" for c in layouts})]
        expected += [f"public {symbol}" for symbol in used]
        lines += [f"extern sl_provider.{name}", f"extern sl_init.{name}"]
        data += [f"expect{index}:"] + [f"    db {quote(line)},0" for line in expected] + ["    db 0"]
        data += [f"file{index}: db {quote(provider['file'])},0"]
        body += [f"    call sl_provider.{name}", f"    lea rdi,[rel expect{index}]",
                 f"    lea rsi,[rel file{index}]", "    call sl_check_provider"]
    body += [f"    call sl_init.{provider['name']}" for provider in providers]
    body += [f"    call sl_{module}.init" for module in inits]
    body += ["    add rsp,8", "    ret", ""]
    source = work / "startup.asm"
    source.write_text("\n".join(lines + data + ["section .text"] + body), encoding="ascii")
    return assemble(source, work / "startup.o")


def quote(text):
    return '"' + text + '"' if '"' not in text else ",".join(str(b) for b in text.encode())


def assemble(source, output, *defines):
    build.run("nasm", "-Werror", "--reproducible", "-f", "elf64",
              "-I", str(ROOT / "compiler/mvp") + "/", "-I", str(build.seed.ROOT / "src") + "/",
              "-DTARGET='linux-app-x64'", *defines, "-o", output, source.name, cwd=source.parent)
    return output


def main():
    if len(sys.argv) == 1 and not sys.stdin.isatty():
        os.execv(build.SLURB, [str(build.SLURB)])
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["check", "build", "test"])
    parser.add_argument("path", nargs="?", type=Path, default=Path.cwd())
    parser.add_argument("--target")
    args = parser.parse_args()
    path = args.path.resolve()
    directory = (path if path.is_dir() else path.parent) / "build" / "slurb"
    try:
        units = list(targets(path, args.target, args.command == "test"))
        if not units:
            raise ValueError("no matching target")
        libraries = dependencies(path, directory)
        for name, sources, entry, kind, native in units:
            status = compile_target(name, sources, entry, directory, args.command, kind, libraries, native)
            if status:
                print(f"{name}: test exited with {status}", file=sys.stderr)
                return 1
    except (OSError, ValueError, KeyError, TypeError, subprocess.CalledProcessError) as error:
        print(f"slurb: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
