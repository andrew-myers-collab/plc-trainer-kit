"""lab03 reference: seal-in start/stop."""


def scan(state, inputs):
    start, stop = inputs["I0"], inputs["I1"]
    run = bool((start or state.get("run", False)) and not stop)  # stop wins
    state["run"] = run
    return {"Q0": run, "Q3": run}  # Q0 run lamp, Q3 fan
