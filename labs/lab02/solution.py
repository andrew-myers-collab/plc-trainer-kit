"""lab02 reference: AND, OR, NOT."""


def scan(state, inputs):
    i0, i1, i2 = inputs["I0"], inputs["I1"], inputs["I2"]
    return {
        "Q0": bool(i0 and i1),               # AND: two contacts in series
        "Q1": bool(i0 or i1),                # OR: two contacts in parallel
        "Q2": bool((i0 or i1) and not i2),   # OR, then a NOT contact in series
    }
