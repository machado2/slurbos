"""Run focused regression checks from a built SlurbOS tree, using only temporary test data.

Run python build.py --host-only first. These checks exercise the local compiler,
its runtime, and the hosted kernel. No VM, real disk or source changes are needed.
Returns 1 for observed regressions. A traceback indicates a setup or harness error.
"""
import copy
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.dont_write_bytecode = True
import build
from compiler import metadata

DRIVER = [sys.executable, ROOT / "compiler/driver.py"]
MAIN = "[OnUnhandled(Std.ReportUnhandled)] int Main()"
WINDOWS = build.HOST == "windows"
failures = []
total = 0


def expect(label, passed, evidence):
    global total
    total += 1
    if not passed:
        failures.append(label)
    print(f"{'PASS' if passed else 'FAIL'}  {label}  {evidence}", flush=True)


def run(folder, *cmd, data=b"", must_pass=True, timeout=60, **environment):
    result = subprocess.run(cmd, input=data, capture_output=True, cwd=folder,
                            timeout=timeout, env=dict(os.environ, **environment))
    if must_pass and result.returncode:
        raise RuntimeError(cmd, result.returncode, result.stderr, result.stdout)
    return result


def put(folder, name, text):
    (folder / name).write_bytes(text.encode("utf-8"))


def package(parent, name, sources, kind="exe", dependency=None):
    folder = parent / name
    folder.mkdir()
    dep = ""
    if dependency:
        dep = f'[dependencies]\n{dependency}={{path="../{dependency}",target="{dependency}"}}\n'
    entry = 'entry="App.Main"\n' if kind == "exe" else ""
    put(folder, "slurb.toml", f'[package]\nname="{name}"\nversion="0.1.0"\n{dep}'
        f'[[target]]\nname="{name}"\nkind="{kind}"\nsources={sources}\n{entry}')
    return folder


def binary(p, name):
    return p / "build/slurb" / (name + build.EXE)


def library(p, name):
    return p / "build/slurb" / (name + ".dll" if WINDOWS else "lib" + name + ".so")


def provider_swap(work):
    provider = package(work, "coords", ["lib.slurb"], "dll")
    app = package(work, "client", ["app.slurb"], dependency="coords")
    source = """module Lib;
static let Scale: int = Prepare();
int Prepare() { File.WriteText("marker.txt", "init"); return 1; }
public class Pair {
    public int Left;
    public int Right;
    public Pair(int a, int b) { Left = a; Right = b; }
}
"""
    put(provider, "lib.slurb", source)
    put(app, "app.slurb", "module App; import Lib.Pair; " + MAIN +
        ' { let p = Pair(11, 22); Print($"{p.Left} {p.Right}\\n"); return 0; }')
    run(app, *DRIVER, "build")
    image = binary(app, "client")
    old, new = library(app, "coords"), library(provider, "coords")
    section = work / "coords.slmeta"
    run(work, "objcopy", "-O", "binary", "-j", ".slmeta", old, section)
    blob = section.read_bytes()
    unit = metadata.decode(blob, build.HOST)["Lib"]
    pair = next(t for t in unit["types"] if t["name"] == "Lib.Pair")
    expect("C1c Typed metadata records field identities and offsets",
           [(f["name"], f["offset"]) for f in pair["fields"]] == [("Left", 0), ("Right", 8)]
           and unit["package"] == "coords" and unit["functions"], pair["fields"])
    malformed = [blob[:-1], blob + blob, b"BAD!" + blob[4:],
                 blob.replace(b'"offset":8', b'"offset":0')]
    for bad in malformed:
        try:
            metadata.decode(bad, build.HOST)
        except ValueError:
            continue
        raise AssertionError("malformed SLMD record was accepted")
    expect("C1d Invalid SLMD records rejected", len(set(malformed)) == 4, len(malformed))
    marker = app / "marker.txt"
    baseline = run(app, image).stdout
    assert baseline == b"11 22\n" and marker.exists()
    marker.unlink()
    put(provider, "lib.slurb", source.replace("public int Left;\n    public int Right;",
                                              "public int Right;\n    public int Left;"))
    run(provider, *DRIVER, "build")
    abi = run(app, sys.executable, ROOT / "compiler/tools/abi.py", old, new, must_pass=False)
    expect("C1a Reject reordered fields in ABI report", abi.returncode == 1 and
           b"verdict  incompatible" in abi.stdout, abi.stdout.splitlines()[-1])
    old.write_bytes(new.read_bytes())
    prior = run(app, image, must_pass=False)
    initialized = marker.exists()
    run(app, *DRIVER, "build")
    fresh = run(app, image).stdout
    expect("C1b Reject reordered fields before initialization",
           prior.returncode != 0 and not initialized and fresh == baseline,
           f"old client {prior.stdout!r}, init {initialized}, rebuilt client {fresh!r}")


def deferred_libraries(work):
    leaf = package(work, "seed", ["lib.slurb"], "dll")
    lib = package(work, "deferred", ["lib.slurb"], "dll", "seed")
    app = package(work, "lateclient", ["app.slurb"], dependency="deferred")
    manifest = (app / "slurb.toml").read_text().replace('target="deferred"', 'target="deferred",load="lazy"')
    put(app, "slurb.toml", manifest)
    base = r"""module Seed;
static let N: int = First();
int First() { Print("seed\n"); return 7; }
public int SeedValue(int n) => N + n;"""
    api = r"""module Late;
import Seed.SeedValue;
public static let Factor: int = Prepare();
int Prepare() { Task.Yield(); Print("late\n"); return SeedValue(1); }
public int Add(int n) => Factor + n;
public T Identity<T>(T n) { Task.Yield(); return n; }"""
    put(leaf, "lib.slurb", base)
    put(lib, "lib.slurb", api)
    put(app, "app.slurb", r"""module App;
import Late.Factor;
import Late.Add;
import Late.Identity;
int Read(int n) => Add(n);
[OnUnhandled(Std.ReportUnhandled)]
int Main(Vector<string> args) {
    Print("main\n");
    if (args.Count == 0) { return 0; }
    if (args.Count == 1) { Print($"{Factor} {Add(5)}\n"); return 0; }
    if (args.Count == 2) {
        let a = start Identity<string>("joined");
        let r = wait a;
        Print($"{r.OrPropagate()} {Add(9)}\n");
        return 0;
    }
    if (args.Count == 3) {
        let a = start Read(10);
        let b = start Read(20);
        let x = wait a;
        let y = wait b;
        Print($"{x.OrPropagate()} {y.OrPropagate()}\n");
        return 0;
    }
    let a = spawn Read(3);
    let b = spawn Read(4);
    let z = Add(5);
    let x = wait a;
    let y = wait b;
    Print($"{x.OrPropagate()} {y.OrPropagate()} {z}\n");
    return 0;
}""")
    run(app, *DRIVER, "build")
    image = binary(app, "lateclient")
    direct, nested = library(app, "deferred"), library(app, "seed")
    original = direct.read_bytes()

    def invoke(n, **extra):
        return run(app, image, *(["x"] * n), **extra)

    for n, answer in enumerate((b"8 13\n", b"joined 17\n", b"18 28\n", b"11 12 13\n"), 1):
        for _ in range(12 if n == 4 else 1):
            result = invoke(n, SLURB_HEAP="count")
            if result.stdout != b"main\nseed\nlate\n" + answer or result.stderr != b"heap live 0\n":
                break
        expect(f"Deferred graph initialized once on first use, case {n}",
               result.stdout == b"main\nseed\nlate\n" + answer and result.stderr == b"heap live 0\n",
               (result.stdout, result.stderr))
    direct.unlink()
    result = invoke(0)
    expect("Unreached import does not open a missing library", result.stdout == b"main\n", result.stdout)
    result = invoke(1, must_pass=False)
    expect("Missing library rejected on a data access",
           result.returncode != 0 and result.stdout == b"main\n" and b"missing provider" in result.stderr,
           (result.returncode, result.stdout, result.stderr[:120]))
    for changed, path, replacement in (
            (lib, direct, api.replace("int Add(int n) => Factor + n", "int Add(bool n) => n ? 1 : 0")),
            (leaf, nested, base.replace("int SeedValue(int n) => N + n", "int SeedValue(bool n) => n ? N : 0"))):
        direct.write_bytes(original)
        put(changed, "lib.slurb", replacement)
        run(changed, *DRIVER, "build")
        path.write_bytes(library(changed, changed.name).read_bytes())
        rejected = invoke(3, must_pass=False)
        expect("Deferred replacement rejected before initialization of " + changed.name,
               rejected.returncode != 0 and rejected.stdout == b"main\n" and
               b"incompatible provider" in rejected.stderr,
               (rejected.returncode, rejected.stdout, rejected.stderr[:140]))


