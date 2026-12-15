"""Small state-vector engines for the B92 and E91 educational simulations.

These functions calculate Born-rule probabilities; they are simulation engines,
not claims of hardware execution or loophole-free security.
"""
from __future__ import annotations
import math, random
import numpy as np

def b92_probabilities(bit: int):
    states = (np.array([1.0, 0.0]), np.array([0.5, math.sqrt(3)/2]))
    # USD POVM: conclusive outcomes identify the opposite state's null space.
    psi = states[bit]; other = states[1-bit]
    null = np.array([-other[1], other[0]])
    p_conclusive = float(abs(np.vdot(null, psi)) ** 2)
    return {"state_vector": psi.tolist(), "measurement_null_vector": null.tolist(), "conclusive_probability": p_conclusive}

def simulate_b92(n: int, seed: int = 7, channel_error: float = 0.0, detector_efficiency: float = 1.0):
    rng=random.Random(seed); rows=[]
    for i in range(int(n)):
        bit=rng.randrange(2); p=b92_probabilities(bit)["conclusive_probability"] * max(0.0,min(1.0,detector_efficiency))
        conclusive=rng.random()<p; value=bit if conclusive else None
        if conclusive and rng.random()<max(0.0,min(1.0,channel_error)): value ^= 1
        rows.append({"index":i,"alice_bit":bit,"state":b92_probabilities(bit)["state_vector"],"conclusive":conclusive,"bob_bit":value})
    return rows

def simulate_e91(n: int, seed: int = 7, channel_error: float = 0.0, detector_efficiency: float = 1.0):
    rng=random.Random(seed); rows=[]; angles_a=(0.0,math.pi/4); angles_b=(math.pi/8,-math.pi/8)
    for i in range(int(n)):
        a=rng.randrange(2); b=rng.randrange(2); detected=rng.random() < max(0.0,min(1.0,detector_efficiency)); alice=rng.randrange(2)
        p_same=math.cos(angles_a[a]-angles_b[b])**2
        bob=alice if rng.random()<p_same else 1-alice
        if rng.random()<max(0.0,min(1.0,channel_error)): bob^=1
        rows.append({"pair":i,"alice_setting":a,"bob_setting":b,"alice_outcome":alice,"bob_outcome":bob,"detected":detected,"p_same":p_same})
    return rows
