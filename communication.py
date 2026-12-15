"""QKD API layer. All physics lives in qkd_core (BB84, B92, E91, QRNG, QBER study, Cascade, Toeplitz privacy amplification, AES-GCM).
This module keeps the stable result schema the UI/API/tests use and adds the network, comparison and showcase workflows.
Every result is labelled a software simulation; no hardware is used or claimed."""
from __future__ import annotations
import hashlib, heapq, os, time
from typing import Any, Dict, Optional
import numpy as np
import qkd_core as K

BB84_ABORT_QBER = K.QBER_ABORT
_clamp = lambda v, lo, hi: max(lo, min(float(v), hi))

# ------------------------------------------------------------------ learning modules (objective, prerequisites, outcomes, sample IO, questions)
def module_catalog() -> list:
    return [
        dict(id="01-bb84", title="BB84 simulation", mode="software simulation (exact state-vector model)", objective="Follow every qubit from Alice's preparation through the channel to Bob's measurement, sift by matching bases and distil a key.",
             prerequisites=["Qubit, superposition, measurement in the Z and X bases", "Binary entropy (optional)"], outcomes=["Explain why mismatched bases are discarded (about half of all qubits)", "Read QBER as the error rate of a disclosed sample", "Describe error correction and privacy amplification"],
             sample_input=dict(mode="bb84", transmissions=2048, channel_error=0, eve_probability=0, seed=7), sample_output="sifted ≈ 1024, QBER 0, key retained, ~430 secret bits after Cascade + Toeplitz hashing",
             observation_questions=["How many qubits survive sifting, and why about half?", "What happens to the key length when you raise the noise to 5%?", "Why is part of the sifted key revealed publicly and then thrown away?"],
             interpretation="QBER near 0 with a small confidence interval means the retained key is usable. The key length reported is already reduced by the error-correction leak and a finite-size safety margin."),
        dict(id="02-eve-qber", title="Eavesdropping and QBER", mode="software simulation (Monte Carlo, repeated trials)", objective="Show how intercept-resend disturbs the qubits and how that appears statistically as QBER, compared with a no-Eve baseline and with channel noise.",
             prerequisites=["Module 01"], outcomes=["Predict QBER = 25% × interception fraction", "Explain why noise and Eve cannot be told apart by QBER alone", "Use a calibrated baseline and per-basis QBER as extra evidence"],
             sample_input=dict(mode="sweep", transmissions=2000, trials=100, seed=7), sample_output="Eve 100%: mean QBER ≈ 25%, abort rate 100%; noise 5%: ≈ 3.3% (depolarizing), abort rate 0%",
             observation_questions=["At what interception fraction does the key start to be rejected?", "Which noise setting gives the same QBER as a 40% Eve?", "Why does asymmetric bit-flip noise show different Z and X QBER but Eve does not?"],
             interpretation="Alice and Bob attribute every error to Eve (worst case). Noise only costs key rate. A trusted calibration lets them test for an excess error rate."),
        dict(id="03-b92-e91-qrng", title="B92, E91 and QRNG", mode="software simulation", objective="Compare the two-state B92 and the entanglement-based E91 with BB84, and run a quantum random-bit generator through the NIST statistical tests.",
             prerequisites=["Module 01", "Bell states and the CHSH inequality (for E91)"], outcomes=["Explain B92's 25% conclusive rate", "Read CHSH |S| > 2 as an entanglement witness and |S| ≤ 2√2 as the quantum limit", "Interpret NIST p-values and the pass-proportion test, including failures on defective sources"],
             sample_input=dict(mode="e91", transmissions=6000, seed=7), sample_output="E91: |S| ≈ 2.8 (limit 2.83), key QBER 0; with full Eve |S| ≈ 1.4 and the key is rejected",
             observation_questions=["Why can S not exceed 2.83?", "What does Eve do to the Bell test?", "Which NIST tests catch a source that is 55% ones?"],
             interpretation="E91 security rests on the Bell test; a loophole-free test is not claimed. Passing NIST tests does not certify randomness, failing them proves a defect."),
        dict(id="04-secure-comms", title="Secure communication and trusted-node network", mode="software simulation", objective="Use the distilled key in a real symmetric cipher and forward a session key across trusted relays, rejecting compromised links.",
             prerequisites=["Module 01", "AES-GCM and one-time-pad ideas"], outcomes=["Describe HKDF + AES-256-GCM keyed by a QKD key", "Explain why relays must be trusted", "Show a route aborted or re-routed when a link fails its QBER gate"],
             sample_input=dict(mode="network", nodes=3, transmissions=3000, message="Quantum research confirmed", seed=7), sample_output="2 links SECURE; session key wrapped hop by hop; Bob decrypts the AES-GCM message; tampering is rejected",
             observation_questions=["Which parties see the session key?", "What happens when only one link is attacked?", "How many key bits does each link consume?"],
             interpretation="Trusted-node QKD protects links, not the end-to-end path against a corrupt relay. The authenticated classical channel is assumed.")]

