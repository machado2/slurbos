"""Self-hosted positive and negative corpus, and the application checks:
ELF programs and shared objects on Linux, PE programs and DLLs on Windows."""
from pathlib import Path
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
from time import perf_counter

import build
from compiler.tests import number_text as generated
from compiler.tests import patterns

ENTRY = "[OnUnhandled(Std.ReportUnhandled)]\nint Main()"
WINDOWS = build.HOST == "windows"
# The driver's command line and the profile a module's metadata names.
DRIVER = [sys.executable, str(build.ROOT / "compiler/driver.py")] if WINDOWS else [str(build.OUT / "slurb")]
PROFILE = b"windows-app-x64" if WINDOWS else b"linux-app-x64"


def library_file(name):
    return f"{name}.dll" if WINDOWS else f"lib{name}.so"


def target_file(folder, name):
    return folder / "build/slurb" / (name + build.EXE)


def exported(image):
    """The names a program or library exports to the images that load it."""
    if WINDOWS:
        listing = subprocess.run(["objdump", "-p", image], capture_output=True, check=True).stdout.decode()
        table = listing.partition("[Ordinal/Name Pointer] Table")[2]
        return {line.split()[-1] for line in table.splitlines() if line.strip().startswith("[")}
    listing = subprocess.run(["nm", "-D", "--defined-only", image], capture_output=True, check=True).stdout
    return {line.split()[-1] for line in listing.decode().splitlines()}
EXAMPLES = build.ROOT / "compiler/examples"
CONFORMANCE = Path(__file__).with_name("conformance")
RECLAIM = Path(__file__).with_name("reclaim")
FEATURES = ["shapes", "text", "drops", "trace", "config", "borrows", "clones", "dictionary", "equality", "bytes", "generics", "dispatch", "containers", "closures", "statics", "iterators", "keys", "wide", "overloads", "variants", "initialization", "numbers", "floats", "moves", "views", "methods", "slices", "adapters", "parsing", "native", "callbacks", "suspension", "bridge", "files", "reclaim", "handlers", "payloads", "native_stack", "generic_errors"]
DROPS = b"""drop c
consume b
drop b
drop a
--
drop y
drop x
--
drop partial
--
--
drop loop0
drop loop1
--
drop v0
--
drop m1
drop temp
label opt
--
drop opt
drop m2
drop v1
drop v2
drop whole
drop second
"""
TRACE = b"""Ledger.StoreError.ConnectionLost at line 9:23
  at Ledger.Rollback
  at Ledger.Save
  at Ledger.Outer
  at Ledger.Main
caused by Ledger.StoreError.DuplicateKey at line 6:26
  at Ledger.Write
  at Ledger.Save
  at Ledger.Outer
  at Ledger.Main
"""
PROGRAM = r"""
module Arithmetic;
bool Odd(int x) => (x & 1) != 0;
void Output(string s) { Print(s); }
int Check(int x) {
    let first = try (x / 0);
    let n = first catch (error) => error.Is<DivideByZero>() ? 19 : 0;
    return n;
}
[OnUnhandled(Std.ReportUnhandled)]
int Main() {
    let mut i: int = 0x7fff_ffff;
    let answer = try { i += 1; 0 };
    let n = answer catch (e) => e.Is<Overflow>() ? 23 : 0;
    if (i != 2147483647 || n + Check(1) != 42) { return 1; }
    if (false && (1 / 0 == 0) || !Odd(0b1011)) { return 2; }
    if (-2147483648 % -1 != 0 || (true ? 8 : 1 / 0) != 8) { return 3; }
    int x = -2147483648;
    if ((try (x / -1) catch (e) => 17) != 17) { return 4; }
    let z = try (byte)256;
    if (match z { Ok(_) => true, Err(e) => !e.Is<Overflow>() }) { return 5; }
    let mut mask = 3;
    mask <<= 5;
    mask ^= 1;
    if (mask != 97 || (-2 >> 1) != -1) { return 6; }
    let none: int? = None;
    let deep: int?? = Some(None);
    if ((none ?? 9) != 9 || ((deep ?? Some(4)) ?? 7) != 7) { return 7; }
    if ('\u{1f63a}' != '😺' || "\u00e1" != "á") { return 8; }
    Output("a\0b\n");
    return 0;
}
"""


ITERATOR = ("class R { int c; public R() { c = 0; } "
            "public mut int? Next() { if (c > 2) { return None; } c += 1; return Some(c); } } ")


def run(argv, cwd, status=0, data=b""):
    result = subprocess.run(argv, cwd=cwd, input=data, capture_output=True, timeout=60 if WINDOWS else 20)
    assert result.returncode == status, (argv, result.returncode, result.stderr, result.stdout[:200], data[:1500])
    return result