def provider_trace_tables(work):
    app = package(work, "traceclient", ["app.slurb"])
    deps, imports, calls = [], [], []
    for i in range(19):
        name = "mod" + str(i)
        root = package(work, name, ["lib.slurb"], "dll")
        put(root, "lib.slurb", f"module M{i}; enum Fault {{ Broken }} "
            f"public int Fail{i}() {{ fail Fault.Broken; }}")
        mode = "startup" if i % 2 == 0 else "lazy"
        deps.append(f'{name}={{path="../{name}",target="{name}",load="{mode}"}}')
        imports.append(f"import M{i}.Fail{i};")
        calls.append(f"let step{i} = try Fail{i}(); "
                     f'let n{i} = step{i} catch (e) => {{ let t = e.Trace; Print($"{{t[0]}}"); 0 }};')
    with (app / "slurb.toml").open("a", encoding="ascii") as f:
        f.write("\n[dependencies]\n" + "\n".join(deps) + "\n")
    put(app, "app.slurb", "module App;\n" + "\n".join(imports) + "\n" + MAIN +
        " {\n" + "\n".join(calls) + "\nreturn 0; }\n")
    run(app, *DRIVER, "build", timeout=180)
    result = run(app, binary(app, "traceclient"), SLURB_HEAP="count")
    expect("Trace names survive more than sixteen mixed startup and deferred providers",
           result.stdout == "".join(f"M{i}.Fail{i}" for i in range(19)).encode() and
           result.stderr == b"heap live 0\n", (result.stdout, result.stderr))


def unavailable_workers(work):
    # Assemble a private runtime with the first thread creation forced to
    # fail in each pool. Leave the OS and the normal runtime untouched.
    from compiler import driver
    from unittest.mock import patch
    original = driver.assemble

    def assemble(source, output, *defines):
        if source.name in ("linux.asm", "windows.asm"):
            for file, label in (("pool.inc", "pool_create"), ("tasks.inc", "start_worker")):
                body = (source.parent / file).read_text(encoding="ascii")
                pos = body.index("    mov eax,56\n    system", body.index(label + ":\n"))
                replacement = f"""; Synthetic EAGAIN once, then exercise normal recovery.
section .data
..@test_{label}: db 1
section .text
    xor eax,eax
    xchg al,[rel ..@test_{label}]
    test al,al
    jz .real_clone
    mov rax,-11
    jmp .cloned
.real_clone:
    mov eax,56
    system
.cloned:"""
                put(output.parent, file, body[:pos] + replacement + body[pos + len("    mov eax,56\n    system"):])
            # Assemble in the private work directory, where NASM resolves
            # quoted includes before its normal search directories.
            put(output.parent, source.name, source.read_text(encoding="ascii"))
            source = output.parent / source.name
        return original(source, output, *defines)

    source = work / "unavailable.slurb"
    put(work, source.name, r"""module App;
int Submit(int n) {
    let data = [n];
    let t = Executor.Submit(() => data[0] + 0);
    let r = wait t;
    return r.OrPropagate();
}
int ReadFile() {
    let value = File.ReadText("input");
    return value.Count;
}
int Tick() => 3;
[OnUnhandled(Std.ReportUnhandled)]
int Main() {
    let failed = try Submit(7);
    let a = failed catch (e) => e.Is<IoError>() ? 1 : 0;
    let tick = start Tick();
    let attempt = try ReadFile();
    let b = attempt catch (e) => e.Is<IoError>() ? 2 : 0;
    let retryRead = try ReadFile();
    let done = wait tick;
    let good = retryRead.OrPropagate();
    Print($"{a} {b} {done.OrPropagate()} {good} {Submit(5)}\n");
    return 0;
}""")
    put(work, "input", "test")
    with patch.object(driver, "assemble", assemble):
        driver.compile_target("unavailable", [source], "App.Main", work, "build")
    result = run(work, work / ("unavailable" + build.EXE), SLURB_HEAP="count", timeout=15)
    expect("Recovery after root and I/O worker creation failures",
           result.stdout == b"1 2 3 4 5\n" and result.stderr == b"heap live 0\n",
           (result.stdout, result.stderr))


def task_results(work):
    provider = package(work, "results", ["lib.slurb"], "dll")
    app = package(work, "taskclient", ["app.slurb"], dependency="results")
    put(provider, "lib.slurb", r"""module Provider;
public T Identity<T>(T x) { Task.Yield(); return x; }
public Vector<T> Pack<T>(T x) {
    let mut v = Vector<T>();
    v.Add(x);
    return v;
}
public Thread<Vector<int>> Go(int n) => spawn Pack(n);""")
    put(app, "app.slurb", r"""module App;
import Provider.Identity;
import Provider.Pack;
import Provider.Go;
[OnUnhandled(Std.ReportUnhandled)]
int Main() {
    let a = start Pack(17);
    let r = wait a;
    let v = r.OrPropagate();
    let b = spawn Identity<Vector<int>>(v);
    let rb = wait b;
    let v2 = rb.OrPropagate();
    let c = Go(25);
    let rc = wait c;
    let v3 = rc.OrPropagate();
    Print($"{v2[0] + v3[0]}\n");
    return 0;
}""")
    run(app, *DRIVER, "build")
    result = run(app, binary(app, "taskclient"), SLURB_HEAP="count")
    expect("Generic task results, waits and executor lifetime across libraries",
           result.stdout == b"42\n" and result.stderr == b"heap live 0\n", (result.stdout, result.stderr))


def generic_errors(work):
    provider = package(work, "errors", ["lib.slurb"], "dll")
    app = package(work, "receiver", ["app.slurb"], dependency="errors")
    put(provider, "lib.slurb", """module FailureLib;
public class Invalid<T> {
    public T Value;
    public Invalid(T value) { Value = value; }
}
public enum Failed<T> { Missing, Bad(T) }
class Tag { public Tag() {} }
public int NameConflict() { fail Invalid<Tag>(Tag()); }
public int Reject<T>(T value) { fail Invalid<T>(value); }
public int Missing<T>(T value) { fail Failed<T>.Bad(value); }
public string Identify<T>(T value) => typeOf<Invalid<T>>();
""")
    put(app, "app.slurb", r"""module App;
import FailureLib.Invalid;
import FailureLib.Failed;
import FailureLib.NameConflict;
import FailureLib.Reject;
import FailureLib.Missing;
import FailureLib.Identify;
class Tag { public Tag() {} }
string Explain(AnyError error) {
    if (error.Is<Invalid<Tag>>()) { return "local"; }
    if (error.Is<Failed<string>>()) { return "enum"; }
    let projected = error.As<Invalid<string>>();
    return match projected {
        Some(item) => $"string {item.Value}",
        None => "foreign",
    };
}
string Check(Result<int> result) => match result { Ok(_) => "unexpected", Err(error) => Explain(error) };
[OnUnhandled(Std.ReportUnhandled)]
int Main() {
    Print($"{Check(try NameConflict())} {Check(try Reject(Tag()))} {Check(try Reject("hello"))} {Check(try Missing("bad"))}\n");
    Print($"{Identify(Tag())}\n");
    return 0;
}""")
    run(app, *DRIVER, "build")
    caught = run(app, binary(app, "receiver"), SLURB_HEAP="count")
    expect("Generic error identity and release across libraries",
           caught.stdout == b"foreign local string hello enum\nFailureLib.Invalid<App.Tag>\n"
           and caught.stderr == b"heap live 0\n", (caught.stdout, caught.stderr))

    # The expanded strings alone exceed the original 4 MiB static pool.
    put(work, "growing.slurb", r"""module Growing;
int Grow<T>(int n) {
    if (n == 0) { return 0; }
    return 1 + Grow<Vector<T>>(n - 1);
}
[OnUnhandled(Std.ReportUnhandled)]
int Main() {
    if (Grow<int>(1050) != 1050) { return 1; }
    if (Grow<int>(1050) != 1050) { return 2; }
    Print("ok\n");
    return 0;
}""")
    run(work, *DRIVER, "build", "growing.slurb")
    result = run(work, binary(work, "growing"), SLURB_HEAP="count")
    expect("Descriptor storage grows beyond a fixed pool",
           result.stdout == b"ok\n" and result.stderr == b"heap live 0\n", result.stderr)


