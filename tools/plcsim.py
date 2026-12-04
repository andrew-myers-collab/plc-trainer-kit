"""plcsim: a small PLC scan-cycle simulator for the trainer labs.

The blocks use the IEC 61131-3 names (TON, TOF, TP, CTU, CTD, SR, RS,
R_TRIG, F_TRIG). The scan time is fixed at 100 ms. This is a teaching
model, not a conformance test of any runtime.

Usage:
    python tools/plcsim.py run <lab_id> [--solution] [--csv]
    python tools/plcsim.py gen <lab_id>
"""
import argparse
import csv
import importlib.util
import io
import os
import re
import sys

SCAN_MS = 100
TOOLS_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_DIR = os.path.dirname(TOOLS_DIR)
LABS_DIR = os.path.join(REPO_DIR, "labs")


class PlcSimError(ValueError):
    """A bad input file, a bad value, or a bad trace."""


# ---- contacts, coils and compare ----------------------------------------

def NO(x):
    """Normally open contact: passes power when the bit is 1."""
    return bool(x)


def NC(x):
    """Normally closed contact: passes power when the bit is 0."""
    return not x


def GT(a, b): return a > b
def GE(a, b): return a >= b
def EQ(a, b): return a == b
def NE(a, b): return a != b
def LE(a, b): return a <= b
def LT(a, b): return a < b


# ---- edge detection (SIM007) ---------------------------------------------

class R_TRIG:
    """Q is true for one scan when CLK goes from 0 to 1."""

    def __init__(self):
        self.prev = None  # set from the first input, so scan 1 has no edge
        self.Q = False

    def __call__(self, CLK):
        CLK = bool(CLK)
        if self.prev is None:
            self.prev = CLK
        self.Q = CLK and not self.prev
        self.prev = CLK
        return self.Q


class F_TRIG:
    """Q is true for one scan when CLK goes from 1 to 0."""

    def __init__(self):
        self.prev = None
        self.Q = False

    def __call__(self, CLK):
        CLK = bool(CLK)
        if self.prev is None:
            self.prev = CLK
        self.Q = self.prev and not CLK
        self.prev = CLK
        return self.Q


# ---- bistables (SIM006) --------------------------------------------------

class SR:
    """Set-dominant latch: Q1 = S1 OR (NOT R AND Q1)."""

    def __init__(self):
        self.Q1 = False

    def __call__(self, S1, R):
        self.Q1 = bool(S1) or (self.Q1 and not R)
        return self.Q1


class RS:
    """Reset-dominant latch: Q1 = NOT R1 AND (S OR Q1)."""

    def __init__(self):
        self.Q1 = False

    def __call__(self, S, R1):
        self.Q1 = (not R1) and (bool(S) or self.Q1)
        return self.Q1


# ---- timers (SIM002 to SIM004) -------------------------------------------
# ET is the time since the event that started the timer. The scan in which
# the event occurs has ET = 0; each later scan adds 100 ms.

class TON:
    """On-delay: Q goes true when IN has been true for PT ms."""

    def __init__(self, PT):
        self.PT = int(PT)
        self.ET = 0
        self.Q = False
        self._in = False

    def __call__(self, IN):
        IN = bool(IN)
        if IN and self._in:
            self.ET = min(self.ET + SCAN_MS, self.PT)
        else:
            self.ET = 0  # IN is false, or IN rose in this scan
        self._in = IN
        self.Q = IN and self.ET >= self.PT
        return self.Q


class TOF:
    """Off-delay: Q is true while IN, and for PT ms after IN falls."""

    def __init__(self, PT):
        self.PT = int(PT)
        self.ET = 0
        self.Q = False
        self._in = False

    def __call__(self, IN):
        IN = bool(IN)
        if IN:
            self.ET = 0
            self.Q = True
        elif self._in:  # IN fell in this scan
            self.ET = 0
            self.Q = self.PT > 0
        elif self.Q:
            self.ET = min(self.ET + SCAN_MS, self.PT)
            self.Q = self.ET < self.PT
        self._in = IN
        return self.Q


class TP:
    """Pulse: Q is true for PT ms after a rising edge of IN.

    A new edge during the pulse is ignored.
    """

    def __init__(self, PT):
        self.PT = int(PT)
        self.ET = 0
        self.Q = False
        self._in = False

    def __call__(self, IN):
        IN = bool(IN)
        if self.Q:
            self.ET = min(self.ET + SCAN_MS, self.PT)
            if self.ET >= self.PT:
                self.Q = False
        elif IN and not self._in:
            self.ET = 0
            self.Q = self.PT > 0
        elif not IN:
            self.ET = 0
        self._in = IN
        return self.Q


# ---- counters (SIM005) ---------------------------------------------------