def _strip(r: dict) -> dict: return K.strip_secret(r)

# ------------------------------------------------------------------ BB84
def run_bb84(*, transmissions: int = 256, channel_error: float = 0.0, eve_probability: float = 0.0, seed: Optional[int] = 7, test_fraction: float = 0.25,
             message: Optional[str] = None, loss_db: float = 0.0, detector_efficiency: float = 1.0, dark_count_rate: float = 0.0, noise_model: str = "depolarizing", readout_error: float = 0.0) -> Dict[str, Any]:
    n = int(max(1, min(int(transmissions), 20000)))
    r = K.bb84_run(n, eve=_clamp(eve_probability, 0, 1), noise=_clamp(channel_error, 0, .75), noise_model=noise_model, loss_db=_clamp(loss_db, 0, 60), detector_efficiency=_clamp(detector_efficiency, 0, 1),
                   dark_count=_clamp(dark_count_rate, 0, 1), readout_error=_clamp(readout_error, 0, .5), test_fraction=test_fraction, seed=seed, message=message)
    r = _strip(r); st = r["stats"]; pp = r["postprocessing"] or {}
    st.update(received=st["detected"], mismatches=pp.get("errors_before", 0), observed_error_rate=st["qber"], abort_threshold=K.QBER_ABORT, qber_confidence_interval=st["qber_ci95"],
              estimated_final_key_bits=st["final_key_bits"], expected_detection_rate=st["expected_detection_probability"], channel_flips=None)
    use = r.get("key_use")
    r["secure_message"] = None if use is None else (dict(ciphertext_b64=None, bytes=len(message.encode()), key_exposed=False, reason=use.get("reason")) if not use.get("performed") else
        dict(ciphertext_hex=use["ciphertext_hex"], nonce_hex=use["nonce_hex"], bytes=len(message.encode()), key_exposed=False, scheme="AES-256-GCM, key = HKDF-SHA256(privacy-amplified QKD key)", bob_decrypted=use["bob_decrypted"],
             verification=dict(verified=bool(use["bob_decrypted_matches"] and use["tamper_rejected"]), tamper_rejected=use["tamper_rejected"], security_strength_bits=use["security_strength_bits"])))
    r["reconciliation"] = dict(performed=bool(pp), method="Cascade (4 passes) + 64-bit hash confirmation", leakage_bits=pp.get("leaked_bits", 0), errors_before=pp.get("errors_before"), errors_after=pp.get("errors_after_cascade"), efficiency_vs_shannon=pp.get("cascade_efficiency"),
                               assumption="Ideal authenticated classical channel; all parities are counted as leaked to Eve.")
    r["privacy_amplification"] = dict(performed=bool(pp), hash="Toeplitz two-universal hashing", input_bits=pp.get("n_in", 0), output_bits=pp.get("final_length", 0), failure_probability=K.EPS_PA, keys_identical=pp.get("keys_identical"))
    r["finite_key"] = dict(status="estimate_only", model="n(1-h(Q_upper)) - leak_EC - 2log2(1/eps_PA); Q_upper = Wilson upper bound, eps_PE=1e-4", sample_size=st["tested"], sample_errors=st["test_errors"], wilson_qber_interval=st["qber_ci95"], final_secure_key_length_bits=st["final_key_bits"], composable_proof=False)
    r["raw_trace"] = [dict(index=x["index"], alice_bit=x["alice_bit"], alice_basis=x["alice_basis"], eve_basis=x["eve_basis"], bob_basis=x["bob_basis"], bob_bit=x["bob_bit"], detected=x["detected"], sifted=x["sifted"], error=x["error"]) for x in r["rows"]]
    r["trace_schema"] = "index, Alice bit/basis, Eve basis (if intercepted), Bob basis/bit, detected, sifted, error"
    r["benchmark"] = dict(source="simulation", data_status="parameterised simulation; no measured device data", qber_threshold_source="asymptotic BB84 bound 11% (Shor-Preskill, one-way reconciliation)", hardware_parameters=dict(loss_db=loss_db, detector_efficiency=detector_efficiency, dark_count_rate=dark_count_rate))
    r["export"] = dict(format="JSON", raw_trace_included=True, secret_key_material_excluded=True)
    return r

