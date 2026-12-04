"""lab04 reference: SR latch with reset priority (RS), compared with SR."""
from plcsim import RS, SR, block


def scan(state, inputs):
    s, r = inputs["I0"], inputs["I1"]
    rs = block(state, "rs", RS)
    sr = block(state, "sr", SR)
    return {
        "Q0": rs(S=s, R1=r),  # reset priority
        "Q1": sr(S1=s, R=r),  # set priority, for comparison
    }