def generic_metadata(work):
    provider = package(work, "genericapi", ["lib.slurb"], "dll")
    app = package(work, "genericclient", ["app.slurb"], dependency="genericapi")
    source = """module Lib;
static let Scale: int = Prepare();
int Prepare() { File.WriteText("marker.txt", "init"); return 1; }
int Unused(int x) => x;
public interface Source<T> { T Read(); }
public class Adapter : Source<int> {
    public Adapter() {}
    public int Read() => 7;
}
public class Node<T> {
    public Vector<Node<T>> Children;
    public T Item;
    public Node(T value) { Item = value; Children = Vector<Node<T>>(); }
}
public class Holder<T> where T : Source<int> {
    public T Item;
    public Holder(T value) { Item = value; }
}
public int Choose<T,U>(T x, U y) where T : Clone => 3;
public int Probe<T>(in T value) where T : Source<int> => 4;
string Describe<T>(in T value) => typeOf<T>();
public string Nested<T>(T value) {
    let values = [value];
    return Describe(in values);
}
"""
    put(provider, "lib.slurb", source)
    put(app, "app.slurb", """module App;
import Lib.Source; import Lib.Adapter; import Lib.Choose; import Lib.Probe; import Lib.Nested;
class Feed : Source<int> { public Feed() {} public int Read() => 7; }
""" + MAIN + """ {
    let adapter = Adapter();
    Assert(Choose(1, 2) + Probe(in Feed()) == adapter.Read());
    Assert(Nested("x") == "Vector<string>");
    return 0;
}""")
    run(app, *DRIVER, "build")
    image = binary(app, "genericclient")
    old, new = library(app, "genericapi"), library(provider, "genericapi")
    marker = app / "marker.txt"
    run(app, image)
    assert marker.exists()
    marker.unlink()
    section = work / "generic.slmeta"
    run(work, "objcopy", "-O", "binary", "-j", ".slmeta", old, section)
    unit = metadata.decode(section.read_bytes(), build.HOST)["Lib"]
    types = {t["name"]: t for t in unit["types"]}
    probe = next(f for f in unit["functions"] if f["name"] == "Lib.Probe")
    template = next(d for d in unit["descriptors"] if d["type"] == "vp0")
    node = types["Lib.Node"]
    shape = metadata.shapes(unit)["Lib.Node/shape"]
    expect("SLMD recursive generic identity",
           unit["typeGraph"][node["fields"][0]["type"]]["arguments"] == ["sLib@Node.p0."]
           and shape.count("Lib.Node=") == 1, shape)
    expect("SLMD generic slot, bound and hidden argument layout",
           types["Lib.Source"]["slots"][0]["result"] == "p0" and
           [a["offset"] for a in types["Lib.Holder"]["hidden"]] == [8, 16] and
           [a["offset"] for a in probe["hidden"]] == [32, 16] and
           probe["hidden"][1]["interface"] == "nLib@Source$1." and
           template["size"] == 40 and template["operations"]["identity"] == 32 and
           template["context"] == [dict(parameter=0, offset=-8)], probe["hidden"])
    for table, index, key, value in [
            ("functions", unit["functions"].index(probe), "hidden", []),
            ("types", unit["types"].index(types["Lib.Source"]), "parameters", 2),
            ("descriptors", unit["descriptors"].index(template), "context", []),
            ("descriptors", unit["descriptors"].index(template), "size", 32),
            ("typeGraph", "vp0", "arguments", ["p1"])]:
        invalid = copy.deepcopy(unit)
        invalid[table][index][key] = value
        try:
            metadata.encode(invalid, build.HOST)
        except ValueError:
            continue
        raise AssertionError(f"accepted inconsistent {table} {key}")
    expect("SLMD rejects inconsistent generic records", True, "four tables")
    original = old.read_bytes()
    for before, after, compatible in [
            ("int Unused(int x) => x;", "bool Unused(bool x) => x;", True),
            ("where T : Clone", "where U : Clone", False),
            ("where T : Source<int> =>", "where T : Source<long> =>", False),
            ("Adapter : Source<int>", "Adapter", False),
            ("T Read()", "T? Read()", False)]:
        replacement = source.replace(before, after)
        if before == "T Read()":
            # Update the implementation so the replacement itself remains valid.
            replacement = replacement.replace("int Read() => 7", "int? Read() => Some(7)")
        put(provider, "lib.slurb", replacement)
        run(provider, *DRIVER, "build")
        report = run(app, sys.executable, ROOT / "compiler/tools/abi.py", old, new, must_pass=False)
        old.write_bytes(new.read_bytes())
        result = run(app, image, must_pass=False)
        expect("Generic replacement " + after, report.returncode == (0 if compatible else 1)
               and marker.exists() == compatible and (result.returncode == 0) == compatible
               and (compatible or b"incompatible provider" in result.stderr)
               and (after != "Adapter" or b"Adapter/shape" in result.stderr),
               (report.stdout.splitlines()[-1:], result.returncode, result.stderr[:90]))
        marker.unlink(missing_ok=True)
        old.write_bytes(original)


def compiler_tables(work):
    # The GUI utilities exposed this in the exports pass when two imports
    # with the same short name were both beyond byte 46340.
    clash = b"module L;\n" + b" " * 50000 + b"import One.Press;\nimport Two.Press;\n"
    header = b"int Press(int value) "
    contracts = b"".join(b"#class " + owner + b".Press %d\n" % len(header) + header
                        for owner in (b"One", b"Two"))
    for prefix in (b"", b"#exports\n", contracts, contracts + b"#exports\n"):
        result = run(work, build.SLURB, data=prefix + clash, must_pass=False)
        expect("Late duplicate import " + ("typed " if prefix.startswith(b"#class") else "") +
               ("exports" if prefix.endswith(b"#exports\n") else "emit"),
               result.returncode == 1 and result.stderr.splitlines() ==
               [b"3:12: duplicate function", b"2:50012: note: previous declaration"],
               result.stderr[:160])
    split = clash.replace(b"import Two", b"int A() { return Press(1); }\nmodule L;\nimport Two")
    result = run(work, build.SLURB, data=contracts + split + b"int B() { return Press(2); }\n")
    expect("Typed imports remain file-local",
           re.findall(rb"^sl_refcall (\w+)\.Press,1", result.stdout, re.M) == [b"One", b"Two"],
           result.stdout[-160:])

    # The last methods and the last closure formerly overlapped unrelated
    # type, module-storage and ownership tables. Exercise them together.
    rows = ["module Large;", "static let Sentinel: int = 17;"]
    for i in range(128):
        rows.append(f"class C{i} {{ public C{i}() {{}}")
        rows += [f"public T Echo{k}<T>(T x) => x;" for k in range(23)]
        rows.append("}")
    rows += [f"int F{i}() {{ let f = () => {i}; return f(); }}" for i in range(1100)]
    rows += [f"int F{i}() => {i};" for i in range(1100, 1870)]
    rows += ["int Forward<T>(T x) => F1869();",
             MAIN + " { let c = C127(); return c.Echo22(Forward(Sentinel)) - F1099(); }"]
    source = "\n".join(rows).encode()
    compiled = run(work, build.SLURB, data=source, must_pass=False, timeout=100)
    expect("Dense function, method and closure tables", compiled.returncode == 0 and
           compiled.stdout.count(b"; md function ") == 1872 + 128 * 24 and
           b"sl_Large.C127.Echo22" in compiled.stdout and b"sl_Large.F1869" in compiled.stdout,
           (compiled.returncode, compiled.stdout.count(b"; md function "), compiled.stderr[:130]))
    rejected = run(work, build.SLURB, data=source + b"\nint Extra() => 0;", must_pass=False)
    expect("Reject the first excess function", rejected.returncode == 1 and
           b"too many functions" in rejected.stderr, rejected.stderr[:130])
    excess = run(work, build.SLURB, data=source + b"\nclass C128 { public C128() {} }", must_pass=False)
    expect("Reject the first excess class", excess.returncode == 1 and
           b"class limit" in excess.stderr, excess.stderr[:130])

    # Execute through the last method and its generic witness. Keep classes
    # in the old parameter/result ranges alive across dynamic dispatch.
    p = package(work, "wide", ["wide.slurb"])
    rows = ["module App;", "interface Score { int Value(); }",
            "interface Apply<T> { T Read<U>(U item) where U : Score; }"]
    for i in range(127):
        rows.append(f"class C{i} : Score {{ public C{i}() {{}} public int Value() => {i}; }}")
    rows.append("class C127 : Apply<int> { public C127() {}")
    rows += [f"public int Pad{i}() => {i};" for i in range(22)]
    rows += ["public int Read<V>(V item) where V : Score => item.Value() + Pad21(); }",
             "int Use(in Apply<int> op) => op.Read(C32()) + op.Read(C40()) + op.Read(C64());",
             "C126 Build() => C126();", MAIN + """ {
    let op = C127();
    let result = try Build();
    let opt: C100? = Some(C100());
    let value = match result { Ok(v) => v.Value(), Err(_) => -1 };
    let other = opt?.Value() ?? -1;
    Print($"{Use(in op)} {value} {other}\\n");
    return 0;
}"""]
    put(p, "wide.slurb", "\n".join(rows))
    run(p, *DRIVER, "build")
    out = run(p, binary(p, "wide")).stdout
    expect("High class IDs preserve interface dispatch, results and options",
           out == b"199 126 100\n", out[:100])


