"""Exercise the seed through the shipped CLI, the native linker, and the host runtime."""
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from build import EXE, OBJ, RUNTIME, SEED, WINDOWS, link

SAMPLE, SOURCE = sys.argv[1:]
SAMPLE_SOURCE = Path(__file__).resolve().parents[1] / "examples" / "choose.slurb"
HEADER = "[OnUnhandled(Std.ReportUnhandled)]\nint Main() {\n"


def run(args, cwd, expected=0):
    result = subprocess.run(args, cwd=cwd, capture_output=True, timeout=30)
    if result.returncode != expected:
        raise AssertionError(f"{args}: expected {expected}, got {result.returncode}\n"
                             f"{result.stdout!r}\n{result.stderr!r}")
    assert not result.stdout, (args, result.stdout)
    return result.stderr.decode("utf-8", "replace")


def coff_sections(data):
    machine, count, timestamp, symbols, symbol_count, opt, _ = struct.unpack_from("<HHIIIHH", data)
    assert (machine, timestamp, opt) == (0x8664, 0, 0)
    strings = symbols + symbol_count * 18
    assert strings + 4 <= len(data)
    length, = struct.unpack_from("<I", data, strings)
    assert strings + length <= len(data)
    assert struct.unpack_from("<II", data, symbols) == (0, 4)
    assert data[strings + 4:strings + length] == b"slurb_seed_Main\0"
    sections = {}
    for i in range(count):
        name, _, _, size, start, reloc, _, reloc_count, _, flags = struct.unpack_from(
            "<8sIIIIIIHHI", data, 20 + 40 * i)
        assert start + size <= len(data)
        sections[name.rstrip(b"\0").decode()] = (data[start:start + size], reloc, reloc_count, flags)
    return sections


def metadata(section):
    magic, schema, size = struct.unpack_from("<4sIQ", section)
    assert (magic, schema) == (b"SLMD", 1)
    assert size and len(section) == ((16 + size + 7) & ~7)
    assert not any(section[16 + size:])
    return json.loads(section[16:16 + size])


def reject(root, body, diagnostic, complete=False):
    path = root / "bad.slurb"
    data = body if complete else HEADER + body + "\n}"
    path.write_bytes(data if isinstance(data, bytes) else data.encode())
    obj = root / "preserve.obj"
    obj.write_bytes(b"old object")
    for args in (["check", path], ["emit", path, obj]):
        message = run([SEED, *args], root, 1)
        assert diagnostic in message, (body, message, diagnostic)
    assert obj.read_bytes() == b"old object"


def check_frontend(root):
    cases = [
        ("let n = 1; n = 2; return n;", "immutable"),
        ("let mut n = 1; n = false; return n;", "changes the local's type"),
        ("if (1) { return 2; } return 0;", "condition must be bool"),
        ("return false;", "Main must return int"),
        ("let a = 0; let a = 1; return a;", "duplicate local"),
        ("{ let t = 0; } return t;", "unknown local"),
        ("return missing;", "unknown local"),
        ("return true + false;", "requires int"),
        ("return 1 == true;", "same type"),
        ("return 2147483648;", "outside int range"),
        ("return -2147483649;", "outside int range"),
        ("if (true) { return 1; }", "every path"),
        ("return 3", "expected ';'"),
        ("/* comment", "unterminated block comment"),
        ("let t = start Work(); return 0;", "reserved word"),
        ("let value = !1; return 0;", "requires bool"),
        ("let m = -true; return 0;", "requires int"),
        ("".join(f"let n{i} = 0;" for i in range(257)) + "return 0;", "local limit"),
        ("return " + "(" * 140 + "1" + ")" * 140 + ";", "nesting limit"),
    ]
    for body, diagnostic in cases:
        reject(root, body, diagnostic)
    reject(root, "int Main() { return 0; }", "expected '['", True)
    reject(root, "[OnUnhandled(Std.ReportUnhandled)] async int Main() { return 0; }",
           "expected 'int'", True)
    reject(root, HEADER + "return 0;\n} int Again() { return 1; }", "one Main", True)
    reject(root, b"\xef\xbb\xbf//\xc3(", "byte 5: InvalidUtf8", True)
    reject(root, b"//\0", "byte 2: unexpected NUL", True)
    for invalid in (b"\xc0\x80", b"\xed\xa0\x80", b"\xf4\x90\x80\x80", b"\xe2\x82"):
        reject(root, b"//" + invalid, "byte 2: InvalidUtf8", True)
    reject(root, b" " * (1048576 + 1), "source limit", True)
    assert "usage: slurb check SOURCE.slurb" in run([SEED], root, 2)
    for name in ("x", "slurb", "wrong.txt", "bad.slur", "bad.slurb.bak", "bad.SLURB", "bad.sluxb"):
        assert "usage:" in run([SEED, "check", name], root, 2)
    assert "usage:" in run([SEED, "emit", SAMPLE_SOURCE, "wrong.bin"], root, 2)
    assert "cannot read" in run([SEED, "check", "missing.slurb"], root, 1)
    assert "cannot publish" in run([SEED, "emit", SAMPLE_SOURCE, "missing/file.o"], root, 1)
    path = root / "unicode-\u03bb.slurb"
    path.write_bytes((HEADER + "// \u03bb\u20ac\U0001f680\nreturn 1;}").encode().ljust(1048576))
    run([SEED, "emit", path, path.with_suffix(OBJ)], root)