def test():
    # Every program in the corpus runs with released heap blocks overwritten,
    # so a use of released storage cannot pass by reading stale contents.
    os.environ.setdefault("SLURB_HEAP", "poison")
    cases = [PROGRAM.encode(), (EXAMPLES / "copy.slurb").read_bytes(),
             (EXAMPLES / "recovery.slurb").read_bytes(), (EXAMPLES / "loans.slurb").read_bytes(),
             (EXAMPLES / "tasks.slurb").read_bytes(), (EXAMPLES / "inventory.slurb").read_bytes()]
    cases += [(EXAMPLES / (name + ".slurb")).read_bytes() for name in FEATURES]
    commands = (EXAMPLES / "commands.slurb").read_bytes()
    # conformance: corpus
    failures = [
        "let v = [1]; let b = v; return v.Count;",
        "let v = [1]; if (true) { let b = v; } return v.Count;",
        "let v = [1]; v.Add(3); return 0;",
        "let mut v = [1]; let a = v[0]; v.Add(2); return a.Copy();",
        "let mut v = [1]; let a = v.GetMut(0); let b = v.GetMut(0); *a = 9; return 0;",
        "let mut v = [1]; let mut a = v[0]; *a = 9; return 0;",
        "return 1__2;", "return 0b2;", "return 0x;", "return 1 && 2;",
        "return true ? 1 : false;", "return 0; /*", "try (1 / 0); return 0;",
        "let n: int = false; return n;", "return match true { true => 0 };",
        "return match false { true => 0, false if true => 1 };",
        r"let c = '\uD800'; return 0;", r"let c = 'ab'; return 0;",
        "return true catch (e) => 0;", "let n = None; return 0;",
        "return 1 ?? 2;", "return 0; // \udc80\n",
    ]
    rejected = [(ENTRY + " {\n" + x + "\n}").encode(errors="surrogateescape") for x in failures]
    for before, after in [
            (b'Command("finish")', b'Command("check")'),
            (b'Command("finish")', b'Command("if")'),
            (b'Command("finish")', b'Command("bad-name")'),
            (b'finish;', b'finish extra;'),
            (b'{value * 2}', b'value'),
            (b'{value * 2}', b'{true}'),
            (b'notes/a.txt "', b'notes/a.txt"'),
            (b'notes/a.txt "', b'notes/*.txt "'),
            (b'notes/a.txt "', b'{missing} "'),
            (b'void Finish()', b'void Finish<T>()')]:
        assert before in commands
        rejected.append(commands.replace(before, after))
    for body in ("let h = start F(); return 0;", "let h = start F(); let r = wait h; _ = wait h; return 0;",
                 "let h = start F(); if (true) { _ = wait h; } return 0;",
                 "let h = start F(); let x = 1 / 0; _ = wait h; return x;",
                 "let mut n = 0; let h = start G(ref n); n = 2; _ = wait h; return n;",
                 "let mut n = 0; let h = spawn G(ref n); _ = wait h; return n;"):
        rejected.append(("int F() => 1; int G(ref int x) => *x; " + ENTRY + " {" + body + "}").encode())
    for declaration in (
            # A returned borrow of a local, and of nothing borrowed.
            "in Vector<int> F(in Vector<Vector<int>> v) { let w = [[1]]; return w[0]; }",
            "in string F() { return \"x\"; }",
            "in Vector<int> F(in Vector<int> a, in Vector<int> b) => b; int G() { let mut a = [1]; let mut b = [2]; let f = F(in a, in b); b.Add(3); return f.Count; }",
            # A borrowed result keeps its argument borrowed.
            "in string F(in Vector<string> v) => v[0]; int G() { let mut v = [\"a\"]; let f = F(in v); v.Add(\"b\"); return f.Count; }",
            # Nested patterns: a missing case and an arm that can never run.
            "int F(bool? x) => match x { Some(true) => 1, None => 3 };",
            "int F(bool? x) => match x { Some(_) => 1, None => 3, _ => 4 };",
            "int F((int, bool) p) => match p { (0, true) => 1, (_, false) => 2 };",
            # Clone and equality are explicit opt-ins checked at the declaration.
            "class A { public int X; public A() { X = 1; } } int F() { let a = A(); let b = a.Clone(); return 0; }",
            "class A { public int X; public A() { X = 1; } } int F() { let a = A(); return a == A() ? 1 : 0; }",
            "class B { public int X; public B() { X = 1; } } class A : Clone { public B Inner; public A() { Inner = B(); } }",
            "class A : Clone, Drop { public int X; public A() { X = 1; } mut void Drop() {} }",
            "enum E { Leaf(int) } int F() => E.Leaf(1) == E.Leaf(1) ? 1 : 0;",
            # Optional loans from a dictionary keep it borrowed.
            "int F() { let mut d = Dictionary<string, Vector<int>>(); d.Insert(\"a\", [1]); "
            "let r = d.Get(\"a\"); d.Insert(\"b\", [2]); return match r { Some(v) => v.Count, None => 0 }; }",
            "int F() { let d = Dictionary<int, int>(); d.Insert(1, 2); return 0; }",
            "int F() { let n = 3; return n?.Count ?? 0; }",
            # Generic bounds and interface conformance.
            "class A { public A() {} } int F<T>(in T a, in T b) where T : Equatable => a == b ? 1 : 0; int G() => F(in A(), in A());",
            "interface I { int M(); } class A : I { public A() {} }",
            "interface I { int M(); } class A : I { public A() {} public bool M() => true; }",
            "interface I { int M(); } class B { public B() {} } int F<T>(T x) where T : I => x.M(); int G() => F(B());",
            "interface I { int M(); } int F<T>(T x) where T : I => x.N();",
            "int F<T>(T x) => x.Count;",
            "enum E { X } T F<T>() { fail E.X; } int G() { let x = F(); return 0; }",
            "interface I { int M(); } class B { public B() {} } int F(in I x) => x.M(); int G() { let b = B(); return F(in b); }",
            # Generic classes.
            "class S<T> { public S() {} public int F() where T : Clone => 1; } class P { public P() {} } int G() { let s = S<P>(); return s.F(); }",
            "class S<T> { public S() {} } int G() { let s = S(); return 0; }",
            "class S<T> : Copy { public T V; public S(T v) { V = v; } }",
            "class S<T> { public S() {} } int G() { let s = S<int, int>(); return 0; }",
            "interface I { int M(); } class R<T> where T : I { public R() {} } int G() { let r = R<int>(); return 0; }",
            "class S<T> : Equatable { public T V; public S(T v) { V = v; } } class P { public P() {} } int G() { let a = S<P>(P()); let b = S<P>(P()); return a == b ? 1 : 0; }",
            "class S<T> { public T V; public S(T v) { V = v; } public T Twin() => V.Clone(); }",
            # Closures.
            "fn() -> int G() { let mut c = 0; let f: fn() -> int = () => { c += 1; return c; }; return f; }",
            "int G() { let mut c = 0; let f = () => { c += 1; }; c = 5; f(); return c; }",
            "int G() { let c = 0; let f = () => { c += 1; }; f(); return c; }",
            "fn() -> int G(in Vector<int> v) { let g: fn() -> int = () => v.Count; return g; }",
            "class T { public int V; public T() { V = 1; } } int G() { let t = T(); let f = (int x) => x + t.V; let w = t; return f(1); }",
            "int G() { let f: fn(int) -> int = (a, b) => a; return 0; }",
            "int G() { let f = (x) => x; return 0; }",
            "int G() { let f: fn(int) -> int = (a) => a; return f(1, 2); }",
            "int G() { let f: fn(int) -> int = (a) => \"s\"; return 0; }",
            # Module storage, static methods and assertions.
            "static let A: int = B + 1; static let B: int = Foo(); int Foo() => 1;",
            "static let A: Vector<int> = [1];",
            "class P { public int X; public P() { X = 1; } public static int F() => X; }",
            "class P { public P() {} public static int F() => 1; } int G() { let p = P(); return p.F(); }",
            "class P { public P() {} public int F() => 1; } int G() => P.F();",
            "int G() { Assert(1); return 0; }",
            # Iterators and slices.
            "class A { public A() {} } int G() { let mut s = 0; foreach (x in A()) { s += x; } return s; }",
            "class A { public A() {} public mut int Next() => 1; } int G() { foreach (x in A()) { } return 0; }",
            ITERATOR + "int G() { let r = R(); foreach (i in r) { } return 0; }",
            ITERATOR + "int G() { let mut r = R(); foreach (i in r) { let n = r.Next(); } return 0; }",
            "in Vector<int> F(in Vector<int> a) { let v = [1]; return v.Slice(0, 1); }",
            "int G() { let v = [1, 2]; let s = v.Slice(0, 1); s.Add(3); return 0; }",
            # Hashable dictionary keys.
            "class P : Copy { public int X; public P() { X = 1; } } int G() { let d = Dictionary<P, int>(); return d.Count; }",
            "class P : Hashable { public int X; public P() { X = 1; } } int G() { let d = Dictionary<P, int>(); let k = d.Keys(); return d.Count; }",
            "class P : Hashable { public Vector<int> X; public P() { X = [1]; } }",
            # long.
            "int G() { let a: long = 9223372036854775808; return 0; }",
            "int G() { long a = 5; int b = a; return b; }",
            # Overloads.
            "int F(int a) => 1; int F(int b) => 2;",
            "int F(int a) => 1; int F(string b) => 2; int G() => F(true);",
            "int F(long a) => 1; int F(int a, int b) => 2; int G() => F(\"s\");",
            "int F(int a) => 1; int F(string b) => 2; int G() { let f: fn(int) -> int = F; return 0; }",
            "int F<T>(T a, int b) => 1; int F<T>(int a, T b) => 2; int G() => F(1, 2);",
            # Generic enums.
            "enum E<T> { A(T) } int G() { let e: E = E.A(1); return 0; }",
            "enum E<T> { A(T), B } int G() { let e = E.B; return 0; }",
            "enum E<T> { A(T) } void G() { fail E<string>.A(1); }",
            "enum E<T> : Equatable { A(T) } class C { public C() {} } "
            "int G() { let a = E.A(C()); let b = E.A(C()); if (a == b) { return 1; } return 0; }",
            "enum E<T> { A(T) } int G() { let e: E<int, int> = E.A(1); return 0; }",
            "enum E<T> { A(T) } int G() { let e: E<string> = E.A(1); return 0; }",
            # Integer types.
            "int G() { let a: byte = 256; return 0; }",
            "int G() { let a: uint = -1; return 0; }",
            "int G() { let e: ulong = 1; let i = 2; let z = e + i; return 0; }",
            "int G() { let x: int = 5; let y: uint = x; return 0; }",
            "int G() { let x = 99999999999999999999; return 0; }",
            "int G() { let x: sbyte = -0x81; return 0; }",
            # Floating types.
            "int G() { let a = 1.5 + 1; return 0; }",
            "int G() { let a: double = 1; return 0; }",
            "int G() { let x = 1e309; return 0; }",
            "int G() { let x = 1.79769313486231581e308; return 0; }",
            "int G() { let x: float = 3.5e38; return 0; }",
            "int G() { let x = 1.5; let y = x << 1; return 0; }",
            "int G() { let x = 1.5f; return 0; }",
            "int G() { let f: float = 1.0; let d = 2.0; let g: float = f + d; return 0; }",
            # Partial moves.
            MOVES + "int G() { let p = Pair(Tag(), Tag()); Take(p.Left); Take(p.Left); return 0; }",
            MOVES + "int G() { let p = Pair(Tag(), Tag()); Take(p.Left); All(p); return 0; }",
            MOVES + "int G() { let p = Pair(Tag(), Tag()); Take(p.Left); return p.Size(); }",
            MOVES + "int G() { let g = Guarded(Tag()); Take(g.Inner); return 0; }",
            MOVES + "int G() { let p = Pair(Tag(), Tag()); let mut i = 0; while (i < 2) { Take(p.Left); i = i + 1; } return 0; }",
            MOVES + "int G() { let p = Pair(Tag(), Tag()); if (true) { Take(p.Left); } Take(p.Left); return 0; }",
            # Text slices are views, not stored fields.
            "class Holder { public TextSlice Part; public Holder(TextSlice p) { Part = p; } }",
            "int G() { let s: TextSlice = \"a\".Before(\"b\"); let n: int = s; return 0; }",
            # Generic methods.
            GENERIC + "int G() { let r = R(); let v = r.Empty(); return 0; }",
            GENERIC + "int G() { let r = R(); let v = r.Two(Plain()); return 0; }",
            GENERIC + "interface Named { int Size(); } class N : Named { public N() {} public int Size<T>() => 1; }",
            GENERIC + "int G() { let r = R(); let s: string = r.Id(5); return 0; }",
            # Exclusive slices keep the length of the vector they view.
            "int G() { let mut v = [1, 2]; let mut s = v.SliceMut(0, 1); s.Add(3); return 0; }",
            "int G() { let mut v = [1, 2]; let mut s = v.SliceMut(0, 1); let x = s.RemoveAt(0); return 0; }",
            "void Grow(ref Vector<int> items) {} int G() { let mut v = [1, 2]; let mut s = v.SliceMut(0, 1); Grow(ref s); return 0; }",
            "int G() { let v = [1, 2]; let s = v.SliceMut(0, 1); return 0; }",
            "int G() { let mut v = [1, 2]; let s = v.SliceMut(0, 1); v.Add(1); s.Set(0, 1); return 0; }",
            # Iterator<T> and its adapters.
            "class Bad : Iterator<int> { public Bad() {} }",
            "class Bad : Iterator<int> { public Bad() {} public mut string? Next() => None; }",
            "int G(ref Iterator<int> it) { let v = it.Collect(); return 0; }",
            "int G(Iterator<int> it) { let x = it.Next(); return 0; }",
            "int G(Iterator<int> it) { let v = it.Filter((x) => x + 1); return 0; }",
            "int G(Iterator<int> it) { let v = it.Collect(); let w = it.Collect(); return 0; }",
            "class Range : Iterator<int> { public Range() {} public mut int? Next() => None; } "
            "int G() { let it: Iterator<string> = Range(); return 0; }",
            # Native declarations, pointers and unsafe code.
            'extern "native" int getpid(); int G() => getpid();',
            'extern "native" int f(bool b);',
            'extern "native" int f(string s);',
            'public extern "native" int f(int v);',
            'extern "native" int getpid(); int G() { unsafe { let p = getpid; } return 0; }',
            'extern "native" int f(int v) => v; int G() { let p = f; return 0; }',
            'extern "native" int f(int v) => v; int f(long v) => 0;',
            'extern "native" int f(int v) => v; int G() { unsafe { let p: native fn(long) -> int = f; } return 0; }',
            'extern "native" int f(int v); int G() { unsafe { let p: native fn(int) -> long = f; } return 0; }',
            'extern "native" int f(int v) => v; int G() { unsafe { let p = f; return p(); } }',
            'extern "native" int f(int v) => v; int G() { unsafe { let p = f; return p(false); } }',
            'extern "native" int f(int v) => v; int G() { unsafe { let p = f; let q = p + 1; } return 0; }',
            'extern "native" int f(int v) => v; int G() { unsafe { let p = f; let q = *p; } return 0; }',
            'extern "native" void use(native fn(string) -> int f);',
            'extern "native" void use(native fn(void) -> int f);',
            'extern "native" int f(' + ','.join('int x' + str(i) for i in range(65)) + ');',
            'int G(byte* p) => 0;',
            'extern "native" void* m(ulong n); int G() { unsafe { let p = m(8); let x = *p; } return 0; }',
            'extern "native" byte* m(ulong n); int G() { unsafe { let p = m(8); return (int)p; } }',
            'extern "native" byte* m(ulong n); int G() { unsafe { let p = m(8); let q = p + true; } return 0; }',
            'extern "native" byte* m(ulong n); int G() { unsafe { let p = m(8); let q = p * 2; } return 0; }',
            'extern "native" int getpid(); int getpid() => 1;',
            'extern native int f();',
            # A callback converted without sync and Drop hooks must be
            # synchronous, also through calls.
            'extern "native" int f(int v) { Task.Yield(); return v; } int U() { unsafe { let p = f; } return 0; }',
            'void Pause() { Timer.Sleep(1); } extern "native" int f(int v) { Pause(); return v; } int U() { unsafe { let p = f; } return 0; }',
            'int Through(fn() -> int g) => g(); extern "native" int h(int v) => Through(() => v); int U() { unsafe { let p = h; } return 0; }',
            "class R : Drop { public int X; public R() { X = 1; } mut void Drop() { Task.Yield(); } }",
            # Pipes are owned, and a read that may fail must not skip a join.
            "int G() { let p = Pipe.Open(); let q = p; p.Close(); return 0; }",
            "int W(in Pipe p) => 1; int G() { let p = Pipe.Open(); let h = start W(in p); "
            "let t = p.ReadText(); _ = wait h; return 0; }",
            "int G() { let t: Thread<int> = 3; return 0; }",
            "int G() { let token = Cancellation.Token(); let x = Cancellation.With(token, (n) => n); return 0; }"):
        rejected.append((declaration + "\n" + ENTRY + " => 0;").encode())
    for before, after in [(b"let mut item", b"let item"),
                          (b"Quantity = quantity;", b""),
                          (b"item.Restock(5);", b"item.Quantity = 5;"),
                          (b"item.Restock(5);", b"let b = item;")]:
        rejected.append(cases[5].replace(before, after))
    # A handler is a void (in UnhandledError) function of the module.
    for before, after in [(b"[OnUnhandled(Report)]", b"[OnUnhandled(Missing)]"),
                          (b"[OnUnhandled(Report)]", b"[OnUnhandled(Backup)]"),
                          (b"spawn(onUnhandled: Quiet)", b"spawn(onUnhandled: Refresh)"),
                          (b"void Quiet(in UnhandledError failure)", b"int Quiet(in UnhandledError failure)"),
                          (b"Std.ReportUnhandled(failure);", b"Std.ReportUnhandled(3);")]:
        rejected.append(cases[41].replace(before, after))
    # Generic error constructors require all type arguments.
    for before, after in [(b"class Rejected {", b"class Rejected<T> {"),
                          (b'fail Rejected("escaped", 4);', b'fail "escaped";'),
                          (b"error.Is<Minor>()", b"error.Is<Unknown>()")]:
        rejected.append(cases[42].replace(before, after))
    with tempfile.TemporaryDirectory(dir=build.OUT) as folder:
        root = Path(folder)
        # SLURB_ALL_FAILURES=1 lists every failing case instead of the first.
        survey = os.environ.get("SLURB_ALL_FAILURES")
        failures = []
        for code in cases + [commands] + rejected:
            bad = code in rejected
            outputs = []
            try:
                for compiler in [build.OUT / ("stage2" + build.EXE), build.SLURB]:
                    result = run([compiler], root, int(bad), code)
                    if bad:
                        assert b":" in result.stderr, (code, result.stderr)
                    outputs.append((result.stdout, result.stderr))
                assert outputs[0] == outputs[1]
            except AssertionError as error:
                if not survey:
                    raise
                failures.append((error.args[0][2] if len(error.args[0]) > 2 else b"", code[:400]))
        for stderr, code in failures:
            print("FAILED", stderr, code)
        assert not failures, len(failures)
        # The corpus writes its sources as text: keep them UTF-8 with plain
        # line ends on Windows too, where Python would otherwise translate.
        write_text, read_text = Path.write_text, Path.read_text
        if WINDOWS:
            Path.write_text = lambda self, data, encoding="utf-8", errors=None, newline="\n": write_text(
                self, data, encoding, errors, newline)
            Path.read_text = lambda self, encoding="utf-8", errors=None: read_text(self, encoding, errors)
        try:
            applications(root, cases)
        finally:
            Path.write_text, Path.read_text = write_text, read_text
    print(f"Passed stage 2/3 language corpus and {'Windows' if WINDOWS else 'Linux'} application checks.")


def stage_two(root):
    """Give the second compiler a complete, private driver installation."""
    from compiler.tools.package import members
    home = root / "stage2"
    for name, source in members():
        path = home / name
        path.parent.mkdir(exist_ok=True, parents=True)
        if source == build.SLURB:
            source = build.OUT / ("stage2" + build.EXE)
        shutil.copyfile(source, path)
        if not WINDOWS and name.startswith("build/"):
            path.chmod(0o755)
    return [sys.executable, home / ("bin/slurb.py" if WINDOWS else "bin/slurb")]