def transfer_contracts(work):
    provider = package(work, "shipping", ["lib.slurb"], "dll")
    caller = package(work, "sender", ["app.slurb"], dependency="shipping")
    siblings = package(work, "siblings", ["app.slurb", "lib.slurb"])
    source = r"""module Jobs;
static let Ready: int = Initialize();
int Initialize() { Print("init\n"); return 1; }
int Use<T>(T item) => 7;
public int Forward<A, B>(A ignored, B item) => Launch(item);
[ThreadBound]
class Panel { public int N; public Panel() { N = 4; } }
public fn() -> int Create() { let p = Panel(); return () => p.N; }
int Read<T>(in T item) => 9;
public fn() -> int Capture<A,B>(A ignored, B item) => () => Read(in item);
public int RunHere(fn() -> int f) => f();
public int Submit(fn() -> int f) => RunAway(f);
int RunAway(fn() -> int f) {
    let h = Executor.Submit(f);
    let result = wait h;
    return result.OrPropagate();
}
public int Launch<T>(T value) {
    let h = spawn Use(value);
    let result = wait h;
    return result.OrPropagate();
}
public class Worker<T> {
    public Worker() {}
    public int Run(T item) => Launch(item);
}
"""
    client = r"""module App;
import Jobs.Forward;
import Jobs.Worker;
import Jobs.Create;
import Jobs.Capture;
import Jobs.Submit;
import Jobs.RunHere;
[ThreadBound]
class Window { public Window() {} }
[OnUnhandled(Std.ReportUnhandled)]
int Main() {
    let w = Worker<int>();
    Print($"{Forward(Window(), 5)} {w.Run(6)} {RunHere(Create())} {Submit(() => 2)} {Submit(Capture(Window(), 3))} {RunHere(Capture(4, Window()))}\n");
    return 0;
}"""
    put(provider, "lib.slurb", source)
    put(siblings, "lib.slurb", source)
    for project in (caller, siblings):
        put(project, "app.slurb", client)
        run(project, *DRIVER, "build")
        result = run(project, binary(project, project.name), SLURB_HEAP="count")
        expect("Only transferred arguments must cross threads in " + project.name,
               result.stdout == b"init\n7 7 4 2 9 9\n" and result.stderr == b"heap live 0\n", (result.stdout, result.stderr))
        for variant in (client.replace(", 5)", ", Window())"),
                        client.replace("RunHere(Create())", "Submit(Create())"),
                        client.replace("RunHere(Capture", "Submit(Capture"),
                        client.replace("RunHere(Create())", "LaunchLocal()").replace(
                            "[OnUnhandled", "int LaunchLocal() { let f = Create(); let t = spawn f(); return 1; }\n[OnUnhandled"),
                        client.replace("Worker<int>", "Worker<Window>").replace(".Run(6)", ".Run(Window())")):
            put(project, "app.slurb", variant)
            rejected = run(project, *DRIVER, "build", must_pass=False)
            expect("Imported thread restriction in " + project.name,
                   rejected.returncode == 1 and b"thread-bound value" in rejected.stderr, rejected.stderr[:160])
    old = library(caller, "shipping")
    section = work / "shipping.slmeta"
    run(work, "objcopy", "-O", "binary", "-j", ".slmeta", old, section)
    unit = metadata.decode(section.read_bytes(), build.HOST)["Jobs"]
    masks = {f["name"]: f["transfer"] for f in unit["functions"]}
    expect("Generic launch and forwarding in SLMD",
           masks["Jobs.Forward"] == 2 and masks["Jobs.Worker.Run"] == masks["Jobs.Launch"] == 1, masks)
    expect("Closure environment contracts in SLMD",
           masks["Jobs.Create"] == 65536 and masks["Jobs.Capture"] == 2 << 26 and
           masks["Jobs.RunHere"] == 0 and masks["Jobs.Submit"] == 256, masks)
    changed = source.replace("=> Launch(item);", "=> Launch(ignored);", 1)
    put(provider, "lib.slurb", changed)
    run(provider, *DRIVER, "build")
    old.write_bytes(library(provider, "shipping").read_bytes())
    result = run(caller, binary(caller, caller.name), must_pass=False)
    expect("A replacement transferring a different argument must not initialize",
           result.returncode == 1 and b"Forward/shape" in result.stderr and not result.stdout, result.stderr[:160])


def generic_witnesses(work):
    sample = ROOT / "compiler/tests/conformance"
    source = "module Lib;\n"
    for name in ("interface_method_context", "interface_method_overload"):
        decl = (sample / (name + ".slurb")).read_text().split("[OnUnhandled", 1)[0]
        source += decl[decl.index("public interface"):]
    provider = package(work, "witness", ["lib.slurb"], "dll")
    caller = package(work, "calls", ["app.slurb"], dependency="witness")
    put(provider, "lib.slurb", source)
    put(caller, "app.slurb", """module App;
import Lib.Points; import Lib.Pair; import Lib.Calls; import Lib.Score; import Lib.Echo;
import Lib.IntRead; import Lib.Convert; import Lib.ReadBoth;
import Lib.Add; import Lib.Simple; import Lib.First; import Lib.Second; import Lib.Sum;
int Direct(in Calls<string> c) => c.Add("hello", Points(8));
int Reader(in IntRead r) => r.Read(0);
int Converted(in Convert<string> c) => c.Echo("hi", 15);
class Mine<T> : Convert<T> {
    public Mine() {}
    public B Echo<B>(T item, B value) => value;
}
[OnUnhandled(Std.ReportUnhandled)]
int Main() {
    let v = Pair<Points, string>(Points(9));
    let n = Sum(in v, "z");
    let r = ReadBoth();
    let mine = Mine<string>();
    Print($"{Add(in v)} {Direct(in v)} {n} {Simple(in v)} {Reader(in r)} {First(in r)} {Second(in r)} {Converted(in r)} {Second(in mine)}\\n");
    return 0;
}
""")
    run(caller, *DRIVER, "build")
    result = run(caller, binary(caller, "calls"), SLURB_HEAP="count")
    expect("Generic interface dispatch with imported and local implementations",
           result.stdout == b"13 17 23 31 2 42 42 15 42\n" and result.stderr == b"heap live 0\n",
           (result.stdout, result.stderr))
    section = work / "dispatch.slmeta"
    run(work, "objcopy", "-O", "binary", "-j", ".slmeta", library(caller, "witness"), section)
    unit = metadata.decode(section.read_bytes(), build.HOST)["Lib"]
    calls = next(t for t in unit["types"] if t["name"] == "Lib.Calls")
    slot = calls["slots"][0]
    impl = next(f for f in unit["functions"] if f["name"] == "Lib.Pair.Add")
    overload = next(c for c in unit["conformances"] if c["interface"] == "nLib@IntRead.")
    expect("SLMD distinguishes method slots and the receiver's hidden arguments",
           slot["parameters"] == ["p0", "p1"] and impl["parameters"] == ["p1", "p2"] and
           [h["parameter"] for h in slot["hidden"]] == [1, 1] and
           [h["parameter"] for h in impl["hidden"]] == [0, 1, 2, 0, 2] and
           overload["slots"] == ["Lib.ReadBoth.Read$1"], (slot, overload))
    overload["slots"] = ["Lib.ReadBoth.Read"]
    try:
        metadata.encode(unit, build.HOST)
    except ValueError:
        expect("SLMD rejects the wrong overload in an interface slot", True, overload["slots"])
    else:
        raise AssertionError("accepted an incompatible overload")


def bound_inference(work):
    sample = (ROOT / "compiler/tests/conformance/bound_inference.slurb").read_text()
    declarations, entry = sample.split("[OnUnhandled", 1)
    source = "module Sources;\n" + declarations[declarations.index("public interface"):]
    symbols = ("Source", "Number", "Value", "Fetch", "Direct", "Relay", "Twice", "Inner",
               "Shelf", "Deep", "DirectRelay", "Reader")
    client = "module App;\n" + "".join(f"import Sources.{name};\n" for name in symbols)
    client += "[OnUnhandled" + entry
    provider = package(work, "sources", ["lib.slurb"], "dll")
    caller = package(work, "caller", ["app.slurb"], dependency="sources")
    put(provider, "lib.slurb", source)
    put(caller, "app.slurb", client)
    run(caller, *DRIVER, "build")
    result = run(caller, binary(caller, "caller"), SLURB_HEAP="count")
    expect("Nested and forwarded interface inference across libraries",
           result.stdout == b"8 x 13 8 x 15 x 8 x 8\n" and result.stderr == b"heap live 0\n",
           (result.stdout, result.stderr))
    put(caller, "app.slurb", client.replace("Fetch(in b)", "Fetch<Value<string>, int>(in b)"))
    result = run(caller, *DRIVER, "build", must_pass=False)
    expect("A generic receiver cannot supply a different interface instance",
           result.returncode == 1 and b"type argument does not conform" in result.stderr,
           result.stderr[:160])


