"""Run the private SlurbOS response experiment inside a disposable VM."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import shutil
import sys
import tempfile
from time import monotonic, sleep

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import boot

from results import SCENARIOS, verify, summarize


def prompt(log, after=0, seconds=125):
    until = monotonic() + seconds
    data = b""
    while monotonic() < until:
        if log.exists():
            data = log.read_bytes()[after:].replace(b"\r\n", b"\n")
            if data.endswith(b"trial> "):
                return data.decode("ascii")
            if any(word in data for word in (b"failed ", b"fatal:", b"timeout phase", b"required.")):
                break
        sleep(.1)
    raise AssertionError((log, data[-800:]))


def experiment(trials):
    def run(folder, send, capture):
        log = folder / "COM1.log"
        print(prompt(log).strip(), flush=True)
        for index, key in enumerate(trials, start=1):
            before = log.stat().st_size
            print(index, key, flush=True)
            send(key, False)
            try:
                raw = prompt(log, before)
                result = next(s for s in raw.splitlines() if s.startswith("result "))
                print(result, flush=True)
            except Exception:
                capture(folder / f"failed-{key}.png")
                raise
        send("q", False)
        boot.wait_for(log, b"halted\n", 20)
    return run


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trials", nargs="?", default="ipabcrfm")
    args = parser.parse_args()
    if not args.trials or any(k not in SCENARIOS for k in args.trials):
        parser.error("expected a sequence of trial keys from " + "".join(SCENARIOS))
    build = boot.ROOT / "build"
    manifest = build / "response/image.json"
    digest = json.loads(manifest.read_text(encoding="ascii"))["build/response/SlurbOS.iso"]
    dest = Path(tempfile.mkdtemp(dir=build, prefix="response-"))
    print(dest, flush=True)
    image = dest / boot.ISO.name
    shutil.copyfile(manifest.parent / image.name, image)
    if boot.sha256(image.read_bytes()).hexdigest() != digest:
        raise ValueError("image differs from the fixture build")
    shutil.copyfile(manifest, dest / manifest.name)
    compiler = json.loads((manifest.parent / "compiler.json").read_text(encoding="ascii"))
    data = dict(image=digest, cpus=1, memory_mib=boot.MEMORY, trials=args.trials, compiler=compiler)
    (dest / "run.json").write_text(json.dumps(data, indent=2) + "\n", encoding="ascii")
    boot.vmware(dest, "", False, 0, experiment=experiment(args.trials))
    raw = (dest / "COM1.log").read_bytes()
    (dest / "serial.log").write_bytes(raw)
    data["serial_sha256"] = sha256(raw).hexdigest()
    (dest / "run.json").write_text(json.dumps(data, indent=2) + "\n", encoding="ascii")
    log = raw.decode("ascii").replace("\r\n", "\n")
    rows = verify(log, args.trials, compiler)
    (dest / "trials.json").write_text(json.dumps(rows, indent=2) + "\n", encoding="ascii")
    summarize(rows)


if __name__ == "__main__":
    main()
