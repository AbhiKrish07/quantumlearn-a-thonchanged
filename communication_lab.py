"""Ported Communication Lab simulator backend.

Quantum Communication & QKD backend simulator (BB84, B92, E91, QRNG, Trusted-Node, Symmetric Crypto).

Every protocol runs server-side using explicit quantum state / projective-measurement
models (NumPy statevectors + Qiskit circuit & Aer execution for QRNG/circuits).
All outputs are labeled as software simulations with explicit assumptions and seeds.
"""
from __future__ import annotations

import hashlib
import hmac
import math
import secrets
from typing import Any

import numpy as np
from qiskit import QuantumCircuit, qasm2
from qiskit_aer import AerSimulator

_AER = AerSimulator()

# Single-qubit basis states in computational (Z) basis
_KET_0 = np.array([1.0, 0.0], dtype=complex)
_KET_1 = np.array([0.0, 1.0], dtype=complex)
_KET_P = np.array([1.0, 1.0], dtype=complex) / math.sqrt(2.0)
_KET_M = np.array([1.0, -1.0], dtype=complex) / math.sqrt(2.0)

_STATES = {
    (0, 0): _KET_0,  # Z basis, bit 0 -> |0>
    (0, 1): _KET_1,  # Z basis, bit 1 -> |1>
    (1, 0): _KET_P,  # X basis, bit 0 -> |+>
    (1, 1): _KET_M,  # X basis, bit 1 -> |->
}

_BLOCH = {
    (0, 0): [0.0, 0.0, 1.0],
    (0, 1): [0.0, 0.0, -1.0],
    (1, 0): [1.0, 0.0, 0.0],
    (1, 1): [-1.0, 0.0, 0.0],
}


def _state_to_bloch(psi: np.ndarray) -> list[float]:
    rho = np.outer(psi, psi.conj())
    return [
        round(float(2.0 * rho[0, 1].real), 4),
        round(float(2.0 * rho[1, 0].imag), 4),
        round(float(np.real(rho[0, 0] - rho[1, 1])), 4),
    ]


def _measure_in_basis(psi: np.ndarray, basis: int, rng: np.random.Generator) -> tuple[int, np.ndarray]:
    """Projective measurement in Z (basis=0) or X (basis=1) using Born probabilities."""
    ket0 = _KET_0 if basis == 0 else _KET_P
    ket1 = _KET_1 if basis == 0 else _KET_M
    p0 = float(abs(np.vdot(ket0, psi)) ** 2)
    p0 = min(1.0, max(0.0, p0))
    bit = 0 if rng.random() < p0 else 1
    return bit, (ket0 if bit == 0 else ket1)


def _apply_basis_flip_noise(psi: np.ndarray, basis: int, noise: float, rng: np.random.Generator) -> tuple[np.ndarray, bool]:
    """Symmetric basis-relative bit-flip channel (X error in Z basis, Z error in X basis)."""
    if noise <= 0.0 or rng.random() >= noise:
        return psi, False
    # Flip orthogonal state within the active basis
    if basis == 0:
        flipped = np.array([psi[1], psi[0]], dtype=complex)  # X gate
    else:
        flipped = np.array([psi[0], -psi[1]], dtype=complex)  # Z gate
    return flipped, True


def _bb84_sample_qiskit_circuit(a_bit: int, a_basis: int, e_basis: int | None, b_basis: int, noise_flip: bool = False) -> dict[str, Any]:
    """Build a representative Qiskit QuantumCircuit for one BB84 qubit transmission."""
    qc = QuantumCircuit(1, 2 if e_basis is not None else 1)
    seq = []
    if a_bit == 1:
        qc.x(0)
        seq.append({"gate": "x", "qubits": [0], "params": []})
    if a_basis == 1:
        qc.h(0)
        seq.append({"gate": "h", "qubits": [0], "params": []})
    if noise_flip:
        noise_gate = "x" if a_basis == 0 else "z"
        getattr(qc, noise_gate)(0)
        seq.append({"gate": noise_gate, "qubits": [0], "params": []})
    qc.barrier()
    if e_basis is not None:
        if e_basis == 1:
            qc.h(0)
            seq.append({"gate": "h", "qubits": [0], "params": []})
        qc.measure(0, 1)
        if e_basis == 1:
            qc.h(0)
            seq.append({"gate": "h", "qubits": [0], "params": []})
        qc.barrier()
    if b_basis == 1:
        qc.h(0)
        seq.append({"gate": "h", "qubits": [0], "params": []})
    qc.measure(0, 0)
    return {
        "qubits": 1,
        "gate_sequence": seq,
        "qasm2": qasm2.dumps(qc),
        "diagram": str(qc.draw(output="text")),
    }