def conformance(root, driver):
    """Run the fixtures that map the specification to observable outcomes.

    A header line states the outcome: //= the standard output, //# the exit
    status, or //! a diagnostic that must reject the program."""
    # Separate build trees prevent the second driver reusing a cached
    # translation from the first, even if their executables are identical.
    second = stage_two(root)
    outcomes = {}
    for name, tool, mode in (("conformance", driver, "--release"), ("conformance-debug", second, "--debug")):
        fixture_suite(root / name, tool, mode, outcomes)
        diagnostic_sites(root / (name + "-sites"), tool, mode)


def diagnostic_sites(folder, driver, mode):
    """Check exact primary and secondary sites on both sides of a file boundary."""
    folder.mkdir()
    (folder / "slurb.toml").write_text(
        '[package]\nname="sites"\nversion="1"\n[[target]]\nname="sites"\nkind="exe"\n'
        'sources=["base.slurb","actions.slurb"]\nentry="App.Main"\n')

    def reject(base, actions, *expected):
        # No trailing newline. Both files have a BOM, with distinct line endings.
        (folder / "base.slurb").write_bytes(b"\xef\xbb\xbfmodule App;\r" + base.replace("\n", "\r").encode())
        (folder / "actions.slurb").write_bytes(b"\xef\xbb\xbfmodule App;\r\n" + actions.replace("\n", "\r\n").encode())
        actual = run([*driver, "check", mode, "."], folder, 1).stderr.splitlines()
        assert len(actual) == len(expected), actual
        for line, site in zip(actual, expected):
            assert line.endswith(site.encode()), (site, line)

    reject("int Value() => 4;", "int Value() => 5;",
           "actions.slurb:2:5: duplicate function", "base.slurb:2:5: note: previous declaration")
    reject("interface Size { int Count(); }", "class R : Size { public R() {} public bool Count() => true; }",
           "actions.slurb:2:7: interface method result differs", "base.slurb:2:22: note: required interface method",
           "base.slurb:2:11: note: interface declared here", "actions.slurb:2:44: note: implementation declared here")
    reject("int F(int n, long m) => n;\nint F(long m, int n) => n;", "int Test() => F(1, 1);",
           "actions.slurb:2:15: ambiguous overloaded call", "base.slurb:2:5: note: candidate declared here",
           "base.slurb:3:5: note: candidate declared here")
    item = "class Item { public Item() {} }\nvoid Take(Item i) {}"
    reject(item, "int Test(bool flag) {\n    let a = Item();\n    if (flag) { Take(a); }\n    Take(a);\n    return 0;\n}",
           "actions.slurb:5:10: use after move", "actions.slurb:4:22: note: moved here",
           "actions.slurb:3:9: note: binding declared here")
    reject(item + "\nclass Pair { public Item A; public Item B; public Pair() { A = Item(); B = Item(); } }",
           "int Test() {\n    let mut p = Pair();\n    Take(p.A);\n    Take(p.B);\n    p.B = Item();\n"
           "    Take(p.A);\n    return 0;\n}",
           "actions.slurb:7:12: use after move", "actions.slurb:4:12: note: moved here",
           "actions.slurb:3:13: note: binding declared here")
    pair = "void Two(ref int a, ref int b) {}"
    reject(pair, "int Test() {\n    let mut n = 1;\n    Two(ref n, ref n);\n    return 0;\n}",
           "actions.slurb:4:20: conflicting exclusive loan", "actions.slurb:4:13: note: borrowed here",
           "actions.slurb:3:13: note: borrowed binding declared here")
    reject(pair + "\nclass Item { public int X; public Item() { X = 1; } }",
           "int Test() {\n    let mut n = Item();\n    Two(ref n.X, ref n.X);\n    return 0;\n}",
           "actions.slurb:4:22: conflicting exclusive loan", "actions.slurb:4:13: note: borrowed here",
           "actions.slurb:3:13: note: borrowed binding declared here")


def fixture_suite(folder, driver, mode, outcomes):
    folder.mkdir()
    source = folder / "p.slurb"
    # Each fixture's outcome and the milliseconds its build and run took
    # go to conformance.txt in the build folder, failures included.
    rows = []
    try:
        for path in sorted(CONFORMANCE.glob("*.slurb")):
            rows.append([path.stem, "failed", 0, 0])
            result = fixture(path, folder, source, driver, rows[-1], mode)
            previous = outcomes.setdefault(path.name, result)
            assert result == previous, (path.name, previous, result)
            rows[-1][1] = "passed"
    finally:
        failed = sum(row[1] == "failed" for row in rows)
        report = [f"# {len(rows)} fixtures on {build.HOST}, {failed} failed, "
                  f"{sum(row[2] + row[3] for row in rows)} ms\n", "# fixture outcome build-ms run-ms\n"]
        report += ["%s %s %d %d\n" % tuple(row) for row in rows]
        (build.OUT / (folder.name + ".txt")).write_bytes("".join(report).encode("ascii"))


def fixture(path, folder, source, driver, row, mode):
    text = path.read_text(encoding="utf-8")
    output = reject = None
    status = 0
    for line in text.splitlines():
        if line.startswith("//= "):
            output = line[4:].encode().decode("unicode_escape").encode("latin-1")
        if line.startswith("//!"):
            reject = line[3:].strip().encode()
        if line.startswith("//# "):
            status = int(line[4:])
    source.write_text(text, encoding="utf-8")
    began = perf_counter()
    built = subprocess.run([*driver, "build", mode, source], cwd=folder, capture_output=True, timeout=60)
    row[2] = round((perf_counter() - began) * 1000)
    if reject is not None:
        assert built.returncode != 0 and reject in built.stderr, (path.name, built.stderr)
        return "rejected", built.returncode, built.stdout, built.stderr.replace(os.fsencode(folder), b".")
    assert built.returncode == 0, (path.name, built.stderr)
    began = perf_counter()
    result = subprocess.run([target_file(folder, "p")], cwd=folder, capture_output=True, timeout=20)
    row[3] = round((perf_counter() - began) * 1000)
    assert result.returncode == status, (path.name, result.returncode, result.stderr)
    assert output is None or result.stdout == output, (path.name, result.stdout)
    return "ran", result.returncode, result.stdout, result.stderr


def steady(root, driver):
    """Run each reclamation fixture for three rounds and for nine: the
    blocks live at exit must not depend on how long the program ran.
    A steady header can also specify the exact live count (* for any
    stable count) and the output expected once per round."""
    # conformance: steady
    folder = root / "steady"
    folder.mkdir()
    source = folder / "p.slurb"
    counted = dict(os.environ, SLURB_HEAP="count")
    for path in sorted(RECLAIM.glob("*.slurb")):
        program = path.read_bytes()
        checks = program.splitlines()[0].split()[2:]
        source.write_bytes(program)
        built = subprocess.run([*driver, "build", source], cwd=folder, capture_output=True, timeout=60)
        assert built.returncode == 0, (path.name, built.stderr)
        live = []
        for rounds in ("3", "9"):
            result = subprocess.run([target_file(folder, "p"), rounds], cwd=folder,
                                    capture_output=True, timeout=30, env=counted)
            assert result.returncode == 0, (path.name, rounds, result.returncode, result.stderr)
            assert result.stderr.startswith(b"heap live "), (path.name, result.stderr)
            if checks and checks[0] != b"*":
                expected = b"heap live " + checks[0] + b"\n"
                assert result.stderr == expected, (path.name, rounds, result.stderr, expected)
            if len(checks) > 1:
                expected = checks[1] * int(rounds)
                assert result.stdout == expected, (path.name, rounds, result.stdout, expected)
            live.append(result.stderr)
        assert live[0] == live[1], (path.name, live)


ACROSS_LIB = """module Lib;
public enum Problem { Missing(string), Plain }
public enum Tone { Warm, Cool }
public class Detail { public string Why; public Detail(string w) { Why = w; } }
[ThreadBound]
public class Local { public int N; public Local(int n) { N = n; } }
public interface Source<T> { mut T? Next(); }
public class Repeat<T> : Iterator<T> where T : Clone {
    T item;
    int left;
    public Repeat(T value) { item = value; left = 2; }
    public int Next(int n) => n;
    public mut T? Next() { if (left == 0) { return None; } left -= 1; return Some(item.Clone()); }
}
int Compute(int n) => n + 4;
public static let limit: int = 7;
public static let label: string = $"lib-{Compute(-1)}";
public static let shade: Tone = Tone.Cool;
public static let total: Mutex<int> = Mutex(0);
public void Add(int n) { *total.Lock() += n; }
public int Fail(int n) { if (n == 0) { fail Problem.Missing("k1"); } fail Detail("deep"); }
public bool IsProblem(AnyError e) => e.Is<Problem>();
public int Work(int n) { Timer.Sleep(1); return n * 2 + 1; }
public string Shout(string s) => $"{s}!";
public void Report(in UnhandledError u) { Print($"handled {u.Entry}\\n"); }
public int First(ref Source<int> s) => match s.Next() { Some(v) => v, None => 0 };
public in string Head(in Vector<string> v) => v[0];
"""
ACROSS_APP = """module App;
import Lib.Problem; import Lib.Tone; import Lib.Detail; import Lib.limit; import Lib.label; import Lib.shade;
import Lib.total; import Lib.Add; import Lib.Fail; import Lib.IsProblem; import Lib.Work; import Lib.Shout;
import Lib.Report; import Lib.Local; import Lib.Source; import Lib.First; import Lib.Head;
import Lib.Repeat;
class Count : Source<int> { int n; public Count() { n = 2; } public mut int? Next() { n += 1; return Some(n); } }
int Raise() { fail Problem.Missing("mine"); }
[OnUnhandled(Report)]
int Main() {
    Add(4);
    let mut held = total.Lock();
    *held += 1;
    let a = (try Fail(0)) catch (e) => e.Is<Problem>() ? 1 : 0;
    let b = (try Fail(1)) catch (e) => e.Is<Detail>() ? 1 : 0;
    let mine = try Raise();
    let seen = match mine { Ok(v) => false, Err(e) => IsProblem(e) };
    let t = spawn Work(4);
    let s = spawn(onUnhandled: Report) Shout("hi");
    let w = (wait t).OrPropagate();
    let x = (wait s).OrPropagate();
    let tone = match shade { Warm => "warm", Cool => "cool" };
    let mut count = Count();
    let words = ["head", "tail"];
    let lengths = Repeat<string>("xyz").Map((s) => s.Count).Collect();
    Assert(lengths.Count == 2 && lengths[1] == 3);
    Print($"{limit} {label} {tone} {*held} {a} {b} {seen} {w} {x} {First(ref count)} {Head(in words).Copy()}\\n");
    return Raise();
}
"""


def across(root, driver):
    """Public declarations of every kind cross a module boundary, between
    the sources of one package and into a shared library alike: module
    storage and its mutexes, enums and classes as error types with one
    identity, handlers, thread targets, parameterized interfaces, borrowed
    results, and the thread-bound mark of a class."""
    # conformance: across
    expected = b"7 lib-3 cool 5 1 1 true 9 hi! 3 head\nhandled Main\n"
    bound = ACROSS_APP.replace("int Raise()", "int Use(Local l) => l.N;\nint Raise()").replace(
        "let t = spawn Work(4);", "let t = spawn Work(4); let l = Local(1); let u = spawn Use(l);")
    package = root / "across"
    package.mkdir()
    (package / "slurb.toml").write_text('[package]\nname = "across"\nversion = "0.1.0"\n[[target]]\nname = "app"\n'
                                        'kind = "exe"\nsources = ["app.slurb", "lib.slurb"]\nentry = "App.Main"\n')
    (package / "lib.slurb").write_text(ACROSS_LIB)
    (package / "app.slurb").write_text(ACROSS_APP)
    run([*driver, "build"], package)
    assert run([target_file(package, "app")], package, 1).stdout == expected
    (package / "app.slurb").write_text(bound)
    assert b"a thread-bound value stays on its thread" in run([*driver, "build"], package, 1).stderr
    provider = root / "shared/lib"
    client = root / "shared/app"
    provider.mkdir(parents=True)
    client.mkdir()
    (provider / "slurb.toml").write_text('[package]\nname = "lib"\nversion = "0.1.0"\n[[target]]\nname = "lib"\n'
                                         'kind = "dll"\nsources = ["lib.slurb"]\n')
    (provider / "lib.slurb").write_text(ACROSS_LIB)
    (client / "slurb.toml").write_text('[package]\nname = "app"\nversion = "0.1.0"\n[dependencies]\n'
                                       'lib = { path = "../lib", target = "lib" }\n[[target]]\nname = "app"\n'
                                       'kind = "exe"\nsources = ["app.slurb"]\nentry = "App.Main"\n')
    (client / "app.slurb").write_text(ACROSS_APP)
    run([*driver, "build"], provider)
    run([*driver, "build", "--debug"], client)
    assert run([target_file(client, "app")], client, 1).stdout == expected
    shared = target_file(client, "app").parent / library_file("lib")
    assert b"lib.slurb" in run(["objdump", "--dwarf=decodedline", shared], client).stdout
    if not WINDOWS:
        assert b"GNU_EH_FRAME" in run(["readelf", "-lW", shared], client).stdout
    else:
        # Interrupted cache writes must not leave the linker or a running
        # client with a partial runtime or a dangling import library.
        objects = client / "build/slurb/.cache/objects"
        for pattern in ("slurbrt.dll-*", "kernel32-*", "KERNELBASE-*"):
            for entry in objects.glob(pattern):
                entry.write_bytes(b"partial")
            assert list(objects.glob(pattern))
        run([*driver, "build", "--debug"], client)
        assert run([target_file(client, "app")], client, 1).stdout == expected
    (client / "app.slurb").write_text(bound)
    assert b"a thread-bound value stays on its thread" in run([*driver, "build"], client, 1).stderr