def run_basic(*, transmissions: int = 32, channel_error: float = 0.0, seed: Optional[int] = 7) -> Dict[str, Any]:
    return run_bb84(transmissions=max(16, transmissions), channel_error=channel_error, seed=seed)

# ------------------------------------------------------------------ B92 / E91 / QRNG
def run_b92(*, transmissions: int = 4000, channel_error: float = 0.0, eve_probability: float = 0.0, seed: Optional[int] = 7, noise_model: str = "depolarizing") -> Dict[str, Any]:
    r = _strip(K.b92_run(int(max(32, min(transmissions, 40000))), eve=_clamp(eve_probability, 0, 1), noise=_clamp(channel_error, 0, .75), noise_model=noise_model, seed=seed))
    r["raw_trace"] = r["rows"]; r["stats"]["key_bits"] = r["stats"]["key_bits"]; return r

def run_e91(*, transmissions: int = 6000, channel_error: float = 0.0, eve_probability: float = 0.0, seed: Optional[int] = 7, noise_model: str = "depolarizing") -> Dict[str, Any]:
    r = _strip(K.e91_run(int(max(300, min(transmissions, 60000))), eve=_clamp(eve_probability, 0, 1), noise=_clamp(channel_error, 0, .75), noise_model=noise_model, seed=seed))
    r["stats"]["chsh"] = r["stats"]["abs_S"]; r["stats"]["bell_violation"] = r["stats"]["bell_violated"]; r["raw_trace"] = r["rows"]; return r

def run_qrng(*, bits: int = 4096, seed: Optional[int] = 7, source: str = "aer_hadamard") -> Dict[str, Any]:
    n = int(max(128, min(bits, 200000)))
    r = K.qrng_run(n, source=source, seed=seed, streams=100 if n >= 1000 else 10, stream_bits=1024)
    r["stats"]["bias"] = abs(r["stats"]["ones_ratio"] - .5); r["tests_reliable"] = n >= 1000
    r["statistical_tests"] = r["nist_tests"]; r["benchmark"] = dict(source=r["config"]["source"], data_status=r["mode_label"])
    r["random_bits"] = K.qrng_source(min(n, 8192), source, seed).astype(int).astype(str).tolist(); r["random_bits"] = "".join(r["random_bits"])
    return r

