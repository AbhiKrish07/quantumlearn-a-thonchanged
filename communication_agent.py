"""Scenario agent: turns a plain-language scenario into a reproducible simulation and explains the result from the numbers it produced.
Deterministic (no LLM needed): every sentence in the narrative is generated from the returned statistics, so it cannot drift from the run."""
from __future__ import annotations
import math, re
from typing import Any, Dict
import communication as C
import qkd_core as K

SCEN = [("space", r"satellite|space|orbit|\bleo\b|micius|ground station|downlink", "Satellite downlink (LEO)", 20.0),
        ("hospital", r"hospital|clinic|patient|medical", "Hospital secure link", 2.0), ("data-center", r"data.?cent|campus|server room|datacenter", "Data-centre link", 0.4),
        ("living-room", r"living.?room|home|house|room|classroom|demo", "Living-room demo", 0.0), ("metro-fiber", r"metro|city|bank|financ|fib(?:er|re)|telecom|urban", "Metro fibre link", 8.0)]
def _num(m): return float(m.group(1)) if m else None

def parse(text: str) -> Dict[str, Any]:
    t = text.lower(); u = []; p: Dict[str, Any] = {}
    proto = "bb84"
    for name, rx in (("qrng", r"\bqrng\b|random(?:ness)? (?:number|bit)|random bits|entropy source"), ("b92", r"\bb92\b|two.state|non.orthogonal"), ("e91", r"\be91\b|entangl|\bbell\b|chsh|ekert"),
                     ("network", r"network|relay|trusted.node|hops?\b|multi.?hop|mesh|key forwarding|\d+ nodes"), ("study", r"\bsweep\b|\bstudy\b|monte carlo|noise (?:vs|versus) eve|distinguish noise|systematic")):
        if re.search(rx, t): proto = name; break
    u.append(("protocol", f"I read this as a **{proto.upper()}** experiment"))
    key, label, default_loss = "lab", "Research lab bench", 0.0
    for k, rx, lab, dl in SCEN:
        if re.search(rx, t): key, label, default_loss = k, lab, dl; break
    u.append(("setting", f"setting: **{label}**"))
    m = re.search(r"(\d+(?:\.\d+)?)\s*%\s*(?:of\s*)?(?:channel\s*)?(?:depolari[sz]ing\s*)?(?:noise|error|noisy|flip)|(?:noise|error rate|depolari[sz]ing)(?: rate| of| at| level|:|=)?\s*(\d+(?:\.\d+)?)\s*%", t)
    noise = None
    if m: noise = float(m.group(1) or m.group(2)) / 100
    elif re.search(r"noisy|noise|turbulen|imperfect", t): noise = 0.03
    p["channel_error"] = min(noise or 0.0, 0.5)
    if noise: u.append(("noise", f"noise **{p['channel_error']:.1%}** depolarizing" + ("" if m else " (you said 'noisy'; I assumed 3%)")))
    eve_words = re.search(r"\beve\b|eavesdrop|intercept|attacker|spy|tap(?:ped|ping)|hacker|adversar", t)
    if eve_words:
        m = re.search(r"(?:eve|eavesdrop\w*|intercept\w*|attack\w*|tap\w*)[^\d%]{0,28}(\d+(?:\.\d+)?)\s*%|(\d+(?:\.\d+)?)\s*%\s*(?:of\s*)?(?:the\s*)?(?:qubits\s*|photons\s*)?(?:are\s*)?(?:eve|eavesdrop|intercept)", t)
        frac = (float(m.group(1) or m.group(2)) / 100) if m else (0.5 if re.search(r"partial|half|sometimes|occasional", t) else 1.0)
        p["eve_probability"] = min(max(frac, 0), 1); u.append(("eve", f"Eve intercept-resend on **{p['eve_probability']:.0%}** of qubits"))
    else: p["eve_probability"] = 0.0
    m = re.search(r"(\d+(?:\.\d+)?)\s*db", t); km = re.search(r"(\d+(?:\.\d+)?)\s*km", t)
    if m: loss = float(m.group(1)); u.append(("loss", f"channel loss **{loss:g} dB** (as stated)"))
    elif km and key != "space": loss = float(km.group(1)) * 0.2; u.append(("loss", f"**{km.group(1)} km** of fibre at 0.2 dB/km = **{loss:.1f} dB**"))
    else:
        loss = default_loss
        if loss: u.append(("loss", f"typical loss for this setting: **{loss:g} dB**"))
    p["loss_db"] = min(loss, 60.0)
    nq = re.search(r"(\d[\d,]*)\s*(?:qubits?|photons?|pulses?|transmissions?|bits?|pairs?)", t)
    T = 10 ** (-p["loss_db"] / 10)
    if nq: n = int(nq.group(1).replace(",", "")); u.append(("size", f"**{n}** transmissions (as stated)"))
    else:
        n = int(min(20000, max(4000, 1800 / max(T * 0.5, 1e-4)))); u.append(("size", f"**{n}** transmissions (sized so that about {int(n * T * 0.5)} sifted bits survive the loss)"))
    p["transmissions"] = min(max(n, 64), 20000)
    mm = re.search(r"[\"“']([^\"”']{3,120})[\"”']", text); p["message"] = mm.group(1) if mm else ("Quantum research confirmed" if proto in ("bb84", "network") else None)
    if proto == "network":
        nn = re.search(r"(\d+)\s*nodes?", t); p["nodes"] = min(max(int(nn.group(1)), 2), 8) if nn else 3
        p["topology"] = "mesh" if re.search(r"mesh|reroute|backup|alternative|redundan", t) else "chain"
        if p["topology"] == "mesh" and eve_words: p["compromised_edge"] = "Alice-Relay 1"; p["eve_probability"] = 0.0; u.append(("eve", "attack placed on the **Alice–Relay 1** link; the mesh should reroute"))
        u.append(("network", f"**{p['nodes']}** nodes, **{p['topology']}** topology"))
    sd = re.search(r"seed\s*(\d+)", t); p["seed"] = int(sd.group(1)) if sd else 7
    return dict(protocol=proto, scenario=key, label=label, params=p, understood=u)

