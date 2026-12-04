"""Trace compare tool and CLI exit codes."""
import io
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOLS = os.path.join(REPO, "tools")
sys.path.insert(0, TOOLS)
import checklabs  # noqa: E402
import compare  # noqa: E402
import plcsim  # noqa: E402

LAB03 = os.path.join(REPO, "labs", "lab03")
BAD = os.path.join(REPO, "samples", "bad")


def quiet(fn, *args):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = fn(*args)
    return code, out.getvalue() + err.getvalue()


class TestCompare(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.trace = plcsim.trace_to_csv(plcsim.run_lab(LAB03))

    def write(self, text):
        path = os.path.join(self.tmp, "mytrace.csv")
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        return path

    def test_matching_trace(self):
        code, out = quiet(compare.main, [os.path.join(LAB03, "expected.csv"), self.write(self.trace)])
        self.assertEqual(code, 0, out)
        self.assertIn("match: 12 cycles", out)

    def test_first_differing_cycle(self):
        lines = self.trace.splitlines()
        lines[7] = "6,0,1,1,1"  # cycle 6: Q0 stays on although stop is pushed
        code, out = quiet(compare.main, [os.path.join(LAB03, "expected.csv"), self.write("\n".join(lines) + "\n")])
        self.assertEqual(code, 1)
        self.assertIn("first difference at cycle 6: Q0 expected 0, got 1", out)

    def test_short_trace_and_bad_file(self):
        lines = self.trace.splitlines()[:6]
        code, out = quiet(compare.main, [os.path.join(LAB03, "expected.csv"), self.write("\n".join(lines) + "\n")])
        self.assertEqual(code, 1)
        self.assertIn("cycle 5", out)
        code, _ = quiet(compare.main, [os.path.join(BAD, "expected-corrupt.csv"), self.write(self.trace)])
        self.assertEqual(code, 2)


class TestCliExitCodes(unittest.TestCase):
    def test_checklabs_exit_codes(self):
        code, out = quiet(checklabs.main, [])
        self.assertEqual(code, 0)
        self.assertEqual(out.count(" PASS cycles="), 10)
        self.assertIn("labs=10 pass=10 fail=0", out)
        self.assertEqual(quiet(checklabs.main, ["a", "b"])[0], 2)
        self.assertEqual(quiet(checklabs.main, [os.path.join(REPO, "no-such-folder")])[0], 2)

    def test_checklabs_corrupted_expected_fails(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp)
        lab = os.path.join(tmp, "lab03")
        shutil.copytree(LAB03, lab)
        shutil.copy(os.path.join(BAD, "expected-corrupt.csv"), os.path.join(lab, "expected.csv"))
        code, out = quiet(checklabs.main, [tmp])
        self.assertEqual(code, 1)
        self.assertIn("lab03 FAIL", out)
        self.assertIn("labs=1 pass=0 fail=1", out)

    def test_plcsim_run_lab03_prints_12_rows(self):
        r = subprocess.run([sys.executable, os.path.join(TOOLS, "plcsim.py"), "run", "lab03", "--solution"],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        rows = [l for l in r.stdout.splitlines() if l.strip()[:1].isdigit()]
        self.assertEqual(len(rows), 12)

    def test_doclint_usage_exit_2(self):
        r = subprocess.run([sys.executable, os.path.join(TOOLS, "doclint.py"), "no-such-path"],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 2)
        r = subprocess.run([sys.executable, os.path.join(TOOLS, "doclint.py")], capture_output=True, text=True)
        self.assertEqual(r.returncode, 2)


if __name__ == "__main__":
    unittest.main()