def imported_method_origins(work):
    sample = (ROOT / "compiler/tests/conformance/method_sources.slurb").read_text()
    declarations, entry = sample.split("[OnUnhandled", 1)
    source = declarations[declarations.index("public interface"):]
    source = "module Records;\n" + source
    client = """module App;
import Records.Record;
import Records.Selector;
import Records.Via;
import Records.Dispatch;
[OnUnhandled""" + entry
    provider = package(work, "methods", ["lib.slurb"], "dll")
    caller = package(work, "methodcaller", ["app.slurb"], dependency="methods")
    siblings = package(work, "siblings", ["app.slurb", "lib.slurb"])
    put(provider, "lib.slurb", source)
    put(siblings, "lib.slurb", source)
    for project in (caller, siblings):
        put(project, "app.slurb", client)
        run(project, *DRIVER, "build")
        program = binary(project, project.name)
        result = run(project, program, SLURB_HEAP="count")
        expect("Direct and interface method loans in " + project.name,
               result.stdout == b"3 8 15 8 15 20\n" and result.stderr == b"heap live 0\n",
               (result.stdout, result.stderr))
    old = library(caller, "methods")
    section = work / "method.slmeta"
    run(work, "objcopy", "-O", "binary", "-j", ".slmeta", old, section)
    unit = metadata.decode(section.read_bytes(), build.HOST)["Records"]
    origins = {f["name"]: f["origin"] for f in unit["functions"]}
    expect("Method SLMD distinguishes receiver, arguments and dispatch",
           origins["Records.Record.Choose"] == "receiver,2"
           and origins["Records.Record.Argument"] == "1"
           and origins["Records.Record.Last"] == "2"
           and origins["Records.Record.Forward"] == "receiver"
           and origins["Records.Dispatch"] == origins["Records.Via"] == "all", origins)
    put(provider, "lib.slurb", source.replace("return b;", "return a;"))
    run(provider, *DRIVER, "build")
    old.write_bytes(library(provider, "methods").read_bytes())
    result = run(caller, binary(caller, caller.name), must_pass=False)
    expect("Changed method source invalidates the old client",
           result.returncode == 1 and b"Record.Choose/shape" in result.stderr
           and not result.stdout, result.stderr[:160])


def inferred_origins(work):
    source = """module Lib;
static let Marker: int = Prepare();
int Prepare() { File.WriteText("origin-init", "ok"); return 1; }
public in int Either(in int a, in int b, in int c, bool first) {
    if (first) { return a; }
    return c;
}
public in T Pick<T>(in T a, in T b) => a;
public ref int Second(ref int a, ref int b) => b;
public in int Forward(in int a, in int b, in int c) => Either(in c, in a, in b, false);
"""
    client = """module App;
import Lib.Either;
import Lib.Pick;
import Lib.Second;
import Lib.Forward;
""" + MAIN + """ {
    let mut x = 3; let mut y = 5; let mut z = 7;
    let a = Either(in x, in y, in z, false); y = 6;
    let one = *a; let b = Forward(in x, in y, in z); x = 9;
    let c = Pick(in x, in y);
    let value = one + *b + *c;
    let d = Second(ref y, ref z); y = 11; *d = 8;
    return value + y + z - 41;
}"""
    combined = package(work, "together", ["app.slurb", "lib.slurb"])
    provider = package(work, "chosen", ["lib.slurb"], "dll")
    app = package(work, "caller", ["app.slurb"], dependency="chosen")
    put(combined, "app.slurb", client)
    put(combined, "lib.slurb", source)
    put(provider, "lib.slurb", source)
    put(app, "app.slurb", client)
    for project in (combined, app):
        run(project, *DRIVER, "build")
        program = binary(project, project.name)
        result = run(project, program, SLURB_HEAP="count")
        expect("Precise multi-module lenders in " + project.name, result.stderr == b"heap live 0\n", result.stderr)
    section = work / "chosen.slmeta"
    old = library(app, "chosen")
    run(work, "objcopy", "-O", "binary", "-j", ".slmeta", old, section)
    unit = metadata.decode(section.read_bytes(), build.HOST)["Lib"]
    origins = {f["name"]: f["origin"] for f in unit["functions"] if f["public"]}
    expect("SLMD emits canonical subsets", origins == {
        "Lib.Either": "1,3", "Lib.Pick": "1", "Lib.Second": "2", "Lib.Forward": "2,3"}, origins)
    for invalid in ["", "0", "3,1", "1,1", "1,4", "1,2,3", "1,9", "0,1"]:
        altered = copy.deepcopy(unit)
        next(f for f in altered["functions"] if f["name"] == "Lib.Either")["origin"] = invalid
        try:
            metadata.encode(altered, build.HOST)
        except ValueError:
            continue
        raise AssertionError(f"accepted invalid origin set {invalid}")
    marker = app / "origin-init"
    marker.unlink()
    changed = source.replace("return c;", "return b;")
    put(combined, "lib.slurb", changed)
    result = run(combined, *DRIVER, "build", must_pass=False)
    expect("Cached caller rechecked when the returned origin changes",
           result.returncode == 1 and b"conflicting live loan" in result.stderr, result.stderr[:140])
    put(provider, "lib.slurb", changed)
    run(provider, *DRIVER, "build")
    new = library(provider, "chosen")
    report = run(app, sys.executable, ROOT / "compiler/tools/abi.py", old, new, must_pass=False)
    old.write_bytes(new.read_bytes())
    result = run(app, binary(app, "caller"), must_pass=False)
    expect("Changed lender contract rejected before library initialization",
           report.returncode == 1 and result.returncode == 1 and not marker.exists()
           and b"incompatible provider" in result.stderr, result.stderr[:160])


def imported_loans(work):
    lib = package(work, "origins", ["lib.slurb"], "dll")
    app = package(work, "borrower", ["app.slurb"], dependency="origins")
    put(lib, "lib.slurb", """module Lib;
public in int Forward(in int a) => a;
public in int Either(in int a, in int b, bool first) { if (first) { return a; } return b; }
public ref int Select(ref int a, ref int b, bool first) { if (first) { return a; } return b; }
public ref int Target(in int a, ref int b) => b;
public in T Pick<T>(in T a, in T b, bool first) { if (first) { return a; } return b; }
""")
    prefix = ("module App; import Lib.Forward; import Lib.Either; import Lib.Select; import Lib.Target; import Lib.Pick; " +
              MAIN + " { let mut x = 3; let mut y = 5; ")
    put(app, "app.slurb", prefix + """
        let a = Either(in x, in y, true);
        if (a.Copy() != 3) { return 1; }
        let b = Pick(in x, in y, false);
        if (b.Copy() != 5) { return 2; }
        let c = Select(ref x, ref y, false);
        *c = 7;
        let d = Target(in x, ref y);
        x = 6;
        *d = *d + 1;
        return x + y - 14;
    }""")
    run(app, *DRIVER, "build")
    run(app, binary(app, "borrower"), SLURB_HEAP="poison")
    expect("Imported shared, generic and exclusive loans", True, "both branches and access modes")
    for call in ("Either(in x, in y, false)", "Pick(in x, in y, true)", "Select(ref x, ref y, true)"):
        for owner in ("x", "y"):
            put(app, "app.slurb", prefix + f"let r = {call}; {owner} = 1; return r.Copy(); }}")
            result = run(app, *DRIVER, "build", must_pass=False)
            expect("Imported loan protects " + owner + " for " + call,
                   result.returncode == 1 and b"conflicting live loan" in result.stderr, result.stderr[:160])
    put(app, "app.slurb", prefix + "let r = Either(in x, in y, false); "
        "let forwarded = Forward(in r); y = 10; return forwarded.Copy(); }")
    result = run(app, *DRIVER, "build", must_pass=False)
    expect("Forwarding retains additional loan origins",
           result.returncode == 1 and b"conflicting live loan" in result.stderr, result.stderr[:160])
    section = work / "loans.slmeta"
    run(work, "objcopy", "-O", "binary", "-j", ".slmeta", library(app, "origins"), section)
    unit = metadata.decode(section.read_bytes(), build.HOST)["Lib"]
    for name, expected, invalid in [("Either", "all", "1"), ("Pick", "all", "2"),
                                    ("Target", "2", "all"), ("Target", "2", "1")]:
        altered = copy.deepcopy(unit)
        fn = next(f for f in altered["functions"] if f["name"] == "Lib." + name)
        assert fn["origin"] == expected
        fn["origin"] = invalid
        try:
            metadata.encode(altered, build.HOST)
        except ValueError:
            continue
        raise AssertionError(f"accepted invalid loan origin {name} {invalid}")
    expect("SLMD verifies complete lender sets", True, "four invalid origins")


