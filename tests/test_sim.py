"""Simulator block tests: SIM001 to SIM008."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))
import plcsim  # noqa: E402
from plcsim import CTD, CTU, F_TRIG, R_TRIG, RS, SR, TOF, TON, TP, PlcSimError, Simulator  # noqa: E402


def run_block(blk, values):
    """Call a one-input block once per value; return (Q list, ET list)."""
    qs, ets = [], []
    for v in values:
        qs.append(int(blk(v)))
        ets.append(getattr(blk, "ET", None))
    return qs, ets


class TestSIM001ScanOrder(unittest.TestCase):
    def test_outputs_written_at_end_of_scan(self):
        seen = []

        def scan(state, inputs):
            seen.append(dict(sim.outputs))  # the output image during the logic
            return {"Q0": inputs["I0"]}

        sim = Simulator(scan)
        sim.step({"I0": 1})
        sim.step({"I0": 0})
        self.assertEqual(seen, [{}, {"Q0": 1}])
        self.assertEqual(sim.outputs, {"Q0": 0})

    def test_inputs_read_once_as_a_copy(self):
        def scan(state, inputs):
            inputs["I0"] = 0  # a change by the logic does not reach the caller
            return {"Q0": 1}

        live = {"I0": 1}
        Simulator(scan).step(live)
        self.assertEqual(live, {"I0": 1})

    def test_logic_runs_top_to_bottom(self):
        def scan(state, inputs):
            m = inputs["I0"]          # rung 1 sets a memory bit
            return {"Q0": m and 1}    # rung 2 sees it in the same scan

        self.assertEqual(Simulator(scan).step({"I0": 1}), {"Q0": 1})


class TestSIM002TON(unittest.TestCase):
    def test_q_at_pt(self):
        qs, ets = run_block(TON(300), [1, 1, 1, 1, 1])
        self.assertEqual(ets, [0, 100, 200, 300, 300])
        self.assertEqual(qs, [0, 0, 0, 1, 1])

    def test_reset_when_in_false(self):
        t = TON(300)
        qs, ets = run_block(t, [1, 1, 1, 1, 0, 1])
        self.assertEqual(qs, [0, 0, 0, 1, 0, 0])
        self.assertEqual(ets[4:], [0, 0])

    def test_lab05_key_point(self):
        # IN rises at cycle 1, PT = 1500 ms: Q goes high at cycle 16.
        qs, _ = run_block(TON(1500), [0] + [1] * 20)
        self.assertEqual(qs.index(1), 16)


class TestSIM003TOF(unittest.TestCase):
    def test_holds_for_pt_after_fall(self):
        qs, ets = run_block(TOF(300), [1, 1, 0, 0, 0, 0, 0])
        self.assertEqual(qs, [1, 1, 1, 1, 1, 0, 0])
        self.assertEqual(ets, [0, 0, 0, 100, 200, 300, 300])

    def test_in_returns_during_delay(self):
        qs, ets = run_block(TOF(300), [1, 0, 0, 1, 0, 0, 0, 0])
        self.assertEqual(qs, [1, 1, 1, 1, 1, 1, 1, 0])
        self.assertEqual(ets[3], 0)

    def test_off_at_start(self):
        qs, _ = run_block(TOF(300), [0, 0])
        self.assertEqual(qs, [0, 0])


class TestSIM004TP(unittest.TestCase):
    def test_pulse_length(self):
        qs, _ = run_block(TP(300), [1, 1, 1, 1, 1, 1])
        self.assertEqual(qs, [1, 1, 1, 0, 0, 0])

    def test_new_edge_during_pulse_ignored(self):
        qs, _ = run_block(TP(300), [1, 0, 1, 0, 0, 0])
        self.assertEqual(qs, [1, 1, 1, 0, 0, 0])

    def test_new_pulse_after_end(self):
        qs, _ = run_block(TP(200), [1, 0, 0, 1, 0, 0])
        self.assertEqual(qs, [1, 1, 0, 1, 1, 0])


class TestSIM005Counters(unittest.TestCase):
    def test_ctu_counts_edges_and_resets(self):
        c = CTU(2)
        out = [c(v) for v in [1, 1, 0, 1]]
        self.assertEqual((c.CV, out), (2, [False, False, False, True]))
        c(0, R=True)
        self.assertEqual((c.CV, c.Q), (0, False))

    def test_ctd_loads_and_counts_down(self):
        c = CTD(2)
        self.assertTrue(c.Q)  # CV = 0 at the start
        c(0, LD=True)
        self.assertEqual((c.CV, c.Q), (2, False))
        out = [c(v) for v in [1, 0, 1, 1]]
        self.assertEqual((c.CV, out), (0, [False, False, True, True]))

    def test_reset_has_priority_over_count(self):
        c = CTU(1)
        c(1, R=True)
        self.assertEqual(c.CV, 0)


class TestSIM006Latches(unittest.TestCase):
    def test_sr_set_priority_and_retain(self):
        b = SR()
        self.assertTrue(b(1, 1))
        self.assertTrue(b(0, 0))   # retained
        self.assertFalse(b(0, 1))

    def test_rs_reset_priority_and_retain(self):
        b = RS()
        self.assertTrue(b(1, 0))
        self.assertTrue(b(0, 0))   # retained
        self.assertFalse(b(1, 1))


class TestSIM007Edges(unittest.TestCase):
    def test_r_trig_one_scan_and_no_first_scan_edge(self):
        qs, _ = run_block(R_TRIG(), [1, 1, 0, 1, 1])
        self.assertEqual(qs, [0, 0, 0, 1, 0])

    def test_f_trig_one_scan_and_no_first_scan_edge(self):
        qs, _ = run_block(F_TRIG(), [0, 1, 0, 0])
        self.assertEqual(qs, [0, 0, 1, 0])
        qs, _ = run_block(F_TRIG(), [0, 0])
        self.assertEqual(qs, [0, 0])


class TestSIM008InputChecks(unittest.TestCase):
    def write(self, text):
        fd, path = tempfile.mkstemp(suffix=".csv")
        with os.fdopen(fd, "w") as f:
            f.write(text)
        self.addCleanup(os.remove, path)
        return path

    def test_rejects_value_not_0_or_1(self):
        with self.assertRaises(PlcSimError):
            plcsim.read_inputs(self.write("cycle,I0\n0,0\n1,2\n"))
        with self.assertRaises(PlcSimError):
            Simulator(lambda s, i: {}).step({"I0": 5})

    def test_rejects_cycle_gap(self):
        with self.assertRaises(PlcSimError):
            plcsim.read_inputs(self.write("cycle,I0\n0,0\n1,1\n3,0\n"))

    def test_accepts_good_file(self):
        header, rows = plcsim.read_inputs(self.write("cycle,I0,I1\n0,0,1\n1,1,0\n"))
        self.assertEqual((header, len(rows)), (["cycle", "I0", "I1"], 2))


if __name__ == "__main__":
    unittest.main()