def mapping():
    """Check cases.txt: every behavioral case of the language description
    and every section of the specification names a fixture or a tagged
    test, every name exists, and no fixture is left unmapped."""
    # conformance: mapping
    docs = build.ROOT / "language/docs"
    lines = (docs / "language.md").read_text(encoding="utf-8").splitlines()
    table = lines[lines.index("## Behavioral cases for conformance") + 1:]
    rows = []
    for line in table:
        if line.startswith("## "):
            break
        if line.startswith("| ") and not line.startswith(("| Case", "| ---")):
            rows.append(line.split("|")[1].strip())
    sections = [line[3:] for line in (docs / "specification.md").read_text(encoding="utf-8").splitlines()
                if line.startswith("## ")]
    fixtures = {path.stem for path in CONFORMANCE.glob("*.slurb")}
    tags = set()
    for path in (Path(__file__), build.ROOT / "build.py", Path(__file__).with_name("clean.py")):
        tags.update(re.findall(r"(?:#|//) conformance: ([a-z-]+)", path.read_text(encoding="utf-8")))
    cases, covered, used, described = {}, {}, set(), None
    for line in (CONFORMANCE / "cases.txt").read_text(encoding="utf-8").splitlines():
        if line.startswith("# "):
            described = line[2:]
        if not line.startswith(("case ", "section ")):
            continue
        key, names = line.split(": ", 1)
        names = names.split()
        assert names, line
        for name in names:
            if name.startswith("edition:"):
                assert name[8:] in tags, f"cases.txt names the missing test tag {name}"
            else:
                assert name in fixtures, f"cases.txt names the missing fixture {name}"
                used.add(name)
        if key.startswith("case "):
            number = int(key[5:])
            assert number == len(cases) + 1 and number <= len(rows), line
            assert described == rows[number - 1], f"case {number} no longer matches language.md"
            cases[number] = names
        else:
            covered[key[8:]] = names
    assert len(cases) == len(rows), f"{len(rows) - len(cases)} behavioral cases have no fixture"
    assert list(covered) == sections, "cases.txt and the specification disagree on sections"
    assert used == fixtures, f"unmapped fixtures: {sorted(fixtures - used)}"
    return len(rows), len(sections), len(fixtures)


def platform_packages(root, driver):
    """Only the active host adapter participates in the module graph."""
    # conformance: packages
    folder = root / "adapters"
    folder.mkdir()
    manifest = folder / "slurb.toml"
    package = """[package]
name = "platform-test"
version = "0.1.0"
[[target]]
name = "probe"
kind = "test"
entry = "Probe.Main"
sources = ["main.slurb"]
[target.platform.windows]
sources = ["windows.slurb"]
native = ["kernel32"]
[target.platform.linux]
sources = ["linux.slurb"]
native = ["m"]
"""
    manifest.write_text(package)
    (folder / "main.slurb").write_text("module Probe; import Adapter.Name;\n" + ENTRY +
                                       ' { Print(Name()); return 0; }')
    for host in ("windows", "linux"):
        (folder / f"{host}.slurb").write_text(f'module Adapter; public string Name() => "{host}";')
    selected = "windows" if WINDOWS else "linux"
    other = "linux" if WINDOWS else "windows"
    assert run([*driver, "test"], folder).stdout == selected.encode()
    (folder / f"{other}.slurb").write_text("invalid unused source")
    assert run([*driver, "test"], folder).stdout == selected.encode()
    application = package.replace('kind = "test"', 'kind = "exe"')
    for setting, subsystem in (("", 3), ("windowed = false", 3), ("windowed = true", 2)):
        manifest.write_text(application.replace('entry =', setting + "\nentry ="))
        run([*driver, "build"], folder)
        program = target_file(folder, "probe")
        if WINDOWS:
            data = program.read_bytes()
            pe = int.from_bytes(data[60:64], "little")
            assert data[pe:pe + 4] == b"PE\0\0"
            offset = pe + 24 + 68  # COFF header and PE32+ Subsystem
            assert int.from_bytes(data[offset:offset + 2], "little") == subsystem
            if subsystem == 2:
                # A windowed program launched without any console handles
                # can still write optional diagnostics and exit normally.
                startup = subprocess.STARTUPINFO()
                startup.dwFlags = subprocess.STARTF_USESTDHANDLES
                startup.hStdInput = startup.hStdOutput = startup.hStdError = 0
                subprocess.run([program], cwd=folder, startupinfo=startup, timeout=10, check=True)
        assert run([program], folder).stdout == selected.encode()
    for invalid in (package.replace("entry =", "windowed = true\nentry ="),
                    application.replace("entry =", 'windowed = "yes"\nentry =')):
        manifest.write_text(invalid)
        assert b"expected windowed" in run([*driver, "check"], folder, 1).stderr
    for original, bad in [(f"platform.{other}", "platform.other"),
                          (f'"{other}.slurb"', '"typo.txt"'),
                          ('native = ["m"]', 'native = ["-lbad option"]'),
                          ('native = ["kernel32"]', 'unknown = true')]:
        manifest.write_text(package.replace(original, bad))
        assert b"probe: expected" in run([*driver, "check"], folder, 1).stderr


def moved(root, driver):
    """A source file that moves between directories of its package keeps
    its module declaration: imports by qualified name still resolve and a
    declaration without public stays private to the module."""
    # conformance: moved
    folder = root / "moved"
    (folder / "deep/er").mkdir(parents=True)
    manifest = ('[package]\nname = "moved"\nversion = "0.1.0"\n[[target]]\nname = "unit"\nkind = "test"\n'
                'sources = ["main.slurb", "%s"]\nentry = "App.Main"\n')
    main = folder / "main.slurb"
    uses = "module App; import Lib.Shared;\n" + ENTRY + ' { Print($"{Shared()}\\n"); return 0; }'
    hidden = "module App; import Lib.Hidden;\n" + ENTRY + " => Hidden();"
    (folder / "lib.slurb").write_text("module Lib; int Hidden() => 4; public int Shared() => Hidden() + 1;")
    for place in ("lib.slurb", "deep/er/lib.slurb"):
        if place != "lib.slurb":
            os.replace(folder / "lib.slurb", folder / place)
        (folder / "slurb.toml").write_text(manifest % place)
        main.write_text(uses)
        assert run([*driver, "test", "--target", "unit"], folder).stdout == b"5\n"
        main.write_text(hidden)
        assert b"missing or private provider for Lib.Hidden" in run([*driver, "check"], folder, 1).stderr


def debug_lines(root, driver):
    """Resolve instructions in two modules and a second file of one module."""
    folder = root / "debug lines"
    folder.mkdir()
    (folder / "slurb.toml").write_text(
        '[package]\nname = "lines"\nversion = "1"\n[[target]]\nname = "lines"\nkind = "exe"\n'
        'sources = ["main.slurb", "next file.slurb", "lib.slurb"]\nentry = "App.Main"\n')
    (folder / "main.slurb").write_bytes(
        b'\xef\xbb\xbfmodule App;\r\n[OnUnhandled(Std.ReportUnhandled)]\r\nint Main() {\r\n    return Answer();\r\n}')
    (folder / "next file.slurb").write_bytes(
        b'\xef\xbb\xbfmodule App;\nimport Lib.Twice;\nint Answer() => Twice(21);\n')
    (folder / "lib.slurb").write_bytes(
        b'module Lib;\npublic int Twice(int n) {\n    if (n == 0) { return 0; }\n    return n * 2;\n}\n')
    binary = target_file(folder, "lines")
    run([*driver, "build", "--debug"], folder)
    run([binary], folder, 42)
    decoded = run(["objdump", "--dwarf=decodedline", binary], folder).stdout
    info = run(["objdump", "--dwarf=info", binary], folder).stdout
    assert info.count(b"DW_TAG_subprogram") >= 3, info
    for name in (b"App.Main", b"App.Answer", b"Lib.Twice"):
        assert name in info, info
    addresses = re.findall(rb"\s+\d+\s+(0x[0-9a-f]+)\s+x", decoded)
    assert addresses, decoded
    locations = run(["addr2line", "-e", binary, *(a.decode() for a in addresses)], folder).stdout.splitlines()
    for filename, line in (("main.slurb", 4), ("next file.slurb", 3), ("lib.slurb", 4)):
        assert any(location.endswith(f"{filename}:{line}".encode()) for location in locations), locations
    if not WINDOWS:
        frames = run(["readelf", "--debug-dump=frames", binary], folder).stdout
        assert frames.count(b"FDE cie=") >= 3 and b"DW_CFA_def_cfa_register: r6" in frames, frames
        assert b"DW_CFA_undefined: r16" in frames, frames
        assert b"GNU_EH_FRAME" in run(["readelf", "-lW", binary], folder).stdout
        symbols = run(["readelf", "-sW", binary], folder).stdout
        for name in (b"App.Main", b"App.Answer", b"Lib.Twice"):
            assert re.search(rb"\s[1-9]\d* FUNC\s+GLOBAL\s+DEFAULT\s+\d+ sl_" +
                             re.escape(name) + rb"$", symbols, re.M), symbols[-800:]
    run([*driver, "build", "--release"], folder)
    assert b".debug_line" not in run(["objdump", "-h", binary], folder).stdout
    run([binary], folder, 42)


def incremental(root, driver):
    """Measure the same two-module application across edits and cache repair."""
    folder = root / "incremental"
    folder.mkdir()
    filename = "módulo.slurb"
    (folder / "slurb.toml").write_text(
        '[package]\nname = "timed"\nversion = "1"\n[[target]]\nname = "timed"\nkind = "exe"\n'
        f'sources = ["main.slurb", "{filename}"]\nentry = "App.Main"\n', encoding="utf-8")
    (folder / "main.slurb").write_text(
        'module App; import Lib.Value;\n' + ENTRY + ' { Print($"{Value()}"); return 0; }\n')
    library = folder / filename
    provider = "module Lib; int Helper() => 21; public int Value() => Helper() * 2;\n"
    library.write_text(provider)
    cache = folder / "build/slurb/.cache"
    rows = ["# slurb build, two modules, elapsed wall time in ms", "# edit ms caller provider"]

    def measure(edit, caller, callee, expected):
        before = perf_counter()
        run([*driver, "build"], folder)
        elapsed = 1000 * (perf_counter() - before)
        log = (cache / "cache.log").read_text(encoding="utf-8")
        assert log == f"{caller} main.slurb\n{callee} {filename}\n", (edit, log)
        assert run([target_file(folder, "timed")], folder).stdout == expected
        rows.append(f"{edit} {elapsed:.2f} {caller} {callee}")

    measure("clean", "miss", "miss", b"42")
    measure("unchanged", "hit", "hit", b"42")
    provider = provider.replace("21", "20")
    library.write_text(provider)
    measure("private-body", "hit", "miss", b"40")
    library.write_text(provider.replace("public int", "public long").replace("Helper() *", "(long)Helper() *"))
    measure("public-result", "miss", "miss", b"40")
    entries = [entry for entry in cache.iterdir() if re.fullmatch("[0-9a-f]{64}", entry.name)]
    # A well-formed entry from another module has a valid payload checksum.
    # It must not become a hit under the other module's key.
    payloads = [entry.read_bytes() for entry in entries]
    assert len(payloads) > 1
    for entry, data in zip(entries, payloads[1:] + payloads[:1]):
        entry.write_bytes(data)
    measure("wrong-slot", "miss", "miss", b"40")
    for entry in cache.iterdir():
        if re.fullmatch("[0-9a-f]{64}", entry.name):
            entry.write_bytes(entry.read_bytes()[:55])
    measure("truncated-cache", "miss", "miss", b"40")
    measure("repaired", "hit", "hit", b"40")
    objects = {entry: entry.read_bytes() for entry in (cache / "objects").iterdir()}
    assert len(objects) >= 4, len(objects)
    for entry, data in objects.items():
        entry.write_bytes(data[:-1])
    measure("truncated-objects", "hit", "hit", b"40")
    assert sum(entry.read_bytes() == data for entry, data in objects.items()) >= 2
    assert not list(cache.glob(".cache-*"))
    (build.OUT / "incremental.txt").write_bytes(("\n".join(rows) + "\n").encode("ascii"))


