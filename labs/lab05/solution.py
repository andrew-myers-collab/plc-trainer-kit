"""lab05 reference: on-delay timer (TON), PT = 1500 ms."""
from plcsim import TON, block


def scan(state, inputs):
    t1 = block(state, "t1", TON, 1500)
    q = t1(inputs["I0"])
    return {"Q0": q, "T1_ET": t1.ET}