def run(parsed: Dict[str, Any]) -> Dict[str, Any]:
    pr, p = parsed["protocol"], dict(parsed["params"])
    if pr == "network": return C.run_trusted_network(nodes=p.get("nodes", 3), transmissions=p["transmissions"], channel_error=p["channel_error"], eve_probability=p["eve_probability"], seed=p["seed"], message=p.get("message"), topology=p.get("topology", "chain"), compromised_edge=p.get("compromised_edge"))
    if pr == "qrng": return C.run_qrng(bits=max(p["transmissions"], 4096), seed=p["seed"])
    if pr == "b92": return C.run_b92(transmissions=max(p["transmissions"], 4000), channel_error=p["channel_error"], eve_probability=p["eve_probability"], seed=p["seed"])
    if pr == "e91": return C.run_e91(transmissions=max(p["transmissions"], 4000), channel_error=p["channel_error"], eve_probability=p["eve_probability"], seed=p["seed"])
    if pr == "study": return C.run_qber_sweep(trials=60, transmissions=1000, seed=p["seed"])
    return C.run_bb84(transmissions=p["transmissions"], channel_error=p["channel_error"], eve_probability=p["eve_probability"], loss_db=p["loss_db"], seed=p["seed"], message=p.get("message"))

def _pct(x): return f"{x * 100:.1f}%"