class CTU:
    """Up counter: CV + 1 on a rising edge of CU; R sets CV to 0."""

    def __init__(self, PV):
        self.PV = int(PV)
        self.CV = 0
        self.Q = False
        self._cu = False

    def __call__(self, CU, R=False):
        CU = bool(CU)
        if R:
            self.CV = 0
        elif CU and not self._cu:
            self.CV += 1
        self._cu = CU
        self.Q = self.CV >= self.PV
        return self.Q


class CTD:
    """Down counter: CV - 1 on a rising edge of CD; LD sets CV to PV."""

    def __init__(self, PV):
        self.PV = int(PV)
        self.CV = 0
        self.Q = True
        self._cd = False

    def __call__(self, CD, LD=False):
        CD = bool(CD)
        if LD:
            self.CV = self.PV
        elif CD and not self._cd:
            self.CV -= 1
        self._cd = CD
        self.Q = self.CV <= 0
        return self.Q


def block(state, name, cls, *args):
    """Return the block instance stored in state[name]; make it once."""
    if name not in state:
        state[name] = cls(*args)
    return state[name]


# ---- scan cycle (SIM001, SIM008) -----------------------------------------

class Simulator:
    """Runs a scan function one scan at a time.

    Each scan: copy the input image, run the logic, then write the output
    image. During the logic, self.outputs still holds the last scan.
    """

    def __init__(self, scan_fn):
        self.scan_fn = scan_fn
        self.state = {}
        self.outputs = {}

    def step(self, inputs):
        image = {}
        for name, value in inputs.items():
            if value not in (0, 1) or isinstance(value, float):
                raise PlcSimError(f"input {name} has value {value!r}; use 0 or 1")
            image[name] = int(value)
        result = self.scan_fn(self.state, image)
        self.outputs = {k: int(v) for k, v in result.items()}
        return dict(self.outputs)


def read_int_csv(path):
    """Read a CSV of integers with a first column 'cycle'.

    Returns (columns, rows). Raises PlcSimError for a bad header, a bad
    value, a short row, or a gap in cycle (the cycles must be 0, 1, 2 ...).
    """
    with open(path, newline="", encoding="utf-8") as f:
        reader = csv.reader(f)
        try:
            header = [h.strip() for h in next(reader)]
        except StopIteration:
            raise PlcSimError(f"{path}: file is empty") from None
        if not header or header[0] != "cycle" or len(header) < 2:
            raise PlcSimError(f"{path}: header must start with 'cycle' and name at least one column")
        if len(set(header)) != len(header):
            raise PlcSimError(f"{path}: duplicate column in header")
        rows = []
        for lineno, raw in enumerate(reader, start=2):
            if not raw or all(not c.strip() for c in raw):
                continue
            if len(raw) != len(header):
                raise PlcSimError(f"{path}:{lineno}: expected {len(header)} values, found {len(raw)}")
            row = {}
            for name, cell in zip(header, raw):
                cell = cell.strip()
                if not re.fullmatch(r"-?\d+", cell):
                    raise PlcSimError(f"{path}:{lineno}: {name} value {cell!r} is not an integer")
                row[name] = int(cell)
            if row["cycle"] != len(rows):
                raise PlcSimError(f"{path}:{lineno}: cycle {row['cycle']} found, {len(rows)} expected (gap or bad order)")
            rows.append(row)
    if not rows:
        raise PlcSimError(f"{path}: no data rows")
    return header, rows


def read_inputs(path):
    """Read inputs.csv; every value other than cycle must be 0 or 1."""
    header, rows = read_int_csv(path)
    for i, row in enumerate(rows):
        for name in header[1:]:
            if row[name] not in (0, 1):
                raise PlcSimError(f"{path}: cycle {i}: input {name} is {row[name]}; use 0 or 1")
    return header, rows


def lab_path(lab_id, labs_dir=LABS_DIR):
    path = os.path.join(labs_dir, lab_id)
    if not os.path.isdir(path):
        raise PlcSimError(f"lab not found: {path}")
    return path


def load_solution(lab_dir):
    """Import labs/<id>/solution.py and return its scan function."""
    if TOOLS_DIR not in sys.path:
        sys.path.insert(0, TOOLS_DIR)
    path = os.path.join(lab_dir, "solution.py")
    name = "solution_" + os.path.basename(os.path.normpath(lab_dir))
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.scan


def run_rows(scan_fn, header, rows):
    """Run one scan per input row. Returns a list of trace rows."""
    sim = Simulator(scan_fn)
    trace = []
    for row in rows:
        inputs = {name: row[name] for name in header[1:]}
        outputs = sim.step(inputs)
        trace.append({"cycle": row["cycle"], "inputs": inputs, "outputs": outputs})
    return trace


def run_lab(lab_dir):
    header, rows = read_inputs(os.path.join(lab_dir, "inputs.csv"))
    return run_rows(load_solution(lab_dir), header, rows)