# ------------------------------------------------------------------ QBER study / sweep
def run_qber_sweep(*, trials: int = 100, transmissions: int = 2000, seed: int = 7, noise_model: str = "depolarizing", full_grid: bool = True, include_raw: bool = False) -> Dict[str, Any]:
    trials = int(max(10, min(trials, 1000))); n = int(max(200, min(transmissions, 20000)))
    grid = K.qber_study(n, trials, seed=seed, noise_model=noise_model, include_raw=include_raw) if full_grid else K.qber_study(n, trials, noises=(0, .05), eves=(0, 1.0), seed=seed, noise_model=noise_model, include_raw=include_raw)
    pick = lambda p, f: next(c for c in grid["cells"] if abs(c["noise"] - p) < 1e-9 and abs(c["eve"] - f) < 1e-9)
    pts = []
    for label, (p, f) in (("baseline", (0, 0)), ("noise", (.05, 0)), ("eve", (0, 1.0))):
        c = pick(p, f); pts.append(dict(scenario=label, trials=trials, mean_qber=c["mean_qber"], stdev_qber=c["std_qber"], ci95_qber=c["ci95"], min_qber=c["min_qber"], max_qber=c["max_qber"], theory_qber=c["theory_qber"], abort_rate=c["abort_rate"],
                                        aggregate_qber_interval=dict(low=max(0, c["mean_qber"] - c["ci95"]), high=c["mean_qber"] + c["ci95"], confidence=.95), noise=p, eve_fraction=f))
    return dict(schema_version="qkd-core/v3", protocol="BB84-QBER-sweep", simulation_only=True, mode_label="software simulation (Monte Carlo)", seed=seed, config=dict(trials=trials, transmissions=n, noise_model=noise_model),
                points=pts, study=grid, method="independent Monte Carlo trials, one seed per trial", environment=K.environment())

# ------------------------------------------------------------------ comparison and showcase
def run_protocol_comparison(*, transmissions: int = 4000, seed: int = 7, trials: int = 20) -> Dict[str, Any]:
    rows = []
    for name, fn in (("BB84", lambda s, **k: K.bb84_run(transmissions, seed=s, postprocess=False, **k)), ("B92", lambda s, **k: K.b92_run(transmissions, seed=s, **k)), ("E91", lambda s, **k: K.e91_run(transmissions, seed=s, **k))):
        for label, kw in (("no Eve", {}), ("depolarizing noise 3%", dict(noise=.03)), ("Eve 100%", dict(eve=1.0))):
            runs = [fn(seed + i, **kw) for i in range(trials)]; stats = [x["stats"] for x in runs]
            yld = np.mean([(s["key_bits"] + s.get("tested", 0)) / transmissions if name != "E91" else s["sifted_key_bits"] / transmissions for s in stats])
            sig = np.mean([s["abs_S"] for s in stats]) if name == "E91" else None
            rows.append(dict(protocol=name, condition=label, trials=trials, key_rate=float(yld), qber=float(np.mean([s["qber"] for s in stats])), qber_std=float(np.std([s["qber"] for s in stats], ddof=1)), abs_S=sig,
                             abort_rate=float(np.mean([not s["secure"] for s in stats])), eve_signal="sample QBER" if name == "BB84" else ("QBER of conclusive outcomes" if name == "B92" else "CHSH |S| falls below 2 and key QBER rises")))
    report = "# QKD protocol comparison (mean over %d trials, %d transmissions)\n\n| Protocol | Condition | Yield/pulse | QBER | CHSH |S| | Abort rate |\n|---|---|---:|---:|---:|---:|\n" % (trials, transmissions) + "\n".join(
        f"| {r['protocol']} | {r['condition']} | {r['key_rate']:.3f} | {r['qber']:.3f} | {'-' if r['abs_S'] is None else format(r['abs_S'], '.2f')} | {r['abort_rate']:.2f} |" for r in rows) + "\n\nAll rows are software simulations."
    comp = [dict(protocol=r["protocol"], key_rate=r["key_rate"], qber=r["qber"], eve_signal=r["eve_signal"], condition=r["condition"], loss_sensitivity="B92 needs unambiguous discrimination; E91 needs coincidence detection", assumptions="ideal single-photon/pair source, authenticated classical channel") for r in rows]
    return dict(schema_version="qkd-core/v3", protocol="QKD-comparison", simulation_only=True, mode_label="software simulation", config=dict(transmissions=transmissions, seed=seed, trials=trials), comparison=comp, rows=rows, judge_report_markdown=report,
                limitations=["All rows are software simulations."])

