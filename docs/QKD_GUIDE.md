# Qubit Research – QKD & Secure Quantum Communication (final round)

**Mode label for everything below: software simulation.** No hardware is used or claimed.

## Architecture / protocol flow
```mermaid
flowchart LR
  A[Alice: random bits + bases] -->|qubits| E{Eve intercept-resend?}
  E --> N[Pauli channel noise, loss, dark counts]
  N --> B[Bob: random basis measurement]
  B --> S[Basis comparison + sifting]
  S --> Q[QBER sample + Wilson upper bound]
  Q -->|QBER > 11%| X[ABORT, discard key]
  Q -->|ok| C[Cascade error correction + hash confirmation]
  C --> P[Toeplitz privacy amplification]
  P --> K[HKDF-SHA256 -> AES-256-GCM message]
  P --> T[Trusted-node network: per-link keys, OTP-wrapped session key]
```
Code map: `qkd_core.py` (single physics/crypto engine) → `communication.py` (API schema, network, showcase, modules) → `server.py` (`/api/communication/*`) → `ui/comm-sim.js`. `communication_lab.py` only supplies Bloch/circuit visuals. Evidence: `python3 -m communication_evidence`.

## Versions and setup
Python 3.9+; pinned versions of the last evidence run are in `evidence/qkd/requirements.lock.txt` and `manifest.json`. `pip install -r requirements.txt` then `python3 -m uvicorn server:app --port 8000`.

## Facilitator / demo instructions (10 min)
1. `/api/communication/run` mode `showcase` (UI: Communication → Showcase). Point out each of the six stages and the sifted count (≈ half).
2. Set Eve to 100%: QBER ≈ 25%, run is ABORTED, no message is sent.
3. Set depolarizing noise 5%: QBER ≈ 3%, key retained, Cascade fixes all errors, key shrinks (privacy amplification).
4. Mode `study`: grid of noise × Eve with 95% CI, abort rate and the calibrated excess-error test. Ask: *can QBER tell noise from Eve?* (No – see below.)
5. Modes `b92`, `e91`, `qrng` (try `qrng_source=biased_control`), then `network` with `topology=mesh` and `compromised_edge=Alice-Relay 1`.
Second-person test: give this page and the sample inputs in `/api/communication/modules` to a teammate who has not seen the project; record their questions in `evidence/qkd/usability_notes.md`.

## Interpretation guide (all modules)
* QBER = errors / sampled sifted bits. Report with the 95% Wilson interval; the key length uses the upper bound.
* QBER cannot distinguish noise from an eavesdropper. Security therefore treats **all** errors as Eve's; noise reduces key length or aborts. Extra evidence: per-basis QBER asymmetry (bit-flip/dephasing noise) and an excess-error test against a *trusted calibration* (`separation` in the study).
* Key length = n(1 − h(Q_upper)) − leaked parity bits − 2·log2(1/ε). This is a simplified finite-key bound, **not** a composable proof.
* E91: |S| > 2 witnesses entanglement; finite-sample |S| can exceed 2√2 by ~1σ. Not device-independent QKD (no loophole analysis).
* QRNG: p ≥ 0.01 passes a NIST SP 800-22 test; across streams the pass proportion must be ≥ 0.96. Aer sampling is a PRNG, so passing validates the pipeline, not physical randomness; controls (biased, correlated) must fail.

## Assumptions and non-goals
Single-photon source (no PNS), authenticated classical channel (assumed), ideal detectors except loss/dark counts, trusted relays see session keys.

## Release notes (final round)
* New single engine `qkd_core.py`; removed the old fabricated B92 conclusive coin-flip and the E91 formula that gave S = 3.
* Real Cascade, Toeplitz privacy amplification, HKDF + AES-256-GCM (Bob decrypts with his own key, tamper test).
* Link keys/digests no longer exposed; random-padding fallback removed.
* QBER study grid, NIST subset, 90B min-entropy, negative controls, mesh reroute, manifest with SHA-256 and versions.
* Tests: `tests/test_qkd_physics.py` (physics invariants).
