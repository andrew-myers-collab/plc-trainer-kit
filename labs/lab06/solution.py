"""lab06 reference: off-delay (TOF, 800 ms) and pulse (TP, 500 ms)."""
from plcsim import TOF, TP, block


def scan(state, inputs):
    t1 = block(state, "t1", TOF, 800)
    t2 = block(state, "t2", TP, 500)
    q0 = t1(inputs["I0"])
    q1 = t2(inputs["I1"])
    return {"Q0": q0, "Q1": q1, "T1_ET": t1.ET, "T2_ET": t2.ET}
