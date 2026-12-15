# QKD evidence bundle (software simulation)

Run id `qkd-7-2000-100` · regenerate: `python3 -m communication_evidence` · seed `7` · 100 independent trials per scenario (seed sequence `[seed, noise_idx, eve_idx, trial]`).

## Mode labels
Simulation = exact state-vector/Pauli-channel software model. Analogy = none used. Hardware = none: no hardware is used or claimed.

## 1. BB84 with Eve and noise
35 scenarios × 100 trials. Raw per-trial rows: `qber_study_raw.csv` (3500 rows). Summary: `qber_study_summary.csv`. Figures: qber_vs_eve.png, abort_rate_heatmap.png.
Findings: QBER alone cannot tell channel noise from an eavesdropper: the same QBER arises from noise-only and from Eve-only settings (see iso_qber). BB84 security therefore ATTRIBUTES ALL ERRORS TO EVE; noise only costs key rate. Full intercept-resend adds ~25% QBER; the abort threshold (11%) is crossed for Eve fractions above roughly 44% on a clean channel. Asymmetric channel noise (bit-flip or dephasing) shows different Z- and X-basis QBERs, while intercept-resend and depolarizing noise are symmetric; a calibrated baseline lets Alice and Bob test for an EXCESS error rate and estimate the interception fraction. Excess-error detection needs a trusted calibration of the channel noise; a noise level an eavesdropper can hide under is not distinguishable from her presence.

## 2. Protocol comparison
| Protocol | Condition | Yield | QBER (mean ± sd) | CHSH \|S\| | Abort rate |
|---|---|---:|---:|---:|---:|
| BB84 | no Eve | 0.505 | 0.000 ± 0.000 | - | 0.00 |
| BB84 | depolarizing noise 3% | 0.505 | 0.022 ± 0.011 | - | 0.00 |
| BB84 | Eve 100% | 0.505 | 0.249 ± 0.030 | - | 1.00 |
| B92 | no Eve | 0.252 | 0.000 ± 0.000 | - | 0.00 |
| B92 | depolarizing noise 3% | 0.262 | 0.035 ± 0.012 | - | 0.00 |
| B92 | Eve 100% | 0.381 | 0.336 ± 0.031 | - | 1.00 |
| E91 | no Eve | 0.222 | 0.000 ± 0.000 | 2.82 | 0.00 |
| E91 | depolarizing noise 3% | 0.223 | 0.022 ± 0.006 | 2.72 | 0.00 |
| E91 | Eve 100% | 0.223 | 0.243 ± 0.027 | 1.37 | 1.00 |

## 3. B92 / E91
B92 conclusive rate 0.249 (theory 0.25); under full intercept-resend conclusive-outcome QBER 0.340.
E91 |S| = 2.854 ± 0.024 (1σ statistical error; the Tsirelson limit 2.828 is a bound on the expectation value, so a finite-sample estimate can exceed it by about 1σ); with full Eve |S| = 1.435 → ABORT: no Bell violation or QBER too high.

## 4. QRNG
Simulated source: 8/8 NIST SP 800-22 subset tests pass, min-entropy 0.964 bit/bit (90B MCV). Negative control (55% ones): 0/8 pass. Pass proportions over 100 streams are in `qrng_aer.json`.

## 5. Secure use and trusted nodes
AES-256-GCM keyed by HKDF over the Toeplitz-hashed key; Bob decrypts with his own copy; tampering rejected. Chain/mesh network runs with per-link Cascade + privacy amplification, secret link keys never serialised, compromised-link reroute: `network_chain.json`, `network_mesh_reroute.json`.

## Assumptions and limits
Single-photon source, authenticated classical channel, no side channels, no composable finite-key proof (simplified bound). Trusted relays see session keys. QRNG is simulated, not a physical entropy source.

## Files and SHA-256
- `abort_rate_heatmap.png` `afbad03ae13d38de…`
- `b92.json` `f668910901775fe8…`
- `b92_eve.json` `8c3305e1aff462a9…`
- `comparison.json` `94c7de0cd9d2c472…`
- `e91.json` `5ea3fb7b7b4028df…`
- `e91_eve.json` `956a201d4fa4bae2…`
- `modules.json` `d02b8bb76f64df5f…`
- `network_chain.json` `12b7b9d3a839489a…`
- `network_mesh_reroute.json` `37637aa528592032…`
- `qber_study.json` `ba899c8a270acca1…`
- `qber_study_raw.csv` `b31338f2485abf03…`
- `qber_study_summary.csv` `308f01873c08391a…`
- `qber_vs_eve.png` `ec37b199e0198558…`
- `qrng_aer.json` `b693328f2d175778…`
- `qrng_biased_control.json` `38a2f37f4a08c7b3…`
- `qrng_correlated_control.json` `9ae2cd3647437758…`
- `requirements.lock.txt` `72c67422475f00cb…`
- `showcase.json` `5efa7550e23f510d…`
