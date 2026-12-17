"""Run the immutable application block experiment on temporary hosted RAM volumes."""
import argparse
import hashlib
import json
from pathlib import Path
from statistics import median
import subprocess
import sys
from threading import Timer
from time import perf_counter_ns

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2]))

import build

STEPS = ("image", "installed", "scanned", "loaded", "changed", "verified", "recovered", "full", "released", "empty")


def compile_test():
    suffix = ".obj" if build.HOST == "windows" else ".o"
    objects = [build.OUT / (name + suffix) for name in build.hosted_order()]
    target = build.OUT / ("sharing" + build.EXE)
    code = build.module(HERE / "blocks.slurb", "sharing", build.HOST)
    build.link(target, [*objects[:-2], code, objects[-1]])
    return target


def validate(rows, enabled):
    if tuple(rows) != STEPS or rows["image"]["enabled"] != enabled:
        raise ValueError("incomplete run")
    before = rows["installed"]["sectors"]
    after = rows["scanned"]["sectors"]
    expected = before // 2 if enabled else before
    if before <= 0 or before % 2 or after != expected or rows["loaded"]["sectors"] != after:
        raise ValueError("inconsistent sector count")
    if rows["changed"]["sectors"] <= after:
        raise ValueError("private update did not keep the pinned version")
    for field in ("reads", "writes", "flushes"):
        counts = [rows[step][field] for step in STEPS[1:]]
        if sorted(counts) != counts or min(counts) < 0:
            raise ValueError(f"inconsistent {field}")
    if (rows["verified"]["sectors"] != after or rows["recovered"]["sectors"] != after or
            rows["full"]["sectors"] != rows["image"]["capacity"] or
            rows["released"]["sectors"] != after or rows["empty"]["sectors"]):
        raise ValueError("unreclaimed or missing sectors")


def trial(target, enabled):
    rows = {}
    with subprocess.Popen([target], stdin=subprocess.PIPE, stdout=subprocess.PIPE) as proc:
        stop = Timer(240, proc.kill)
        stop.start()
        try:
            began = perf_counter_ns()
            proc.stdin.write(str(enabled).encode("ascii"))
            proc.stdin.close()
            for line in iter(proc.stdout.readline, b""):
                at = perf_counter_ns()
                name, *fields = line.decode("ascii").split()
                if name in rows or name not in STEPS:
                    raise ValueError(line)
                row = {k: int(v) for k, v in (pair.split("=") for pair in fields)}
                row["elapsed_us"] = (at - began) // 1000
                rows[name] = row
                print(f"{enabled} {name} {row}", flush=True)
                began = at
            if proc.wait() != 0:
                raise RuntimeError(f"SlurbFS block test stopped at {proc.returncode} after {list(rows)}")
        finally:
            stop.cancel()
            if proc.poll() is None:
                proc.kill()
                proc.wait()
    validate(rows, enabled)
    return rows


def summarize(trials):
    order = ""
    for rows in trials:
        enabled = rows["image"]["enabled"]
        if enabled not in (0, 1) or any(r["elapsed_us"] < 0 for r in rows.values()):
            raise ValueError("incorrect run configuration or duration")
        validate(rows, enabled)
        order += str(enabled)
    if not order:
        raise ValueError("missing sharing observations")
    for key in sorted(set(order)):
        runs = [r for r in trials if r["image"]["enabled"] == int(key)]
        print(f"sharing={key}, {len(runs)} runs")
        for step in STEPS[1:]:
            elapsed = [r[step]["elapsed_us"] for r in runs]
            print(step, runs[0][step]["sectors"], median(elapsed), min(elapsed), max(elapsed))


def measure(target, order):
    trials = [trial(target, int(key)) for key in order]
    summarize(trials)
    return trials


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("order", type=str, nargs="?", default="01")
    parser.add_argument("--build-only", action="store_true")
    parser.add_argument("--read", nargs="+", type=Path, help="verify previously recorded JSON files")
    args = parser.parse_args()
    if args.read:
        for path in args.read:
            record = json.loads(path.read_text(encoding="ascii"))
            print(record["host"], record["sha256"])
            summarize(record["runs"])
        return
    if not args.order or set(args.order) - set("01"):
        parser.error("use 0 for independent or 1 for shared blocks")
    target = compile_test()
    if not args.build_only:
        result = {"host": build.HOST, "sha256": hashlib.sha256(target.read_bytes()).hexdigest(),
                  "runs": measure(target, args.order)}
        (build.OUT / "sharing.json").write_text(json.dumps(result, indent=2) + "\n", "ascii")


if __name__ == "__main__":
    main()
