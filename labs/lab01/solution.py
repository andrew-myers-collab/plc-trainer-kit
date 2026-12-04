"""lab01 reference: contact and coil."""
from plcsim import NC, NO


def scan(state, inputs):
    i0 = inputs["I0"]
    return {
        "Q0": NO(i0),  # green lamp: normally open contact
        "Q1": NC(i0),  # red lamp: normally closed contact
    }