def literal_bits(root):
    # Compare the compiler's immediates, independent of the parser and
    # formatter in the runtime. Include signed zero and exact halfway cases.
    for single, kind, register in ((False, "double", "rax"), (True, "float", "eax")):
        items = list(generated.literals(single))
        for start in range(0, len(items), 64):
            batch = items[start:start + 64]
            source = "module Literals;\n" + "".join(
                f"{kind} F{i}() => {value};\n" for i, (value, _) in enumerate(batch))
            for compiler in [build.OUT / ("stage2" + build.EXE), build.SLURB]:
                assembly = run([compiler], root, data=source.encode()).stdout.decode("ascii")
                actual = re.findall(rf"^mov {register},0x([a-f0-9]+)$", assembly, re.M)
                assert len(actual) == len(batch), (compiler, kind, len(actual), len(batch))
                for bits, (literal, expected) in zip(actual, batch):
                    assert bits == expected, (compiler, kind, literal, bits, expected)


def forwarded(root):
    package = root / "forwarded"
    package.mkdir()
    fixture = Path(__file__).with_name("abi") / "native_forwarded.slurb"
    (package / fixture.name).write_bytes(fixture.read_bytes())
    (package / "slurb.toml").write_text("""[package]
name = "forwarded"
version = "0.1.0"
[[target]]
name = "forwarded"
kind = "test"
sources = ["native_forwarded.slurb"]
entry = "Forwarded.Main"
native = ["ole32"]
""")
    run([*DRIVER, "test", "--target", "forwarded"], package)


