"""lab09 reference: traffic light sequencer.

Selector I3 on: red 2000 ms, green 2000 ms, yellow 1000 ms, repeat.
Selector I3 off: red only.
"""
from plcsim import TON, block

RED, GREEN, YELLOW = 0, 1, 2


def scan(state, inputs):
    run = bool(inputs["I3"])
    step = state.get("step", RED)
    t_red = block(state, "t_red", TON, 2000)
    t_green = block(state, "t_green", TON, 2000)
    t_yellow = block(state, "t_yellow", TON, 1000)
    t_red(run and step == RED)
    t_green(run and step == GREEN)
    t_yellow(run and step == YELLOW)
    if not run:
        step = RED
    elif step == RED and t_red.Q:
        step = GREEN
    elif step == GREEN and t_green.Q:
        step = YELLOW
    elif step == YELLOW and t_yellow.Q:
        step = RED
    state["step"] = step
    return {"Q0": run and step == GREEN, "Q1": step == RED, "Q2": run and step == YELLOW}