def explain(parsed: Dict[str, Any], r: Dict[str, Any]) -> Dict[str, Any]:
    pr, p, s = parsed["protocol"], parsed["params"], r.get("stats", {})
    happened, why, losses, nxt = [], [], [], []
    eve, noise, loss = p.get("eve_probability", 0), p.get("channel_error", 0), p.get("loss_db", 0)
    T = 10 ** (-loss / 10)
    if pr in ("bb84", "b92"):
        q = s["qber"]; th = K.theory_qber(noise, eve)
        if pr == "bb84":
            happened += [f"Alice sent **{s['sent']}** qubits in random Z/X bases; Bob detected **{s['detected']}** ({_pct(s['detected'] / s['sent'])}).", f"Matching bases: **{s['sifted']}** sifted bits; **{s['tested']}** were revealed to estimate the error rate.",
                         f"Measured QBER **{_pct(q)}** (95% interval {_pct(s['qber_ci95']['low'])}–{_pct(s['qber_ci95']['high'])}); theory for these settings is **{_pct(th)}**."]
            pp = r.get("postprocessing") or {}
            if pp: happened.append(f"Cascade corrected {pp['errors_before']} → {pp['errors_after_cascade']} errors (disclosing {pp['leaked_bits']} parity bits); privacy amplification left **{pp['final_length']}** secret bits.")
            ku = r.get("key_use") or {}
            if ku.get("performed"): happened.append(f"The key became an AES-256-GCM key: Bob decrypted the message with his own copy and a tampered ciphertext was **rejected**.")
        else:
            happened += [f"{s['sent']} B92 photons; only **{s['conclusive']}** ({_pct(s['conclusive_rate'])}) were conclusive (theory 25%).", f"QBER on conclusive outcomes: **{_pct(q)}**."]
        why.append("Mismatched bases give random results and are discarded, so about half of the detected qubits survive sifting." if pr == "bb84" else "B92 uses two non-orthogonal states, so Bob can only be sure about a bit when his measurement excludes one of them: 1/4 of photons.")
        if eve: why.append(f"Eve measures in a random basis and resends; she guesses wrong half the time and then Bob errs half the time, so each intercepted qubit adds 25%: {eve:.0%} × 25% = **{_pct(eve / 4)}** extra QBER.")
        if noise: why.append(f"Depolarizing noise p = {noise:.1%} flips the measured bit with probability 2p/3 = **{_pct(2 * noise / 3)}**.")
        if not eve and not noise: why.append("With no Eve and no noise the bases and states are perfectly correlated, so QBER is 0.")
        if loss: losses.append(f"Channel loss **{loss:g} dB** → transmittance {T:.2%}. Lost photons are never measured: they cut the key rate but add no errors.")
        losses.append(f"Total errors seen: {_pct(q)} = Eve ({_pct(eve / 4)}) + noise ({_pct(2 * noise / 3)}) combined. QBER alone cannot tell these two apart; BB84 therefore treats all of it as Eve.")
        sec = s.get("secure"); verdict = ("**Key retained.**" if sec and s.get("final_key_bits", 1) else ("**QBER is fine but the sample is too small for a secret key** — more transmissions (or less loss) are needed." if sec else f"**Abort: QBER {_pct(q)} is above the 11% limit, the key is discarded.**"))
        nxt = ["same scenario with a 50% eavesdropper", "same scenario with 8% noise", "E91 entanglement version of this scenario", "trusted-node network with two relays"] if not eve else ["same scenario without Eve", "partial 20% eavesdropper and 2% noise", "QBER study of noise versus eavesdropping"]
    elif pr == "e91":
        happened += [f"{s['pairs']} entangled pairs were measured at the CHSH angles.", f"CHSH S = **{s['S']:.3f} ± {s['S_sigma']:.3f}** (classical limit 2, quantum limit 2.828); key QBER **{_pct(s['qber'])}**."]
        why += ["The singlet state gives E(a,b) = −cos 2(a−b); at these angles S = 2√2 ≈ 2.83, which no local hidden-variable theory can reach.", "A finite sample can land about 1σ above 2.83; that is statistics, not a violation of the bound."]
        if eve: why.append("Eve measuring Bob's qubit breaks the entanglement, so S falls to about √2 ≈ 1.41 and the Bell test fails.")
        if noise: why.append("Noise reduces the correlation visibility and therefore S.")
        verdict = "**Bell test passed and key retained.**" if s.get("secure") else "**Bell violation lost or QBER too high: abort.**"
        losses.append("E91 detects Eve through the Bell test as well as QBER, but this simulation assumes every pair is detected (no detection-loophole analysis).")
        nxt = ["E91 with a 100% eavesdropper", "E91 with 5% noise", "BB84 with the same noise"]
    elif pr == "qrng":
        happened += [f"{s['bits']} bits generated; **{s['tests_passed']}/{s['tests_total']}** NIST SP 800-22 tests passed; min-entropy **{s['min_entropy_per_bit_mcv']:.3f}** bit/bit.", f"Across {r['config']['streams']} independent streams the pass proportions were {'all acceptable' if all(v['ok'] for v in r['pass_proportions'].values()) else 'not all acceptable'}."]
        why += ["Each simulated measurement of H|0⟩ gives 0 or 1 with probability 1/2.", "A p-value ≥ 0.01 passes; ~1% of good streams fail a given test by chance, which is why the pass proportion across streams matters."]
        losses.append("This is a **simulated** source (Qiskit Aer sampling): the tests validate the pipeline and catch defective sources, they cannot certify physical randomness.")
        verdict = "**Statistical checks passed (simulation only).**" if s.get("all_tests_passed") else "**One or more tests failed — inspect the p-values.**"
        nxt = ["QRNG with a biased source control", "QRNG of 20000 bits", "BB84 with 5% noise"]
    elif pr == "network":
        links = r["links"]; ok = r["stats"]["secure"]
        happened += [f"Route: **{' → '.join(r.get('route') or [])}**." if r.get("route") else "No secure route.", *[f"{l['link']}: {l['status']}, QBER {_pct(l['qber'])}, distilled {l['key_budget']['final_distilled_bits']} bits" for l in links]]
        sm = r.get("secure_message") or {}
        if sm.get("bob_decrypted"): happened.append("A random session key was one-time-pad wrapped hop by hop; Bob decrypted the AES-256-GCM message and a tampered ciphertext was rejected.")
        why += ["Each link runs its own BB84 + Cascade + privacy amplification; the relay unwraps and re-wraps the session key, so it sees the key.", "A link that fails its QBER gate is excluded; the mesh topology can reroute, the chain cannot."]
        if r["stats"].get("rerouted"): why.append("The compromised link was detected and traffic took the alternative route.")
        losses.append("Trusted relays are an explicit assumption: a corrupt relay breaks end-to-end secrecy.")
        verdict = "**End-to-end delivery succeeded.**" if ok else "**Blocked: a link failed its security gate; no partial key was reused.**"
        nxt = ["mesh network where the first link is attacked", "network of 5 nodes with 2% noise", "BB84 satellite downlink"]
    else:
        cells = r["study"]["cells"]; hi = [c for c in cells if c["eve"] == 1.0 and c["noise"] == 0]
        happened += [f"{len(cells)} scenarios × {r['config']['trials']} independent trials.", f"Full Eve gives QBER **{_pct(hi[0]['mean_qber'])}** and abort rate {hi[0]['abort_rate']:.0%}." if hi else "Study complete."]
        why += list(r["study"]["conclusions"][:3]); verdict = "**QBER cannot separate noise from Eve on its own; calibrated baselines can.**"; losses.append("All trials are independent Monte-Carlo runs; raw per-trial rows are in the evidence bundle.")
        nxt = ["BB84 with 40% eavesdropper", "BB84 with 15% noise"]
    summary = f"{parsed['label']} · {pr.upper()}: " + re.sub(r"\*\*", "", happened[{"bb84": 2, "b92": -1, "e91": 1, "qrng": 0, "network": 0, "study": 1}.get(pr, -1)]) + " " + re.sub(r"\*\*", "", verdict)
    md = f"### {parsed['label']} — {pr.upper()}\n\n**What I understood**\n" + "\n".join(f"- {w}" for _, w in parsed["understood"]) + "\n\n**What happened**\n" + "\n".join(f"- {h}" for h in happened) + "\n\n**Why (the physics)**\n" + "\n".join(f"- {w}" for w in why) + "\n\n**Where the losses and errors come from**\n" + "\n".join(f"- {l}" for l in losses) + f"\n\n**Verdict:** {verdict}\n\nThe simulator on the right shows the scene, charts and raw evidence. *Software simulation, seed {p.get('seed', 7)}; every number above is from this run.*"
    return dict(markdown=md, summary=summary, verdict=verdict, understood=parsed["understood"], happened=happened, why=why, losses=losses, next=nxt)

def scenario(text: str) -> Dict[str, Any]:
    parsed = parse(text); r = run(parsed); n = explain(parsed, r)
    return dict(scenario=dict(key=parsed["scenario"], label=parsed["label"], protocol=parsed["protocol"], text=text), params=parsed["params"], result=r, narrative=n)