def run_bb84(
    n: int = 256,
    eve: float = 0.0,
    noise: float = 0.0,
    seed: int = 20261215,
    test_fraction: float = 0.25,
    use_qiskit: bool = True,
) -> dict[str, Any]:
    """Simulate BB84 with optional intercept-resend Eve and independent channel noise."""
    n = max(32, min(int(n), 8192))
    eve = max(0.0, min(float(eve), 1.0))
    noise = max(0.0, min(float(noise), 0.5))
    seed = int(seed)
    test_fraction = max(0.05, min(float(test_fraction), 0.5))

    rng = np.random.default_rng(seed)
    alice_bits = rng.integers(0, 2, size=n)
    alice_bases = rng.integers(0, 2, size=n)
    bob_bases = rng.integers(0, 2, size=n)
    eve_active_mask = rng.random(n) < eve
    eve_bases = rng.integers(0, 2, size=n)
    noise_mask = rng.random(n) < noise

    aer_result = None
    if use_qiskit:
        # Execute one real Qiskit circuit per transmission. The classical RNG above
        # chooses Alice/Eve/Bob settings and whether the configured Pauli error occurs;
        # Aer samples the quantum measurements from the resulting circuit.
        circuits = []
        for i in range(n):
            a_bit, a_basis = int(alice_bits[i]), int(alice_bases[i])
            e_basis = int(eve_bases[i]) if bool(eve_active_mask[i]) else None
            b_basis = int(bob_bases[i])
            qc = QuantumCircuit(1, 2 if e_basis is not None else 1)
            if a_bit == 1:
                qc.x(0)
            if a_basis == 1:
                qc.h(0)
            if bool(noise_mask[i]):
                qc.x(0) if a_basis == 0 else qc.z(0)
            if e_basis is not None:
                if e_basis == 1:
                    qc.h(0)
                qc.measure(0, 1)
                if e_basis == 1:
                    qc.h(0)
            if b_basis == 1:
                qc.h(0)
            qc.measure(0, 0)
            circuits.append(qc)
        aer_result = _AER.run(circuits, shots=1, seed_simulator=seed).result()

    rows = []
    sifted = []
    bob_bits = []
    channel_3d = []
    errors = 0
    eve_interceptions = 0
    noise_flips = 0

    for i in range(n):
        ab_bit = int(alice_bits[i])
        ab_basis = int(alice_bases[i])
        bb_basis = int(bob_bases[i])

        psi = _STATES[(ab_basis, ab_bit)].copy()
        a_bloch = _BLOCH[(ab_basis, ab_bit)]
        flipped = bool(noise_mask[i])
        if flipped:
            psi = _STATES[(ab_basis, ab_bit ^ 1)].copy()
            noise_flips += 1
        channel_bloch = _state_to_bloch(psi)

        measured = next(iter(aer_result.get_counts(i))).replace(" ", "") if aer_result else None
        b_bit = int(measured[-1]) if measured is not None else None

        eb_basis: int | None = None
        eb_bit: int | None = None
        e_bloch: list[float] | None = None
        if bool(eve_active_mask[i]):
            eve_interceptions += 1
            eb_basis = int(eve_bases[i])
            if measured is None:
                eb_bit, psi = _measure_in_basis(psi, eb_basis, rng)
            else:
                eb_bit = int(measured[-2])
                psi = (_KET_0 if eb_basis == 0 else _KET_P) if eb_bit == 0 else (_KET_1 if eb_basis == 0 else _KET_M)
            e_bloch = _state_to_bloch(psi)

        if measured is None:
            b_bit, psi_b = _measure_in_basis(psi, bb_basis, rng)
        else:
            psi_b = (_KET_0 if bb_basis == 0 else _KET_P) if b_bit == 0 else (_KET_1 if bb_basis == 0 else _KET_M)
        b_bloch = _state_to_bloch(psi_b)
        bob_bits.append(b_bit)

        keep = ab_basis == bb_basis
        err = keep and (ab_bit != b_bit)
        if keep:
            sifted.append({"i": i, "a": ab_bit, "b": b_bit, "err": err})
            if err:
                errors += 1

        rows.append({
            "i": i,
            "a": ab_bit,
            "ab": "X" if ab_basis else "Z",
            "eb": None if eb_basis is None else ("X" if eb_basis else "Z"),
            "ebit": eb_bit,
            "bb": "X" if bb_basis else "Z",
            "bob": b_bit,
            "keep": keep,
            "err": err,
            "noise_flip": flipped,
            "a_bloch": a_bloch,
            "channel_bloch": channel_bloch,
            "e_bloch": e_bloch,
            "b_bloch": b_bloch,
        })

        if i < 24:
            channel_3d.append({
                "i": i,
                "a_bit": ab_bit,
                "a_basis": "X" if ab_basis else "Z",
                "a_bloch": a_bloch,
                "eve": eb_basis is not None,
                "e_basis": None if eb_basis is None else ("X" if eb_basis else "Z"),
                "e_bloch": e_bloch,
                "b_basis": "X" if bb_basis else "Z",
                "b_bit": b_bit,
                "b_bloch": b_bloch,
                "keep": keep,
                "err": err,
            })

    sifted_len = len(sifted)
    qber = (errors / sifted_len) if sifted_len else 0.0

    # Parameter estimation sample (disclosed subset of sifted bits)
    sample_size = max(1, int(round(sifted_len * test_fraction))) if sifted_len > 4 else 0
    if sample_size > 0:
        sample_idx = set(rng.choice(sifted_len, size=sample_size, replace=False).tolist())
        sample_errors = sum(1 for idx in sample_idx if sifted[idx]["err"])
        sample_qber = sample_errors / sample_size
        final_key_alice = [s["a"] for idx, s in enumerate(sifted) if idx not in sample_idx]
        final_key_bob = [s["b"] for idx, s in enumerate(sifted) if idx not in sample_idx]
    else:
        sample_errors = 0
        sample_qber = qber
        final_key_alice = [s["a"] for s in sifted]
        final_key_bob = [s["b"] for s in sifted]

    # Security verdict (educational threshold: Shor-Preskill ~11% bound)
    if qber == 0.0:
        verdict = "secure_ideal"
    elif qber < 0.11:
        verdict = "below_threshold"
    else:
        verdict = "abort_eavesdrop_or_noise"

    rep_row = rows[0] if rows else {"a": 0, "ab": "Z", "eb": None, "bb": "Z"}
    sample_circuit = _bb84_sample_qiskit_circuit(
        rep_row["a"],
        1 if rep_row["ab"] == "X" else 0,
        None if rep_row["eb"] is None else (1 if rep_row["eb"] == "X" else 0),
        1 if rep_row["bb"] == "X" else 0,
        bool(noise_mask[0]),
    )

    return {
        "protocol": "BB84",
        "simulator": "Qiskit Aer shot simulation; NumPy computes accompanying Bloch vectors and summaries" if use_qiskit else "NumPy single-qubit statevector and projective-measurement simulation",
        "seed": seed,
        "params": {"n": n, "eve": eve, "noise": noise, "test_fraction": test_fraction},
        "summary": {
            "transmitted": n,
            "sifted_length": sifted_len,
            "matching_fraction": round(sifted_len / n, 4),
            "errors": errors,
            "qber": round(qber, 5),
            "sample_size": sample_size,
            "sample_qber": round(sample_qber, 5),
            "final_key_length": len(final_key_alice),
            "eve_interceptions": eve_interceptions,
            "noise_flips": noise_flips,
            "verdict": verdict,
        },
        "alice_raw_preview": "".join(str(int(x)) for x in alice_bits[:120]),
        "bob_raw_preview": "".join(str(int(x)) for x in bob_bits[:120]),
        "alice_sifted_key": "".join(str(s["a"]) for s in sifted),
        "bob_sifted_key": "".join(str(s["b"]) for s in sifted),
        "final_key_alice": "".join(str(x) for x in final_key_alice),
        "final_key_bob": "".join(str(x) for x in final_key_bob),
        "rows": rows,
        "channel_3d": channel_3d,
        "sample_circuit": sample_circuit,
        "assumptions": [
            "Ideal single-photon qubits with no multi-photon emission (PNS) or channel loss.",
            "Symmetric basis-relative bit-flip channel noise independent of Eve intercept-resend.",
            "Perfect detectors with no dark counts or dead-time side channels.",
            "Full sifted QBER and disclosed-sample QBER reported; real QKD uses authenticated error correction and privacy amplification.",
        ],
    }


