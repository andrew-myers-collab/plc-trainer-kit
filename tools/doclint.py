"""doclint: check the trainer docs, labs, and parts list.

Usage:
    python tools/doclint.py [--json] [--strict] PATH [PATH ...]

PATH is a file or a folder (folders are read recursively).
Exit 0: no errors. Exit 1: one or more errors. Exit 2: usage.
Warnings (DOC008, DOC016) do not change the exit code, except with --strict.
"""
import argparse
import csv
import json
import os
import re
import sys

HEADER_KEYS = ["Title", "Doc-ID", "Revision", "Status", "Hazard-Class", "Reviewed-By", "Reviewed-Date"]
LESSON_SECTIONS = ["Purpose", "Safety", "Concepts", "Wiring", "Steps", "Check your work",
                   "If it does not work", "References"]
EXERCISE_SECTIONS = ["Goal", "Inputs and outputs", "Required behavior", "Hints", "Expected trace"]
BUILD_SECTIONS = ["Purpose", "Safety", "Parts and tools", "Steps", "Check your work",
                  "If it does not work", "References"]
PARTS_HEADER = ["part_id", "name", "spec", "qty", "unit", "safety_note", "alt_ok"]
WIRING_COLUMNS = ["point", "type", "device", "terminal", "voltage", "sink_or_source"]
WIRING_VOLTAGES = {"24 V DC", "0 V"}
LAB_FILES = ["lesson.md", "exercise.md", "inputs.csv", "expected.csv", "solution.py"]
READ_FIRST_LINES = ["Status: not tested by an instructor",
                    "This kit teaches logic; it is not safety training."]

FORBIDDEN = re.compile(r"\b(mains|120\s?V|230\s?V|240\s?V|wall outlet|breakers?|contactors?|backfeed\w*)\b", re.I)
CLAIM = re.compile(r"\b(certified|compliant|approved)\b", re.I)
NEGATION = re.compile(r"\b(not|no|never|nor|without)\b", re.I)
PART_REF = re.compile(r"\[(P-\d{3})\]")
VOLTAGE = re.compile(r"(\d+(?:\.\d+)?)\s*(kV|V)\b")
CURRENT = re.compile(r"(\d+(?:\.\d+)?)\s*(mA|A)\b")
STEP = re.compile(r"^(\d+)\.\s+(.*)$")
WARNING_RULES = {"DOC008", "DOC016"}


