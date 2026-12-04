"""lab10 reference: tank fill with low and high level switches and a fault latch.

I0 start, I1 stop (auto mode seal-in), I2 fault reset, I3 fill enable,
I4 low level switch (1 = liquid at or above it), I5 high level switch.
Q0 auto lamp, Q1 fault lamp, Q2 low level lamp, Q3 pump (the fan).
"""
from plcsim import SR, TON, block


def scan(state, inputs):
    start, stop, reset = inputs["I0"], inputs["I1"], inputs["I2"]
    enable, low, high = inputs["I3"], inputs["I4"], inputs["I5"]
    pump_prev = state.get("pump", False)

    auto = bool((start or state.get("auto", False)) and not stop)
    sensor_bad = block(state, "t1", TON, 500)(high and not low)  # high on, low off
    fill_timeout = block(state, "t2", TON, 3000)(pump_prev)      # pump runs too long
    fault = block(state, "fault", SR)(S1=sensor_bad or fill_timeout, R=reset)

    pump = auto and bool(enable) and not fault and not high and (not low or pump_prev)
    state["auto"], state["pump"] = auto, pump
    return {"Q0": auto, "Q1": fault, "Q2": not low, "Q3": pump}