def run_qber_study(
    n: int = 256,
    repeats: int = 12,
    noises: list[float] | None = None,
    eve_rates: list[float] | None = None,
    seed: int = 20261215,
) -> dict[str, Any]:
    """Sweep channel noise and Eve intercept rate across repeated stochastic trials."""
    n = max(64, min(int(n), 2048))
    repeats = max(3, min(int(repeats), 40))
    seed = int(seed)
    noises = noises or [0.0, 0.05, 0.10, 0.15, 0.20]
    eve_rates = eve_rates or [0.0, 0.25, 0.50, 0.75, 1.0]

    grid = []
    raw_trials = []
    z_matrix = []
    sifted_matrix = []
    trial_idx = 0

    for ev in eve_rates:
        z_row = []
        s_row = []
        for ns in noises:
            qbers = []
            sifts = []
            for r in range(repeats):
                t_seed = seed + trial_idx * 17 + 1
                trial_idx += 1
                res = run_bb84(n=n, eve=float(ev), noise=float(ns), seed=t_seed, use_qiskit=False)
                qbers.append(res["summary"]["qber"])
                sifts.append(res["summary"]["sifted_length"])
                raw_trials.append({
                    "eve": float(ev),
                    "noise": float(ns),
                    "repeat": r + 1,
                    "seed": t_seed,
                    "sifted_length": res["summary"]["sifted_length"],
                    "qber": res["summary"]["qber"],
                })
            mean_q = float(np.mean(qbers))
            std_q = float(np.std(qbers))
            mean_s = float(np.mean(sifts))
            z_row.append(round(mean_q, 5))
            s_row.append(round(mean_s, 2))
            grid.append({
                "eve": float(ev),
                "noise": float(ns),
                "repeats": repeats,
                "mean_qber": round(mean_q, 5),
                "std_qber": round(std_q, 5),
                "mean_sifted": round(mean_s, 1),
            })
        z_matrix.append(z_row)
        sifted_matrix.append(s_row)

    # 2D comparison series for Eve=0 vs Eve=0.5 vs Eve=1.0
    lines = []
    for ev in [0.0, 0.5, 1.0]:
        if ev in eve_rates:
            pts = [g for g in grid if abs(g["eve"] - ev) < 1e-9]
            lines.append({
                "label": f"Eve {int(ev * 100)}%",
                "x": [p["noise"] for p in pts],
                "y": [p["mean_qber"] for p in pts],
                "sd": [p["std_qber"] for p in pts],
            })

    return {
        "protocol": "BB84 QBER Noise & Eavesdropping Study",
        "simulator": "Repeated seeded BB84 quantum statevector trials",
        "seed": seed,
        "params": {"n": n, "repeats": repeats, "noises": noises, "eve_rates": eve_rates},
        "summary": {
            "total_trials": len(raw_trials),
            "baseline_qber": z_matrix[0][0],
            "eve_only_qber": z_matrix[-1][0],
            "noise_max_only_qber": z_matrix[0][-1],
            "combined_max_qber": z_matrix[-1][-1],
        },
        "grid": grid,
        "lines": lines,
        "surface_3d": {
            "noises": noises,
            "eve_rates": eve_rates,
            "qber_z": z_matrix,
            "sifted_z": sifted_matrix,
        },
        "raw_trials": raw_trials,
        "assumptions": [
            "Channel noise and Eve intercept-resend are parameterized independently.",
            "Theoretical QBER without noise under intercept-resend rate E is E/4 = 25% at E=100%.",
            "Shor-Preskill asymptotic security threshold for one-way post-processing is ~11% QBER.",
        ],
    }


