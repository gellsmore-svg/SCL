"""Independent acceptance check for one pinned string.

The process reads the acceptance text on stdin and compares it with the marker
in argv. Exit 0 when the marker occurs. Exit 1 when it does not. This file does
not load the live model.
"""

from __future__ import annotations

import sys


def main() -> int:
    if len(sys.argv) != 2 or not sys.argv[1].strip():
        print("usage: acceptance_marker.py MARKER", file=sys.stderr)
        return 2
    text = sys.stdin.read()
    return 0 if sys.argv[1] in text else 1


if __name__ == "__main__":
    raise SystemExit(main())
