"""Each lab reference solution matches its trace; hand-written key points."""
import os
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import plcsim  # noqa: E402
from checklabs import check_lab  # noqa: E402

LABS = os.path.join(REPO, "labs")
LAB_IDS = [f"lab{n:02d}" for n in range(1, 11)]


def outputs(lab_id):
    return plcsim.flat_rows(plcsim.run_lab(os.path.join(LABS, lab_id)))


class TestLabTraces(unittest.TestCase):
    pass


def make_test(lab_id):
    def test(self):
        ok, cycles, msg = check_lab(os.path.join(LABS, lab_id))
        self.assertTrue(ok, msg)
        self.assertGreater(cycles, 0)
    return test


for _lab in LAB_IDS:
    setattr(TestLabTraces, f"test_{_lab}_reference_passes", make_test(_lab))


class TestKeyPoints(unittest.TestCase):
    """Points checked by hand, so that a regenerated trace cannot hide a bug."""

    def test_lab03_seal_in(self):
        rows = outputs("lab03")
        self.assertEqual(len(rows), 12)
        self.assertEqual([r["Q0"] for r in rows], [0, 0, 1, 1, 1, 1, 0, 0, 0, 0, 1, 1])

    def test_lab05_q_high_at_cycle_16(self):
        rows = outputs("lab05")
        self.assertEqual(rows[1]["I0"], 1)
        self.assertEqual(rows[0]["I0"], 0)
        self.assertEqual((rows[15]["Q0"], rows[16]["Q0"]), (0, 1))
        self.assertEqual(rows[16]["T1_ET"], 1500)

    def test_lab06_tof_and_tp(self):
        rows = outputs("lab06")
        self.assertEqual([rows[c]["Q0"] for c in (7, 14, 15)], [1, 1, 0])
        self.assertEqual([r["Q1"] for r in rows[3:9]], [1, 1, 1, 1, 1, 0])
        self.assertEqual([r["Q1"] for r in rows[13:19]], [1, 1, 1, 1, 1, 0])

    def test_lab08_no_edge_on_first_scan(self):
        rows = outputs("lab08")
        self.assertEqual((rows[0]["I0"], rows[0]["Q0"]), (1, 0))
        self.assertEqual((rows[2]["Q1"], rows[4]["Q0"], rows[4]["Q2"]), (1, 1, 1))

    def test_lab09_one_lamp_at_a_time(self):
        rows = outputs("lab09")
        self.assertTrue(all(r["Q0"] + r["Q1"] + r["Q2"] == 1 for r in rows))
        self.assertEqual((rows[22]["Q1"], rows[23]["Q0"], rows[44]["Q2"], rows[55]["Q1"]), (1, 1, 1, 1))

    def test_lab10_faults(self):
        rows = outputs("lab10")
        self.assertEqual((rows[54]["Q1"], rows[55]["Q1"], rows[55]["Q3"]), (0, 1, 0))
        self.assertEqual((rows[60]["Q1"], rows[60]["Q3"]), (0, 1))
        self.assertEqual((rows[69]["Q1"], rows[72]["Q1"]), (1, 1))  # reset does not clear a present fault


if __name__ == "__main__":
    unittest.main()