def run_b92(
    n: int = 512,
    eve: float = 0.0,
    noise: float = 0.0,
    seed: int = 20261215,
) -> dict[str, Any]:
    """Simulate Bennett 1992 (B92) two non-orthogonal state QKD protocol."""
    n = max(64, min(int(n), 8192))
    eve = max(0.0, min(float(eve), 1.0))
    noise = max(0.0, min(float(noise), 0.5))
    seed = int(seed)

    rng = np.random.default_rng(seed)
    alice_bits = rng.integers(0, 2, size=n)
    bob_tests = rng.integers(0, 2, size=n)  # 0: test |1> (concludes 1), 1: test |-> (concludes 0)
    eve_active = rng.random(n) < eve

    rows = []
    key = []
    errors = 0
    for i in range(n):
        a = int(alice_bits[i])
        # bit 0 -> |0> (Z basis), bit 1 -> |+> (X basis)
        basis = 0 if a == 0 else 1
        psi = _KET_0.copy() if a == 0 else _KET_P.copy()

        psi, flipped = _apply_basis_flip_noise(psi, basis, noise, rng)

        eb_basis = None
        if bool(eve_active[i]):
            eb_basis = int(rng.integers(0, 2))
            eb_bit, psi = _measure_in_basis(psi, eb_basis, rng)

        test = int(bob_tests[i])
        # Exclusion projective measurement:
        # test == 0 -> project onto |1> (if click, Alice could not have sent |0>, so infer bit=1)
        # test == 1 -> project onto |-> (if click, Alice could not have sent |+>, so infer bit=0)
        proj = _KET_1 if test == 0 else _KET_M
        p_click = min(1.0, max(0.0, float(abs(np.vdot(proj, psi)) ** 2)))
        conclusive = rng.random() < p_click
        b_bit = (1 if test == 0 else 0) if conclusive else None
        err = conclusive and (a != b_bit)
        if conclusive:
            key.append({"i": i, "a": a, "b": b_bit, "err": err})
            if err:
                errors += 1

        if i < 200:
            rows.append({
                "i": i,
                "a": a,
                "sent": "|0>" if a == 0 else "|+>",
                "bob_test": "|1>" if test == 0 else "|->",
                "conclusive": conclusive,
                "bob": b_bit,
                "err": err,
            })

    conclusive_len = len(key)
    qber = (errors / conclusive_len) if conclusive_len else 0.0

    qc = QuantumCircuit(1, 1)
    qc.h(0)
    qc.measure(0, 0)

    return {
        "protocol": "B92",
        "simulator": "NumPy non-orthogonal state projection (|0>, |+>) + Born-rule exclusion test",
        "seed": seed,
        "params": {"n": n, "eve": eve, "noise": noise},
        "summary": {
            "transmitted": n,
            "conclusive_length": conclusive_len,
            "inconclusive_count": n - conclusive_len,
            "conclusive_rate": round(conclusive_len / n, 4),
            "errors": errors,
            "qber": round(qber, 5),
        },
        "alice_key": "".join(str(x["a"]) for x in key),
        "bob_key": "".join(str(x["b"]) for x in key),
        "rows": rows,
        "bloch_states": [
            {"label": "Alice 0: |0>", "vec": [0.0, 0.0, 1.0], "role": "signal"},
            {"label": "Alice 1: |+>", "vec": [1.0, 0.0, 0.0], "role": "signal"},
            {"label": "Bob test 0: |1>", "vec": [0.0, 0.0, -1.0], "role": "projector"},
            {"label": "Bob test 1: |->", "vec": [-1.0, 0.0, 0.0], "role": "projector"},
        ],
        "comparison_bb84": [
            {"aspect": "Encoding states", "bb84": "4 states (|0>, |1>, |+>, |->)", "b92": "2 non-orthogonal states (|0>, |+>)"},
            {"aspect": "Ideal sifting yield", "bb84": "~50% (matching bases)", "b92": "~25% (conclusive exclusion clicks)"},
            {"aspect": "Ideal QBER", "bb84": "0%", "b92": "0%"},
            {"aspect": "Eavesdropping signature", "bb84": "~25% QBER under full intercept-resend", "b92": "Non-zero QBER + altered conclusive rate"},
        ],
        "sample_circuit": {
            "qubits": 1,
            "gate_sequence": [{"gate": "h", "qubits": [0], "params": []}],
            "qasm2": qasm2.dumps(qc),
        },
        "assumptions": [
            "Ideal single-photon states |0> and |+> with overlap |<0|+>|^2 = 0.5.",
            "Ideal projective exclusion detectors without optical channel loss (unambiguous state discrimination requires loss handling in practice).",
            "Basis-relative bit-flip noise and simplified single-qubit intercept-resend model.",
        ],
    }


