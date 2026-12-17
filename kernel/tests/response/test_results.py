"""Exercise rejection of invalid observations without booting a guest."""
import json
import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from results import comparison, nearest, read_run, verify
from sharing import validate

EVIDENCE = Path(__file__).resolve().parents[1] / "evidence/response"

TRIAL = ("response 1 pages=30422\ntrial> start 1\nstudio ready\n"
         "result flags=1 windows=0 draw=0 phase=6 ticks=268 dispatches=1200 "
         "input=128 shown=128 frames=128 last=254 scan=1 bytes=2000000 "
         "minimum=21000 free=30422 pending=0\npoints" + 128 * " 0/0" + "\ntrial> halted\n")


class Results(unittest.TestCase):
    def test_rank(self):
        self.assertEqual([nearest(list(reversed(range(1, 129))), p) for p in (50, 95, 99)], [64, 122, 127])
        self.assertEqual(verify(TRIAL, "p", None)[0]["p99"], 0)

    def test_invalid(self):
        for text in ("", TRIAL[:-1], TRIAL.replace("shown=128", "shown=127"),
                     TRIAL.replace("0/0", "2/1", 1), TRIAL.replace("0/0", "0/10", 1),
                     TRIAL.replace("0/0", "", 1), TRIAL.replace("pending=0", "pending=1"),
                     TRIAL.replace("scan=1", "scan=1054"), TRIAL.replace("flags=1", "flags=1 flags=1"),
                     TRIAL.replace("free=30422", "free=30421"), TRIAL.replace("draw=0", "draw=-1")):
            with self.subTest(text=text[:64]), self.assertRaises(ValueError):
                verify(text, "p", None)

    def test_recorded_run(self):
        metadata, rows = read_run(EVIDENCE)
        self.assertEqual(len(rows), 56)
        self.assertEqual("".join(r["key"] for r in rows), metadata["trials"])
        for a, b in ("cx", "my", "lz"):
            check = comparison(rows, a, b)
            self.assertEqual(check["reasons"], ["build slowed by more than 5%"])
        for row in rows:
            with self.subTest(key=row["key"]):
                self.assertEqual(row["out"], 0)
                if row["key"] == "f":
                    self.assertEqual(row["late"], 0)

    def test_shared_blocks(self):
        series = []
        for host in ("windows", "linux"):
            data = json.loads((EVIDENCE / (host + ".json")).read_text(encoding="ascii"))
            self.assertEqual(data["host"], host)
            runs = data["runs"]
            self.assertEqual(len(runs), 8)
            for rows, mode in zip(runs, "01100110"):
                validate(rows, int(mode))
            series.append([{k: {n: v for n, v in row.items() if n != "elapsed_us"}
                            for k, row in rows.items()} for rows in runs])
        self.assertEqual(*series)
        sample = series[0][1]
        for step in ("scanned", "verified", "full", "released", "empty"):
            sample[step]["sectors"] += 1
            with self.subTest(step=step), self.assertRaises(ValueError):
                validate(sample, 1)
            sample[step]["sectors"] -= 1

    def test_budgets(self):
        def run(order, **changes):
            records = []
            for key in order:
                row = dict(key=key, p95=10, p99=15, build=400, copy=200, late=1, buildwait=1)
                if key == "x":
                    row.update(p95=9, p99=16, build=420, copy=210)
                    row.update(changes)
                records.append(row)
            return comparison(records, "c", "x")["reasons"]
        order = "cxxcxccx"
        self.assertFalse(run(order))
        self.assertTrue(run("cxcxcxcx"))
        self.assertTrue(run("cxxc"))
        for item in (dict(p95=10), dict(p99=17), dict(late=2), dict(buildwait=26),
                     dict(build=421), dict(copy=211)):
            self.assertTrue(run(order, **item))


if __name__ == "__main__":
    unittest.main()
