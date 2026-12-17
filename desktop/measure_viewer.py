"""Measure the full-detail scene with each available renderer offline.

Frame samples end at a CPU-readable image. Input samples end when the
window update returns. Neither includes display scan-out or GPU timestamps.
"""
from pathlib import Path
from statistics import median
import argparse
import math
import os
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
VIEWER = ROOT / "desktop/viewer"
PROBE = VIEWER / "build/slurb" / ("viewer-probe.exe" if os.name == "nt" else "viewer-probe")
FIELDS = ("prepare_us", "cpu_us", "provider_us", "differing_pixels", "setup_us",
          "commands_us", "queue_us", "import_us", "upload_bytes", "read_bytes",
          "skipped_texture_bytes", "retained_bytes", "reused")
VERTICES = 24 * 28 + 36 * 4
TEXELS = 288 * 96 * 4
READBACK = 708 * 458 * 4


def results(output, poses=25, *, release=False):
    samples = []
    for line in output.splitlines():
        if line.startswith("provider "):
            samples.append((line[9:], []))
            continue
        if not line.startswith("frame "):
            raise ValueError(f"Unexpected probe output {line!r}")
        _, index, *rest = line.split()
        if not samples or int(index) != len(samples[-1][1]) or tuple(rest[::2]) != FIELDS:
            raise ValueError(f"Malformed measurement {line!r}")
        record = dict(zip(FIELDS, map(int, rest[1::2]), strict=True))
        costs = sum(record[key] for key in ("setup_us", "commands_us", "queue_us", "import_us"))
        if costs > record["provider_us"] or min(record.values()) < 0:
            raise ValueError(f"Inconsistent monotonic times {line!r}")
        if len(samples) == 1:
            if any(record[key] for key in FIELDS[3:]):
                raise ValueError(f"Unexpected software measurement {line!r}")
        else:
            warm = not release and int(index) > 0
            if (record["read_bytes"] != READBACK or record["reused"] != int(warm)
                    or record["upload_bytes"] != VERTICES + (0 if warm else TEXELS)
                    or record["skipped_texture_bytes"] != (TEXELS if warm else 0)
                    or not 3 * READBACK + TEXELS <= record["retained_bytes"] <= 67108864
                    or record["differing_pixels"] > 324):
                raise ValueError(f"Unexpected GPU result {line!r}")
        samples[-1][1].append(record)
    if not samples or samples[0][0] != "CPU worker" or any(len(rows) != poses for _, rows in samples):
        raise ValueError("The benchmark did not complete all poses")
    return samples


def report(samples):
    print("708 x 458 pixels, end-to-end render time in milliseconds, excluding display")
    print("Provider                         median    p95  setup  encode  queue  import  worst pixel count")
    for name, rows in samples:
        def mid(key):
            return median(row[key] for row in rows) / 1000
        times = sorted(row["provider_us"] for row in rows)
        p95 = times[math.ceil(0.95 * len(times)) - 1] / 1000
        print(f"{name:<32} {mid('provider_us'):6.2f} {p95:6.2f} {mid('setup_us'):6.2f} "
              f"{mid('commands_us'):7.2f} {mid('queue_us'):6.2f} {mid('import_us'):7.2f} "
              f"{max(row['differing_pixels'] for row in rows):8}")
        if rows[0]["read_bytes"]:
            print(f"  {rows[0]['upload_bytes']:,} bytes uploaded on first pose, "
                  f"{rows[-1]['upload_bytes']:,} on final pose, {READBACK:,} read per frame")
            print(f"  {sum(row['skipped_texture_bytes'] for row in rows):,} texture bytes skipped, "
                  f"{max(row['retained_bytes'] for row in rows):,} peak bytes before release")