def transitive_metadata(work):
    # Consumers explicitly import every name needed to parse a declaration.
    # Binding must still close over indirect types, independent of unit order.
    folder = package(work, "depth", ["tree.slurb", "branch.slurb", "leaf.slurb"], "dll")
    put(folder, "leaf.slurb", """module Leaf;
public class Item<T> { public T Value; public Item(T v) { Value = v; } }""")
    put(folder, "branch.slurb", """module Branch; import Leaf.Item;
public class Twig<T> { public Item<T> Child; public Twig(T v) { Child = Item<T>(v); } }""")
    put(folder, "tree.slurb", """module Tree; import Leaf.Item; import Branch.Twig;
public class Root<T> { public Twig<T> Left; public Root(T v) { Left = Twig<T>(v); } }""")
    run(folder, *DRIVER, "build")
    section = work / "depth.slmeta"
    run(work, "objcopy", "-O", "binary", "-j", ".slmeta", library(folder, "depth"), section)
    units = metadata.decode(section.read_bytes(), build.HOST)
    shape = metadata.shapes(units["Tree"])["Tree.Root/shape"]
    expect("SLMD transitive generic representation",
           [part.split("=")[0] for part in shape.split("|")[2:]] ==
           ["Branch.Twig", "Leaf.Item", "Tree.Root"], shape)


def publication(work):
    provider = package(work, "mathlib", ["lib.slurb"], "dll")
    app = package(work, "consumer", ["app.slurb"], dependency="mathlib")
    put(app, "app.slurb", "module App; import Lib.Value; " + MAIN + " => Value(1) - 1;")
    image = binary(app, "consumer")
    lib = library(app, "mathlib")
    for cmd in ("check", "build"):
        put(provider, "lib.slurb", "module Lib; public int Value(int x) => x;")
        run(app, *DRIVER, "build")
        run(app, image)
        before = (image.read_bytes(), lib.read_bytes())
        if cmd == "check":
            put(provider, "lib.slurb", "module Lib; public int Value(int x) => x+1;")
            run(app, *DRIVER, "check")
            expect("C2 Successful check leaves installed dependencies alone",
                   before == (image.read_bytes(), lib.read_bytes()) and not library(provider, "mathlib").exists(),
                   "published target and provider")
        put(provider, "lib.slurb", "module Lib; public int Value(bool x) => 2;")
        rejected = run(app, *DRIVER, cmd, must_pass=False)
        after = (image.read_bytes(), lib.read_bytes())
        prior = run(app, image, must_pass=False)
        expect("C2 Keep working package after failed " + cmd,
               rejected.returncode == 1 and before == after and prior.returncode == 0,
               f"command exit {rejected.returncode}, library changed {before[1] != after[1]}, "
               f"old client exit {prior.returncode} {prior.stderr.strip()!r}")


def returned_places(work):
    code = """module Fields;
class Named {
    public string Name;
    public Named(string name) { Name = name; }
    public in string Label() => Name;
}
in string Text(in Named n) => n.Name;
void Use(int i) {
    let n = Named($"item{i}");
    let a = n.Label();
    let b = Text(in n);
    if (a.Copy() != b.Copy()) { panic("field mismatch"); }
}
"""
    put(work, "fields.slurb", code + MAIN +
        " { let mut i = 0; while (i < 100) { Use(i); i += 1; } return 0; }")
    run(work, *DRIVER, "build", "fields.slurb")
    result = run(work, binary(work, "fields"), SLURB_HEAP="count", must_pass=False)
    expect("Returning shared fields keeps no ownerless cells",
           result.returncode == 0 and result.stderr == b"heap live 0\n", result.stderr[:100])
    for expr in ('"constant"', 'n.Name.Copy()'):
        put(work, "fields.slurb", code + "in string Bad(in Named n) => " + expr + "; " + MAIN + " => 0;")
        result = run(work, *DRIVER, "check", "fields.slurb", must_pass=False)
        expect("Reject borrowed result from " + expr, result.returncode == 1 and
               b"borrowed return requires a place" in result.stderr, result.stderr[:140])


def reborrows(work):
    prelude = """module Loans;
in int Either(in int a, in int b, bool first) { if (first) { return a; } return b; }
void Touch(in int r, ref int v) { *v = 4; Print($"{r.Copy()}"); }
ref int Forward(ref int a) => a;
in int Read(in int a) => a;
ref int Relay(ref int a) { let r = Forward(ref a); return Forward(ref r); }
"""
    choose = "let r = Either(in x, in y, false); "
    borrow = "let r = Relay(ref x); "
    for label, valid, body in [
            ("First owner in a later argument", False, choose + "Touch(in r, ref x);"),
            ("Second owner in a later argument", False, choose + "Touch(in r, ref y);"),
            ("Independent owner in a later argument", True, choose + "Touch(in r, ref z);"),
            ("Active exclusive child", False, borrow + "let s = Forward(ref r); *r = 4; *s = 3;"),
            ("Last use of exclusive child", True, borrow + "let s = Forward(ref r); *s = 4; *r = 3;"),
            ("Shared child prevents write", False, borrow + "let s = Read(in r); *r = 4; let k = *s;"),
            ("Shared child permits read", True, borrow + "let s = Read(in r); let k = *r + *s;")]:
        put(work, "loans.slurb", prelude + MAIN + " { let mut x = 1; let mut y = 2; let mut z = 3; "
            + body + " return 0; }")
        result = run(work, *DRIVER, "check", "loans.slurb", must_pass=False)
        expect(label, result.returncode == (0 if valid else 1) and
               (valid or b"conflicting live loan" in result.stderr), result.stderr[:160])


def generic_moves(work):
    source = """module Moves;
class Duo<T> {
    public T A;
    public T B;
    public Duo(T a, T b) { A = a; B = b; }
}
class Tag : Drop {
    public string Name;
    public Tag(string n) { Name = n; }
    mut void Drop() { Print($"drop {Name}\\n"); }
}
T Take<T>(Duo<T> p, bool first) {
    if (first) { return p.A; }
    return p.B;
}
T Replace<T>(Duo<T> initial, T value) {
    let mut p = initial;
    let a: T = p.A;
    p.A = value;
    return p.A;
}
"""
    put(work, "move.slurb", source + MAIN + """ {
        let tag = Take(Duo<Tag>(Tag("a"), Tag("b")), false);
        let other = Replace(Duo<Tag>(Tag("c"), Tag("d")), Tag("e"));
        Print($"{tag.Name} {other.Name}\\n");
        let name = Take(Duo<string>($"foo{1}", $"bar{2}"), true);
        Print($"{name}\\n");
        return Replace(Duo<int>(0, 2), 3) - 3;
    }""")
    run(work, *DRIVER, "build", "move.slurb")
    result = run(work, binary(work, "move"), SLURB_HEAP="count", must_pass=False)
    expect("Generic field moves drop each owner once", result.returncode == 0 and
           result.stdout == b"drop a\ndrop c\ndrop d\nb e\nfoo1\ndrop e\ndrop b\n"
           and result.stderr == b"heap live 0\n", (result.returncode, result.stdout, result.stderr[:150]))
    put(work, "move.slurb", source.replace("    p.A = value;", "") + MAIN + " => 0;")
    result = run(work, *DRIVER, "check", "move.slurb", must_pass=False)
    expect("Generic field cannot move twice", result.returncode == 1 and
           b"use after move" in result.stderr, result.stderr[:150])