def run_end_to_end_showcase(*, transmissions: int = 2048, channel_error: float = 0.0, eve_probability: float = 0.0, seed: int = 7, message: str = "Quantum research confirmed") -> Dict[str, Any]:
    res = run_bb84(transmissions=transmissions, channel_error=channel_error, eve_probability=eve_probability, seed=seed, message=message); ev = res["events"]; use = res["secure_message"] or {}
    ok_use = bool((use.get("verification") or {}).get("verified"))
    stages = [dict(stage="Alice prep", status="complete", detail=ev[0]["detail"]), dict(stage="Channel / Eve", status="complete", detail=ev[1]["detail"]), dict(stage="Bob measurement", status="complete", detail=ev[2]["detail"]),
              dict(stage="Basis comparison and sifting", status="complete", detail=ev[3]["detail"]), dict(stage="QBER and security check", status="complete", detail=ev[4]["detail"]), dict(stage="Key use", status="complete" if ok_use else "not_run", detail=ev[5]["detail"] + ("; message decrypted by Bob and tamper rejected" if ok_use else "; key discarded"))]
    return dict(schema_version="qkd-core/v3", protocol="BB84 end-to-end showcase", simulation_only=True, mode_label="software simulation", objective="Show a complete QKD path from Alice's preparation to authenticated-encryption use of the key.",
                prerequisites=["No hardware required", "Python 3.9+, numpy, cryptography, qiskit/qiskit-aer (for QRNG)", "Keep the seed to reproduce the run"], learning_outcomes=module_catalog()[0]["outcomes"],
                sample_configuration=dict(transmissions=transmissions, channel_error=channel_error, eve_probability=eve_probability, seed=seed, message=message), stages=stages,
                actual_output=dict(sifted_bits=res["stats"]["sifted"], qber=res["stats"]["qber"], qber_interval=res["stats"]["qber_ci95"], secure=res["stats"]["secure"], final_key_bits=res["stats"]["final_key_bits"], key_use=use),
                interpretation=module_catalog()[0]["interpretation"], observation_questions=module_catalog()[0]["observation_questions"], modules=module_catalog(), run=res)

# ------------------------------------------------------------------ trusted-node network
_MESH = dict(nodes=["Alice", "Relay 1", "Relay 2", "Bob"], edges=[("Alice", "Relay 1"), ("Relay 1", "Bob"), ("Alice", "Relay 2"), ("Relay 2", "Bob")])

def _link(name: str, n: int, noise: float, eve: float, seed: Optional[int]) -> tuple:
    r = K.bb84_run(n, eve=_clamp(eve, 0, 1), noise=_clamp(noise, 0, .75), seed=seed); st = r["stats"]; sec = r["_secret"]; fl = st["final_key_bits"]
    status = "SECURE" if (st["secure"] and fl >= 256) else ("COMPROMISED" if not st["secure"] else "INSUFFICIENT_KEY")
    pub = dict(link=name, secure=status == "SECURE", status=status, qber=st["qber"], qber_percent=st["qber"] * 100, qber_upper_bound=st["qber_upper_bound"], sifted=st["sifted"], noise_rate=float(noise), eve_rate=float(eve), key_digest=None,
               key_budget=dict(raw_qubits_sent=n, sifted_bits=st["sifted"], error_correction_leak_bits=(r["postprocessing"] or {}).get("leaked_bits", 0), final_distilled_bits=fl, session_key_wrap_bits_consumed=256 if status == "SECURE" else 0, privacy_amplification_method="Toeplitz two-universal hashing"),
               keys_identical=(r["postprocessing"] or {}).get("keys_identical"))
    return pub, (sec if status == "SECURE" else None)

