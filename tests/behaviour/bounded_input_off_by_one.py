"""Implementation under test, not part of SCL. Deliberately nonconforming with contract A: it rejects 100 itself (off by one).

Usage: python bounded_input_off_by_one.py VALUE. Prints accept or reject. A non-integer is rejected.
It knows nothing about the model, the contract or the checker.
"""

import sys

LIMIT = 100


def accepts(text: str) -> bool:
    try:
        value = int(text, 10)
    except ValueError:
        return False
    return value < LIMIT


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("usage: bounded_input_off_by_one.py VALUE", file=sys.stderr)
        raise SystemExit(2)
    print("accept" if accepts(sys.argv[1]) else "reject")
