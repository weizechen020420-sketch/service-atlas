"""Replay synthetic regional request counters under three AI routing policies."""
import argparse
import csv
from datetime import datetime, timedelta
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parent
REGIONS = ("APAC", "EMEA", "AMER")
POLICIES = ("primary", "fallback", "checked")
FIELDS = ("start_utc", "region", "requests", "slow", "failed", "valid",
          "recovered", "recovered_valid", "accepted", "accepted_valid")
STAMP = "%Y-%m-%dT%H:%MZ"
STEP = timedelta(minutes=5)
# Assumed microdollars per call, including failed primary calls.
PRICES = {"primary": 4000, "fallback": 1400, "check": 600}


def synthetic():
    """Create four mutually consistent nested counts for the rescue path."""
    start = datetime(2026, 6, 8, 9)
    for i in range(12):
        for j, region in enumerate(REGIONS):
            requests = (1800, 6200, 16000)[j] + (i * 71 + j * 43) % 401
            slow = requests // 500
            failed = requests // 400
            # One regional incident that a traffic-weighted global ratio can hide.
            if region == "APAC":
                failed += {5: 24, 6: 139, 7: 222}.get(i, 0)
            valid = requests - slow - failed - requests // 1000
            recovered = failed * 94 // 100
            recovered_valid = recovered * 88 // 100
            accepted_valid = recovered_valid * 99 // 100
            accepted = accepted_valid + (recovered - recovered_valid) // 10
            yield ((start + STEP * i).strftime(STAMP), region, requests, slow,
                   failed, valid, recovered, recovered_valid, accepted, accepted_valid)


def validate(v):
    if not v["requests"] or v["valid"] > v["requests"] - v["slow"] - v["failed"]:
        raise ValueError("invalid primary totals")
    if not v["recovered_valid"] <= v["recovered"] <= v["failed"]:
        raise ValueError("recovery exceeds eligible requests")
    if not v["accepted_valid"] <= v["accepted"] <= v["recovered"]:
        raise ValueError("invalid accepted totals")
    if (v["accepted_valid"] > v["recovered_valid"]
            or v["accepted"] - v["accepted_valid"] > v["recovered"] - v["recovered_valid"]):
        raise ValueError("accepted labels must be a subset of recovered labels")


def read(source):
    rows = csv.reader(source, strict=True)
    if tuple(next(rows, ())) != FIELDS:
        raise ValueError("unexpected CSV header")
    result = {}
    for line, row in enumerate(rows, 2):
        if len(row) != len(FIELDS):
            raise ValueError(f"unexpected field count on line {line}")
        stamp, region = row[:2]
        start = datetime.strptime(stamp, STAMP)
        if stamp != start.strftime(STAMP) or start.minute % 5:
            raise ValueError("expected a UTC five-minute boundary")
        if region not in REGIONS or (start, region) in result:
            raise ValueError(f"unknown or duplicate region slot on line {line}")
        if any(not re.fullmatch(r"0|[1-9][0-9]{0,7}", f) for f in row[2:]):
            raise ValueError(f"expected integer counts below 100 million on line {line}")
        counts = dict(zip(FIELDS[2:], map(int, row[2:])))
        validate(counts)
        result[start, region] = counts
        if len(result) > 36:
            raise ValueError("expected exactly one hour")
    if len(result) != 36:
        raise ValueError("expected 12 complete slots across 3 regions")
    first = min(result)[0]
    expected = {(first + STEP * i, r) for i in range(12) for r in REGIONS}
    if set(result) != expected:
        raise ValueError("missing or nonconsecutive slot")
    return result


def route(v, policy):
    """Return counts and integer costs. Retries never increase the denominator."""
    if policy not in POLICIES:
        raise ValueError("unrecognized policy")
    n = v["requests"]
    rescue = v["failed"] if policy != "primary" else 0
    checks = v["recovered"] if policy == "checked" else 0
    extra, valid = {"primary": (0, 0),
                    "fallback": (v["recovered"], v["recovered_valid"]),
                    "checked": (v["accepted"], v["accepted_valid"])}[policy]
    return dict(requests=n, missed=v["slow"] + v["failed"] - extra,
                valid=v["valid"] + valid, retries=rescue, checks=checks,
                micro_usd=(n * PRICES["primary"] + rescue * PRICES["fallback"]
                           + checks * PRICES["check"]))


def summarize(slots):
    if len(slots) != 3:
        raise ValueError("need three consecutive slots")
    counts = {k: sum(s[k] for s in slots) for k in slots[0]}
    n, bad, valid = counts["requests"], counts["missed"], counts["valid"]
    on_time = n - bad
    latest = slots[-1]
    # Compare integers before rounding. Both windows must exceed threshold.
    counts.update(
        remaining=n // 100 - bad,
        alert=100 * bad > n and 100 * latest["missed"] > 2 * latest["requests"],
        quality_ok=bool(on_time and 200 * valid >= 199 * on_time),
        last_missed=latest["missed"], last_requests=latest["requests"],
    )
    return counts


def replay(rows):
    first = min(rows)[0]
    starts = [first + i * STEP for i in range(12)]
    data = {"schema": 1, "start": first.strftime(STAMP),
            "prices": PRICES, "regions": {}}
    for region in ("Global",) + REGIONS:
        scope = REGIONS if region == "Global" else (region,)
        totals = [{k: sum(rows[t, r][k] for r in scope) for k in FIELDS[2:]}
                  for t in starts]
        policies = {}
        for policy in POLICIES:
            slots = [route(v, policy) for v in totals]
            policies[policy] = [summarize(slots[i:i+3]) for i in range(10)]
        data["regions"][region] = policies
    return data


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--csv", type=Path, default=ROOT / "windows.csv")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="verify the saved replay")
    mode.add_argument("--out", type=Path, help="write dashboard JSON to a new file")
    mode.add_argument("--fixture", action="store_true", help="print synthetic CSV only")
    args = parser.parse_args(argv)
    try:
        if args.fixture:
            writer = csv.writer(sys.stdout, lineterminator="\n")
            writer.writerow(FIELDS)
            writer.writerows(synthetic())
            return 0
        with args.csv.open(encoding="utf-8-sig", newline="") as stream:
            data = replay(read(stream))
        raw = (json.dumps(data, indent=2, allow_nan=False) + "\n").encode()
        if args.check:
            if (ROOT / "replay.json").read_bytes() != raw:
                print("Saved replay differs", file=sys.stderr)
                return 1
            print("PASS | 4 scopes × 3 policies × 10 windows reproduced")
        elif args.out:
            with args.out.open("xb") as dest:
                dest.write(raw)
        else:
            sys.stdout.write(raw.decode())
        return 0
    except (OSError, csv.Error, ValueError, OverflowError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    sys.exit(main())