def semantics(work):
    for label, valid, code in [
        ("C3e Incomparable methods are ambiguous", False,
         "class A { public A() {} public int F(int x, int y, long z) => 1; "
         "public int F(long x, long y, int z) => 2; } " +
         MAIN + " { let a = A(); return a.F(1,2,3); }"),
        ("C7a A loan may originate in either branch", False,
         MAIN + " { let mut a = [1]; let mut b = [2]; let mut r = a[0]; "
         "if (true) { r = b[0]; } b.Add(3); return r.Copy(); }"),
        ("C7b A loop may run zero times", False,
         MAIN + " { let mut a = [1]; let mut b = [2]; let mut r = a[0]; "
         "while (false) { r = b[0]; } a.Add(3); return r.Copy(); }"),
        ("C7c A live loan crosses a break", False,
         MAIN + " { let mut a = [1]; let mut b = [2]; let mut r = a[0]; "
         "while (true) { if (true) { r = b[0]; break; } break; } b.Add(3); return r.Copy(); }"),
        ("C7d Both branches replace the same loan", True,
         MAIN + " { let mut a = [1]; let mut b = [2]; let mut r = a[0]; "
         "if (true) { r = b[0]; } else { r = b[0]; } a.Add(3); return r.Copy(); }"),
        ("C7e Each back edge restores its owner", True,
         MAIN + " { let mut v = [1]; while (true) { let w = v; "
         "if (w.Count > 0) { v = [2]; continue; } break; } return 0; }"),
        ("C7f A continue skips reinitialization", False,
         MAIN + " { let mut v = [1]; while (true) { let w = v; "
         "if (w.Count > 0) { continue; } v = [2]; } return 0; }"),
        ("C7g A break carries a move to the exit", False,
         MAIN + " { let v = [1]; while (true) { let w = v; break; } return v.Count; }"),
        ("C7h A loop-carried loan invalidates an earlier mutation", False,
         MAIN + " { let a = [1]; let mut b = [2]; let mut r = a[0]; "
         "while (true) { b.Add(3); let n = r.Copy(); r = b[0]; } return 0; }"),
        ("C7i A loan ends within its iteration", True,
         MAIN + " { let mut a = [1]; while (a.Count < 5) { "
         "let r = a[0]; let n = r.Copy(); a.Add(n); } return 0; }"),
        ("C7j Both alternatives may consume the same owner", True,
         MAIN + " { let v = [1]; let w = true ? v : v; return w.Count; }"),
        ("C7k A failure bypasses reinitialization", False,
         "int Consume(Vector<int> v) => 1 / v.Count; " + MAIN +
         " { let mut v = [1]; let z = try { let n = Consume(v); v = [2]; n }; return v.Count; }"),
        ("C7l A moved field cannot initialize itself", False,
         "class A { public Vector<int> V; public A() { V = [1]; } } " + MAIN +
         " { let mut a = A(); let v: Vector<int> = a.V; a.V = a.V; return 0; }"),
        ("C7m An outer field must be restored on continue", False,
         "class A { public Vector<int> V; public A() { V = [1]; } } " + MAIN +
         " { let mut a = A(); while (true) { let v: Vector<int> = a.V; continue; } return 0; }"),
        ("C7n A later iteration can invalidate a condition loan", False,
         MAIN + " { let a = [1]; let mut b = [2]; let mut r = a[0]; "
         "while (b.RemoveAt(0) > r.Copy()) { r = b[0]; } return 0; }"),
        ("C7o Interpolation keeps an element loan live", False,
         MAIN + ' { let mut v = [1]; let r = v[0]; v.Add(2); Print($"{r.Copy()}"); return 0; }'),
        ("C7p An outer loan is dead before a loop", True,
         MAIN + " { let mut a = [1]; let r = a[0]; let n = r.Copy(); "
         "while (a.Count < 5) { a.Add(n); } return 0; }"),
        ("C7q A closure cannot take conflicting ref arguments", False,
         "int Sum(ref int a, ref int b) => *a + *b; " + MAIN +
         " { let f = Sum; let mut n = 0; return f(ref n, ref n); }"),
        ("C7r An argument cannot move its receiver", False,
         "class A { public A() {} public int Read(A other) => 0; } " + MAIN +
         " { let a = A(); return a.Read(a); }"),
        ("C7s A loan used only by the other branch is dead here", True,
         MAIN + " { let mut a = [1]; let r = a[0]; if (true) { a.Add(2); } "
         "else { return r.Copy(); } return 0; }"),
        ("C7t Literal text and escapes do not extend a loan", True,
         MAIN + ' { let mut a = [1]; let n = a[0]; let x = n.Copy(); '
         r'a.Add(x); Print($"n {{n}} {x}\n"); return 0; }'),
        ("C7u A loan origin can take two iterations to reach a use", False,
         MAIN + " { let a = [1]; let b = [2]; let mut c = [3]; let mut r = a[0]; "
         "let mut s = b[0]; while (true) { c.Add(0); let n = r.Copy(); r = s; s = c[0]; } return 0; }"),
        ("C7v A move on an inner break reaches the outer continue", False,
         MAIN + " { let mut v = [1]; while (true) { while (true) { let w = v; break; } "
         "continue; } return 0; }"),
        ("C7w Reinitialization after the inner break is sufficient", True,
         MAIN + " { let mut v = [1]; while (true) { while (true) { let w = v; break; } "
         "v = [2]; continue; } return 0; }"),
        ("C7x A failure preserves the previous loan origin", False,
         MAIN + " { let v = [1]; let a = [2]; let mut r = v[0]; "
         "let z = try { let x = 1/0; r = a[0]; x }; let w = v; return r.Copy(); }"),
        ("C3a Incomparable overloads are ambiguous", False,
         "int F(int x, int y, long z) => 1; int F(long x, long y, int z) => 2; " +
         MAIN + " => F(1,2,3);"),
        ("C3b Borrowing mode alone cannot define an overload", False,
         "int F(int a) => 1; int F(in int a) => 2; " + MAIN + " => F(1);"),
        ("C3c Public overloads by type are valid", True,
         "public int F(int a) => 1; public int F(long b) => 2; " + MAIN + " => F(1)-1;"),
    ]:
        put(work, "demo.slurb", "module Demo; " + code)
        r = run(work, *DRIVER, "check", "demo.slurb", must_pass=False)
        expect(label, r.returncode == (0 if valid else 1),
               f"check exit {r.returncode} {r.stderr.decode(errors='replace').strip().split('demo.slurb')[-1]}")
    for method in ("Graphemes", "NormalizeNfc"):
        put(work, "demo.slurb", "module Text; " + MAIN +
            ' { let s = "text"; _ = s.' + method + '(); return 0; }')
        r = run(work, *DRIVER, "check", "demo.slurb", must_pass=False)
        expect("C6 Table-free text diagnostic for " + method,
               r.returncode == 1 and b"no Unicode tables" in r.stderr, r.returncode)
    app = package(work, "scope", ["imports.slurb", "main.slurb", "lib.slurb"])
    put(app, "imports.slurb", "module App; import Lib.Add; int One() => Add(1,0);")
    put(app, "main.slurb", "module App; " + MAIN + " => Add(1,2) - 3;")
    put(app, "lib.slurb", "module Lib; public int Add(int a,int b) => a+b;")
    r = run(app, *DRIVER, "build", must_pass=False)
    expect("C4 A sibling file must import Add itself", r.returncode == 1,
           f"build exit {r.returncode}")
    put(app, "main.slurb", "module App; import Lib.Add; " + MAIN + " => Add(1,2) - 3;")
    run(app, *DRIVER, "build")
    run(app, binary(app, "scope"))
    for name, definition, use in [
        ("Pair", "public class Pair { public int A; public Pair(int a) { A=a; } }",
         "let p = Pair(3); return p.A;"),
        ("Num", "public static let Num: int = 3;", "return Num;"),
        ("Tone", "public enum Tone { Cold, Warm }", "let t: Tone = Tone.Cold; return 1;"),
    ]:
        directive = f"import Lib.{name}; "
        put(app, "lib.slurb", "module Lib; " + definition)
        put(app, "imports.slurb", "module App; " + directive + "int X() => 2;")
        put(app, "main.slurb", "module App; " + MAIN + " { " + use + " }")
        rejected = run(app, *DRIVER, "check", must_pass=False)
        put(app, "main.slurb", "module App; " + directive + MAIN + " { " + use + " }")
        run(app, *DRIVER, "check")
        expect("C4 File-local import of " + name, rejected.returncode == 1 and
               b"main.slurb" in rejected.stderr, rejected.returncode)


def overloads(work):
    provider = package(work, "choices", ["lib.slurb", "types.slurb"], "dll")
    put(provider, "types.slurb", "module Types; public enum Tone { Red, Blue }")
    app = package(work, "caller", ["app.slurb"], dependency="choices")
    put(provider, "lib.slurb", "module Lib; int F(string s) => 3; "
        "public int F(int a) => 1; public int F(long b) => 2;")
    put(app, "app.slurb", "module App; import Lib.F; " + MAIN +
        " { let n: long = 4; return F(n) + F(1) - 3; }")
    run(app, *DRIVER, "build")
    result = run(app, binary(app, "caller"), must_pass=False)
    expect("C3d Cross-library overload selection", result.returncode == 0, result.returncode)
    put(provider, "types.slurb", "module Types; public enum Tone { Blue, Red }")
    run(provider, *DRIVER, "build")
    report = run(work, sys.executable, ROOT / "compiler/tools/abi.py", library(app, "choices"),
                 library(provider, "choices"), must_pass=False)
    expect("C1e Enum tag order in multi-module metadata", report.returncode == 1 and
           b"Types.Tone/layout" in report.stdout, report.stdout.splitlines()[-1])