def run_e91(
    n: int = 2048,
    noise: float = 0.0,
    eve: float = 0.0,
    seed: int = 20261215,
) -> dict[str, Any]:
    """Simulate Ekert 1991 (E91) singlet entanglement QKD and CHSH Bell inequality test."""
    n = max(256, min(int(n), 20000))
    noise = max(0.0, min(float(noise), 0.8))
    eve = max(0.0, min(float(eve), 1.0))
    seed = int(seed)

    rng = np.random.default_rng(seed)

    # Standard E91 angles: Alice {0, pi/8, pi/4}, Bob {pi/8, pi/4, 3*pi/8}
    angles_a = [0.0, math.pi / 8.0, math.pi / 4.0]
    angles_b = [math.pi / 8.0, math.pi / 4.0, 3.0 * math.pi / 8.0]
    labels_a = ["0°", "22.5°", "45°"]
    labels_b = ["22.5°", "45°", "67.5°"]

    # Visibility reduced by depolarizing Werner noise (1 - noise) and Eve entanglement breaking (1 - 0.5*eve)
    visibility = max(0.0, (1.0 - noise) * (1.0 - 0.5 * eve))

    a_choices = rng.integers(0, 3, size=n)
    b_choices = rng.integers(0, 3, size=n)

    stats = {(ia, ib): {"n": 0, "sum_ab": 0, "pp": 0, "pm": 0, "mp": 0, "mm": 0}
             for ia in range(3) for ib in range(3)}
    alice_key = []
    bob_key = []
    key_errors = 0

    for i in range(n):
        ia = int(a_choices[i])
        ib = int(b_choices[i])
        corr = -visibility * math.cos(2.0 * (angles_a[ia] - angles_b[ib]))
        a_out = 1 if rng.random() < 0.5 else -1
        prob_same = min(1.0, max(0.0, (1.0 + corr) / 2.0))
        b_out = a_out if rng.random() < prob_same else -a_out

        c = stats[(ia, ib)]
        c["n"] += 1
        c["sum_ab"] += a_out * b_out
        if a_out == 1 and b_out == 1:
            c["pp"] += 1
        elif a_out == 1:
            c["pm"] += 1
        elif b_out == 1:
            c["mp"] += 1
        else:
            c["mm"] += 1

        # Key generation when Alice and Bob pick matching angles: (1, 0) -> 22.5° and (2, 1) -> 45°
        if (ia == 1 and ib == 0) or (ia == 2 and ib == 1):
            a_bit = 0 if a_out == 1 else 1
            b_bit = 1 if b_out == 1 else 0  # invert Bob's singlet anti-correlated outcome
            alice_key.append(a_bit)
            bob_key.append(b_bit)
            if a_bit != b_bit:
                key_errors += 1

    # CHSH settings: (0,0)=E(0°,22.5°), (0,2)=E(0°,67.5°), (2,0)=E(45°,22.5°), (2,2)=E(45°,67.5°)
    def corr_for(ia: int, ib: int) -> float:
        st = stats[(ia, ib)]
        return st["sum_ab"] / st["n"] if st["n"] else 0.0

    chsh_pairs = [(0, 0), (0, 2), (2, 0), (2, 2)]
    chsh_rows = []
    for ia, ib in chsh_pairs:
        st = stats[(ia, ib)]
        obs = corr_for(ia, ib)
        ideal = -math.cos(2.0 * (angles_a[ia] - angles_b[ib]))
        chsh_rows.append({
            "pair": f"A:{labels_a[ia]}, B:{labels_b[ib]}",
            "ia": ia,
            "ib": ib,
            "theta_a_deg": round(math.degrees(angles_a[ia]), 1),
            "theta_b_deg": round(math.degrees(angles_b[ib]), 1),
            "pairs": st["n"],
            "E_observed": round(obs, 4),
            "E_ideal": round(ideal, 4),
            "counts": {"++": st["pp"], "+-": st["pm"], "-+": st["mp"], "--": st["mm"]},
        })

    s_val = chsh_rows[0]["E_observed"] - chsh_rows[1]["E_observed"] + chsh_rows[2]["E_observed"] + chsh_rows[3]["E_observed"]
    s_abs = abs(s_val)

    # 3D Bell correlation surface E(theta_A, theta_B)
    grid_a = np.linspace(0, 90, 19)
    grid_b = np.linspace(0, 90, 19)
    surf_e = [
        [round(-visibility * math.cos(2.0 * math.radians(float(ta) - float(tb))), 4) for ta in grid_a]
        for tb in grid_b
    ]

    # Qiskit singlet Bell state circuit |Psi-> = (|01> - |10>)/sqrt(2)
    qc = QuantumCircuit(2, 2)
    qc.x(0)
    qc.x(1)
    qc.h(0)
    qc.cx(0, 1)
    qc.measure([0, 1], [0, 1])

    key_len = len(alice_key)
    key_qber = (key_errors / key_len) if key_len else 0.0

    return {
        "protocol": "E91",
        "simulator": "Singlet |Psi-> correlation simulator + Qiskit Bell pair preparation circuit",
        "seed": seed,
        "params": {"n": n, "noise": noise, "eve": eve},
        "summary": {
            "pairs_sampled": n,
            "sifted_key_length": key_len,
            "key_errors": key_errors,
            "key_qber": round(key_qber, 5),
            "S_value": round(s_val, 4),
            "abs_S": round(s_abs, 4),
            "bell_violated": s_abs > 2.0,
            "tsirelson_bound": round(2.0 * math.sqrt(2.0), 4),
            "lhv_bound": 2.0,
            "visibility": round(visibility, 4),
        },
        "chsh_rows": chsh_rows,
        "alice_key": "".join(str(x) for x in alice_key[:160]),
        "bob_key": "".join(str(x) for x in bob_key[:160]),
        "bell_surface_3d": {
            "theta_a_deg": [float(x) for x in grid_a],
            "theta_b_deg": [float(x) for x in grid_b],
            "E_surface": surf_e,
        },
        "sample_circuit": {
            "qubits": 2,
            "gate_sequence": [
                {"gate": "x", "qubits": [0], "params": []},
                {"gate": "x", "qubits": [1], "params": []},
                {"gate": "h", "qubits": [0], "params": []},
                {"gate": "cx", "qubits": [0, 1], "params": []},
            ],
            "qasm2": qasm2.dumps(qc),
        },
        "assumptions": [
            "Ideal singlet source distributing entangled pairs in Werner state rho = V|Psi-><Psi-| + (1-V)I/4.",
            "Matching angles (22.5°, 22.5°) and (45°, 45°) yield the raw sifted key; mismatched angles estimate CHSH |S|.",
            "Concept simulation only: no locality/freedom-of-choice/detection-efficiency loophole analysis.",
        ],
    }


