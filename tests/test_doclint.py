"""Doc rules DOC001 to DOC016, pass and fail."""
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stdout

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import doclint  # noqa: E402

BAD = os.path.join(REPO, "samples", "bad")
GOOD_LESSON = os.path.join(REPO, "labs", "lab01", "lesson.md")
GOOD_BUILD = os.path.join(REPO, "docs", "01-build-guide.md")
GOOD_WIRING = os.path.join(REPO, "docs", "02-wiring-tables.md")

HEADER = ("Title: T\nDoc-ID: PLC-90\nRevision: A\nStatus: draft\nHazard-Class: low-voltage-dc\n"
          "Reviewed-By:\nReviewed-Date:\n---\n")
PARTS = ("part_id,name,spec,qty,unit,safety_note,alt_ok\n"
         "P-001,Lamp,24 V DC,1,pcs,Use 24 V DC only.,yes\n"
         "P-002,Button,1 NO,2,pcs,Mount it.,yes\n")


def lint(*paths):
    l = doclint.Linter()
    l.lint_paths(list(paths))
    return l.findings


def codes(*paths):
    return {f["code"] for f in lint(*paths)}


class TempDir(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)

    def write(self, name, text):
        path = os.path.join(self.tmp, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        return path


class TestGoodFiles(unittest.TestCase):
    def test_real_repository_has_zero_findings(self):
        findings = lint(*(os.path.join(REPO, d) for d in ("docs", "labs", "parts")))
        self.assertEqual(findings, [])

    def test_good_lesson_build_wiring_pass(self):
        self.assertEqual(codes(GOOD_LESSON, GOOD_BUILD, GOOD_WIRING), set())


class TestOneDefectSamples(unittest.TestCase):
    """Each samples/bad file has exactly one defect."""

    def check(self, name, code):
        self.assertEqual(codes(os.path.join(BAD, name)), {code})

    def test_doc003_sections(self):
        self.check("DOC003-lesson.md", "DOC003")

    def test_doc004_safety_first_line(self):
        self.check("DOC004-lesson.md", "DOC004")

    def test_doc005_first_step_safety(self):
        self.check("DOC005-build-guide.md", "DOC005")

    def test_doc006_consecutive_steps(self):
        self.check("DOC006-lesson.md", "DOC006")

    def test_doc010_forbidden_word(self):
        self.check("DOC010-lesson.md", "DOC010")

    def test_doc011_voltage_in_step(self):
        self.check("DOC011-build-guide.md", "DOC011")

    def test_doc012_wiring_voltage(self):
        self.check("DOC012-wiring-tables.md", "DOC012")

    def test_doc014_expected_columns(self):
        self.check(os.path.join("DOC014", "exercise.md"), "DOC014")


class TestRulesInline(TempDir):
    def test_doc001_header(self):
        self.assertEqual(codes(self.write("a.md", HEADER + "Text.\n")), set())
        self.assertEqual(codes(self.write("b.md", HEADER.replace("Revision: A\n", "") + "Text.\n")), {"DOC001"})
        self.assertEqual(codes(self.write("c.md", "Title: T\nText.\n")), {"DOC001"})

    def test_doc002_reviewed_needs_name_and_date(self):
        bad = HEADER.replace("Status: draft", "Status: reviewed")
        self.assertEqual(codes(self.write("a.md", bad)), {"DOC002"})
        good = bad.replace("Reviewed-By:", "Reviewed-By: A. Reviewer").replace("Reviewed-Date:", "Reviewed-Date: 2026-01-15")
        self.assertEqual(codes(self.write("b.md", good)), set())

    def test_doc007_and_doc008_part_citations(self):
        parts = self.write("parts.csv", PARTS)
        good = self.write("a.md", HEADER + "Use [P-001] and [P-002].\n")
        self.assertEqual(codes(parts, good), set())
        bad = self.write("b.md", HEADER + "Use [P-001] and [P-009].\n")
        found = lint(parts, bad)
        self.assertEqual({f["code"] for f in found}, {"DOC007", "DOC008"})
        self.assertEqual({f["severity"] for f in found if f["code"] == "DOC008"}, {"warning"})

    def test_doc009_csv_defects(self):
        self.assertEqual(codes(self.write("parts.csv", PARTS)), set())
        bad = PARTS + "P-002,Dup,x,1,pcs,note,yes\nP-005,Gap,x,0,pcs,,maybe\n"
        found = [f["message"] for f in lint(self.write("x-parts.csv", bad)) if f["code"] == "DOC009"]
        self.assertTrue(any("duplicate" in m for m in found))
        self.assertTrue(any("gap" in m for m in found))
        self.assertTrue(any("safety_note" in m for m in found))
        self.assertTrue(any("qty" in m for m in found))
        self.assertEqual(codes(self.write("y-parts.csv", "id,name\n")), {"DOC009"})

    def test_doc010_allowed_on_warning_line(self):
        self.assertEqual(codes(self.write("a.md", HEADER + "WARNING: Do no mains wiring.\n")), set())
        self.assertEqual(codes(self.write("b.md", HEADER + "Do no mains wiring.\n")), {"DOC010"})

    def test_doc011_current_above_2_a(self):
        body = "## Steps\n\n1. Safety: unplug the 24 V DC supply.\n2. Set the limit to {}.\n"
        self.assertEqual(codes(self.write("a.md", HEADER + body.format("1.5 A"))), set())
        self.assertEqual(codes(self.write("b.md", HEADER + body.format("3 A"))), {"DOC011"})

    def test_doc012_missing_column(self):
        table = "| point | type | device | terminal | voltage |\n|---|---|---|---|---|\n| I0 | DI | b | I0 | 24 V DC |\n"
        self.assertIn("DOC012", codes(self.write("x-wiring.md", HEADER + table)))

    def test_doc013_lab_files_and_id(self):
        lab = os.path.join(self.tmp, "labs", "lab07")
        shutil.copytree(os.path.join(REPO, "labs", "lab07"), lab)
        self.assertEqual(codes(os.path.join(self.tmp, "labs")), set())
        os.remove(os.path.join(lab, "solution.py"))
        with open(os.path.join(lab, "lesson.md"), encoding="utf-8") as f:
            text = f.read().replace("lab07", "labXX")
        with open(os.path.join(lab, "lesson.md"), "w", encoding="utf-8") as f:
            f.write(text)
        msgs = [f["message"] for f in lint(os.path.join(self.tmp, "labs")) if f["code"] == "DOC013"]
        self.assertEqual(len(msgs), 2, msgs)

    def test_doc015_read_first_lines(self):
        good = os.path.join(REPO, "docs", "00-read-first.md")
        self.assertEqual(codes(good), set())
        with open(good, encoding="utf-8") as f:
            text = f.read().replace("Status: not tested by an instructor\n", "")
        self.assertEqual(codes(self.write("00-read-first.md", text)), {"DOC015"})

    def test_doc016_claim_words(self):
        self.assertEqual(codes(self.write("a.md", HEADER + "The kit is not certified.\n")), set())
        found = lint(self.write("b.md", HEADER + "The kit is certified for training.\n"))
        self.assertEqual([(f["code"], f["severity"]) for f in found], [("DOC016", "warning")])


class TestDoclintCli(TempDir):
    def run_main(self, args):
        out = io.StringIO()
        with redirect_stdout(out):
            code = doclint.main(args)
        return code, out.getvalue()

    def test_json_output(self):
        code, out = self.run_main(["--json", os.path.join(BAD, "DOC004-lesson.md")])
        data = json.loads(out)
        self.assertEqual((code, data["errors"], data["findings"][0]["code"]), (1, 1, "DOC004"))

    def test_strict_counts_warnings(self):
        path = self.write("a.md", HEADER + "This is approved.\n")
        self.assertEqual(self.run_main([path])[0], 0)
        self.assertEqual(self.run_main(["--strict", path])[0], 1)


if __name__ == "__main__":
    unittest.main()
