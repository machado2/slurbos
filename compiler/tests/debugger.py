"""Optional live ELF unwind test for hosts with GNU GDB and tracing access."""
import os
from pathlib import Path
import re
import subprocess
import tempfile

OUT = Path(__file__).resolve().parents[2] / "build/linux"
SOURCE = b'''module Trace;

int Sum(int n) {
    if (n == 0) {
        return 0;
    }
    return n + Sum(n - 1);
}

[OnUnhandled(Std.ReportUnhandled)]
int Main() {
    let result = Sum(4);
    Print($"{result}\\n");
    return 0;
}
'''


def main():
    env = dict(os.environ, DEBUGINFOD_URLS="", LC_ALL="C")
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "recursive.slurb"
        path.write_bytes(SOURCE)
        subprocess.run([OUT / "slurb", "build", "--debug", path], cwd=tmp, check=True)
        result = subprocess.run(
            ["gdb", "-q", "-nx", "-nh", "-batch", "-iex", "set auto-load off",
             "-ex", "break recursive.slurb:5", "-ex", "run", "-ex", "bt", "-ex", "continue",
             "build/slurb/recursive"],
            cwd=tmp, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env, check=True, timeout=30)
    trace = result.stdout.replace(os.fsencode(tmp) + b"/", b"")
    (OUT / "gdb.txt").write_bytes(trace)
    frames = [line for line in trace.splitlines() if line.startswith(b"#")]
    if len(frames) != 7 or b"_start" not in frames[-1]:
        raise AssertionError(trace)
    for i, frame in enumerate(frames[:-1]):
        name = b"Trace.Main" if i == 5 else b"Trace.Sum"
        line = (5, 7, 7, 7, 7, 12)[i]
        if name not in frame or f"recursive.slurb:{line}".encode() not in frame:
            raise AssertionError(frame)
    if not re.search(rb"^10$", trace, re.M) or b"exited normally" not in trace:
        raise AssertionError(trace)
    print("GDB resolved five recursive frames, the caller and the process entry.")


if __name__ == "__main__":
    main()