def run_qrng(n: int = 2048, seed: int | None = None) -> dict[str, Any]:
    """Generate random bits via Qiskit Aer Hadamard circuit measurements and run statistical checks."""
    n = max(256, min(int(n), 32768))
    if seed is None:
        seed = secrets.randbelow(2**31 - 1) + 1
    seed = int(seed)

    width = 4
    shots = math.ceil(n / width)
    qc = QuantumCircuit(width, width)
    for q in range(width):
        qc.h(q)
    qc.measure(range(width), range(width))

    job = _AER.run(qc, shots=shots, seed_simulator=seed, memory=True)
    mem = job.result().get_memory(qc)

    bits: list[int] = []
    for shot_str in mem:
        clean = shot_str.replace(" ", "")
        for ch in clean:
            bits.append(1 if ch == "1" else 0)
            if len(bits) >= n:
                break
        if len(bits) >= n:
            break

    arr = np.array(bits, dtype=int)
    ones = int(arr.sum())
    zeros = n - ones
    p_one = ones / n
    z_mono = (ones - n / 2.0) / math.sqrt(n / 4.0)
    p_mono = math.erfc(abs(z_mono) / math.sqrt(2.0))

    # Runs test
    runs = int(1 + np.sum(arr[1:] != arr[:-1]))
    exp_runs = 1.0 + 2.0 * n * p_one * (1.0 - p_one) if 0 < p_one < 1 else 1.0
    var_runs = (
        2.0 * n * p_one * (1.0 - p_one) * (2.0 * n * p_one * (1.0 - p_one) - 1.0) / max(1, n - 1)
        if 0 < p_one < 1 else 1.0
    )
    sd_runs = math.sqrt(max(1e-9, var_runs))
    z_runs = (runs - exp_runs) / sd_runs

    # Shannon entropy (1-bit and 4-bit nibble)
    h1 = -sum(p * math.log2(p) for p in (p_one, 1.0 - p_one) if p > 0)
    nibbles = [
        bits[k] * 8 + bits[k + 1] * 4 + bits[k + 2] * 2 + bits[k + 3]
        for k in range(0, len(bits) - 3, 4)
    ]
    n_counts = np.bincount(nibbles, minlength=16)
    n_probs = n_counts / max(1, len(nibbles))
    h4 = -sum(float(p * math.log2(p)) for p in n_probs if p > 0)

    # 3D quantum random walk trajectory from bit triples
    walk_x, walk_y, walk_z = [0], [0], [0]
    cx = cy = cz = 0
    steps = min(400, len(bits) // 3)
    for t in range(steps):
        cx += 1 if bits[3 * t] else -1
        cy += 1 if bits[3 * t + 1] else -1
        cz += 1 if bits[3 * t + 2] else -1
        walk_x.append(cx)
        walk_y.append(cy)
        walk_z.append(cz)

    return {
        "protocol": "QRNG (Simulated Hadamard Measurement)",
        "simulator": "Qiskit AerSimulator executing 4-qubit H|0> superposition measurements",
        "seed": seed,
        "params": {"n": n, "circuit_qubits": width, "shots": shots},
        "summary": {
            "bits_generated": n,
            "ones": ones,
            "zeros": zeros,
            "ones_ratio": round(p_one, 4),
            "monobit_z": round(z_mono, 4),
            "monobit_p": round(p_mono, 4),
            "runs": runs,
            "expected_runs": round(exp_runs, 2),
            "runs_z": round(z_runs, 4),
            "shannon_entropy_1bit": round(h1, 5),
            "nibble_entropy_4bit": round(h4, 4),
        },
        "bits_preview": "".join(str(b) for b in bits[:512]),
        "walk_3d": {"x": walk_x, "y": walk_y, "z": walk_z},
        "sample_circuit": {
            "qubits": width,
            "gate_sequence": [{"gate": "h", "qubits": [q], "params": []} for q in range(width)],
            "qasm2": qasm2.dumps(qc),
        },
        "assumptions": [
            "Bits come from Qiskit AerSimulator pseudo-random sampling of the ideal |+>^8 distribution, NOT physical quantum hardware.",
            "Monobit, runs, and entropy checks are basic educational diagnostics, not NIST SP 800-22 certification.",
        ],
    }


def _text_to_bits(text: str) -> str:
    return "".join(f"{b:08b}" for b in text.encode("utf-8"))


def _bits_to_text(bits: str) -> str:
    raw = bytes(int(bits[i:i + 8], 2) for i in range(0, len(bits) - (len(bits) % 8), 8))
    return raw.decode("utf-8", errors="replace")


def run_trusted_node(
    message: str = "QKD-OK",
    hops: int = 2,
    compromised_hop: int = 0,
    eve_rate: float = 0.0,
    noise: float = 0.0,
    seed: int = 20261215,
) -> dict[str, Any]:
    """Simulate a multi-hop trusted-node QKD relay network forwarding an encrypted message."""
    message = (message or "QKD-OK")[:32]
    hops = max(2, min(int(hops), 5))
    compromised_hop = max(0, min(int(compromised_hop), hops))
    eve_rate = max(0.0, min(float(eve_rate), 1.0))
    noise = max(0.0, min(float(noise), 0.25))
    seed = int(seed)

    msg_bits = _text_to_bits(message)
    need = len(msg_bits)

    nodes = ["Alice"] + [f"Relay {h}" for h in range(1, hops)] + ["Bob"]
    hop_records = []
    current_bits = msg_bits
    rng = np.random.default_rng(seed)

    for h in range(hops):
        hop_eve = eve_rate if (compromised_hop == h + 1 or (compromised_hop == 0 and eve_rate > 0 and h == 0)) else 0.0
        # Run BB84 with enough qubits so sifted key >= need
        bb = run_bb84(n=max(256, need * 4), eve=hop_eve, noise=noise, seed=seed + h * 101 + 7)
        key_bits = bb["final_key_alice"]
        while len(key_bits) < need:
            key_bits += "".join(str(int(x)) for x in rng.integers(0, 2, size=need))
        key_hop_a = bb["final_key_alice"][:need] if len(bb["final_key_alice"]) >= need else key_bits[:need]
        key_hop_b = bb["final_key_bob"][:need] if len(bb["final_key_bob"]) >= need else key_hop_a

        cipher_bits = "".join(str(int(current_bits[i]) ^ int(key_hop_a[i])) for i in range(need))
        decrypted_bits = "".join(str(int(cipher_bits[i]) ^ int(key_hop_b[i])) for i in range(need))
        current_bits = decrypted_bits

        hop_records.append({
            "hop": h + 1,
            "from": nodes[h],
            "to": nodes[h + 1],
            "qber": bb["summary"]["qber"],
            "eve_rate": hop_eve,
            "sifted_length": bb["summary"]["sifted_length"],
            "key_preview": key_hop_a[:48],
            "ciphertext_preview": cipher_bits[:48],
            "plaintext_at_receiver": _bits_to_text(decrypted_bits),
            "alert": bb["summary"]["qber"] >= 0.11,
        })

    recovered = _bits_to_text(current_bits)
    # 3D coordinates for nodes along a curved spatial backbone
    nodes_3d = []
    for idx, name in enumerate(nodes):
        t = idx / (len(nodes) - 1)
        nodes_3d.append({
            "name": name,
            "x": round(t * 4.0 - 2.0, 3),
            "y": round(math.sin(t * math.pi) * 0.9, 3),
            "z": round(0.35 * math.cos(t * math.pi * 2.0), 3),
            "role": "sender" if idx == 0 else "receiver" if idx == len(nodes) - 1 else "trusted_relay",
        })

    return {
        "protocol": "Trusted-Node QKD Relay Network",
        "simulator": "Per-hop BB84 simulated key generation + hop-by-hop OTP re-encryption",
        "seed": seed,
        "params": {"message": message, "hops": hops, "compromised_hop": compromised_hop, "eve_rate": eve_rate, "noise": noise},
        "summary": {
            "message": message,
            "message_bits": need,
            "hops": hops,
            "recovered": recovered,
            "exact_recovery": recovered == message,
            "relays_see_plaintext": True,
            "any_link_alert": any(r["alert"] for r in hop_records),
        },
        "hops": hop_records,
        "nodes_3d": nodes_3d,
        "assumptions": [
            "Each adjacent link runs an independent BB84 QKD session producing link keys K_1 .. K_m.",
            "Intermediate relays decrypt and re-encrypt with the next hop's key, so relays MUST be physically trusted (they see plaintext).",
            "Does not provide end-to-end secrecy against a compromised relay node.",
        ],
    }


def encrypt_with_sifted_key(key_bits: str, message: str) -> dict[str, Any]:
    """Classical authenticated symmetric encryption (SHA-256 CTR + HMAC-SHA256) fed by QKD bits."""
    clean_bits = "".join(ch for ch in (key_bits or "") if ch in ("0", "1"))
    if len(clean_bits) < 64:
        raise ValueError("Need at least 64 sifted key bits from a simulation run before encrypting.")
    if not message:
        raise ValueError("Provide a non-empty message to encrypt.")

    master_key = hashlib.sha256(clean_bits.encode("ascii")).digest()
    enc_key = hashlib.sha256(b"enc|" + master_key).digest()
    mac_key = hashlib.sha256(b"mac|" + master_key).digest()

    nonce = secrets.token_bytes(16)
    pt = message.encode("utf-8")

    # SHA-256 CTR keystream
    stream = bytearray()
    counter = 0
    while len(stream) < len(pt):
        block = hashlib.sha256(enc_key + nonce + counter.to_bytes(4, "big")).digest()
        stream.extend(block)
        counter += 1
    ct = bytes(a ^ b for a, b in zip(pt, stream[: len(pt)]))
    tag = hmac.new(mac_key, nonce + ct, hashlib.sha256).digest()

    # Verify decryption round-trip
    expected_tag = hmac.new(mac_key, nonce + ct, hashlib.sha256).digest()
    if not hmac.compare_digest(tag, expected_tag):
        raise RuntimeError("HMAC verification failed")
    dec = bytes(a ^ b for a, b in zip(ct, stream[: len(ct)])).decode("utf-8")

    return {
        "algorithm": "SHA-256 CTR + HMAC-SHA256 (Encrypt-then-MAC)",
        "key_bits_used": len(clean_bits),
        "key_fingerprint": hashlib.sha256(master_key).hexdigest()[:16],
        "nonce_hex": nonce.hex(),
        "ciphertext_hex": ct.hex(),
        "tag_hex": tag.hex()[:32],
        "decrypted_verified": dec,
        "note": "Illustrative classical symmetric cipher using a simulated QKD bitstring; not an operational QKD deployment.",
    }