def check_elf(root, win_main):
    obj = root / "program.o"
    run([SEED, "emit", SAMPLE_SOURCE, obj], root)
    data = obj.read_bytes()
    run([SEED, "emit", SAMPLE_SOURCE, obj], root)
    assert obj.read_bytes() == data
    assert data[:7] == b"\x7fELF\x02\x01\x01"
    assert struct.unpack_from("<HH", data, 16) == (1, 62)
    offset, = struct.unpack_from("<Q", data, 40)
    size, count, names = struct.unpack_from("<HHH", data, 58)
    assert size == 64
    headers = [struct.unpack_from("<IIQQQQIIQQ", data, offset + size*i) for i in range(count)]
    sections = {}
    for name, kind, flags, _, start, length, *_ in headers:
        assert start + length <= len(data)
        key = data[headers[names][4] + name:].split(b"\0", 1)[0].decode()
        sections[key] = data[start:start + length]
        if key == ".text":
            assert flags == 6
        if key == ".slmeta":
            assert flags == 2
    record = metadata(sections[".slmeta"])
    assert (record["module"], record["abi"], record["target"]) == (
        "Sample", "slurb-seed-sysv64-1", "linux-x86_64")
    assert record["functions"] == [win_main]
    assert b"slurb_seed_Main\0" in sections[".strtab"]
    assert sections[".note.GNU-stack"] == b""
    frame = sections[".eh_frame"]
    fde = struct.unpack_from("<I", frame)[0] + 4
    assert struct.unpack_from("<III", frame, fde + 4) == (fde + 4, 0, len(sections[".text"]))
    assert struct.unpack("<QQq", sections[".rela.eh_frame"]) == (fde + 8, (1 << 32) | 2, 0)


def check_linux_executable(path):
    data = Path(path).read_bytes()
    assert data[:7] == b"\x7fELF\x02\x01\x01"
    assert struct.unpack_from("<HH", data, 16) == (2, 62)
    offset, = struct.unpack_from("<Q", data, 32)
    size, count = struct.unpack_from("<HH", data, 54)
    segments = [struct.unpack_from("<II", data, offset + i*size) for i in range(count)]
    assert all(kind not in (2, 3) for kind, _ in segments)  # No dynamic segment or interpreter
    assert (0x6474e551, 6) in segments  # Read/write, non-executable stack


