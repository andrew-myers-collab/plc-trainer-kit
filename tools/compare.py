"""Compare a learner trace with the expected trace of a lab.

Usage:
    python tools/compare.py labs/lab03/expected.csv mytrace.csv

The trace is a CSV with a 'cycle' column, then input and output columns.
Only the columns of the expected file are compared.
Exit 0: traces agree. Exit 1: they differ. Exit 2: usage or file error.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from plcsim import PlcSimError, first_difference, read_int_csv  # noqa: E402


def compare_files(expected_path, trace_path):
    """Return None when the traces agree, else the first difference."""
    ecols, erows = read_int_csv(expected_path)
    _, trows = read_int_csv(trace_path)
    return first_difference(ecols[1:], erows, trows)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 2:
        print("usage: python tools/compare.py <expected.csv> <trace.csv>", file=sys.stderr)
        return 2
    try:
        diff = compare_files(argv[0], argv[1])
    except (OSError, PlcSimError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    if diff:
        print(diff)
        return 1
    _, rows = read_int_csv(argv[0])
    print(f"match: {len(rows)} cycles agree")
    return 0


if __name__ == "__main__":
    sys.exit(main())
