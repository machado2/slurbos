"""Replay a long mixed workload against a new, memory-backed hosted kernel."""
import argparse
from hashlib import sha256
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
DEFAULT = ROOT / ("build/windows/slurbos.exe" if sys.platform == "win32" else "build/linux/slurbos")


def workload(rounds):
    yield "pages", "65520 pages free"
    yield "write io old", ""
    yield "write other old", ""
    balance = 0
    for seq in range(1, rounds + 1):
        receipts = []
        for client in range(1, 9):
            amount = 1 + (seq * 17 + client * 89) % 1000
            balance += amount
            receipts.append((client, amount, balance))
            yield f"deposit {amount} {client} {seq}", f"committed balance {balance}"
        balance += 1
        yield "deposit 1", f"balance {balance}"
        for client, amount, after in reversed(receipts):
            yield f"deposit {amount} {client} {seq}", f"committed balance {after}"
            yield f"deposit {amount + 1} {client} {seq}", "request amount conflict"
            yield f"deposit {amount} {client} {seq + 2}", "request out of order"
            if seq > 1:
                yield f"deposit {amount} {client} {seq - 1}", "stale request"
        yield "balance", f"balance {balance}"
        yield "runrw iocheck io", ""
        yield "cat io", "OK"
        yield "affinity io", "64 file requests retired, 16 threads, 256 resumes, identity and accounting ok"
        yield "run transfer io other", ""
        yield "cmp io other", "equal"
        yield "pages", "65520 pages free"
    for command in ("write ledger 0", "cp io ledger", "rm ledger"):
        yield command, "invalid path or file kind"
    yield "cat ledger", "reserved file"
    # Exercise the upper bound without assuming a particular balance.
    while balance < 2147483647:
        amount = min(1000000, 2147483647 - balance)
        balance += amount
        yield f"deposit {amount}", f"balance {balance}"
    yield "deposit 1", "deposit failed"
    yield f"deposit 1 1 {rounds + 1}", "deposit failed"
    for client, amount, after in receipts:
        yield f"deposit {amount} {client} {rounds}", f"committed balance {after}"
    yield "balance", "balance 2147483647"
    yield "pages", "65520 pages free"
    yield "halt", "halted"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kernel", type=Path, default=DEFAULT)
    parser.add_argument("--rounds", type=int, default=128)
    args = parser.parse_args()
    if not 1 <= args.rounds <= 1024:
        parser.error("choose between 1 and 1024 rounds")
    steps = list(workload(args.rounds))
    commands = "".join(cmd + "\n" for cmd, _ in steps).encode()
    reference = "SlurbOS kernel\n" + "".join(
        f"> {cmd}\n" + (reply + "\n" if reply else "") for cmd, reply in steps)
    run = subprocess.run([args.kernel.resolve()], input=commands, capture_output=True, timeout=300)
    if run.returncode or run.stderr or run.stdout != reference.encode():
        mismatch = next((i for i, (a, b) in enumerate(zip(run.stdout, reference.encode())) if a != b),
                        min(len(run.stdout), len(reference)))
        part = slice(max(0, mismatch - 90), mismatch + 90)
        raise AssertionError((run.returncode, run.stderr[:300], mismatch, run.stdout[part], reference.encode()[part]))
    print(f"{len(steps)} commands, {8 * args.rounds} receipts, {64 * args.rounds} reads in groups of 64, "
          f"{256 * args.rounds} thread resumes")
    print(f"{sha256(run.stdout).hexdigest()}  {len(run.stdout)} transcript bytes")


if __name__ == "__main__":
    main()