def expanding_heap(work):
    # Force several simultaneously live mappings and an individual size
    # class above 64 MiB. Repeat to exercise discard and recommit.
    path = work / "large.bin"
    with path.open("wb") as stream:
        stream.write(b"A")
        stream.seek(33554432)
        stream.write(b"Z")
    put(work, "expand.slurb", """module Expand;
int Check() {
    let first = File.ReadBytes("large.bin");
    let second = File.ReadBytes("large.bin");
    if (first.Count != 33554433 || second.Count != first.Count) { return 1; }
    if (first[0] != (byte)65 || first[33554432] != (byte)90) { return 2; }
    if (second[0] != (byte)65 || second[4194304] != (byte)0 || second[33554432] != (byte)90) { return 3; }
    return 0;
}
[OnUnhandled(Std.ReportUnhandled)] int Main() {
    let mut i = 0;
    while (i < 3) {
        let result = Check();
        if (result != 0) { return result; }
        i += 1;
    }
    return 0;
}""")
    run(work, *DRIVER, "build", "expand.slurb")
    for mode in ("", "count"):
        result = run(work, binary(work, "expand"), SLURB_HEAP=mode, must_pass=False)
        expected = b"heap live 0\n" if mode else b""
        expect("Growing heap " + (mode or "reuse"), result.returncode == 0 and result.stderr == expected,
               (result.returncode, result.stderr[:120]))


def runtime(work):
    put(work, "split.slurb", """module Split;
int Round() {
    let mut items = [1, 2, 3, 4];
    let whole = items.SliceMut(0, 4);
    let (left, right) = whole.SplitAtMut(2);
    right.Set(0, 30);
    return left[0].Copy();
}
[OnUnhandled(Std.ReportUnhandled)]
int Main(Vector<string> args) {
    let rounds = args[0].ParseInt();
    let mut i = 0;
    while (i < rounds) { _ = Round(); i += 1; }
    return 0;
}
""")
    run(work, *DRIVER, "build", "split.slurb")
    counts = {}
    for rounds in (3, 9, 1000):
        result = run(work, binary(work, "split"), str(rounds), SLURB_HEAP="count")
        counts[rounds] = int(re.search(rb"heap live (\d+)", result.stderr).group(1))
    expect("C5 SplitAtMut has steady live allocations", set(counts.values()) == {0}, counts)


def shell_tests(work):
    def session(lines):
        return run(work, build.SHELL, data=(lines + "\nhalt\n").encode()).stdout
    for name, command in [("cap", "handles"), ("ledger", "ledger")]:
        transcript = session(f"write {name} note\ncat {name}\n{command}\ncat {name}")
        after = transcript.split(f"> cat {name}\n".encode())[-1].split(b"\n> ")[0]
        expect(f"K1 {command} preserves a pre-existing file named {name}", after == b"note", after)
    transcript = session("stats\nserve\ncall 5\nstats\npages\nstats\ncall 7\nstop\nstats\npages\nstats")
    counts = [int(n) for n in re.findall(rb"pages free (\d+)", transcript)]
    expect("K2 Page probe preserves ownership with a resident service",
           len(counts) == 5 and counts[0] == counts[3] == counts[4] and counts[1] == counts[2]
           and b"total 12\n" in transcript, counts)
    transcript = session("write hello SLX1this_is_an_ordinary_file_with_32_or_more_characters"
                         "\nwhich hello\nrun hello")
    expect("K3 which and run resolve the same program",
           (b"which hello\nboot\n" in transcript and b"Hello, world!\n" in transcript)
           or (b"which hello\nboot\n" not in transcript and b"not executable\n" in transcript),
           transcript.split(b"> which hello\n")[-1].split(b"\n> halt")[0])


# Link temporary KernelMain replacements against the same hosted objects
# used by the project's kernel/tests/hosted.py. The two probes touch only
# the private RAM disk and the test process's own channels.
checks = {
"channel_close":"""module Kernel;
import Processes.NextJob;
import Processes.Spawn;
import Processes.Grant;
import Processes.Run;
import Processes.Collect;
import Processes.Create;
import Processes.Unpin;
int KernelMain() {
    let job = NextJob();
    let channel = Create();
    let reader = Spawn(13,job);
    let sender = Spawn(0,job);
    if (channel < 0 || reader < 0 || sender < 0) { return 1; }
    Grant(reader,2,2,1,channel);
    Grant(sender,1,1,2,0);
    Grant(sender,2,2,2,channel);
    Unpin(channel);
    let jobStatus = Run(job,0);
    let writerStatus = Collect(sender);
    let readStatus = Collect(reader);
    if (writerStatus != 0) { Print("sender failed\\n"); return 2; }
    if (readStatus == -5 && jobStatus == -5) { Print("reader marked stalled after sender exited\\n"); return 3; }
    if (readStatus != 0 || jobStatus != 0) { return 4; }
    Print("clean end of channel\\n");
    return 0;
}""",
"scrub":"""module Kernel;
import Storage.Mount;
import Storage.Scrub;
import Storage.Payload;
import Storage.Replace;
import Storage.OpenId;
import Storage.Resolve;
import Storage.Get32;
import Storage.Set32;
import Platform.BlockWrite;
import Platform.Put;
import Platform.Fetch;
int KernelMain() {
    if (Mount() != 0) { return 1; }
    Put(0,65);
    Put(2,97);
    if (Replace(0,1,2,1,0,0) != 0) { return 2; }
    Put(2,98);
    if (Replace(0,1,2,1,0,0) != 0) { return 3; }
    let id = Resolve(0,1);
    let newest = OpenId(id);
    if (Fetch(Payload(newest)) != 98) { return 4; }
    let block = (newest - 16384) / 512;
    // Damage one byte on the RAM disk. Keep the live cached data intact.
    Put(Payload(newest),99);
    if (BlockWrite(block) != 0) { return 5; }
    Put(Payload(newest),98);
    Set32(13532,block);
    let errors = Get32(13540);
    Scrub();
    if (Get32(13540) != errors + 1) { return 6; }
    let cached = OpenId(id);
    if (cached < 0) { Print("quarantined\\n"); return 0; }
    let bad = Fetch(Payload(cached)) == 99;
    if (Mount() != 0 || Fetch(Payload(OpenId(id))) != 97) { return 7; }
    if (bad) { Print("damaged byte visible after scrub, previous generation recovered on remount\\n"); return 8; }
    Print("intact after scrub\\n");
    return 0;
}"""}
objects = ["platform", "hostproc", *build.HOSTED, "twinend", *build.CORE[:-1], "digest", "hello"]


def core_tests(work):
    original = build.OUT
    build.OUT = work / "objects"
    build.OUT.mkdir()
    try:
        others = [Path(shutil.copy2(original / (name + build.seed.OBJ), build.OUT)) for name in objects]
        for name, code in checks.items():
            path = build.OUT / (name + ".slurb")
            path.write_text(code, encoding="ascii")
            obj = build.module(path, name, build.HOST)
            dest = build.OUT / (name + build.EXE)
            build.link(dest, [*others, obj])
            result = run(work, dest, must_pass=False)
            label = "K4 Sender exit wakes receiver" if name == "channel_close" else "K5 Scrub isolates damaged bytes"
            expect(label, result.returncode == 0, f"exit {result.returncode} {result.stdout.strip()!r}")
    finally:
        build.OUT = original


PROBES = (provider_swap, deferred_libraries, provider_trace_tables, generic_metadata, generic_errors,
          compiler_tables, unavailable_workers, task_results, imported_loans,
          inferred_origins, imported_method_origins, transfer_contracts, bound_inference, generic_witnesses,
          transitive_metadata, publication,
          returned_places, reborrows, generic_moves, semantics, overloads, runtime,
          expanding_heap, shell_tests, core_tests)
# Probes that take longer than a quick check may. They run with --full-test.
SLOW = ("provider_trace_tables", "semantics", "transfer_contracts")


if __name__ == "__main__":
    if not build.SHELL.is_file() or not build.SLURB.is_file():
        sys.exit("Run python build.py --host-only from the SlurbOS source root first.")
    print("Host", build.HOST)
    # Name probes to run only those.
    named = sys.argv[1:]
    unknown = set(named) - {probe.__name__ for probe in PROBES}
    if unknown:
        sys.exit(f"unknown probes: {', '.join(sorted(unknown))}")
    with tempfile.TemporaryDirectory(prefix="audit-", dir=ROOT / "build") as folder:
        work = Path(folder).resolve()
        for probe in PROBES:
            if named and probe.__name__ not in named:
                continue
            project = work / probe.__name__
            project.mkdir()
            probe(project)
    print(f"{len(failures)} of {total} focused regression checks failed.")
    sys.exit(1 if failures else 0)
