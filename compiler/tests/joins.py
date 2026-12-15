"""Exhaust the two-field move and reinitialization cases across a branch."""
from hashlib import sha256
from itertools import product
from pathlib import Path
import subprocess
import sys

WINDOWS = sys.platform == "win32"
OUT = Path(__file__).resolve().parents[2] / "build" / ("windows" if WINDOWS else "linux")
COMPILERS = ("stage2.exe", "slurb.exe") if WINDOWS else ("stage2", "stage3")
HEADER = """module Probe;
class Item { public Item() {} }
class Pair { public Item A; public Item B; public Pair() { A = Item(); B = Item(); } }
void Take(Item item) {}
int Run(bool flag) {
    let mut pair = Pair();
    if (flag) {"""


def program(left, right, replaced, selected):
    lines = HEADER.splitlines()
    origins = set()
    for branch, end in ((left, "    } else {"), (right, "    }")):
        for index, field in enumerate("AB"):
            if branch & (1 << index):
                lines.append(f"        Take(pair.{field});")
                if index == selected:
                    origins.add(len(lines))
        lines.append(end)
    for index, field in enumerate("AB"):
        if replaced & (1 << index):
            lines.append(f"    pair.{field} = Item();")
    lines.extend([f"    Take(pair.{'AB'[selected]});", "    return 0;", "}"])
    return ("\n".join(lines) + "\n").encode(), len(lines) - 2, origins


def main():
    rejected = accepted = 0
    diagnostics = sha256()
    for left, right, replaced, selected in product(range(4), range(4), range(4), range(2)):
        # A field is available after the join if both arms preserved it,
        # or a subsequent assignment restored that specific field.
        missing = bool((left | right) & ~replaced & (1 << selected))
        source, use, origins = program(left, right, replaced, selected)
        results = []
        for compiler in COMPILERS:
            result = subprocess.run([OUT / compiler], input=source, capture_output=True, timeout=10)
            assert result.returncode == int(missing), (source, result.stderr)
            if missing:
                errors = result.stderr.decode().splitlines()
                assert len(errors) == 3 and errors[0] == f"{use}:15: use after move", (source, errors)
                assert errors[1] in {f"{line}:19: note: moved here" for line in origins}, (source, errors)
                assert errors[2] == "6:13: note: binding declared here", (source, errors)
            results.append((result.stdout, result.stderr))
        assert results[0] == results[1], source
        diagnostics.update(results[0][1])
        if missing:
            rejected += 1
        else:
            accepted += 1
    print(f"{accepted + rejected} field ownership joins per stage, {accepted} accepted and {rejected} rejected.")
    print(diagnostics.hexdigest(), " diagnostic SHA-256")


if __name__ == "__main__":
    main()
