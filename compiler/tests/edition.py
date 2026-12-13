"""Self-hosted positive and negative corpus. Only Linux links applications."""
from pathlib import Path
import subprocess
import tempfile

import build
from compiler.tests import number_text as generated

ENTRY = "[OnUnhandled(Std.ReportUnhandled)]\nint Main()"
EXAMPLES = build.ROOT / "compiler/examples"
FEATURES = ["shapes", "text", "drops", "trace", "config", "borrows", "clones", "dictionary", "equality", "bytes", "generics", "dispatch", "containers", "closures", "statics", "iterators", "keys", "wide", "overloads", "variants", "initialization", "numbers", "floats", "moves", "views", "methods", "slices", "adapters", "parsing", "native", "callbacks", "suspension", "bridge"]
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
    result = subprocess.run(argv, cwd=cwd, input=data, capture_output=True, timeout=20)
    assert result.returncode == status, (argv, result.returncode, result.stderr, result.stdout[:200])
    return result


def test():
    cases = [PROGRAM.encode(), (EXAMPLES / "copy.slurb").read_bytes(),
             (EXAMPLES / "recovery.slurb").read_bytes(), (EXAMPLES / "loans.slurb").read_bytes(),
             (EXAMPLES / "tasks.slurb").read_bytes(), (EXAMPLES / "inventory.slurb").read_bytes()]
    cases += [(EXAMPLES / (name + ".slurb")).read_bytes() for name in FEATURES]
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
            "in string F(in string a, in string b) => a;",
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
            "int G() { let mut c = 0; let f: fn() -> int = () => { c += 1; return c; }; return f(); }",
            "int G(in Vector<int> v) { let g: fn() -> int = () => v.Count; return g(); }",
            "class T { public int V; public T() { V = 1; } } int G() { let t = T(); let f = (int x) => x + t.V; let w = t; return 0; }",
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
            "class P : Hashable { public int X; public P() { X = 1; } } int G() { let d = Dictionary<P, int>(); return d.Count; }",
            "class P : Hashable { public Vector<int> X; public P() { X = [1]; } }",
            # long.
            "int G() { let a: long = 9223372036854775808; return 0; }",
            "int G() { long a = 5; int b = a; return b; }",
            # Overloads.
            "int F(int a) => 1; int F(int b) => 2;",
            "int F(int a) => 1; int F(string b) => 2; int G() => F(true);",
            "int F(long a) => 1; int F(int a, int b) => 2; int G() => F(\"s\");",
            "public int F(int a) => 1; public int F(string b) => 2;",
            "int F(int a) => 1; int F(string b) => 2; int G() { let f: fn(int) -> int = F; return 0; }",
            "int F<T>(T a, int b) => 1; int F<T>(int a, T b) => 2; int G() => F(1, 2);",
            # Generic enums.
            "enum E<T> { A(T) } int G() { let e: E = E.A(1); return 0; }",
            "enum E<T> { A(T), B } int G() { let e = E.B; return 0; }",
            "enum E<T> { A(T) } void G() { fail E.A(1); }",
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
            GENERIC + "class S { public static T Make<T>(T v) => v; }",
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
            'int G(byte* p) => 0;',
            'extern "native" void* m(ulong n); int G() { unsafe { let p = m(8); let x = *p; } return 0; }',
            'extern "native" byte* m(ulong n); int G() { unsafe { let p = m(8); return (int)p; } }',
            'extern "native" byte* m(ulong n); int G() { unsafe { let p = m(8); let q = p + true; } return 0; }',
            'extern "native" byte* m(ulong n); int G() { unsafe { let p = m(8); let q = p * 2; } return 0; }',
            'extern "native" int getpid(); int getpid() => 1;',
            'extern native int f();',
            # Native callbacks and Drop hooks must be synchronous, also through calls.
            'extern "native" int f(int v) { Task.Yield(); return v; }',
            'void Pause() { Timer.Sleep(1); } extern "native" int f(int v) { Pause(); return v; }',
            'int Through(fn() -> int g) => g(); extern "native" int h(int v) => Through(() => v);',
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
    with tempfile.TemporaryDirectory(dir=build.OUT) as folder:
        root = Path(folder)
        for code in cases + rejected:
            bad = code in rejected
            outputs = []
            for compiler in [build.OUT / ("stage2" + build.EXE), build.SLURB]:
                result = run([compiler], root, int(bad), code)
                if bad:
                    assert b":" in result.stderr, (code, result.stderr)
                outputs.append((result.stdout, result.stderr))
            assert outputs[0] == outputs[1]
        if build.HOST == "linux":
            applications(root, cases)
    print("Passed stage 2/3 language corpus" + (" and Linux application checks." if build.HOST == "linux" else "."))