def run_trusted_network(*, nodes: int = 3, transmissions: int = 256, channel_error: float = 0.0, eve_probability: float = 0.0, seed: Optional[int] = 7, message: Optional[str] = None,
                        link1_channel_error: Optional[float] = None, link1_eve_probability: Optional[float] = None, link2_channel_error: Optional[float] = None, link2_eve_probability: Optional[float] = None,
                        topology: str = "chain", compromised_edge: Optional[str] = None) -> Dict[str, Any]:
    """Per-link BB84 + Cascade + privacy amplification gives each link a secret key. The source draws a random 256-bit session key, wraps it with a one-time pad
    from each link key, every trusted relay unwraps and re-wraps it, and Bob decrypts the AES-256-GCM message with it. Secret keys never leave this function."""
    t0 = time.perf_counter(); n_link = int(max(transmissions, 3000)); links, keys = [], {}
    if topology == "mesh":
        names = _MESH["nodes"]; edges = _MESH["edges"]; edge_eve = {compromised_edge: 1.0} if compromised_edge else {}
        for i, (u, v) in enumerate(edges):
            nm = f"{u}-{v}"; pub, sec = _link(f"{u} → {v}", n_link, channel_error, edge_eve.get(nm, eve_probability if compromised_edge is None else 0.0), None if seed is None else seed + 1000 * i); pub["edge"] = nm; links.append(pub); keys[(u, v)] = sec
        adj = {x: [] for x in names}
        for pub, (u, v) in zip(links, edges):
            if pub["secure"]: adj[u].append((v, pub["qber"])); adj[v].append((u, pub["qber"]))
        dist, prev, pq = {"Alice": 0.0}, {}, [(0.0, "Alice")]
        while pq:
            d, u = heapq.heappop(pq)
            if d > dist.get(u, 9e9): continue
            for v, w in adj[u]:
                if d + 1 + w < dist.get(v, 9e9): dist[v] = d + 1 + w; prev[v] = u; heapq.heappush(pq, (d + 1 + w, v))
        route = []; cur = "Bob"
        while cur in prev: route.append(cur); cur = prev[cur]
        route = (["Alice"] + route[::-1]) if "Bob" in prev else []
        hop_keys = [keys.get((a, b)) or keys.get((b, a)) for a, b in zip(route, route[1:])] if route else []
        secure = bool(route); path_links = [f"{a} → {b}" for a, b in zip(route, route[1:])]
    else:
        hop_count = max(1, min(int(nodes) - 1, 8)); route = ["Alice"] + [f"Relay {i}" for i in range(1, hop_count)] + ["Bob"]
        for hop in range(hop_count):
            err = (link1_channel_error if hop == 0 else link2_channel_error) if (link1_channel_error is not None or link2_channel_error is not None) else channel_error
            err = channel_error if err is None else err
            ev = (link1_eve_probability if hop == 0 else link2_eve_probability) if (link1_eve_probability is not None or link2_eve_probability is not None) else eve_probability
            ev = eve_probability if ev is None else ev
            pub, sec = _link(f"{route[hop]} → {route[hop + 1]}", n_link, err, ev, None if seed is None else seed + hop * 1000); links.append(pub); keys[hop] = sec
        secure = all(l["secure"] for l in links); hop_keys = [keys[i] for i in range(hop_count)] if secure else []; path_links = [l["link"] for l in links]
    timeline = [dict(step=1, stage="link_keys", detail="Every link runs BB84 + Cascade + privacy amplification independently"), dict(step=2, stage="security_gate", detail="Each link must pass the QBER gate and distil >= 256 bits", status="PASS" if secure else "ABORT")]
    secure_message = None; session_ok = None
    if secure:
        S = os.urandom(32); hops_out = []; cur = S
        for h, key in enumerate(hop_keys):
            pad = K.pack(key["alice"][:256]); pad_b = K.pack(key["bob"][:256]); wrapped = bytes(x ^ y for x, y in zip(cur, pad)); recovered = bytes(x ^ y for x, y in zip(wrapped, pad_b))
            hops_out.append(dict(hop=h + 1, wrapped_bytes=len(wrapped), recovered_match=recovered == cur, seen_by=route[h + 1], plaintext_session_key_visible_to_node=route[h + 1] != "Bob" or True)); cur = recovered
        session_ok = cur == S; timeline += [dict(step=3, stage="forward", detail="Session key is one-time-pad wrapped per link; each trusted relay unwraps and re-wraps it"), dict(step=4, stage="deliver", detail="Bob recovers the session key and decrypts the AES-256-GCM message" if message is not None else "Bob holds the session key")]
        if message is not None:
            from cryptography.hazmat.primitives.ciphers.aead import AESGCM
            nonce = os.urandom(12); aad = b"qra-trusted-network"; ct = AESGCM(S).encrypt(nonce, message.encode(), aad)
            try: dec = AESGCM(cur).decrypt(nonce, ct, aad).decode()
            except Exception: dec = None
            bad = bytearray(ct); bad[0] ^= 1
            try: AESGCM(cur).decrypt(nonce, bytes(bad), aad); caught = False
            except Exception: caught = True
            secure_message = dict(scheme="AES-256-GCM", bytes=len(message.encode()), ciphertext_hex=ct.hex(), nonce_hex=nonce.hex(), bob_decrypted=dec, integrity_verified=dec == message, tamper_caught=caught, otp_forwarding=hops_out, relay_trust_required=True, key_source="random 256-bit session key wrapped with per-link QKD keys", key_fingerprint=K.fingerprint(S))
        else: secure_message = dict(scheme="AES-256-GCM", otp_forwarding=hops_out, session_key_recovered=session_ok, relay_trust_required=True)
    elif message is not None:
        secure_message = dict(scheme="AES-256-GCM", ciphertext_hex=None, bytes=len(message.encode()), integrity_verified=False, reason="At least one required link failed its QBER gate or distilled too little key", relay_trust_required=True)
        timeline.append(dict(step=3, stage="abort", detail="Payload blocked: no partial key is reused after a failed gate"))
    failed = [l["link"] for l in links if not l["secure"]]
    incident = [] if secure and not failed else ([dict(type="security_abort", failed_links=failed, message="No partial key is reused after a failed QBER gate.")] if not secure else [dict(type="link_compromised_rerouted", failed_links=failed, route=route, message="A compromised link was excluded; traffic re-routed over secure links.")])
    ms = (time.perf_counter() - t0) * 1000
    return dict(schema_version="qkd-core/v3", protocol="BB84-trusted-network", simulation_only=True, mode_label="software simulation", seed=seed,
                config=dict(topology=topology, nodes=len(route) if route else len(_MESH["nodes"]), transmissions_per_link=n_link, channel_error=channel_error, eve_probability=eve_probability, compromised_edge=compromised_edge,
                            link1_channel_error=link1_channel_error, link1_eve_probability=link1_eve_probability, link2_channel_error=link2_channel_error, link2_eve_probability=link2_eve_probability),
                stats=dict(nodes=len(route) if route else len(_MESH["nodes"]), links=len(links), secure=secure, secure_links=sum(l["secure"] for l in links), end_to_end_status="secure" if secure else "aborted", rerouted=bool(topology == "mesh" and failed and secure)),
                route=route, links=links, events=[dict(stage="route", actor="Network", detail=f"{len(links)} links evaluated; route {' → '.join(route) if route else 'none'}"), dict(stage="result", actor="Network", detail="End-to-end secure" if secure else "No secure route")],
                timeline=timeline, secure_message=secure_message, security_incident_log=incident, telemetry=dict(total_ms=round(ms, 2)),
                demo_contract=dict(status="DELIVERED" if secure and message is not None else ("BLOCKED_SECURITY_ABORT" if not secure else "READY"), authenticated_classical_channel=True, trusted_relay_sees_plaintext=True),
                limitations=["Trusted relays must be trusted: each one learns the session key (and plaintext); this is not device-independent or end-to-end QKD.", "Software simulation; no deployed optical link is claimed.", "Classical-channel authentication is assumed, not implemented."],
                environment=K.environment())
