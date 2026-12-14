"""Report whether one build of a Slurb library can replace another.

    python compiler/tools/abi.py OLD NEW

OLD and NEW are shared libraries built by the driver. Each carries the
metadata its importers are checked against when a program starts: the ABI
profile of every module, the contract of every public function, method and
value, the layout of every public type and the list of public names. The
report lists what NEW keeps, adds, changes and removes. A program built
against OLD starts with NEW when everything it imports is kept, so added
contracts are compatible and a changed or removed one breaks the importers
of that name. The exit status is 0 when NEW keeps every contract of OLD
and 1 when it does not.
"""
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "compiler"))
sys.dont_write_bytecode = True
import driver


def contracts(path, work):
    """Map each name in a library's metadata to what is recorded for it."""
    provider = driver.load_provider(path, work)
    found = {}
    for module, header in provider["headers"].items():
        found["profile of " + module] = header.rsplit(" ", 1)[0]
    # Private definitions also have compact link contracts. Their reachable
    # layouts already participate in the shape of each public declaration.
    exported = {item["name"] for unit in provider["units"].values()
                for table in ("types", "functions", "data") for item in unit[table] if item["public"]}
    for record in provider["records"]:
        if record.startswith("+"):
            name, _, contract = record[1:].partition(" ")
            if name.partition("/")[0] in exported:
                found[name] = contract
    for symbol in provider["public"]:
        found.setdefault(symbol, "public")
    return found


def report(old, new):
    with tempfile.TemporaryDirectory() as folder:
        work = Path(folder)
        (work / "old").mkdir()
        (work / "new").mkdir()
        before = contracts(old, work / "old")
        after = contracts(new, work / "new")
    kept = sorted(name for name in before if after.get(name) == before[name])
    lines = [f"old      {old.name}", f"new      {new.name}", f"kept     {len(kept)} contracts"]
    lines += [f"added    {name} {after[name]}" for name in sorted(set(after) - set(before))]
    broken = 0
    for name in sorted(before):
        if name not in after:
            lines.append(f"removed  {name} {before[name]}")
            broken += 1
        elif after[name] != before[name]:
            lines.append(f"changed  {name} {before[name]} -> {after[name]}")
            broken += 1
    if broken:
        lines.append(f"verdict  incompatible: {broken} contracts of the old library are not kept")
    else:
        lines.append("verdict  compatible: programs built against the old library start with the new one")
    return lines, broken


def main():
    if len(sys.argv) != 3:
        print(__doc__.strip(), file=sys.stderr)
        return 2
    try:
        lines, broken = report(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve())
    except (OSError, ValueError) as error:
        print(f"abi: {error}", file=sys.stderr)
        return 2
    sys.stdout.buffer.write(("\n".join(lines) + "\n").encode())
    return 1 if broken else 0


if __name__ == "__main__":
    sys.exit(main())
