#!/usr/bin/env python3
"""Hard bin-size ceiling check (spec Sec.53.6/Sec.55.2, Refs #4).

The Lifter settings page sits at flash offset 130048 (0x0801FC00);
a bin at or over that size overwrites the zero offsets (v1 accident,
131000 B). Run before every flash: exit 0 only if size < 130048,
otherwise REFUSE and exit nonzero. Usage: check_bin_ceiling.py <bin>
"""
import os, sys

BIN_CEILING = 130048

def main(argv):
    if len(argv) != 2:
        print("usage: check_bin_ceiling.py <bin>", file=sys.stderr)
        return 2
    size = os.path.getsize(argv[1])
    if size >= BIN_CEILING:
        print(f"REFUSE: bin {argv[1]} is {size} B >= ceiling {BIN_CEILING} B "
              f"(settings page offset); do not flash")
        return 1
    print(f"OK: bin {argv[1]} is {size} B < ceiling {BIN_CEILING} B "
          f"(headroom {BIN_CEILING - size} B)")
    return 0

if __name__ == "__main__":
    sys.exit(main(sys.argv))