def trace_columns(trace):
    first = trace[0]
    return ["cycle"] + list(first["inputs"]) + list(first["outputs"])


def flat_rows(trace):
    return [{"cycle": t["cycle"], **t["inputs"], **t["outputs"]} for t in trace]


def trace_to_csv(trace):
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\n")
    cols = trace_columns(trace)
    w.writerow(cols)
    for row in flat_rows(trace):
        w.writerow([row[c] for c in cols])
    return out.getvalue()


def format_table(trace, title=""):
    """Return a fixed-width trace table: cycle | inputs | outputs."""
    ins = list(trace[0]["inputs"])
    outs = list(trace[0]["outputs"])
    width = {c: max(len(c), 1) for c in ins + outs}
    for t in trace:
        for c in outs:
            width[c] = max(width[c], len(str(t["outputs"][c])))

    def cells(names, values):
        return " ".join(str(values[n]).rjust(width[n]) for n in names)

    head = "cycle | " + " ".join(n.rjust(width[n]) for n in ins) + " | " + " ".join(n.rjust(width[n]) for n in outs)
    lines = [title] if title else []
    lines += [head, "-" * len(head)]
    for t in trace:
        lines.append(f"{t['cycle']:5d} | {cells(ins, t['inputs'])} | {cells(outs, t['outputs'])}")
    return "\n".join(lines)


def first_difference(expected_cols, expected_rows, actual_rows):
    """Compare rows on the expected columns.

    Returns None when they agree, else a text that names the first cycle
    that differs.
    """
    if actual_rows:
        missing = [c for c in expected_cols if c not in actual_rows[0]]
        if missing:
            return f"trace has no column {', '.join(missing)}"
    for i, exp in enumerate(expected_rows):
        if i >= len(actual_rows):
            return f"first difference at cycle {exp['cycle']}: trace ends after {len(actual_rows)} cycles"
        act = actual_rows[i]
        for c in expected_cols:
            if exp[c] != act[c]:
                return f"first difference at cycle {exp['cycle']}: {c} expected {exp[c]}, got {act[c]}"
    if len(actual_rows) > len(expected_rows):
        return f"first difference at cycle {len(expected_rows)}: trace has {len(actual_rows)} cycles, expected {len(expected_rows)}"
    return None


def lab_title(lab_dir):
    path = os.path.join(lab_dir, "lesson.md")
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                if line.startswith("Title:"):
                    return line.split(":", 1)[1].strip()
                if line.strip() == "---":
                    break
    except OSError:
        pass
    return ""


def expected_trace(lab_dir):
    """Join inputs.csv and expected.csv into one trace (no solution run)."""
    header, rows = read_inputs(os.path.join(lab_dir, "inputs.csv"))
    ecols, erows = read_int_csv(os.path.join(lab_dir, "expected.csv"))
    if len(erows) != len(rows):
        raise PlcSimError("inputs.csv and expected.csv have a different number of cycles")
    return [{"cycle": r["cycle"],
             "inputs": {n: r[n] for n in header[1:]},
             "outputs": {n: e[n] for n in ecols[1:]}} for r, e in zip(rows, erows)]


def write_expected(lab_dir):
    """Run the reference solution and write expected.csv (outputs only)."""
    trace = run_lab(lab_dir)
    outs = list(trace[0]["outputs"])
    with open(os.path.join(lab_dir, "expected.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["cycle"] + outs)
        for t in trace:
            w.writerow([t["cycle"]] + [t["outputs"][c] for c in outs])
    return len(trace)


def main(argv=None):
    p = argparse.ArgumentParser(prog="plcsim", description="PLC scan-cycle simulator (100 ms scan)")
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="print the trace of a lab")
    r.add_argument("lab_id")
    r.add_argument("--solution", action="store_true", help="run the reference solution (else show expected.csv)")
    r.add_argument("--csv", action="store_true", help="print CSV, not a table")
    g = sub.add_parser("gen", help="write expected.csv from the reference solution")
    g.add_argument("lab_id")
    args = p.parse_args(argv)
    try:
        lab_dir = lab_path(args.lab_id)
        if args.cmd == "gen":
            n = write_expected(lab_dir)
            print(f"{args.lab_id}: wrote expected.csv, cycles={n}")
            return 0
        if args.solution:
            trace, source = run_lab(lab_dir), "reference solution"
        else:
            trace, source = expected_trace(lab_dir), "expected.csv"
    except PlcSimError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    if args.csv:
        sys.stdout.write(trace_to_csv(trace))
    else:
        title = f"{lab_title(lab_dir) or args.lab_id} ({source}, scan {SCAN_MS} ms)"
        print(format_table(trace, title))
    return 0


if __name__ == "__main__":
    sys.exit(main())
