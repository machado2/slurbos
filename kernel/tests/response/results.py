"""Validate every response trial before summarizing it. No plotting packages needed."""
from collections import defaultdict
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
from statistics import median
import zlib

SCENARIOS = {"i": 0, "p": 1, "a": 3, "b": 6, "c": 7, "f": 11, "r": 19, "m": 31,
             "u": 39, "d": 71, "g": 103, "n": 63, "e": 95, "h": 127, "w": 267,
             "v": 551, "x": 615, "s": 575, "y": 639,
             "j": 147, "k": 1043, "l": 1055, "z": 1663}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def nearest(data, percent):
    if not data or not 0 < percent <= 100:
        raise ValueError("empty or invalid percentile")
    return sorted(data)[(percent * len(data) - 1) // 100]


def audio_sum():
    def sample(i):
        return sum(min(i % n, n - i % n) * 48000 // n - 12000 for n in (120, 80))
    return sum((v & 255) + ((v >> 8) & 255) for v in map(sample, range(960))) * 128


def signature(assembly):
    check = zlib.adler32(assembly)
    return [len(assembly), check & 65535, check >> 16]


def read_trial(key, text, free, expected):
    flags = SCENARIOS[key]
    lines = text.strip().splitlines()
    require(lines.count(f"start {flags}") == 1 and lines.count("studio ready") == 1,
            f"wrong sequence or app startup for {key}")
    results = [s for s in lines if s.startswith("result ")]
    points = [s for s in lines if s == "points" or s.startswith("points ")]
    require(len(results) == len(points) == 1, "missing or duplicate result")
    fields = results[0].split()[1:]
    require(all(re.fullmatch(r"[a-z0-9]+=-?[0-9]+", f) for f in fields), "invalid record")
    data = {k: int(v) for k, v in (field.split("=") for field in fields)}
    require(len(data) == len(fields), "duplicate field")
    require(data["flags"] == flags and data["phase"] == 6 and data["windows"] == data["draw"] == 0,
            f"incomplete guest job {key}")
    require(data["free"] == free and data["pending"] == 0, "unreleased frames or reservations")
    require(data["ticks"] >= 260 and data["dispatches"] > 0, "short observation interval")
    require(data["minimum"] >= 0 and data["bytes"] >= 0, "invalid resource use")
    if not flags & 256:
        require(data["scan"] <= 1, "unbounded sector check")
    else:
        require(data["scan"] > 1000, "whole-chain control did not scan the large file")
    records = points[0].split()[1:]
    n = 128 if flags & 1 else 0
    require(n == data["input"] == data["shown"] == len(records), "lost pencil position")
    times = []
    prior_poll = prior_ink = 0
    for i, item in enumerate(records):
        poll, ink = map(int, item.split("/"))
        due = i * 2
        require(0 <= poll <= ink and prior_poll <= due + poll and prior_ink <= due + ink <= data["ticks"],
                f"incorrect event order at point {i}")
        prior_poll, prior_ink = due + poll, due + ink
        times.append((poll, ink))
    require((not n or 1 <= data["frames"] <= n) and data["last"] == prior_ink, "unconfirmed frame")
    if flags & 2:
        require(data["pcm"] == audio_sum() and 0 <= data["late"] <= 128 and
                (data["late"] == 0) == (data["worst"] < 2) and data["audio"] >= 254, "bad PCM run")
    if flags & 4:
        require([data[k] for k in ("assembly", "sum1", "sum2")] == expected and
                0 < data["build"] <= data["ticks"], "compiler output or completion mismatch")
    if flags & 8:
        require(data["copied"] == 0 and 0 <= data["copy"] <= data["ticks"], "copy failed")
    if flags & 16:
        if flags & 128:
            require(data["cold"] == data["compressed"] == data["saved"] == 0, "unexpected compression")
        if flags & 1024:
            require(data["cold"] == 1024, "explicit cold hints lost")
        require(data["held"] > 0 and data["minimum"] <= 1536 and data["check"] == 267776 and
                0 <= data["memory"] <= data["ticks"], "pressure test failed")
    values = [v for _, v in times]
    data["key"] = key
    data["points"] = times
    if times:
        for pct in (50, 95, 99):
            data[f"p{pct}"] = nearest(values, pct)
        data["poll95"] = nearest([t for t, _ in times], 95)
        data["over20"] = sum(v > 2 for v in values)
        data["maximum"] = max(values)
    return data


def verify(text, trials, expected):
    banner = re.search(r"^response 1 pages=(\d+)\n", text, flags=re.M)
    require(banner is not None, "missing guest boot")
    free = int(banner[1])
    chunks = text[banner.end():].split("trial> ")
    require(chunks[0] == "" and chunks[-1] == "halted\n" and len(chunks) == len(trials) + 2,
            "missing trial or unclean shutdown")
    return [read_trial(k, raw, free, expected) for k, raw in zip(trials, chunks[1:-1])]


def read_run(folder):
    metadata = json.loads((folder / "run.json").read_text(encoding="ascii"))
    manifest = json.loads((folder / "image.json").read_text(encoding="ascii"))
    require(manifest["build/response/SlurbOS.iso"] == metadata["image"], "wrong image manifest")
    require(metadata["cpus"] == 1 and metadata["memory_mib"] > 0, "invalid VM configuration")
    # COM1 is a device name on Windows. Preserve serial.log in version control.
    path = folder / "serial.log"
    if not path.exists():
        path = folder / "COM1.log"
    raw = path.read_bytes()
    if "serial_sha256" in metadata:
        require(sha256(raw).hexdigest() == metadata["serial_sha256"], "changed serial transcript")
    log = raw.decode("ascii").replace("\r\n", "\n")
    data = verify(log, metadata["trials"], metadata["compiler"])
    return metadata, data


def metrics(rows):
    values = defaultdict(list)
    for row in rows:
        for name, value in row.items():
            if isinstance(value, int):
                values[name].append(value)
    return {name: median(data) for name, data in values.items()}


def comparison(rows, baseline, candidate):
    left = [r for r in rows if r["key"] == baseline]
    right = [r for r in rows if r["key"] == candidate]
    if not left or not right:
        return None
    count = len(left)
    a, b = metrics(left), metrics(right)
    reasons = []
    order = "".join(r["key"] for r in rows if r["key"] in (baseline, candidate))
    pairs = [order[i:i + 2] for i in range(0, len(order), 2)]
    if (count < 4 or count != len(right) or
            set(pairs) != {baseline + candidate, candidate + baseline}):
        reasons.append("insufficient counterbalanced pairs")
    if a["p95"] - b["p95"] < max(1, a["p95"] / 10):
        reasons.append("p95 improvement below budget")
    if b["p99"] > a["p99"] + 1:
        reasons.append("p99 regression")
    if sum(r["late"] for r in right) > sum(r["late"] for r in left):
        reasons.append("more missed audio deadlines")
    for field in ("buildwait", "copywait"):
        if max(r.get(field, 0) for r in right) > 25:
            reasons.append("long runnable wait")
    changes = {}
    for field in ("build", "copy"):
        if field in a:
            changes[field] = round((b[field] / a[field] - 1) * 100, 2)
            if b[field] * 100 > a[field] * 105:
                reasons.append(f"{field} slowed by more than 5%")
    return {"from": baseline, "to": candidate, "changes": changes, "reasons": reasons}


def summarize(rows):
    print("Ticks are 10 ms. Values are medians across trials. Late counts are summed.")
    print("case n     p50   p95   p99  worst   frames  late/blocks      build [min,max]        copy")
    groups = defaultdict(list)
    for row in rows:
        groups[row["key"]].append(row)
    for key, group in groups.items():
        m = metrics(group)
        cols = " ".join(f"{m.get(k, '-'):>5}" for k in ("p50", "p95", "p99", "maximum", "frames"))
        missed = "-"
        if "late" in m:
            missed = f"{sum(r['late'] for r in group)}/{128 * len(group)}"
        build = "-"
        if "build" in m:
            times = [r["build"] for r in group]
            build = f"{m['build']} [{min(times)},{max(times)}]"
        print(f"{key:4} {len(group):2}   {cols}   {missed:>11}   {build:>18} {m.get('copy', '-'):>9}")
    for left, right in ("cu", "cd", "cg", "cv", "cx", "mn", "me", "mh", "ms", "my", "lz"):
        check = comparison(rows, left, right)
        if check:
            note = ", ".join(check["reasons"]) or "within these limits"
            print(f"{left} -> {right}  {check['changes']}  {note}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folders", nargs="+", type=Path)
    args = parser.parse_args()
    records = []
    images = set()
    for folder in args.folders:
        metadata, rows = read_run(folder)
        images.add((metadata["image"], metadata["memory_mib"], metadata["cpus"]))
        records.extend(rows)
    require(len(images) == 1, "different test environments")
    summarize(records)


if __name__ == "__main__":
    main()