def check_object(root):
    obj = root / "program.obj"
    run([SEED, "check", SAMPLE_SOURCE], root)
    run([SEED, "emit", SAMPLE_SOURCE, obj], root)
    first = obj.read_bytes()
    run([SEED, "emit", SAMPLE_SOURCE, obj], root)
    assert obj.read_bytes() == first
    sections = coff_sections(first)
    assert set(sections) == {".text", ".pdata", ".xdata", ".slmeta"}
    assert sections[".text"][3] & 0x20000000
    assert not sections[".slmeta"][3] & 0x80000000
    _, reloc, count, _ = sections[".pdata"]
    assert count == 3
    assert [struct.unpack_from("<IIH", first, reloc + 10*i) for i in range(count)] == [
        (0, 0, 3), (4, 0, 3), (8, 1, 3)]
    assert struct.unpack("<III", sections[".pdata"][0]) == (0, len(sections[".text"][0]), 0)
    record = metadata(sections[".slmeta"][0])
    assert (record["module"], record["abi"], record["target"]) == (
        "Sample", "slurb-seed-win64-1", "windows-x86_64")
    main, = record["functions"]
    assert main["name"] == "Main" and main["result"] == "int" and not main["suspends"]
    assert main["parameters"] == [] and not main["requiresExecutor"]
    assert main["native"] == "slurb_seed_Main" and record["imports"] == []
    assert [(t["name"], t["size"], t["align"]) for t in record["types"]] == [
        ("int", 4, 4), ("bool", 1, 1)]
    assert [(v["name"], v["type"], v["mutable"]) for v in main["locals"]] == [
        ("price", "int", False), ("total", "int", True), ("discounted", "bool", False)]
    assert sections[".xdata"][0][5] & 15 == 2

    check_elf(root, main)
    if WINDOWS:
        exe = Path(SAMPLE).read_bytes()
        assert exe[:2] == b"MZ"
        pe, = struct.unpack_from("<I", exe, 0x3c)
        assert exe[pe:pe+4] == b"PE\0\0" and struct.unpack_from("<H", exe, pe+4)[0] == 0x8664
        assert struct.unpack_from("<H", exe, pe+24)[0] == 0x20b
    else:
        check_linux_executable(SEED)
        check_linux_executable(SAMPLE)
    if Path(SOURCE).resolve() == SAMPLE_SOURCE:
        stderr = run([SAMPLE], root, 37)
        assert not stderr


def check_runtime(root):
    cases = [
        ("return 7 * (8 - 3) + 12 - 4 - 2;", 41),
        ("let x = 7; { let x = x + 2; if (x != 9) { return 1; } } return x;", 7),
        ("let mut x = true; x = !x; if (x == false) { return 21; } else { return 3; }", 21),
        ("if (-2 >= 1) { return 1; } else { if (-3 <= -2) { return 11; } } return 0;", 11),
        ("if (false) { return 2147483647 + 1; } return 0;", 0),
        ("if (-2147483648 < 0) { return 77; } return 0;", 77),
        ("if (1 + 2 * 3 == 7) { return 91; } return 9;", 91),
        ("let mut x = 1; if (false) { x = 3; } else { x = 5; } return x;", 5),
        ("let mut x = 2; x = x * (x + 3) - (4 - x); return x;", 8),
        ("return 2147483647 + 1;", "3:19"),
        ("return -2147483648 - 1;", "3:20"),
        ("return 65536 * 65536;", "3:14"),
        ("let n = -2147483648;\nreturn -n;", "4:8"),
        ("\n".join(f"let n{i} = {i};" for i in range(65)) + "\nreturn n64;", 64),
    ]
    for index, (body, result) in enumerate(cases):
        source = root / "test input.slurb"
        source.write_bytes(b"\xef\xbb\xbf" + (HEADER + body + "\n}\n").replace("\n", "\r\n").encode())
        obj = root / ("test" + OBJ)
        exe = root / ("test" + EXE)
        run([SEED, "emit", source, obj], root)
        if WINDOWS and index == len(cases) - 1:
            assert coff_sections(obj.read_bytes())[".xdata"][0][5] & 15 == 1
        link(exe, [RUNTIME, obj])
        message = run([exe], root, result if isinstance(result, int) else 1)
        if isinstance(result, str):
            assert f"Overflow\n  at Main ({result})" in message.replace("\r\n", "\n"), message
        else:
            assert not message, message


with tempfile.TemporaryDirectory(prefix="slurb seed ") as temp:
    directory = Path(temp)
    check_frontend(directory)
    check_object(directory)
    check_runtime(directory)
    print("Checked source diagnostics, artifact metadata, unwind records, and native execution.")