class Linter:
    def __init__(self):
        self.findings = []
        self.files = 0
        self.part_ids = {}      # part_id -> (path, line)
        self.cited = set()      # part ids cited in markdown
        self.refs = []          # (path, line, part_id)
        self.md_count = 0

    def add(self, path, line, code, msg):
        sev = "warning" if code in WARNING_RULES else "error"
        self.findings.append({"path": path, "line": line, "code": code, "severity": sev, "message": msg})

    # ---- walking ---------------------------------------------------------

    def lint_paths(self, paths):
        for path in paths:
            if os.path.isdir(path):
                for root, dirs, files in os.walk(path):
                    dirs.sort()
                    if re.fullmatch(r"lab\d\d", os.path.basename(root)):
                        self.check_lab_dir(root)
                    for name in sorted(files):
                        self.lint_file(os.path.join(root, name))
            else:
                self.lint_file(path)
        self.check_part_refs()

    def lint_file(self, path):
        name = os.path.basename(path).lower()
        if name.endswith(".md"):
            self.files += 1
            self.md_count += 1
            self.lint_markdown(path)
        elif name.endswith("parts.csv"):
            self.files += 1
            self.lint_parts(path)

    # ---- markdown --------------------------------------------------------

    def lint_markdown(self, path):
        with open(path, encoding="utf-8") as f:
            lines = f.read().splitlines()
        name = os.path.basename(path).lower()
        body_start = self.check_header(path, lines)
        sections = parse_sections(lines, body_start)

        for i, line in enumerate(lines, start=1):
            for ref in PART_REF.findall(line):
                self.cited.add(ref)
                self.refs.append((path, i, ref))
            if not is_warning_line(line):
                m = FORBIDDEN.search(line)
                if m:
                    self.add(path, i, "DOC010", f"forbidden word '{m.group(0)}' outside a WARNING: line")
            for m in CLAIM.finditer(line):
                if not NEGATION.search(line[:m.start()]):
                    self.add(path, i, "DOC016", f"claim word '{m.group(0)}' without a negation")

        required = None
        if name.endswith("lesson.md"):
            required = LESSON_SECTIONS
        elif name.endswith("exercise.md"):
            required = EXERCISE_SECTIONS
        elif "build" in name or "wiring" in name:
            required = BUILD_SECTIONS
        if required:
            self.check_sections(path, sections, required)
        by_name = {s["name"]: s for s in sections}
        if "Safety" in by_name:
            self.check_safety(path, by_name["Safety"])
        if "Steps" in by_name:
            self.check_steps(path, by_name["Steps"])
        if "wiring" in name:
            self.check_wiring_tables(path, lines, body_start)
        if name.endswith("exercise.md"):
            self.check_expected_columns(path, by_name.get("Inputs and outputs"))
        if name == "00-read-first.md":
            stripped = {l.strip() for l in lines[body_start:]}
            for want in READ_FIRST_LINES:
                if want not in stripped:
                    self.add(path, 1, "DOC015", f"missing line '{want}'")

    def check_header(self, path, lines):
        """DOC001, DOC002. Return the index of the first body line."""
        header, end = {}, None
        for i, line in enumerate(lines[:20]):
            if line.strip() == "---":
                end = i
                break
            m = re.match(r"^([A-Za-z-]+):\s*(.*)$", line)
            if m:
                header[m.group(1)] = (m.group(2).strip(), i + 1)
        if end is None:
            self.add(path, 1, "DOC001", "header block is not ended by '---'")
            return 0
        for key in HEADER_KEYS:
            if key not in header:
                self.add(path, 1, "DOC001", f"header key '{key}' missing")
        doc_id = header.get("Doc-ID")
        if doc_id and not re.fullmatch(r"PLC-\d{2}", doc_id[0]):
            self.add(path, doc_id[1], "DOC001", f"Doc-ID '{doc_id[0]}' is not PLC-NN")
        hz = header.get("Hazard-Class")
        if hz and hz[0] != "low-voltage-dc":
            self.add(path, hz[1], "DOC001", f"Hazard-Class '{hz[0]}' is not low-voltage-dc")
        for key in ("Title", "Revision", "Status"):
            if key in header and not header[key][0]:
                self.add(path, header[key][1], "DOC001", f"header key '{key}' is empty")
        status = header.get("Status")
        if status and status[0].lower() == "reviewed":
            by = header.get("Reviewed-By", ("", 1))[0]
            date = header.get("Reviewed-Date", ("", 1))[0]
            if not by or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date):
                self.add(path, status[1], "DOC002", "Status: reviewed needs Reviewed-By and Reviewed-Date (YYYY-MM-DD)")
        return end + 1

    def check_sections(self, path, sections, required):
        """DOC003: the required sections are all present, in this order."""
        names = [s["name"] for s in sections]
        missing = [r for r in required if r not in names]
        if missing:
            self.add(path, 1, "DOC003", f"missing section(s): {', '.join(missing)}")
            return
        order = [names.index(r) for r in required]
        if order != sorted(order):
            self.add(path, 1, "DOC003", f"sections not in order: {', '.join(required)}")

    def check_safety(self, path, section):
        """DOC004: the first line under Safety starts WARNING: or CAUTION:."""
        for lineno, text in section["lines"]:
            if text.strip():
                if not strip_marker(text).startswith(("WARNING:", "CAUTION:")):
                    self.add(path, lineno, "DOC004", "first line under Safety must start 'WARNING:' or 'CAUTION:'")
                return
        self.add(path, section["line"], "DOC004", "Safety section is empty")

    def check_steps(self, path, section):
        """DOC005, DOC006, DOC011."""
        steps = []
        for lineno, text in section["lines"]:
            m = STEP.match(text)
            if m:
                steps.append((lineno, int(m.group(1)), m.group(2)))
        if not steps:
            self.add(path, section["line"], "DOC005", "Steps section has no numbered step")
            return
        if not steps[0][2].startswith("Safety:"):
            self.add(path, steps[0][0], "DOC005", "the first step must start 'Safety:'")
        for want, (lineno, num, _) in enumerate(steps, start=1):
            if num != want:
                self.add(path, lineno, "DOC006", f"step {num} found, step {want} expected")
                break
        for lineno, _, text in steps:
            for m in VOLTAGE.finditer(text):
                volts = float(m.group(1)) * (1000 if m.group(2) == "kV" else 1)
                if volts > 24:
                    self.add(path, lineno, "DOC011", f"voltage {m.group(0)} is above 24 V DC")
            for m in CURRENT.finditer(text):
                amps = float(m.group(1)) / (1000 if m.group(2) == "mA" else 1)
                if amps > 2:
                    self.add(path, lineno, "DOC011", f"current {m.group(0)} is above 2 A")

    def check_wiring_tables(self, path, lines, body_start):
        """DOC012: each table has the wiring columns and a 24 V DC or 0 V voltage."""
        for start, rows in parse_tables(lines, body_start):
            header = [c.lower() for c in rows[0][1]]
            if header != WIRING_COLUMNS:
                self.add(path, start, "DOC012", f"table columns must be {','.join(WIRING_COLUMNS)}")
                continue
            for lineno, cells in rows[2:]:
                if len(cells) != len(WIRING_COLUMNS):
                    self.add(path, lineno, "DOC012", f"row has {len(cells)} cells, 6 expected")
                elif cells[4] not in WIRING_VOLTAGES:
                    self.add(path, lineno, "DOC012", f"voltage '{cells[4]}' must be '24 V DC' or '0 V'")

    def check_expected_columns(self, path, section):
        """DOC014: expected.csv columns match the outputs in exercise.md."""
        exp_path = os.path.join(os.path.dirname(path), "expected.csv")
        if not os.path.exists(exp_path):
            return
        named = []
        if section:
            for lineno, text in section["lines"]:
                cells = split_row(text) if text.strip().startswith("|") else []
                if cells and re.fullmatch(r"Q\d+|T\d+_ET", cells[0]):
                    named.append(cells[0])
        with open(exp_path, newline="", encoding="utf-8") as f:
            header = next(csv.reader(f), [])
        cols = [h.strip() for h in header[1:]] if header[:1] == ["cycle"] else None
        if cols is None:
            self.add(exp_path, 1, "DOC014", "expected.csv header must start with 'cycle'")
        elif sorted(cols) != sorted(named):
            self.add(path, section["line"] if section else 1, "DOC014",
                     f"outputs in exercise ({', '.join(named) or 'none'}) differ from expected.csv ({', '.join(cols)})")

    # ---- labs and parts --------------------------------------------------

    def check_lab_dir(self, lab_dir):
        """DOC013: five files; the lesson names the lab id."""
        lab_id = os.path.basename(lab_dir)
        for name in LAB_FILES:
            if not os.path.isfile(os.path.join(lab_dir, name)):
                self.add(os.path.join(lab_dir, name), 1, "DOC013", f"{lab_id} has no {name}")
        lesson = os.path.join(lab_dir, "lesson.md")
        if os.path.isfile(lesson):
            with open(lesson, encoding="utf-8") as f:
                if lab_id not in f.read():
                    self.add(lesson, 1, "DOC013", f"lesson does not name its lab id '{lab_id}'")

    def lint_parts(self, path):
        """DOC009: header, duplicate id, gap, empty safety_note, bad qty; DOC010, DOC011."""
        with open(path, newline="", encoding="utf-8") as f:
            rows = list(csv.reader(f))
        if not rows or [h.strip() for h in rows[0]] != PARTS_HEADER:
            self.add(path, 1, "DOC009", f"header must be {','.join(PARTS_HEADER)}")
            return
        expected_num = 1
        for lineno, row in enumerate(rows[1:], start=2):
            if not any(c.strip() for c in row):
                continue
            if len(row) != len(PARTS_HEADER):
                self.add(path, lineno, "DOC009", f"row has {len(row)} values, {len(PARTS_HEADER)} expected")
                continue
            rec = dict(zip(PARTS_HEADER, (c.strip() for c in row)))
            pid = rec["part_id"]
            m = re.fullmatch(r"P-(\d{3})", pid)
            if not m:
                self.add(path, lineno, "DOC009", f"part_id '{pid}' is not P-nnn")
            elif pid in self.part_ids:
                self.add(path, lineno, "DOC009", f"duplicate part_id {pid}")
            else:
                if int(m.group(1)) != expected_num:
                    self.add(path, lineno, "DOC009", f"gap: {pid} found, P-{expected_num:03d} expected")
                expected_num = int(m.group(1)) + 1
                self.part_ids[pid] = (path, lineno)
            if not rec["safety_note"]:
                self.add(path, lineno, "DOC009", f"{pid} has an empty safety_note")
            if not re.fullmatch(r"[1-9]\d*", rec["qty"]):
                self.add(path, lineno, "DOC009", f"{pid} qty '{rec['qty']}' is not a positive integer")
            if rec["alt_ok"] not in ("yes", "no"):
                self.add(path, lineno, "DOC009", f"{pid} alt_ok '{rec['alt_ok']}' is not yes or no")
            text = ",".join(row)
            fm = FORBIDDEN.search(text)
            if fm:
                self.add(path, lineno, "DOC010", f"forbidden word '{fm.group(0)}'")
            for vm in VOLTAGE.finditer(rec["spec"]):
                if float(vm.group(1)) * (1000 if vm.group(2) == "kV" else 1) > 24:
                    self.add(path, lineno, "DOC011", f"{pid} voltage {vm.group(0)} is above 24 V DC")
            for cm in CURRENT.finditer(rec["spec"]):
                if float(cm.group(1)) / (1000 if cm.group(2) == "mA" else 1) > 2:
                    self.add(path, lineno, "DOC011", f"{pid} current {cm.group(0)} is above 2 A")

    def check_part_refs(self):
        """DOC007: each [P-nnn] exists; DOC008: each part is cited."""
        if not self.part_ids:
            return
        for path, lineno, ref in self.refs:
            if ref not in self.part_ids:
                self.add(path, lineno, "DOC007", f"part {ref} is not in parts.csv")
        if self.md_count:
            for pid, (path, lineno) in self.part_ids.items():
                if pid not in self.cited:
                    self.add(path, lineno, "DOC008", f"part {pid} is not cited in any document")