def applications(root, cases):
    driver = build.OUT / "slurb"
    source = root / "case.slurb"
    binary = root / "build/slurb/case"
    source.write_bytes(b"\xef\xbb\xbf" + cases[0])
    run([driver, "check", source], root)
    assert run([driver, "test", source], root).stdout == b"a\0b\n"
    source.write_bytes((EXAMPLES / "readers.slurb").read_bytes())
    run([driver, "build", source], root)
    (root / "left.txt").write_bytes(b"L" * 9000)
    (root / "right.txt").write_bytes(b"R" * 17000)
    for _ in range(10):
        assert run([binary], root).stdout == b"L" * 9000 + b"R" * 17000
    source.write_bytes(cases[5])
    run([driver, "test", source], root)
    source.write_bytes(cases[4])
    run([driver, "test", source], root)
    source.write_bytes(cases[3])
    run([driver, "test", source], root)
    source.write_bytes(cases[2])
    run([driver, "test", source], root)
    source.write_bytes(cases[6])
    run([driver, "test", source], root)
    source.write_bytes(cases[7])
    run([driver, "build", source], root)
    assert b"value=43" in run([binary], root).stdout
    source.write_bytes(cases[8])
    run([driver, "build", source], root)
    assert run([binary], root).stdout == DROPS
    source.write_bytes(cases[9])
    run([driver, "build", source], root)
    result = run([binary], root, 1)
    assert result.stdout.endswith(b"Ledger.Rollback;Ledger.Save;Ledger.Outer;Ledger.Main;\n"), result.stdout
    assert TRACE in result.stderr, result.stderr
    source.write_bytes(cases[10])
    run([driver, "build", source], root)
    # Each failed read opens a descriptor; a leak would exhaust this limit.
    limit = subprocess.run(["sh", "-c", "ulimit -n 64 && exec " + str(binary)], cwd=root,
                           capture_output=True, timeout=20)
    assert limit.returncode == 0, (limit.returncode, limit.stderr)
    source.write_bytes(cases[11])
    run([driver, "test", source], root)
    source.write_bytes(cases[12])
    run([driver, "build", source], root)
    assert run([binary], root).stdout == b"drop t'\ndrop t\n"
    source.write_bytes(cases[13])
    run([driver, "build", source], root)
    assert run([binary], root).stdout == b"drop one\n--\ndrop two\ndrop uno\n"
    source.write_bytes(cases[14])
    run([driver, "test", source], root)
    source.write_bytes(cases[15])
    run([driver, "test", source], root)
    source.write_bytes(cases[16])
    run([driver, "build", source], root)
    assert run([binary], root).stdout == b"--\ndrop gone\n--\ndrop t+\ndrop u\ndrop t\n"
    source.write_bytes(cases[17])
    run([driver, "test", source], root)
    source.write_bytes(cases[18])
    run([driver, "build", source], root)
    assert run([binary], root).stdout == b"--\ndrop r1\ndrop r2\ndrop x'\ndrop y'\ndrop x\ndrop y\n"
    source.write_bytes(cases[19])
    run([driver, "build", source], root)
    assert run([binary], root).stdout == b"hi!\ndrop moved\n--\ndrop owned\n"
    source.write_bytes(cases[21])
    run([driver, "test", source], root)
    source.write_bytes(cases[22])
    run([driver, "test", source], root)
    source.write_bytes(cases[23])
    run([driver, "test", source], root)
    source.write_bytes(cases[24])
    run([driver, "test", source], root)
    source.write_bytes(cases[25])
    run([driver, "build", source], root)
    assert run([binary], root).stdout == b"--\ndrop leaf'\ndrop leaf\n"
    source.write_bytes(cases[27])
    run([driver, "test", source], root)
    # Integer conversions and arithmetic check their ranges.
    for body in ["let v: int = 300; return (byte)v;", "let u: uint = 1; let w = -u; return 0;",
                 "let s: sbyte = 127; let t = s + 1; return 0;", "let n: int = -1; let m = (ulong)n; return 0;",
                 "let a: ulong = 18446744073709551615; let b = a * 2; return 0;",
                 "let z = 0.0; let n = (int)(z / z); return 0;", "let b = (byte)256.0; return 0;",
                 "let u = (ulong)-1.0; return 0;", "let l = (long)9.3e18; return 0;"]:
        source.write_bytes(b"module Ranges;\n" + ENTRY.encode() + b" { " + body.encode() + b" }\n")
        run([driver, "build", source], root)
        assert run([binary], root, 1).stderr.startswith(b"Overflow at line 3:")
    # M07: resumable descriptor I/O, executors and the synchronous native bridge.
    source.write_bytes(cases[37])
    run([driver, "build", source], root)
    assert run([binary], root).stdout == (b"immediate\nother 7\ndelayed 1 7\nio error 2\n"
                                          b"same true threads true true\n")
    listing = run([build.OUT / "stage3"], root, 0, cases[37]).stdout
    assert b"sl_thread Suspension.Id,0\n" in listing and b"sl_thread Suspension.Run,1\n" in listing
    source.write_bytes(cases[38])
    run([driver, "build", source], root)
    result = run([binary], root, 7)
    lines = result.stdout.decode().splitlines()
    main = lines[0].split()[1]
    assert lines[:4] == ["main " + main] + ["callback " + main] * 3, lines
    assert lines[4:] == ["queued", "sorted 123 3", "rollback 1", "cancelled 10", "linked 5"], lines
    assert result.stderr == b"Bridge.Problem.Broken at line 25:10\n  at Bridge.Fails\n", result.stderr
    source.write_bytes(cases[36])
    run([driver, "build", source], root)
    assert run([binary], root).stdout == b"0123456789 5\n"
    assert b" T Scaled\n" in subprocess.run(["nm", "-D", binary], capture_output=True, check=True).stdout
    source.write_bytes(cases[35])
    run([driver, "build", source], root)
    assert run([binary], root).stdout == b"7 5000000000 true 99 0 24 5\n"
    source.write_bytes(cases[34])
    run([driver, "build", source], root)
    assert run([binary], root).stdout == (b"5e-324 0 -0 0\n9007199254740992 3.4028235e+38 16777216\n"
                                          b"Infinity -Infinity NaN\n3047523.2 0.25\n")
    for is_single in (False, True):
        program, expected = generated.case(is_single)
        source.write_bytes(program)
        run([driver, "build", source], root)
        assert run([binary], root).stdout == expected
    source.write_bytes(cases[33])
    run([driver, "build", source], root)
    assert run([binary], root).stdout == b"5 64\nw2 w3 \n10\ndrop n2\nkept 2\nbuilt\ndrop n1\ndrop n3\n"
    source.write_bytes(cases[32])
    run([driver, "build", source], root)
    assert run([binary], root).stdout == b"3 3\n2 40 6 80 10 \n"
    source.write_bytes(cases[31])
    run([driver, "build", source], root)
    assert run([binary], root).stdout == b"41 text x 2 y 3 left 7\n18\n"
    source.write_bytes(cases[30])
    run([driver, "build", source], root)
    assert run([binary], root).stdout == b"name|value|name|name\n"
    source.write_bytes(cases[29])
    run([driver, "build", source], root)
    assert run([binary], root).stdout == (b"take a\ndrop a\nright b\ntake c\ndrop c\nkept b\ndrop d\nchosen e\n"
                                          b"take f\ndrop f\nend\ndrop g\ndrop e\ndrop b\n")
    source.write_bytes(cases[28])
    run([driver, "build", source], root)
    assert run([binary], root).stdout == (
        b"0.1 0.2 0.30000000000000004 100 1e+21 123456789012345680000 0.000001 1e-7\n"
        b"-2.5e-300 5e-324 1.7976931348623157e+308 -0 0.1 0.10000000149011612\n"
        b"NaN Infinity -Infinity 12.566370614359172 1.5 -1.5 2.5\n"
        b"0.9999999999999999 0 -2 1000000000000000000 18000000000000000000 255\n"
        b"18446744073709552000 18446744000000000000 -3 16777216 4294967295\n"
        b"-1.5 3 0.5 3\n")
    source.write_bytes(cases[26])
    run([driver, "build", source], root)
    assert run([binary], root).stdout == b"init\nanswer 42 42000000000\n"
    # A failing module initializer is reported before Main runs.
    source.write_bytes(b"module Boot; enum Setup { Broken }\nstatic let X: int = Load();\n"
                       b"int Load() { fail Setup.Broken; }\n" + ENTRY.encode() + b" { Print(\"main\"); return 0; }\n")
    run([driver, "build", source], root)
    failed = run([binary], root, 1)
    assert failed.stdout == b"" and b"Boot.Setup.Broken" in failed.stderr and b"at Boot.init" in failed.stderr
    # Narrowing a long out of range fails with Overflow.
    source.write_bytes(b"module Narrow;\nint G() { let a: long = 3000000000; return (int)a; }\n" +
                       ENTRY.encode() + b" => G();\n")
    run([driver, "build", source], root)
    assert b"Overflow at line 2:" in run([binary], root, 1).stderr
    source.write_bytes(cases[20])
    run([driver, "build", source], root)
    assert run([binary], root).stdout == b"hello 42\n"
    # panic and a failed Assert end the process without unwinding.
    for body, message in ((b'panic($"bad value {x}");', b"panic: bad value 3\n"),
                          (b"Assert(x == 4);", b"panic: assertion failed\n")):
        source.write_bytes(b"module Stop;\n" + ENTRY.encode() +
                           b" {\n    let x = 3;\n    " + body + b"\n    return 0;\n}\n")
        run([driver, "build", source], root)
        assert run([binary], root, 134).stderr == message
    # One shared body serves every instantiation.
    listing = run([build.OUT / "stage3"], root, 0, cases[16]).stdout
    assert listing.count(b"sl_export Generics.IndexOf") == 1 and listing.count(b"call sl_Generics.IndexOf") == 3
    source.write_bytes(cases[1])
    run([driver, "build", source], root)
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
        File.WriteText("lossy", File.ReadTextLossy("input.txt"));
        File.WriteBytes("raw", File.ReadBytes("input.txt"));
        return 0;
    }""")
    run([driver, "test", source], root)
    assert (root / "lossy").read_bytes() == "A\ufffd(".encode()
    assert (root / "raw").read_bytes() == path.read_bytes()
    before = binary.read_bytes()
    source.write_text("int Main() => 0;")
    run([driver, "build", source], root, 1)
    assert binary.read_bytes() == before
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
    run([driver, "test", "--target", "unit"], root)
    lib.write_text("module Lib; int Add(int a,int b) => a+b;")
    assert b"Lib.Add" in run([driver, "check"], root, 1).stderr
    lib.write_text("module Lib; public int Add(bool a,int b) => b;")
    assert b"Lib.Add" in run([driver, "build"], root, 1).stderr
    # Every scalar type crosses modules; sibling exports give result types.
    lib.write_text("module Lib; public long Add(long a, double f) => (long)((double)a * f);\n"
                   "public bool Big(ulong v) => v > 1000; public string Name(int v) => $\"n{v}\";\n"
                   "public void Show(float v) { Print($\"show {v}\\n\"); }\n"
                   "public short Narrow(byte b, sbyte s) => (short)b * (short)s;")
    source.write_text("module Caller; import Lib.Add; import Lib.Big; import Lib.Name; import Lib.Show;\n"
                      "import Lib.Narrow;\n" + ENTRY + " { let a: long = 5000000000; let u: ulong = 2000;\n"
                      "let f: float = 0.5; let b: byte = 200; let t: sbyte = -3; Show(f);\n"
                      "Print($\"{Add(a, 1.5)} {Big(u)} {Name(7)} {Narrow(b, t)}\\n\"); return 0; }")
    assert run([driver, "test", "--target", "unit"], root).stdout == b"show 0.5\n7500000000 true n7 -600\n"
    lib.write_text(lib.read_text().replace("double f) => (long)((double)a * f)", "float f) => a"))
    assert b"Lib.Add expects xfh>13, got xfg>13" in run([driver, "build"], root, 1).stderr
    # Native libraries are named by the target.
    lib.write_text('module Lib; extern "native" float fabsf(float x); extern "native" double sqrt(double x);\n'
                   'public double Root(double v) { unsafe { return sqrt(v); } }\n'
                   'public float Magnitude(float v) { unsafe { return fabsf(v); } }')
    source.write_text("module Caller; import Lib.Root; import Lib.Magnitude;\n" + ENTRY +
                      ' { let f: float = -2.5; Print($"{Root(2.25)} {Magnitude(f)}\\n"); return 0; }')
    assert b"native functions need native libraries" in run([driver, "build"], root, 1).stderr
    manifest = (root / "slurb.toml").read_text()
    (root / "slurb.toml").write_text(manifest.replace('entry = "Caller.Main"', 'entry = "Caller.Main"\nnative = ["c", "m"]'))
    assert run([driver, "test", "--target", "unit"], root).stdout == b"1.5 2.5\n"
    (root / "slurb.toml").write_text(manifest)
    # Suspension is inferred across modules, here through an import cycle. A
    # spawn target that suspends only through two imports gets an executor;
    # a plain entry would stop the process when the thread sleeps.
    lib.write_text("module Lib; import Caller.Tick;\npublic void Wrap() { Tick(); }")
    source.write_text("module Caller; import Lib.Wrap;\npublic void Tick() { Timer.Sleep(1); }\n"
                      "int F() { Wrap(); return 4; }\n" + ENTRY +
                      " { let t = spawn F(); let r = wait t; return r.OrPropagate() - 4; }")
    run([driver, "test", "--target", "unit"], root)
    # Cached checks: a private helper change rebuilds only its module, and a
    # changed imported contract rebuilds its callers.
    log = root / "build/slurb/.cache/cache.log"
    run([driver, "test", "--target", "unit"], root)
    assert log.read_text() == "hit case.slurb\nhit lib.slurb\n"
    lib.write_text(lib.read_text() + "\nint Helper() => 2;")
    run([driver, "test", "--target", "unit"], root)
    assert log.read_text() == "hit case.slurb\nmiss lib.slurb\n"
    lib.write_text(lib.read_text().replace("public void Wrap() { Tick(); }", "public int Wrap() { Tick(); return 0; }"))
    run([driver, "test", "--target", "unit"], root)
    assert log.read_text() == "miss case.slurb\nmiss lib.slurb\n"
    source.write_text(source.read_text() + '\nextern "native" int Cb(int v) { F(); return v; }')
    assert b"a native callback cannot suspend" in run([driver, "build"], root, 1).stderr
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
    assert run([driver, "test", "--target", "unit"], root).stdout == b"a 10 10\n4 x 9\n1\ndrop v 0\ndrop a' 10\ndrop a 10\n"
    # Borrowed results keep their origin across modules.
    lib.write_text(lib.read_text() + "public ref int Slot(int skip, ref int target) => target;\n")
    source.write_text(source.read_text().replace("import Lib.Count;", "import Lib.Count; import Lib.Slot;")
                      .replace("return 0; }", "let mut n = 4; let r = Slot(1, ref n); *r = *r + 3; return n - 7; }"))
    run([driver, "test", "--target", "unit"], root)
    source.write_text(source.read_text().replace("*r = *r + 3;", "let c = n; *r = *r + 3;"))
    assert b"conflicting live loan" in run([driver, "build"], root, 1).stderr
    lib.write_text(lib.read_text().replace("public class Counter", "public class Counter<T>"))
    assert b"a public class cannot be generic" in run([driver, "build"], root, 1).stderr
    libraries(root / "packages", driver)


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
"""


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
                                      "import Geometry.First; import Geometry.Choose;\n" + ENTRY +
                                      " { Describe(\"square\"); if (Area(2, 5) != 30) { return 1; }"
                                      " if (true) { let s = Shape(4); if (s.Corners() != 4) { return 3; } }"
                                      " if (First(\"a\", \"b\") != \"a\") { return 4; }"
                                      " let k = 6; let c = Choose(in k, 1); if (*c != 6) { return 5; }"
                                      " let n: long = 3; if (Ratio(n, 4.0) != 0.75) { return 2; }"
                                      " return Broken(1); }\n")
    run([driver, "build"], client)
    app = client / "build/slurb/app"
    library = client / "build/slurb/libgeometry.so"
    marker = client / "marker.txt"
    # Plain functions cross the library boundary through slurb-sysv64-1
    # reference entries; methods and generic bodies use the profile's direct
    # entries.
    symbols = run(["nm", "-D", library], client).stdout
    assert b"T sl_ref.Geometry.Area\n" in symbols and b"sl_ref.Geometry.First" not in symbols
    assert b"sl_ref.Geometry.Area" in run(["nm", app], client).stdout
    result = run([app], client, 1)
    assert result.stdout == b"shape square\ndrop 4\n" and marker.read_bytes() == b"initialized"
    assert result.stderr.splitlines()[1:] == [b"  at Geometry.Fails", b"  at Geometry.Broken", b"  at App.Main"]
    def replace(old, new):
        # Rebuild only the provider and install it without relinking the client.
        (provider / "geometry.slurb").write_text(GEOMETRY.replace(old, new, 1))
        run([driver, "build"], provider)
        library.write_bytes((provider / "build/slurb/libgeometry.so").read_bytes())
        marker.unlink(missing_ok=True)
    # An added, unused export keeps the client working.
    replace("public int Broken", "public int Extra(int v) => v;\npublic int Broken")
    assert run([app], client, 1).stdout == b"shape square\ndrop 4\n" and marker.exists()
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
                 b"+Geometry.Shape/layout 1"),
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
        assert result.stderr == b"slurb: incompatible provider libgeometry.so: missing " + missing + b"\n"
    # A provider built for another ABI profile is rejected the same way.
    replace("xx", "xx")
    data = library.read_bytes()
    library.write_bytes(data.replace(b"linux-app-x64 stack16", b"linux-app-x65 stack16"))
    result = run([app], client, 1)
    assert b"missing SLM1 linux-app-x64" in result.stderr and not marker.exists()