def input_results(output):
    """Validate both the idle interval and the paired input workloads."""
    lines = output.splitlines()
    if len(lines) != 52 or not lines[0].startswith("device ") or lines[1] != "idle 250 0 0":
        raise ValueError("Incomplete input timing run")
    _, scale, device = lines[0].split(maxsplit=2)
    if not device or not 25 <= int(scale) <= 400:
        raise ValueError("Invalid scale or provider")
    rows = {}
    for action, expected, offset in (("turn", 1, 2), ("menu", 0, 27)):
        samples = []
        amounts = []
        for i, line in enumerate(lines[offset:offset+25]):
            kind, order, us, delta, draws, paints, sent = line.split()
            if (kind != action or int(order) != i or int(us) < 0 or int(delta) <= 0
                    or int(draws) != expected or int(paints) < 1 - expected
                    or int(sent) < 4 * int(delta) or int(sent) % 4):
                raise ValueError(f"Unexpected input result {line!r}")
            samples.append(int(us))
            amounts.append(int(sent))
        rows[action] = samples, amounts
    if min(rows["turn"][1]) <= max(rows["menu"][1]):
        raise ValueError("Menu repaint did not reduce the amount sent to the host")
    return device, int(scale), rows


def report_input(samples):
    device, scale, rows = samples
    print(f"{device} at {scale}%, posted key to host update, excluding display")
    print("Idle 250 ms, no redraw requested")
    for key, (values, amounts) in rows.items():
        times = sorted(values)
        p95 = times[math.ceil(.95 * len(times)) - 1]
        frames = len(times) if key == "turn" else 0
        print(f"{key:<5} median {median(times) / 1000:.2f} ms, p95 {p95 / 1000:.2f} ms, "
              f"{frames} new 3D frames for {len(times)} visible changes, "
              f"{int(median(amounts)):,} median bytes")


def verify(folder):
    """Recheck the raw frame and input samples without a display or GPU."""
    print(folder.name)
    def read(name):
        return (folder / f"viewer-{name}.txt").read_text(encoding="utf-8")

    kept = results(read("measurements"))
    cold = results(read("release"), release=True)
    providers = [name for name, _ in kept]
    if providers != [name for name, _ in cold]:
        raise ValueError("Provider list changed between trials")
    for (name, a), (_, b) in zip(kept, cold, strict=True):
        if any(x["differing_pixels"] != y["differing_pixels"] for x, y in zip(a, b, strict=True)):
            raise ValueError(f"Different reference counts with reuse on {name}")
    report(kept)
    print("Release after each pose")
    report(cold)
    for scale in (100, 200):
        sample = input_results(read(f"input-{scale}"))
        if sample[1] != scale or (sample[0] != "CPU" and sample[0] not in providers):
            raise ValueError("Input sample has the wrong scale or provider")
        report_input(sample)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--built", action="store_true", help="use an already-built viewer probe")
    trials = parser.add_mutually_exclusive_group()
    trials.add_argument("--input", action="store_true", help="compare turning the model with navigating a menu in a hidden window")
    trials.add_argument("--release", action="store_true", help="release frame buffers after every pose for comparison")
    trials.add_argument("--verify", action="store_true", help="recheck the recorded Windows and Linux samples offline")
    options = parser.parse_args()
    if options.verify:
        for host in ("windows", "linux"):
            verify(ROOT / "desktop/evidence/viewer" / host)
        return
    if not options.built:
        subprocess.run([sys.executable, ROOT / "compiler/driver.py", "build", VIEWER,
                        "--target", "viewer-probe"], check=True, cwd=ROOT)
    mode = "--input" if options.input else ("--release" if options.release else "--measure")
    raw = subprocess.check_output([PROBE, mode], timeout=180, cwd=ROOT).decode("utf-8")
    if options.input:
        samples = input_results(raw)
        filename = f"viewer-input-{samples[1]}.txt"
        report_input(samples)
    else:
        samples = results(raw, release=options.release)
        filename = "viewer-release.txt" if options.release else "viewer-measurements.txt"
        report(samples)
    log = ROOT / "build" / ("windows" if os.name == "nt" else "linux") / filename
    log.parent.mkdir(parents=True, exist_ok=True)
    log.write_text(raw, encoding="utf-8")
    print(log)


if __name__ == "__main__":
    main()
