"""Run focused regression checks from a built SlurbOS tree, using only temporary test data.

Run python build.py --host-only first. These checks exercise the local compiler,
its runtime, and the hosted kernel. No VM, real disk or source changes are needed.
Returns 1 for observed regressions. A traceback indicates a setup or harness error.
"""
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


def run(folder, *cmd, data=b"", must_pass=True, **environment):
    result = subprocess.run(cmd, input=data, capture_output=True, cwd=folder,
                            timeout=60, env=dict(os.environ, **environment))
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
    if (Fetch(newest+48) != 98) { return 4; }
    let block = (newest - 16384) / 512;
    // Damage one byte on the RAM disk. Keep the live cached data intact.
    Put(newest+48,99);
    if (BlockWrite(block) != 0) { return 5; }
    Put(newest+48,98);
    Set32(13532,block);
    let errors = Get32(13540);
    Scrub();
    if (Get32(13540) != errors + 1) { return 6; }
    let cached = OpenId(id);
    if (cached < 0) { Print("quarantined\\n"); return 0; }
    let bad = Fetch(cached+48) == 99;
    if (Mount() != 0 || Fetch(OpenId(id)+48) != 97) { return 7; }
    if (bad) { Print("damaged byte visible after scrub, previous generation recovered on remount\\n"); return 8; }
    Print("intact after scrub\\n");
    return 0;
}"""}
objects = ['platform','console','hostproc', *build.HOSTED, 'memory','storage','loader','processes','jobs','channel','ledger','digest','hello']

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


if __name__ == "__main__":
    if not build.SHELL.is_file() or not build.SLURB.is_file():
        sys.exit("Run python build.py --host-only from the SlurbOS source root first.")
    print("Host", build.HOST)
    with tempfile.TemporaryDirectory(prefix="audit-", dir=ROOT / "build") as folder:
        work = Path(folder).resolve()
        for probe in [provider_swap, publication, semantics, overloads, runtime, shell_tests, core_tests]:
            probe(work)
    print(f"{len(failures)} of {total} focused regression checks failed.")
    sys.exit(1 if failures else 0)