def applications(root, cases):
    driver = DRIVER
    mapping()
    conformance(root, driver)
    incremental(root, driver)
    literal_bits(root)
    patterns.test((build.OUT / ("stage2" + build.EXE), build.SLURB))
    debug_lines(root, driver)
    platform_packages(root, driver)
    moved(root, driver)
    steady(root, driver)
    across(root, driver)
    source = root / "case.slurb"
    binary = target_file(root, "case")
    source.write_bytes(b"\xef\xbb\xbf" + cases[0])
    run([*driver, "check", source], root)
    assert run([*driver, "test", source], root).stdout == b"a\0b\n"
    source.write_bytes((EXAMPLES / "readers.slurb").read_bytes())
    run([*driver, "build", source], root)
    (root / "left.txt").write_bytes(b"L" * 9000)
    (root / "right.txt").write_bytes(b"R" * 17000)
    for _ in range(10):
        assert run([binary], root).stdout == b"L" * 9000 + b"R" * 17000
    source.write_bytes(cases[5])
    run([*driver, "test", source], root)
    source.write_bytes(cases[4])
    run([*driver, "test", source], root)
    source.write_bytes(cases[3])
    run([*driver, "test", source], root)
    source.write_bytes(cases[2])
    run([*driver, "test", source], root)
    source.write_bytes(cases[6])
    run([*driver, "test", source], root)
    source.write_bytes(cases[7])
    run([*driver, "build", source], root)
    assert b"value=43" in run([binary], root).stdout
    source.write_bytes(cases[8])
    run([*driver, "build", source], root)
    assert run([binary], root).stdout == DROPS
    source.write_bytes(cases[9])
    run([*driver, "build", source], root)
    result = run([binary], root, 1)
    assert result.stdout.endswith(b"Ledger.Rollback;Ledger.Save;Ledger.Outer;Ledger.Main;\n"), result.stdout
    assert TRACE in result.stderr, result.stderr
    source.write_bytes(cases[10])
    run([*driver, "build", source], root)
    # Each failed read opens a descriptor; a leak would exhaust this limit.
    if not WINDOWS:
        limit = subprocess.run(["sh", "-c", "ulimit -n 64 && exec " + str(binary)], cwd=root,
                               capture_output=True, timeout=20)
        assert limit.returncode == 0, (limit.returncode, limit.stderr)
    source.write_bytes(cases[11])
    run([*driver, "test", source], root)
    source.write_bytes(cases[12])
    run([*driver, "build", source], root)
    assert run([binary], root).stdout == b"drop t'\ndrop t\n"
    source.write_bytes(cases[13])
    run([*driver, "build", source], root)
    assert run([binary], root).stdout == b"drop one\n--\ndrop two\ndrop uno\n"
    source.write_bytes(cases[14])
    run([*driver, "test", source], root)
    source.write_bytes(cases[15])
    run([*driver, "test", source], root)
    source.write_bytes(cases[16])
    run([*driver, "build", source], root)
    assert run([binary], root).stdout == b"--\ndrop gone\n--\ndrop t+\ndrop u\ndrop t\n"
    source.write_bytes(cases[17])
    run([*driver, "test", source], root)
    source.write_bytes(cases[18])
    run([*driver, "build", source], root)
    assert run([binary], root).stdout == b"--\ndrop r1\ndrop r2\ndrop x'\ndrop y'\ndrop x\ndrop y\n"
    source.write_bytes(cases[19])
    run([*driver, "build", source], root)
    assert run([binary], root).stdout == b"hi!\ndrop moved\n--\ndrop owned\n"
    source.write_bytes(cases[21])
    run([*driver, "test", source], root)
    source.write_bytes(cases[22])
    run([*driver, "test", source], root)
    source.write_bytes(cases[23])
    run([*driver, "test", source], root)
    source.write_bytes(cases[24])
    run([*driver, "test", source], root)
    source.write_bytes(cases[25])
    run([*driver, "build", source], root)
    assert run([binary], root).stdout == b"--\ndrop leaf'\ndrop leaf\n"
    source.write_bytes(cases[27])
    run([*driver, "test", source], root)
    # Integer conversions and arithmetic check their ranges.
    for body in ["let v: int = 300; return (byte)v;", "let u: uint = 1; let w = -u; return 0;",
                 "let s: sbyte = 127; let t = s + 1; return 0;", "let n: int = -1; let m = (ulong)n; return 0;",
                 "let a: ulong = 18446744073709551615; let b = a * 2; return 0;",
                 "let z = 0.0; let n = (int)(z / z); return 0;", "let b = (byte)256.0; return 0;",
                 "let u = (ulong)-1.0; return 0;", "let l = (long)9.3e18; return 0;"]:
        source.write_bytes(b"module Ranges;\n" + ENTRY.encode() + b" { " + body.encode() + b" }\n")
        run([*driver, "build", source], root)
        assert run([binary], root, 1).stderr.startswith(b"Overflow at line 3:")
    # conformance: suspension
    # M07: resumable descriptor I/O, executors and the synchronous native bridge.
    source.write_bytes(cases[37])
    run([*driver, "build", source], root)
    assert run([binary], root).stdout == (b"immediate\nother 7\ndelayed 1 7\nio error 2\n"
                                          b"same true threads true true\n")
    listing = run([build.SLURB], root, 0, cases[37]).stdout
    assert b"sl_thread Suspension.Id,0\n" in listing and b"sl_thread Suspension.Run,1\n" in listing
    # Blocking file operations and thread joins run on I/O workers while the
    # other tasks of the thread continue. With synchronous calls the reader
    # of this FIFO would wait forever for the writer queued behind it.
    # conformance: reclaim
    # Exercise storage reuse across repeated construction and cleanup.
    # The same result must come out with and without poisoned releases.
    source.write_bytes(cases[40])
    run([*driver, "build", source], root)
    for mode in ("poison", ""):
        result = subprocess.run([binary], cwd=root, capture_output=True, timeout=20,
                                env={**os.environ, "SLURB_HEAP": mode})
        assert (result.returncode, result.stdout, result.stderr) == (0, b"29414761\n", b""), result
    # conformance: handlers
    # Unhandled errors go to the selected handlers: a thread's own, then the
    # executable's for another thread and for Main. A failure escaping a
    # handler is a panic.
    source.write_bytes(cases[41])
    run([*driver, "build", source], root)
    result = run([binary], root, 1)
    assert result.stdout == (b"quiet thread fault\nreport thread\ndisk 5\njoined 9\n"
                             b"report Main\ndisk 7\n"), result.stdout
    assert result.stderr == (b"Handlers.Fault.Disk at line 6:26\n  at Handlers.Backup\n"
                             b"Handlers.Fault.Disk at line 43:10\n  at Handlers.Main\n"), result.stderr
    source.write_bytes(cases[41].replace(b"Std.ReportUnhandled(failure);", b"fail Fault.Lost;"))
    run([*driver, "build", source], root)
    result = run([binary], root, 134)
    assert result.stdout.startswith(b"quiet thread fault\nreport thread\ndisk 5\n"), result.stdout
    assert result.stderr == b"panic: failure in the unhandled-error handler\n", result.stderr
    source.write_bytes((EXAMPLES / "commands.slurb").read_bytes())
    run([*driver, "build", source], root)
    assert run([binary], root).stdout == b"commands ok\n"
    # conformance: entry
    # Main may take the program arguments, without the program name.
    source.write_text("module Args;\n[OnUnhandled(Std.ReportUnhandled)]\n"
                      "int Main(Vector<string> args) {\n"
                      "    foreach (arg in args) { Print($\"[{arg}]\\n\"); }\n"
                      "    return args.Count;\n}\n", encoding="ascii")
    run([*driver, "build", source], root)
    assert run([binary], root).stdout == b""
    assert run([binary, "one", "two words", ""], root, 3).stdout == b"[one]\n[two words]\n[]\n"
    source.write_text("module Args;\n[OnUnhandled(Std.ReportUnhandled)]\n"
                      "void Main(Vector<string> args) { Print($\"{args.Count}\\n\"); }\n", encoding="ascii")
    run([*driver, "build", source], root)
    assert run([binary, "a", "b"], root).stdout == b"2\n"
    for parameters in ("int count", "Vector<int> args", "Vector<string> args, int more"):
        source.write_text("module Args;\n[OnUnhandled(Std.ReportUnhandled)]\n"
                          f"int Main({parameters}) => 0;\n", encoding="ascii")
        assert b"invalid Main signature" in run([*driver, "build", source], root, 1).stderr
    # A class raised as an error: the frames it leaves are cleaned up, the
    # handler reads its fields and the report names it.
    source.write_bytes(cases[42])
    run([*driver, "build", source], root)
    result = run([binary], root, 1)
    assert result.stdout == (b"drop guard1\nrejected too small 1\ndrop guard2\nminor\n"
                             b"drop guard3\n3\n"), result.stdout
    assert result.stderr == b"Payloads.Rejected at line 42:10\n  at Payloads.Main\n", result.stderr
    # Windows has no FIFO in the file system to hold a reader back.
    if not WINDOWS:
        source.write_bytes(cases[39])
        run([*driver, "build", source], root)
        # A WSL checkout can be on a volume without named pipes. Keep
        # the actual blocking-reader test on Linux's temporary filesystem.
        with tempfile.TemporaryDirectory() as working:
            os.mkfifo(Path(working) / "gate")
            assert run([binary], working).stdout == b"read through\ntick 3\ntick 4\nio error 10 true true\n"
    source.write_bytes(cases[38])
    run([*driver, "build", source], root)
    result = run([binary], root, 7)
    lines = result.stdout.decode().splitlines()
    main = lines[0].split()[1]
    # conformance: native
    assert lines[:4] == ["main " + main] + ["callback " + main] * 3, lines
    assert lines[4:] == ["queued", "sorted 123 3", "rollback 1", "cancelled 10", "linked 5"], lines
    assert result.stderr == b"Bridge.Problem.Broken at line 25:10\n  at Bridge.Fails\n", result.stderr
    source.write_bytes(cases[36])
    run([*driver, "build", source], root)
    assert run([binary], root).stdout == b"0123456789 5\n"
    assert "Scaled" in exported(binary)
    source.write_bytes(cases[-1])
    run([*driver, "build", source], root)
    assert run([binary], root).stdout == (b"class propagated\nclass one\nenum\n"
                                          b"drop two\ndrop one\ndrop propagated\n")
    source.write_bytes(cases[-2])
    run([*driver, "build", source], root)
    assert run([binary], root).stdout == b"210 230 42 24\n"
    # Last register and stack slots at the declared scalar limit.
    params = ", ".join(f"int a{i}" for i in range(64))
    values = ", ".join(str(i) for i in range(64))
    source.write_text(f'module Slots; extern "native" int AtEnd({params}) => a0 + a3 + a5 + a63;\n'
                      f'{ENTRY} {{ unsafe {{ let p = AtEnd; return p({values}); }} }}')
    run([*driver, "build", source], root)
    run([binary], root, 71)
    if not WINDOWS:
        # The final zero argument spills. Direct SysV imports must still
        # supply the vector argument count in AL after preparing the stack.
        source.write_bytes((Path(__file__).with_name("abi") / "native_registers.slurb").read_bytes())
        run([*driver, "build", source], root)
        run([binary], root)
    else:
        # Ole32 forwards COM initialization to the system implementation
        # on current Windows. Both names must remain callable imports.
        forwarded(root)
    # The C library differs: long is 32 bits wide on Windows, and msvcrt
    # names the process identifier _getpid.
    source.write_bytes(cases[35].replace(b"labs", b"_abs64").replace(b"getpid", b"_getpid") if WINDOWS
                       else cases[35])
    run([*driver, "build", source], root)
    assert run([binary], root).stdout == b"7 5000000000 true 99 0 24 5\n"
    source.write_bytes(cases[34])
    run([*driver, "build", source], root)
    assert run([binary], root).stdout == (b"5e-324 0 -0 0\n9007199254740992 3.4028235e+38 16777216\n"
                                          b"Infinity -Infinity NaN\n3047523.2 0.25\n")
    for is_single in (False, True):
        program, expected = generated.case(is_single)
        source.write_bytes(program)
        run([*driver, "build", source], root)
        assert run([binary], root).stdout == expected
    source.write_bytes(cases[33])
    run([*driver, "build", source], root)
    assert run([binary], root).stdout == b"5 64\nw2 w3 \n10\ndrop n2\nkept 2\nbuilt\ndrop n1\ndrop n3\n"
    source.write_bytes(cases[32])
    run([*driver, "build", source], root)
    assert run([binary], root).stdout == b"3 3\n2 40 6 80 10 \n"
    source.write_bytes(cases[31])
    run([*driver, "build", source], root)
    assert run([binary], root).stdout == b"41 text x 2 y 3 left 7\n18\n"
    source.write_bytes(cases[30])
    run([*driver, "build", source], root)
    assert run([binary], root).stdout == b"name|value|name|name\n"
    source.write_bytes(cases[29])
    run([*driver, "build", source], root)
    assert run([binary], root).stdout == (b"take a\ndrop a\nright b\ntake c\ndrop c\nkept b\ndrop d\nchosen e\n"
                                          b"take f\ndrop f\nend\ndrop g\ndrop e\ndrop b\n")
    source.write_bytes(cases[28])
    run([*driver, "build", source], root)
    assert run([binary], root).stdout == (
        b"0.1 0.2 0.30000000000000004 100 1e+21 123456789012345680000 0.000001 1e-7\n"
        b"-2.5e-300 5e-324 1.7976931348623157e+308 -0 0.1 0.10000000149011612\n"
        b"NaN Infinity -Infinity 12.566370614359172 1.5 -1.5 2.5\n"
        b"0.9999999999999999 0 -2 1000000000000000000 18000000000000000000 255\n"
        b"18446744073709552000 18446744000000000000 -3 16777216 4294967295\n"
        b"-1.5 3 0.5 3\n")
    source.write_bytes(cases[26])
    run([*driver, "build", source], root)
    assert run([binary], root).stdout == b"init\nanswer 42 42000000000\n"
    # A failing module initializer is reported before Main runs.
    source.write_bytes(b"module Boot; enum Setup { Broken }\nstatic let X: int = Load();\n"
                       b"int Load() { fail Setup.Broken; }\n" + ENTRY.encode() + b" { Print(\"main\"); return 0; }\n")
    run([*driver, "build", source], root)
    failed = run([binary], root, 1)
    assert failed.stdout == b"" and b"Boot.Setup.Broken" in failed.stderr and b"at Boot.init" in failed.stderr
    # Narrowing a long out of range fails with Overflow.
    source.write_bytes(b"module Narrow;\nint G() { let a: long = 3000000000; return (int)a; }\n" +
                       ENTRY.encode() + b" => G();\n")
    run([*driver, "build", source], root)
    assert b"Overflow at line 2:" in run([binary], root, 1).stderr
    source.write_bytes(cases[20])
    run([*driver, "build", source], root)
    assert run([binary], root).stdout == b"hello 42\n"
    # panic and a failed Assert end the process without unwinding.
    for body, message in ((b'panic($"bad value {x}");', b"panic: bad value 3\n"),
                          (b"Assert(x == 4);", b"panic: assertion failed\n")):
        source.write_bytes(b"module Stop;\n" + ENTRY.encode() +
                           b" {\n    let x = 3;\n    " + body + b"\n    return 0;\n}\n")
        run([*driver, "build", source], root)
        assert run([binary], root, 134).stderr == message
    # One shared body serves every instantiation.
    listing = run([build.SLURB], root, 0, cases[16]).stdout
    assert listing.count(b"sl_export Generics.IndexOf") == 1 and listing.count(b"call sl_Generics.IndexOf") == 3
    source.write_bytes(cases[1])
    run([*driver, "build", source], root)
    assert b"IoError" in run([binary], root, 1).stderr
    text = b"x" * 8188 + "😺".encode() + b"\0\n"
    path = root / "input.txt"
    output = root / "output.txt"
    path.write_bytes(b"\xef\xbb\xbf" + text)
    run([binary], root)
    assert output.read_bytes() == text
    path.write_bytes(b"\xef\xbb\xbfA\xc3(")
    assert b"InvalidUtf8 at byte 4" in run([binary], root, 1).stderr
    assert output.read_bytes() == text
    source.write_text(ENTRY + """ {
        File.WriteText("lossy", File.ReadTextLossy("input.txt"));  // conformance: files
        File.WriteBytes("raw", File.ReadBytes("input.txt"));
        return 0;
    }""")
    run([*driver, "test", source], root)
    assert (root / "lossy").read_bytes() == "A\ufffd(".encode()
    assert (root / "raw").read_bytes() == path.read_bytes()
    before = binary.read_bytes()
    source.write_text("int Main() => 0;")
    run([*driver, "build", source], root, 1)
    assert binary.read_bytes() == before
    # conformance: packages
    (root / "slurb.toml").write_text("""[package]
name = "corpus"
version = "0.1.0"
[[target]]
name = "unit"
kind = "test"
sources = ["case.slurb", "lib.slurb"]
entry = "Caller.Main"
""")
    source.write_text("module Caller; import Lib.Add;\n" + ENTRY + " => Add(1,2) - 3;")
    lib = root / "lib.slurb"
    lib.write_text("module Lib; public int Add(int a,int b) => a+b;")
    run([*driver, "test", "--target", "unit"], root)
    lib.write_text("module Lib; int Add(int a,int b) => a+b;")
    assert b"Lib.Add" in run([*driver, "check"], root, 1).stderr
    lib.write_text("module Lib; public int Add(bool a,int b) => b;")
    assert b"Lib.Add" in run([*driver, "build"], root, 1).stderr
    # Every scalar type crosses modules; sibling exports give result types.
    lib.write_text("module Lib; public long Add(long a, double f) => (long)((double)a * f);\n"
                   "public bool Big(ulong v) => v > 1000; public string Name(int v) => $\"n{v}\";\n"
                   "public void Show(float v) { Print($\"show {v}\\n\"); }\n"
                   "public short Narrow(byte b, sbyte s) => (short)b * (short)s;")
    source.write_text("module Caller; import Lib.Add; import Lib.Big; import Lib.Name; import Lib.Show;\n"
                      "import Lib.Narrow;\n" + ENTRY + " { let a: long = 5000000000; let u: ulong = 2000;\n"
                      "let f: float = 0.5; let b: byte = 200; let t: sbyte = -3; Show(f);\n"
                      "Print($\"{Add(a, 1.5)} {Big(u)} {Name(7)} {Narrow(b, t)}\\n\"); return 0; }")
    assert run([*driver, "test", "--target", "unit"], root).stdout == b"show 0.5\n7500000000 true n7 -600\n"
    lib.write_text(lib.read_text().replace("double f) => (long)((double)a * f)", "float f) => a"))
    assert b"Lib.Add expects xfh>13, got xfg>13" in run([*driver, "build"], root, 1).stderr
    # Native libraries are named by the target.
    lib.write_text('module Lib; extern "native" float fabsf(float x); extern "native" double sqrt(double x);\n'
                   'public double Root(double v) { unsafe { return sqrt(v); } }\n'
                   'public float Magnitude(float v) { unsafe { return fabsf(v); } }')
    if WINDOWS:                         # msvcrt has no fabsf
        lib.write_text(lib.read_text().replace("fabsf(float x)", "sqrtf(float x)").replace("fabsf(v)", "sqrtf(v * v)"))
    source.write_text("module Caller; import Lib.Root; import Lib.Magnitude;\n" + ENTRY +
                      ' { let f: float = -2.5; Print($"{Root(2.25)} {Magnitude(f)}\\n"); return 0; }')
    assert b"native functions need native libraries" in run([*driver, "build"], root, 1).stderr
    manifest = (root / "slurb.toml").read_text()
    (root / "slurb.toml").write_text(manifest.replace('entry = "Caller.Main"', 'entry = "Caller.Main"\nnative = ["c", "m"]'))
    assert run([*driver, "test", "--target", "unit"], root).stdout == b"1.5 2.5\n"
    (root / "slurb.toml").write_text(manifest)
    # conformance: effects-across-modules
    # Suspension is inferred across modules, here through an import cycle. A
    # spawn target that suspends only through two imports gets an executor;
    # a plain entry would stop the process when the thread sleeps.
    lib.write_text("module Lib; import Caller.Tick;\npublic void Wrap() { Tick(); }")
    source.write_text("module Caller; import Lib.Wrap;\npublic void Tick() { Timer.Sleep(1); }\n"
                      "int F() { Wrap(); return 4; }\n" + ENTRY +
                      " { let t = spawn F(); let r = wait t; return r.OrPropagate() - 4; }")
    run([*driver, "test", "--target", "unit"], root)
    # Cached checks: a private helper change rebuilds only its module, and a
    # changed imported contract rebuilds its callers.
    log = root / "build/slurb/.cache/cache.log"
    run([*driver, "test", "--target", "unit"], root)
    assert log.read_text() == "hit case.slurb\nhit lib.slurb\n"
    lib.write_text(lib.read_text() + "\nint Helper() => 2;")
    run([*driver, "test", "--target", "unit"], root)
    assert log.read_text() == "hit case.slurb\nmiss lib.slurb\n"
    lib.write_text(lib.read_text().replace("public void Wrap() { Tick(); }", "public int Wrap() { Tick(); return 0; }"))
    run([*driver, "test", "--target", "unit"], root)
    assert log.read_text() == "miss case.slurb\nmiss lib.slurb\n"
    # A callback whose body may suspend is reachable only through sync.
    plain = source.read_text()
    source.write_text(plain + '\nextern "native" int Cb(int v) { F(); return v; }'
                      '\nint Use() { unsafe { let p = Cb; } return 0; }')
    assert b"a callback that may suspend needs sync" in run([*driver, "build"], root, 1).stderr
    source.write_text(plain + '\nextern "native" int Cb(int v) { F(); return v; }'
                      '\nint Use() { unsafe { let p = sync Cb; } return 0; }')
    run([*driver, "build"], root)
    # A public class crosses modules with its methods, Drop and Clone hooks;
    # a public generic function with descriptors for the caller's types.
    lib.write_text("module Lib;\npublic class Counter : Drop, Clone {\n    public string Name; int total;\n"
                   "    public Counter(string name) { Name = name; total = 0; }\n"
                   "    public mut void Add(int n) { total = total + Twice(n); }\n"
                   "    public int Total() => total;\n"
                   "    mut void Drop() { Print($\"drop {Name} {total}\\n\"); }\n"
                   "    public Counter Clone() { let mut c = Counter($\"{Name}'\"); c.Add(total / 2); return c; }\n}\n"
                   "int Twice(int n) => n * 2;\n"
                   "public T Pick<T>(T a, T b, bool first) where T : Clone { if (first) { return a; } return b; }\n"
                   "public int Count<T>(in Vector<T> items) => items.Count;\n")
    source.write_text("module Caller; import Lib.Counter; import Lib.Pick; import Lib.Count;\n"
                      "class Local : Clone { public int V; public Local(int v) { V = v; } }\n" + ENTRY +
                      " { let mut c = Counter(\"a\"); c.Add(5); let d = c.Clone();\n"
                      "Print($\"{c.Name} {c.Total()} {d.Total()}\\n\"); let v = [Counter(\"v\")];\n"
                      "Print($\"{Pick(3, 4, false)} {Pick(\"x\", \"y\", true)} {Pick(Local(9), Local(8), true).V}\\n\");\n"
                      "let mut w = Vector<int>(); w.Add(1); Print($\"{Count(in w)}\\n\"); return 0; }")
    assert run([*driver, "test", "--target", "unit"], root).stdout == b"a 10 10\n4 x 9\n1\ndrop v 0\ndrop a' 10\ndrop a 10\n"
    # Borrowed results keep their origin across modules.
    lib.write_text(lib.read_text() + "public ref int Slot(int skip, ref int target) => target;\n")
    source.write_text(source.read_text().replace("import Lib.Count;", "import Lib.Count; import Lib.Slot;")
                      .replace("return 0; }", "let mut n = 4; let r = Slot(1, ref n); *r = *r + 3; return n - 7; }"))
    run([*driver, "test", "--target", "unit"], root)
    source.write_text(source.read_text().replace("*r = *r + 3;", "let c = n; *r = *r + 3;"))
    assert b"conflicting live loan" in run([*driver, "build"], root, 1).stderr
    # Public generic classes, public interfaces and functions over classes,
    # interface loans and interface bounds cross modules.
    lib.write_text(SHARED_TYPES)
    source.write_text(SHARED_CLIENT.replace("ENTRY", ENTRY))
    assert run([*driver, "test", "--target", "unit"], root).stdout == (
        b"5 1 101 3 x true\nlocal:7 shape4:4 11 11 local shape3 14 6 2\n"
        b"local 101\ndrop locals 2\nlocal 1\nlocal 2\ndrop ints 1\n")
    source.write_text(SHARED_CLIENT.replace("ENTRY", ENTRY).replace("class Twice : Scaler", "class Twice"))
    assert b"type argument does not conform to the bound" in run([*driver, "build"], root, 1).stderr
    source.write_text(SHARED_CLIENT.replace("ENTRY", ENTRY).replace("import Lib.Scaler; ", ""))
    assert b"unknown bound" in run([*driver, "build"], root, 1).stderr
    # A task starts on an imported function through its asynchronous
    # reference entry: the call returns at once and the continuation
    # completes the handle on the caller's thread. Two calls interleave, a
    # borrow, a failure, a narrow result and no result cross the entry. A
    # direct call keeps its result when the callee suspends.
    lib.write_text("module Lib;\nenum Problem { Bad }\n"
                   "public int Work(int n) { Timer.Sleep(20 - n); Print($\"work {n}\\n\"); return n * 2; }\n"
                   "public string Label(in int n, string prefix) { Task.Yield(); return $\"{prefix}{*n}\"; }\n"
                   "public int Fails(int n) { Task.Yield(); fail Problem.Bad; }\n"
                   "public short Narrow(int n) => (short)(0 - n);\n"
                   "public void Quiet() { Print(\"quiet\\n\"); }\n")
    source.write_text("module Caller; import Lib.Work; import Lib.Label; import Lib.Fails; import Lib.Narrow;\n"
                      "import Lib.Quiet;\n" + ENTRY + " {\n"
                      "let a = start Work(4); let b = start Work(9); let k = 7; let c = start Label(in k, \"n\");\n"
                      "let d = start Fails(1); let e = start Narrow(3); let q = start Quiet();\n"
                      "let x = wait a; let y = wait b; let z = wait c; let f = wait d; let g = wait e; _ = wait q;\n"
                      "let message = f catch (err) => 0 - 1;\n"
                      "Print($\"{x.OrPropagate()} {y.OrPropagate()} {z.OrPropagate()} {message} {g.OrPropagate()}\\n\");\n"
                      "return Work(19) - 38; }\n")
    assert run([*driver, "test", "--target", "unit"], root).stdout == b"quiet\nwork 9\nwork 4\n8 18 n7 -1 -3\nwork 19\n"
    listing = run([build.SLURB], root, 0, source.read_bytes()).stdout
    assert b"sl_startasync Lib.Label,73" in listing
    # A thread may run an imported function: the importer supplies the
    # thread entry and calls the owner's function through a checked import.
    source.write_text("module Caller; import Lib.Work;\n" + ENTRY +
                      " { let t = spawn Work(1); let r = wait t; return r.OrPropagate() - 2; }\n")
    assert run([*driver, "test", "--target", "unit"], root).stdout == b"work 1\n"
    # Each module numbers its types from the same start. An error raised in
    # another module must not pass for a local type with the same number.
    lib.write_text("module Lib;\nenum Problem { Bad }\n"
                   "class Refused { public int Code; public Refused(int code) { Code = code; } }\n"
                   "public int Fails(int n) {\n    if (n == 0) { fail Problem.Bad; }\n    fail Refused(n);\n}\n")
    source.write_text("module Caller;\nimport Lib.Fails;\nenum Local { First }\n"
                      "class Other { public int Code; public Other(int code) { Code = code; } }\n"
                      "string Kind(int n) {\n    let outcome = try Fails(n);\n"
                      "    return match outcome {\n        Ok(_) => \"ok\",\n"
                      "        Err(error) => error.Is<Local>() || error.Is<Other>() ? \"local\" : \"foreign\",\n"
                      "    };\n}\nint Own() { fail Local.First; }\n" + ENTRY + " {\n"
                      "    let own = try Own();\n"
                      "    let mine = match own { Ok(_) => \"ok\", Err(error) => error.Is<Local>() ? \"local\" : \"foreign\" };\n"
                      "    Print($\"{Kind(0)} {Kind(1)} {mine}\\n\");\n    return 0;\n}\n")
    run([*driver, "build"], root)
    assert run([target_file(root, "unit")], root).stdout == b"foreign foreign local\n"
    # A module may span files. Each file repeats the module statement, and
    # a diagnostic names the file and line it came from.
    more = root / "more.slurb"
    manifest = (root / "slurb.toml").read_text()
    (root / "slurb.toml").write_text(manifest.replace('"case.slurb", "lib.slurb"',
                                                      '"case.slurb", "lib.slurb", "more.slurb"'))
    assert "more.slurb" in (root / "slurb.toml").read_text()
    lib.write_text("module Lib;\npublic int Twice(int v) => v * 2;\n")
    source.write_text("module Caller; import Lib.Twice;\nclass Crate { public int V; public Crate(int v) { V = v; } }\n" +
                      ENTRY + " { let b = Crate(4); return Sum(in b) - 12; }\n")
    more.write_text("module Caller; import Lib.Twice;\nint Sum(in Crate b) => Twice(b.V) + Half(b.V) + Shared;\n"
                    "static let Shared: int = 2;\nint Half(int v) => v / 2;\n")
    run([*driver, "test", "--target", "unit"], root)
    more.write_text(more.read_text().replace("Half(b.V) + Shared", "Half(b.V) + Missing()"))
    assert b"more.slurb:2:" in run([*driver, "build"], root, 1).stderr
    assert b"unknown function" in run([*driver, "build"], root, 1).stderr
    more.unlink()
    (root / "slurb.toml").write_text(manifest)
    libraries(root / "packages", driver)
    nested(root / "graph", driver)
    packaged(root / "release")


