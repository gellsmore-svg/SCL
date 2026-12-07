"""Independent behavioural checker for an integer upper bound.

Maintained separately from any implementation. It receives only the bound
taken from the pinned contract, derives its own inputs (the bound minus one,
the bound, the bound plus one, and a non-integer), runs the implementation once
per input, and compares what the implementation printed with what the
contract implies. The implementation never supplies an expected answer.

Usage: python bounds_checker.py --maximum N --implementation PATH
Prints one JSON object. Exit 0 when every case passes, 1 when any case fails,
2 for a usage error or an implementation that cannot be run.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys


def expected(value: str, maximum: int) -> str:
    try:
        number = int(value, 10)
    except ValueError:
        return "reject"
    return "accept" if number <= maximum else "reject"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--maximum", required=True, type=int)
    parser.add_argument("--implementation", required=True)
    args = parser.parse_args()
    inputs = [str(args.maximum - 1), str(args.maximum), str(args.maximum + 1), "1.5"]
    cases = []
    for value in inputs:
        invocation = [sys.executable, "-I", args.implementation, value]
        completed = subprocess.run(invocation, capture_output=True, text=True, check=False, timeout=30)
        if completed.returncode != 0:
            print(json.dumps({"error": "implementation failed", "input": value, "stderr": completed.stderr[-500:]}))
            return 2
        observed = completed.stdout.strip()
        want = expected(value, args.maximum)
        cases.append({"input": value, "expected": want, "observed": observed, "pass": observed == want})
    print(json.dumps({"cases": cases}))
    return 0 if all(case["pass"] for case in cases) else 1


if __name__ == "__main__":
    raise SystemExit(main())
