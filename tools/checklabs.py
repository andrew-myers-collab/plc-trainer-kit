"""Run each lab's reference solution and compare it with expected.csv.

Usage:
    python tools/checklabs.py [labs_dir]

Exit 0: all labs pass. Exit 1: one or more labs fail. Exit 2: usage.
"""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from plcsim import LABS_DIR, first_difference, flat_rows, read_int_csv, run_lab  # noqa: E402


def check_lab(lab_dir):
    """Return (ok, cycles, message) for one lab folder."""
    try:
        trace = run_lab(lab_dir)
        ecols, erows = read_int_csv(os.path.join(lab_dir, "expected.csv"))
        diff = first_difference(ecols[1:], erows, flat_rows(trace))
    except Exception as e:  # a broken lab must fail, not stop the run
        return False, 0, f"{type(e).__name__}: {e}"
    return diff is None, len(trace), diff or ""


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) > 1 or (argv and argv[0].startswith("-")):
        print("usage: python tools/checklabs.py [labs_dir]", file=sys.stderr)
        return 2
    labs_dir = argv[0] if argv else LABS_DIR
    if not os.path.isdir(labs_dir):
        print(f"error: not a folder: {labs_dir}", file=sys.stderr)
        return 2
    labs = sorted(d for d in os.listdir(labs_dir)
                  if re.fullmatch(r"lab\d\d", d) and os.path.isdir(os.path.join(labs_dir, d)))
    if not labs:
        print(f"error: no labNN folders in {labs_dir}", file=sys.stderr)
        return 2
    passed = 0
    for lab in labs:
        ok, cycles, msg = check_lab(os.path.join(labs_dir, lab))
        if ok:
            passed += 1
            print(f"{lab} PASS cycles={cycles}")
        else:
            print(f"{lab} FAIL {msg}")
    failed = len(labs) - passed
    print(f"labs={len(labs)} pass={passed} fail={failed}")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