# conformance: package
def packaged(root):
    """The installable archive is reproducible, and the toolchain unpacked
    from it builds and runs a program away from the source tree."""
    tool = [sys.executable, build.ROOT / "compiler/tools/package.py"]
    root.mkdir()
    first = run([*tool, root / "a"], root).stdout.decode().rsplit(None, 1)
    second = run([*tool, root / "b"], root).stdout.decode().rsplit(None, 1)
    assert first[1] == second[1] and Path(first[0]).name == Path(second[0]).name, (first, second)
    with tarfile.open(first[0]) as archive:
        archive.extractall(root / "installed", filter="data")
    (home,) = (root / "installed").iterdir()
    assert (home / "LICENSE").read_text(encoding="utf-8") == (build.ROOT / "LICENSE").read_text(encoding="utf-8")
    assert (home / "README.md").is_file()
    work = root / "work"
    work.mkdir()
    (work / "hello.slurb").write_bytes(b"module Hello;\n" + ENTRY.encode() + b' { Print("installed\\n"); return 0; }\n')
    installed = [sys.executable, home / "bin/slurb.py"] if WINDOWS else [home / "bin/slurb"]
    version = f"Slurb 0.1 ({build.HOST}-x86_64)".encode()
    assert run([*installed, "--version"], work).stdout.strip() == version
    if WINDOWS:
        assert run([home / "bin/slurb.cmd", "--version"], work).stdout.strip() == version
    result = run([*installed, "build", work / "hello.slurb"], work)
    assert str(home) not in str(build.ROOT) and result.stdout.strip().endswith(b"hello" + build.EXE.encode())
    assert run([target_file(work, "hello")], work).stdout == b"installed\n"


# conformance: nested
def nested(root, driver):
    # A library may depend on other libraries. The executable checks its own
    # providers, each library checks the providers it imports from, and only
    # then are they initialized, dependencies first.
    def package(name, kind, sources, needs=(), entry=""):
        path = root / name
        path.mkdir(parents=True)
        text = f'[package]\nname = "{name}"\nversion = "0.1.0"\n'
        if needs:
            text += "[dependencies]\n" + "".join(f'{n} = {{ path = "../{n}", target = "{n}" }}\n' for n in needs)
        text += f'[[target]]\nname = "{name}"\nkind = "{kind}"\nsources = ["{name}.slurb"]\n' + entry
        (path / "slurb.toml").write_text(text)
        (path / f"{name}.slurb").write_text(sources)
        return path
    BASE = ("module Base;\nstatic let Unit: int = Ready();\nint Ready() { Print(\"init base\\n\"); return 5; }\n"
            "public int Value(int v) => v * Unit;\nenum Fault { Low }\n"
            "public int Check(int v) { if (v < 0) { fail Fault.Low; } return v; }\n"
            "public class Meter { public int Reading; public Meter(int r) { Reading = r; } }\n")
    base = package("base", "dll", BASE)
    package("middle", "dll", "module Middle; import Base.Value; import Base.Check; import Base.Meter;\n"
            "static let Offset: int = Start();\nint Start() { Print(\"init middle\\n\"); return Value(1); }\n"
            "public int Scaled(int v) => Value(v) + Offset;\n"
            "public int Guarded(int v) => Check(v);\n"
            "public int Read() { let m = Meter(8); return m.Reading; }\n"
            "public int Later(int v) { let t = start Value(v); let r = wait t; return r.OrPropagate(); }\n", ["base"])
    top = package("top", "exe", "module Top; import Middle.Scaled; import Middle.Guarded; import Middle.Read;\n"
                  "import Base.Value; import Middle.Later;\n" + ENTRY +
                  " { let t = start Scaled(2); let r = wait t;\n"
                  "Print($\"{r.OrPropagate()} {Value(3)} {Read()} {Later(4)}\\n\"); return Guarded(-1); }\n",
                  ["middle", "base"], 'entry = "Top.Main"\n')
    run([*driver, "build"], top)
    app = target_file(top, "top")
    result = run([app], top, 1)
    assert result.stdout == b"init base\ninit middle\n15 15 8 20\n", result
    # Libraries export both reference entries of their plain functions.
    file = library_file("base")
    assert {"sl_ref.Base.Value", "sl_async.Base.Value"} <= exported(top / "build/slurb" / file)
    assert result.stderr.splitlines()[1:] == [b"  at Base.Check", b"  at Middle.Guarded", b"  at Top.Main"]
    library = top / "build/slurb" / file
    def replace(old, new):
        (base / "base.slurb").write_text(BASE.replace(old, new, 1))
        run([*driver, "build"], base)
        library.write_bytes((base / "build/slurb" / file).read_bytes())
    # A provider that only another library imports from is still checked
    # before any initializer runs.
    for old, new, missing in [("public int Check(int v)", "public int Check(int v, int w)", b"+Base.Check 1"),
                              ("public int Reading;", "public long Reading;", b"+Base.Meter/layout 1_F0.1Reading.")]:
        replace(old, new)
        result = run([app], top, 1)
        assert result.stdout == b"", result
        assert result.stderr == f"slurb: incompatible provider {file}: missing ".encode() + missing + b"\n", result
    replace("xx", "xx")
    assert run([app], top, 1).stdout == b"init base\ninit middle\n15 15 8 20\n"
    # A package imports only from its direct dependencies.
    manifest = (top / "slurb.toml").read_text()
    (top / "slurb.toml").write_text(manifest.replace('base = { path = "../base", target = "base" }\n', ""))
    assert b"missing or private provider for Base.Value" in run([*driver, "build"], top, 1).stderr
    # No direct Base dependency is needed when only Middle uses it.
    source = (top / "top.slurb").read_text()
    (top / "top.slurb").write_text(source.replace("import Base.Value;", "").replace("Value(3)", "15"))
    run([*driver, "build"], top)
    assert run([app], top, 1).stdout == b"init base\ninit middle\n15 15 8 20\n"
    replace("public int Reading;", "public long Reading;")
    result = run([app], top, 1)
    assert not result.stdout and b"+Base.Meter/layout" in result.stderr, result
    (top / "top.slurb").write_text(source)
    (top / "slurb.toml").write_text(manifest)
    (base / "slurb.toml").write_text((base / "slurb.toml").read_text().replace(
        "[[target]]", '[dependencies]\nmiddle = { path = "../middle", target = "middle" }\n[[target]]'))
    assert b"dependency cycle through package" in run([*driver, "build"], top, 1).stderr


