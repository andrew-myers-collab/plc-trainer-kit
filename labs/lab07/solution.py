"""lab07 reference: counters (CTU PV=3, CTD PV=2) with reset and load."""
from plcsim import CTD, CTU, block


def scan(state, inputs):
    c1 = block(state, "c1", CTU, 3)
    c2 = block(state, "c2", CTD, 2)
    q0 = c1(CU=inputs["I0"], R=inputs["I2"])
    q1 = c2(CD=inputs["I1"], LD=inputs["I2"])
    return {"Q0": q0, "Q1": q1}