# ---- helpers ---------------------------------------------------------------

def strip_marker(text):
    """Remove a leading list or quote marker."""
    return re.sub(r"^\s*(?:[-*>]\s*)*", "", text)


def is_warning_line(text):
    return strip_marker(text).startswith("WARNING:")


def parse_sections(lines, start):
    """Return '## ' sections with their (line number, text) lines; skip code fences."""
    sections, fence = [], False
    for i in range(start, len(lines)):
        text = lines[i]
        if text.strip().startswith("```"):
            fence = not fence
            continue
        if fence:
            continue
        if text.startswith("## "):
            sections.append({"name": text[3:].strip(), "line": i + 1, "lines": []})
        elif sections:
            sections[-1]["lines"].append((i + 1, text))
    return sections


def split_row(text):
    return [c.strip() for c in text.strip().strip("|").split("|")]


def parse_tables(lines, start):
    """Yield (first line number, [(line number, cells), ...]) for each table."""
    rows = []
    for i in range(start, len(lines) + 1):
        text = lines[i] if i < len(lines) else ""
        if text.strip().startswith("|"):
            rows.append((i + 1, split_row(text)))
        elif rows:
            yield rows[0][0], rows
            rows = []


def main(argv=None):
    p = argparse.ArgumentParser(prog="doclint", description="check trainer docs, labs, and parts")
    p.add_argument("paths", nargs="+", help="files or folders")
    p.add_argument("--json", action="store_true", help="print JSON")
    p.add_argument("--strict", action="store_true", help="count warnings as errors")
    args = p.parse_args(argv)
    for path in args.paths:
        if not os.path.exists(path):
            print(f"error: path not found: {path}", file=sys.stderr)
            return 2
    lint = Linter()
    lint.lint_paths(args.paths)
    if args.strict:
        for f in lint.findings:
            f["severity"] = "error"
    errors = sum(f["severity"] == "error" for f in lint.findings)
    warnings = len(lint.findings) - errors
    if args.json:
        print(json.dumps({"files": lint.files, "errors": errors, "warnings": warnings,
                          "findings": lint.findings}, indent=2))
    else:
        for f in lint.findings:
            print(f"{f['path']}:{f['line']}: {f['code']} {f['severity']}: {f['message']}")
        print(f"files={lint.files} errors={errors} warnings={warnings}")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