SHARED_TYPES = """module Lib;
public interface Named { string Name(); int Size(); }
public interface Scaler { int Scale(int v); }
public class Shape : Named {
    public int Sides;
    public Shape(int sides) { Sides = sides; }
    public string Name() => $"shape{Sides}";
    public int Size() => Sides;
}
public class Stack<T> : Drop {
    Vector<T> items;
    public string Label;
    public Stack(string label) { items = Vector<T>(); Label = label; }
    public mut void Push(T item) { items.Add(item); }
    public int Count() => items.Count;
    public mut T Pop() => items.RemoveAt(items.Count - 1);
    public T Twin(int i) where T : Clone => items[i].Clone();
    mut void Drop() { Print($"drop {Label} {items.Count}\\n"); }
}
public class Pair<A, B> : Clone, Equatable {
    public A Left;
    public B Right;
    public Pair(A left, B right) { Left = left; Right = right; }
}
public class Holder<T> where T : Named {
    T item;
    public Holder(T value) { item = value; }
    public string Label() => item.Name();
    public int Apply<S>(in S scaler) where S : Scaler => scaler.Scale(item.Size());
}
public string Describe<T>(in T item) where T : Named => $"{item.Name()}:{item.Size()}";
public int Total(in Named a, in Named b) => a.Size() + b.Size();
public int Longest(in Vector<Shape> shapes, (int, string) fallback) {
    let mut best = match fallback { (n, _) => n };
    foreach (s in shapes) { if (s.Sides > best) { best = s.Sides; } }
    return best;
}
"""
SHARED_CLIENT = """module Caller; import Lib.Named; import Lib.Scaler; import Lib.Shape; import Lib.Describe;
import Lib.Total; import Lib.Holder; import Lib.Stack; import Lib.Pair; import Lib.Longest;
class Local : Named, Clone, Drop {
    public int V;
    public Local(int v) { V = v; }
    public string Name() => "local";
    public int Size() => 7;
    mut void Drop() { Print($"local {V}\\n"); }
    public Local Clone() => Local(V + 100);
}
class Plain : Named { public Plain() {} public string Name() => "local"; public int Size() => 7; }
class Twice : Scaler { public Twice() {} public int Scale(int v) => v * 2; }
int Sum<T>(in T a, in Named b) where T : Named => a.Size() + b.Size();
ENTRY {
    let mut s = Stack<int>("ints");
    s.Push(4); s.Push(5);
    let top = s.Pop();
    let mut t = Stack<Local>("locals");
    t.Push(Local(1)); t.Push(Local(2));
    let twin = t.Twin(0);
    let p = Pair<int, string>(3, "x");
    let q = p.Clone();
    Print($"{top} {s.Count()} {twin.V} {q.Left} {q.Right} {p == q}\\n");
    let l = Plain();
    let shape = Shape(4);
    let h = Holder<Plain>(Plain());
    let g = Holder<Shape>(Shape(3));
    let twice = Twice();
    let mut shapes = Vector<Shape>();
    shapes.Add(Shape(2));
    Print($"{Describe(in l)} {Describe(in shape)} {Total(in l, in shape)} {Sum(in shape, in l)} ");
    Print($"{h.Label()} {g.Label()} {h.Apply(in twice)} {g.Apply(in twice)} {Longest(in shapes, (1, "a"))}\\n");
    return 0;
}
"""
GENERIC = ("class Plain { public Plain() {} } class R { public R() {} public T Id<T>(T v) => v; "
           "public Vector<T> Two<T>(T v) where T : Clone { let mut x = Vector<T>(); x.Add(v.Clone()); x.Add(v); return x; } "
           "public Vector<T> Empty<T>() => Vector<T>(); } ")
MOVES = ("class Tag { public Tag() {} } class Pair { public Tag Left; public Tag Right; "
         "public Pair(Tag l, Tag r) { Left = l; Right = r; } int Size() => 2; } "
         "class Guarded : Drop { public Tag Inner; public Guarded(Tag t) { Inner = t; } mut void Drop() {} } "
         "void Take(Tag t) {} void All(Pair p) {} ")
GEOMETRY = """module Geometry;
static let Scale: int = Prepare();
int Prepare() {
    File.WriteText("marker.txt", "initialized");
    return 3;
}
public int Area(int w, int h) => w * h * Scale;
public int Describe(string name) {
    Print($"shape {name}\\n");
    return 0;
}
enum Problem { Bad }
int Fails() { fail Problem.Bad; }
public int Broken(int v) => v + Fails();
public double Ratio(long a, double b) => (double)a / b;
public class Shape : Drop {
    public int Sides;
    public Shape(int sides) { Sides = sides; }
    public int Corners() => Sides * Scale / 3;
    mut void Drop() { Print($"drop {Sides}\\n"); }
}
public T First<T>(T a, T b) => a;
public in int Choose(in int a, int b) => a;
public interface Sized { int Size(); }
public class Bag<T> : Drop where T : Sized {
    Vector<T> items;
    public Bag() { items = Vector<T>(); }
    public mut void Add(T item) { items.Add(item); }
    public int First() => items[0].Size();
    mut void Drop() { Print($"drop bag {items.Count}\\n"); }
}
public int Measure(in Sized item) => item.Size() * Scale;
"""


# conformance: libraries
def libraries(root, driver):
    # A shared library package and its client are built separately. The
    # client checks the actual provider before any initialization runs.
    provider = root / "geometry"
    client = root / "shapes"
    provider.mkdir(parents=True)
    client.mkdir()
    (provider / "slurb.toml").write_text("""[package]
name = "geometry"
version = "0.1.0"
[[target]]
name = "geometry"
kind = "dll"
sources = ["geometry.slurb"]
""")
    (client / "slurb.toml").write_text("""[package]
name = "shapes"
version = "0.1.0"
[dependencies]
geometry = { path = "../geometry", target = "geometry" }
[[target]]
name = "app"
kind = "exe"
sources = ["app.slurb"]
entry = "App.Main"
""")
    (provider / "geometry.slurb").write_text(GEOMETRY)
    (client / "app.slurb").write_text("module App; import Geometry.Area; import Geometry.Describe;\n"
                                      "import Geometry.Broken; import Geometry.Ratio; import Geometry.Shape;\n"
                                      "import Geometry.First; import Geometry.Choose;\n"
                                      "import Geometry.Sized; import Geometry.Bag; import Geometry.Measure;\n"
                                      "class Cube : Sized { public Cube() {} public int Size() => 3; }\n" + ENTRY +
                                      " { Describe(\"square\"); if (Area(2, 5) != 30) { return 1; }"
                                      " if (true) { let s = Shape(4); if (s.Corners() != 4) { return 3; } }"
                                      " if (true) { let mut bag = Bag<Cube>(); bag.Add(Cube());"
                                      " if (bag.First() != 3) { return 6; } let c = Cube();"
                                      " if (Measure(in c) != 9) { return 7; } }"
                                      " if (First(\"a\", \"b\") != \"a\") { return 4; }"
                                      " let k = 6; let c = Choose(in k, 1); if (*c != 6) { return 5; }"
                                      " let n: long = 3; if (Ratio(n, 4.0) != 0.75) { return 2; }"
                                      " return Broken(1); }\n")
    run([*driver, "build"], client)
    app = target_file(client, "app")
    file = library_file("geometry")
    library = client / "build/slurb" / file
    marker = client / "marker.txt"
    # Plain functions cross the library boundary through the reference
    # entries of slurb-sysv64-1 or slurb-win64-1; methods and generic bodies
    # use the profile's direct entries.
    symbols = exported(library)
    assert "sl_ref.Geometry.Area" in symbols and "sl_ref.Geometry.First" not in symbols
    assert b"sl_ref.Geometry.Area" in run(["nm", app], client).stdout
    result = run([app], client, 1)
    assert result.stdout == b"shape square\ndrop 4\ndrop bag 1\n" and marker.read_bytes() == b"initialized"
    assert result.stderr.splitlines()[1:] == [b"  at Geometry.Fails", b"  at Geometry.Broken", b"  at App.Main"]
    # conformance: abi
    # The compatibility report compares a rebuilt library with the one the
    # client was built against, and agrees with what the client does.
    first = root / ("first-" + file)
    first.write_bytes(library.read_bytes())
    def compatible(status):
        return run([sys.executable, build.ROOT / "compiler/tools/abi.py", first, library], client, status).stdout
    def replace(old, new):
        # Rebuild only the provider and install it without relinking the client.
        (provider / "geometry.slurb").write_text(GEOMETRY.replace(old, new, 1))
        run([*driver, "build"], provider)
        library.write_bytes((provider / "build/slurb" / file).read_bytes())
        marker.unlink(missing_ok=True)
    assert b"verdict  compatible" in compatible(0)
    # An added, unused export keeps the client working.
    replace("public int Broken", "public int Extra(int v) => v;\npublic int Broken")
    assert run([app], client, 1).stdout == b"shape square\ndrop 4\ndrop bag 1\n" and marker.exists()
    verdict = compatible(0)
    assert b"added    Geometry.Extra 1\n" in verdict and b"verdict  compatible" in verdict, verdict
    rejected = [("public int Area(int w, int h)", "public int Area(in int w, int h)", b"+Geometry.Area 11"),
                ("public int Area(int w, int h) => w * h * Scale;", "public bool Area(int w, int h) => true;",
                 b"+Geometry.Area 11"),
                ("public int Area(int w, int h) => w * h", "public int Area(int w, string h) => w",
                 b"+Geometry.Area 11"),
                ("public int Describe", "int Describe", b"+Geometry.Describe/effect 0"),
                # A function that may now suspend changes its contract.
                ("    Print($\"shape {name}\\n\");", "    Task.Yield();\n    Print($\"shape {name}\\n\");",
                 b"+Geometry.Describe/effect 0"),
                ("public double Ratio(long a, double b) => (double)a / b;",
                 "public double Ratio(long a, float b) => (double)a;", b"+Geometry.Ratio xfh>50"),
                # An imported class checks its field layout and each method contract.
                ("    public int Sides;\n    public Shape(int sides) { Sides = sides; }",
                 "    public byte Kind;\n    public int Sides;\n    public Shape(int sides) { Kind = 1; Sides = sides; }",
                 b"+Geometry.Shape/layout 1_F0.1Sides._D"),
                # A class that stops declaring Drop changes what importers must run.
                ("public class Shape : Drop {", "public class Shape {", b"+Geometry.Shape/layout 1_F0.1Sides._D"),
                # A generic class checks its bounds, an interface its methods.
                ("public class Bag<T> : Drop where T : Sized", "public class Bag<T> : Drop where T : Sized, Clone",
                 b"+Geometry.Bag/layout vp0_F0.0items._DG1I0Geometry@Sized."),
                ("public interface Sized { int Size(); }", "public interface Sized { int Size(); int Extra(); }",
                 b"+Geometry.Sized/layout Size.1m_"),
                ("public int Measure(in Sized item)", "public int Measure(in Sized item, int scale)",
                 b"+Geometry.Measure g0_inGeometry@Sized."),
                ("public int Corners()", "public long Corners()", b"+Geometry.Shape.Corners m"),
                ("public T First<T>(T a, T b)", "public T First<T>(T a, T b) where T : Clone",
                 b"+Geometry.First g1_p0p0>p0"),
                # The origin of a borrowed result is part of the signature.
                ("public in int Choose(in int a, int b) => a;", "public in int Choose(int a, in int b) => b;",
                 b"+Geometry.Choose 71>51")]
    for old, new, missing in rejected:
        replace(old, new)
        result = run([app], client, 1)
        assert result.stdout == b"" and not marker.exists(), result
        assert result.stderr == f"slurb: incompatible provider {file}: missing ".encode() + missing + b"\n"
        verdict = compatible(1)
        name = missing[1:].split()[0]
        assert b"verdict  incompatible" in verdict, verdict
        assert b"changed  " + name + b" " in verdict or b"removed  " + name + b" " in verdict, (name, verdict)
    # A provider built for another ABI profile is rejected the same way.
    replace("xx", "xx")
    data = library.read_bytes()
    library.write_bytes(data.replace(PROFILE + b" stack16", PROFILE[:-1] + b"5 stack16"))
    result = run([app], client, 1)
    assert b"missing SLM1 " + PROFILE in result.stderr and not marker.exists()
