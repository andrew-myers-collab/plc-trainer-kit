"""lab08 reference: edge detection one-shots and a toggle."""
from plcsim import F_TRIG, R_TRIG, block


def scan(state, inputs):
    rise = block(state, "rise", R_TRIG)(inputs["I0"])
    fall = block(state, "fall", F_TRIG)(inputs["I0"])
    if rise:
        state["toggle"] = not state.get("toggle", False)  # flip on each press
    return {"Q0": rise, "Q1": fall, "Q2": state.get("toggle", False)}
