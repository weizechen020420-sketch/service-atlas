import csv
import io
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

import atlas as a


def parsed(rows, fields=a.FIELDS):
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(fields)
    writer.writerows(rows)
    buf.seek(0)
    return a.read(buf)


def invoke(*args):
    return subprocess.run([sys.executable, "-B", str(a.ROOT / "atlas.py"), *args],
                          capture_output=True, timeout=10)


class SourceChecks(unittest.TestCase):
    def setUp(self):
        self.raw = [list(x) for x in a.synthetic()]

    def test_reproducible_input(self):
        self.assertEqual(invoke("--fixture").stdout.replace(b"\r\n", b"\n"),
                         (a.ROOT / "windows.csv").read_bytes())

    def test_unordered_input(self):
        self.assertEqual(a.replay(parsed(reversed(self.raw))), a.replay(parsed(self.raw)))

    def test_missing_extra_duplicate_and_shifted(self):
        for rows in (self.raw[1:], self.raw + self.raw[:1], self.raw[:-1] + self.raw[:1]):
            with self.assertRaises(ValueError):
                parsed(rows)
        self.raw[0][0] = "2026-06-08T10:05Z"
        with self.assertRaises(ValueError):
            parsed(self.raw)

    def test_wrong_header_and_truncated_row(self):
        with self.assertRaises(ValueError):
            parsed(self.raw, a.FIELDS[::-1])
        self.raw[0].pop()
        with self.assertRaises(ValueError):
            parsed(self.raw)

    def test_invalid_metadata(self):
        for k, bad in ((0, "2026-06-08T09:01Z"), (0, "2026-06-08T09:00+01"),
                       (1, "UNKNOWN"), (2, 0), (2, "01"), (2, -1), (2, 0.25), (2, 10**8)):
            altered = self.raw[0][:]
            altered[k] = bad
            with self.subTest(value=bad), self.assertRaises(ValueError):
                parsed([altered] + self.raw[1:])

    def test_contradictory_labels(self):
        # Each checked success or error must exist in its parent cohort.
        for counts in ((100, 30, 80, 0, 0, 0, 0, 0),
                       (100, 0, 10, 91, 0, 0, 0, 0),
                       (100, 0, 10, 90, 11, 0, 0, 0),
                       (100, 0, 10, 90, 10, 9, 10, 8),
                       (100, 0, 10, 90, 10, 8, 9, 9)):
            with self.subTest(counts=counts), self.assertRaises(ValueError):
                parsed([self.raw[0][:2]+list(counts)] + self.raw[1:])


class Decisions(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = a.replay(parsed(a.synthetic()))["regions"]

    def test_incident(self):
        v = self.data["APAC"]["primary"][5]
        self.assertEqual((v["requests"], v["missed"], v["remaining"]), (5876, 408, -350))
        self.assertTrue(v["alert"])
        self.assertTrue(v["quality_ok"])
        self.assertEqual([i for i, x in enumerate(self.data["APAC"]["primary"]) if x["alert"]], [4, 5])

    def test_request_weighting(self):
        for p in a.POLICIES:
            for i, combined in enumerate(self.data["Global"][p]):
                for k in ("requests", "missed", "valid", "retries", "checks", "micro_usd"):
                    self.assertEqual(combined[k], sum(self.data[r][p][i][k] for r in a.REGIONS))
        self.assertEqual(self.data["Global"]["primary"][5]["remaining"], 27)

    def test_shadow_tradeoff(self):
        direct, rescue, checked = (self.data["APAC"][p][5] for p in a.POLICIES)
        self.assertEqual({v["requests"] for v in (direct, rescue, checked)}, {5876})
        self.assertTrue(rescue["remaining"] >= 0 and not rescue["quality_ok"])
        self.assertTrue(checked["remaining"] < 0 and checked["quality_ok"])
        self.assertEqual(checked["micro_usd"], 24285000)

    def test_call_billing(self):
        row = dict(requests=20, slow=2, failed=5, valid=12, recovered=4,
                   recovered_valid=3, accepted=2, accepted_valid=2)
        out = a.route(row, "checked")
        self.assertEqual((out["missed"], out["valid"]), (5, 14))
        self.assertEqual(out["micro_usd"], 20*4000+5*1400+4*600)
        with self.assertRaises(ValueError):
            a.route(row, "unknown")

    def test_exact_limits(self):
        def slot(bad):
            return dict(requests=100, missed=bad, valid=100-bad)
        self.assertFalse(a.summarize([slot(0),slot(0),slot(3)])["alert"])
        self.assertFalse(a.summarize([slot(2),slot(2),slot(2)])["alert"])
        self.assertTrue(a.summarize([slot(1),slot(0),slot(3)])["alert"])
        at_limit = dict(requests=200, missed=0, valid=199)
        self.assertTrue(a.summarize([at_limit]*3)["quality_ok"])
        self.assertFalse(a.summarize([at_limit, at_limit, dict(at_limit, valid=198)])["quality_ok"])

    def test_no_answers_and_incomplete_window(self):
        down = dict(requests=50, missed=50, valid=0)
        self.assertFalse(a.summarize([down]*3)["quality_ok"])
        with self.assertRaises(ValueError):
            a.summarize([down]*2)

    def test_sparse_budget(self):
        row = dict(requests=10, missed=0, valid=10)
        self.assertEqual(a.summarize([row]*3)["remaining"], 0)

    def test_saved_json(self):
        self.assertEqual(invoke("--check").returncode, 0)
        self.assertEqual(json.loads(invoke().stdout)["regions"], self.data)

    def test_cli_preserves_existing_output(self):
        with TemporaryDirectory() as d:
            out = Path(d) / "review.json"
            self.assertEqual(invoke("--out",out).returncode, 0)
            self.assertEqual(invoke("--out",out).returncode, 2)
            self.assertEqual(out.read_bytes(), (a.ROOT / "replay.json").read_bytes())

    def test_cli_mismatch_is_distinct_from_bad_input(self):
        with TemporaryDirectory() as d:
            source = Path(d) / "hour.csv"
            source.write_text("bad header",encoding="utf-8")
            self.assertEqual(invoke("--csv",source,"--check").returncode, 2)
            source.write_text((a.ROOT / "windows.csv").read_text().replace("06-08", "06-09"),
                              encoding="utf-8")
            self.assertEqual(invoke("--csv",source,"--check").returncode, 1)


if __name__ == "__main__":
    unittest.main()
