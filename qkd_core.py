"""qkd_core: the single physics/crypto core behind the API, the UI, the evidence generator and the tests.

Everything here is a SOFTWARE SIMULATION (labelled as such in every result). What is simulated exactly:
  * single-qubit pure states as 2-component state vectors, Pauli channels, projective (Born-rule) measurements,
    vectorised over thousands of qubits (BB84, B92);
  * two-qubit states as 4-component state vectors with projective measurements at arbitrary angles (E91);
  * intercept-resend Eve as an actual projective measurement followed by re-preparation of the collapsed state.
What is NOT modelled: multi-photon pulses (PNS), detector side channels, finite coherence of a real optical link,
loophole-free Bell tests, authentication of the classical channel (assumed ideal and pre-authenticated).
Classical post-processing is real code: Cascade error correction, Toeplitz privacy amplification, HKDF-SHA256,
AES-256-GCM (via `cryptography`), NIST SP 800-22 statistical tests.
"""
from __future__ import annotations
import hashlib, math, os, platform, secrets, sys
from typing import Any, Optional
import numpy as np

QBER_ABORT = 0.11            # asymptotic Shor-Preskill threshold for BB84 with one-way reconciliation
EPS_PE = 1e-4                # failure probability of the parameter-estimation confidence bound
EPS_PA = 1e-6                # privacy-amplification (hash) failure probability
Z_PE = 3.719                 # one-sided normal quantile for EPS_PE

# ------------------------------------------------------------------ single-qubit machinery
_S2 = math.sqrt(0.5)
KET = np.array([[1, 0], [0, 1], [_S2, _S2], [_S2, -_S2]], dtype=complex)    # index = basis*2 + bit: Z0 Z1 X0 X1
PAULI = np.array([[[1, 0], [0, 1]], [[0, 1], [1, 0]], [[0, -1j], [1j, 0]], [[1, 0], [0, -1]]], dtype=complex)  # I X Y Z

def prepare(basis: np.ndarray, bit: np.ndarray) -> np.ndarray:
    return KET[basis * 2 + bit].copy()

def apply_pauli(states: np.ndarray, which: np.ndarray) -> np.ndarray:
    return np.einsum("nij,nj->ni", PAULI[which], states)

def measure(states: np.ndarray, basis: np.ndarray, rng: np.random.Generator):
    """Projective measurement in Z (basis 0) or X (basis 1). Returns (outcome bit, post-measurement state)."""
    k0, k1 = KET[basis * 2], KET[basis * 2 + 1]
    p1 = np.abs(np.einsum("ni,ni->n", k1.conj(), states)) ** 2
    out = (rng.random(len(basis)) < p1).astype(np.int8)
    return out, KET[basis * 2 + out]

def channel(states: np.ndarray, p: float, model: str, rng: np.random.Generator) -> np.ndarray:
    """Pauli channels: depolarizing (X,Y,Z each p/3), bitflip (X w.p. p), dephasing (Z w.p. p)."""
    if p <= 0: return states
    hit = rng.random(len(states)) < p
    if model == "depolarizing": w = np.where(hit, rng.integers(1, 4, len(states)), 0)
    elif model == "bitflip": w = np.where(hit, 1, 0)
    elif model == "dephasing": w = np.where(hit, 3, 0)
    else: raise ValueError("noise_model must be depolarizing, bitflip or dephasing")
    return apply_pauli(states, w)

def h2(p: float) -> float:
    p = min(max(float(p), 0.0), 1.0)
    return 0.0 if p in (0.0, 1.0) else -(p * math.log2(p) + (1 - p) * math.log2(1 - p))

def wilson(k: int, n: int, z: float = 1.96) -> dict:
    if n <= 0: return dict(low=0.0, high=1.0, estimate=0.0)
    p = k / n; d = 1 + z * z / n; c = (p + z * z / (2 * n)) / d; r = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return dict(low=max(0.0, c - r), high=min(1.0, c + r), estimate=p)

def theory_qber(noise: float, eve: float, model: str = "depolarizing") -> float:
    """Expected sifted-key QBER: Eve's intercept-resend adds e1=eve/4; the channel then flips the outcome w.p. q
    (depolarizing: q=2p/3 in both bases; bit-flip/dephasing: q=p in one basis, 0 in the other => average p/2)."""
    e1 = eve / 4.0
    q = {"depolarizing": 2.0 * noise / 3.0, "bitflip": noise / 2.0, "dephasing": noise / 2.0}[model]
    return e1 + q - 2 * e1 * q

def environment() -> dict:
    env = {"python": sys.version.split()[0], "platform": platform.platform(), "numpy": np.__version__}
    for mod in ("qiskit", "qiskit_aer", "cryptography", "scipy"):
        try: env[mod] = __import__(mod).__version__
        except Exception: env[mod] = None
    return env


_CACHE: dict = {}
def _cached(fn):
    """Deterministic simulations (explicit seed) are memoised so repeated UI/API calls return instantly."""
    import functools, json
    @functools.wraps(fn)
    def w(*a, **k):
        if k.get("seed", 7) is None: return fn(*a, **k)
        key = (fn.__name__, json.dumps([a, k], sort_keys=True, default=str))
        if key not in _CACHE:
            if len(_CACHE) > 48: _CACHE.pop(next(iter(_CACHE)))
            _CACHE[key] = fn(*a, **k)
        return _CACHE[key]
    return w

# ------------------------------------------------------------------ BB84
def bb84_exchange(n: int, *, eve: float = 0.0, noise: float = 0.0, noise_model: str = "depolarizing", loss_db: float = 0.0,
                  detector_efficiency: float = 1.0, dark_count: float = 0.0, readout_error: float = 0.0, rng: np.random.Generator) -> dict:
    """One BB84 quantum phase. Order along the link: Alice -> Eve (intercept-resend on a fraction `eve` of qubits)
    -> Pauli channel (noise) -> fibre loss + detector efficiency -> Bob (random basis) with dark counts and readout error."""
    a_bit = rng.integers(0, 2, n); a_bas = rng.integers(0, 2, n); b_bas = rng.integers(0, 2, n); e_bas = rng.integers(0, 2, n)
    psi = prepare(a_bas, a_bit)
    e_mask = rng.random(n) < eve
    if e_mask.any():
        idx = np.flatnonzero(e_mask); e_out, resent = measure(psi[idx], e_bas[idx], rng); psi[idx] = resent
    else: e_out = np.zeros(0, dtype=np.int8)
    psi = channel(psi, noise, noise_model, rng)
    transmit = 10 ** (-loss_db / 10.0) * detector_efficiency
    click = rng.random(n) < transmit
    b_bit, _ = measure(psi, b_bas, rng)
    dark = (~click) & (rng.random(n) < dark_count)            # a dark count produces a click with a random value
    b_bit = np.where(dark, rng.integers(0, 2, n), b_bit).astype(np.int8)
    click = click | dark
    if readout_error > 0: b_bit = np.where(rng.random(n) < readout_error, 1 - b_bit, b_bit).astype(np.int8)
    return dict(a_bit=a_bit.astype(np.int8), a_bas=a_bas, b_bas=b_bas, e_bas=e_bas, e_mask=e_mask, b_bit=b_bit, click=click, dark=dark)

def sift_and_estimate(ex: dict, test_fraction: float, rng: np.random.Generator) -> dict:
    keep = np.flatnonzero(ex["click"] & (ex["a_bas"] == ex["b_bas"]))
    k = len(keep); m = int(min(k, max(1, round(k * test_fraction)))) if k else 0
    perm = rng.permutation(k) if k else np.zeros(0, int)
    test_idx = keep[perm[:m]]; key_idx = np.sort(keep[perm[m:]])
    err_t = int((ex["a_bit"][test_idx] != ex["b_bit"][test_idx]).sum()) if m else 0
    q = err_t / m if m else 0.0
    zk = keep[ex["a_bas"][keep] == 0]; xk = keep[ex["a_bas"][keep] == 1]
    qz = float((ex["a_bit"][zk] != ex["b_bit"][zk]).mean()) if len(zk) else 0.0
    qx = float((ex["a_bit"][xk] != ex["b_bit"][xk]).mean()) if len(xk) else 0.0
    return dict(sift_idx=keep, test_idx=test_idx, key_idx=key_idx, sifted=k, tested=m, test_errors=err_t, qber=q, ci95=wilson(err_t, m),
                upper=wilson(err_t, m, Z_PE)["high"], qber_sifted_all=float((ex["a_bit"][keep] != ex["b_bit"][keep]).mean()) if k else 0.0,
                qber_z_diagnostic=qz, qber_x_diagnostic=qx)

# ---- classical post-processing
def cascade(a: np.ndarray, b: np.ndarray, q_est: float, rng: np.random.Generator, passes: int = 10):
    """Cascade error correction (Brassard-Salvail). Alice's string is the reference; returns (corrected Bob, parity bits disclosed)."""
    n = len(a); b = b.copy(); leaked = 0
    if n == 0: return b, 0
    par = lambda x, idx: int(x[idx].sum() & 1)
    def bsearch(idx):
        nonlocal leaked
        while len(idx) > 1:
            h = len(idx) // 2; leaked += 1
            idx = idx[:h] if par(a, idx[:h]) != par(b, idx[:h]) else idx[h:]
        b[idx[0]] ^= 1; return int(idx[0])
    k1 = int(min(n, max(4, math.ceil(0.73 / max(q_est, 0.02)))))
    blocks_by_pass, owner = [], []
    for p in range(passes):
        k = min(n, k1 * 2 ** p, max(8, n // 4)) if p >= 4 else min(n, k1 * 2 ** p); perm = np.arange(n) if p == 0 else rng.permutation(n)
        blocks = [perm[i:i + k] for i in range(0, n, k)]; own = np.empty(n, int)
        for bi, blk in enumerate(blocks): own[blk] = bi
        blocks_by_pass.append(blocks); owner.append(own)
        for bi, blk in enumerate(blocks):
            leaked += 1
            if par(a, blk) != par(b, blk):
                stack = [bsearch(blk)]
                while stack:                                      # cascade: a fixed bit re-opens earlier blocks
                    pos = stack.pop()
                    for q in range(p):
                        qb = blocks_by_pass[q][owner[q][pos]]; leaked += 1
                        if par(a, qb) != par(b, qb): stack.append(bsearch(qb))
    return b, leaked

def toeplitz_hash(bits: np.ndarray, out_len: int, seed_bits: np.ndarray) -> np.ndarray:
    """Universal hashing over GF(2) with a Toeplitz matrix built from the public random seed (n+out_len-1 bits). Row-chunked to bound memory."""
    n = len(bits)
    if out_len <= 0 or n == 0: return np.zeros(0, dtype=np.int8)
    x = bits.astype(np.int32); out = np.empty(out_len, dtype=np.int8); cols = np.arange(n)[None, :] + (n - 1)
    for r0 in range(0, out_len, 256):
        r1 = min(out_len, r0 + 256); idx = np.arange(r0, r1)[:, None] - cols + 2 * (n - 1) + 0
        idx = np.arange(r0, r1)[:, None] - np.arange(n)[None, :] + (n - 1)
        out[r0:r1] = ((seed_bits[idx].astype(np.int32) @ x) & 1).astype(np.int8)
    return out

def key_length(n_key: int, q_upper: float, leak_ec: int) -> int:
    """Finite-key length: n(1 - h(Q_upper)) - leak_EC - 2 log2(1/eps_PA)   [simplified Tomamichel-style bound; NOT a full composable proof]."""
    return max(0, int(math.floor(n_key * (1 - h2(q_upper)) - leak_ec - 2 * math.log2(1 / EPS_PA))))

def pack(bits: np.ndarray) -> bytes:
    b = np.packbits(bits.astype(np.uint8)); return bytes(b)

def hkdf_sha256(ikm: bytes, info: bytes, length: int = 32, salt: Optional[bytes] = None) -> bytes:
    prk = _hmac(salt or b"\x00" * 32, ikm); out, t, i = b"", b"", 1
    while len(out) < length: t = _hmac(prk, t + info + bytes([i])); out += t; i += 1
    return out[:length]
def _hmac(key: bytes, msg: bytes) -> bytes:
    import hmac; return hmac.new(key, msg, hashlib.sha256).digest()

def fingerprint(key: bytes) -> str: return hashlib.sha256(b"fp|" + key).hexdigest()[:16]

def distill(alice: np.ndarray, bob: np.ndarray, q_sample: float, q_upper: float, rng: np.random.Generator) -> dict:
    """Error correction + confirmation + privacy amplification. Returns SECRET keys under `_alice_key`/`_bob_key` (never serialised by the API)."""
    n = len(alice); errors_before = int((alice != bob).sum())
    bob_c, leaked = cascade(alice, bob, max(q_sample, 0.005), rng)
    residual = int((alice != bob_c).sum())
    confirm = hashlib.sha256(pack(alice)).digest()[:8] == hashlib.sha256(pack(bob_c)).digest()[:8]; leaked += 64        # 64-bit hash comparison is disclosed
    ell = key_length(n, q_upper, leaked) if confirm else 0
    seed = rng.integers(0, 2, n + max(ell, 1) - 1).astype(np.int8)
    ka, kb = toeplitz_hash(alice, ell, seed), toeplitz_hash(bob_c, ell, seed)
    ideal_leak = n * h2(q_sample)
    return dict(n_in=n, errors_before=errors_before, errors_after_cascade=residual, leaked_bits=int(leaked), cascade_efficiency=(leaked - 64) / ideal_leak if ideal_leak > 0 else None,
                confirmation_passed=bool(confirm), final_length=int(ell), keys_identical=(bool(len(ka) == len(kb) and np.array_equal(ka, kb)) if ell > 0 else None),
                key_fingerprint=fingerprint(pack(ka)) if ell else None, _alice_key=ka, _bob_key=kb)

def aes_gcm_demo(key_a: np.ndarray, key_b: np.ndarray, message: str, context: bytes = b"qra-bb84") -> dict:
    """Alice encrypts with AES-256-GCM under HKDF(key_a); Bob decrypts with HKDF(key_b); a tampered ciphertext must be rejected."""
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    if len(key_a) < 128: return dict(performed=False, reason=f"distilled key has {len(key_a)} bits; at least 128 are needed. Increase the number of transmitted qubits.")
    ka = hkdf_sha256(pack(key_a), context); kb = hkdf_sha256(pack(key_b), context)
    nonce = os.urandom(12); raw = message.encode(); ct = AESGCM(ka).encrypt(nonce, raw, context)
    try: plain = AESGCM(kb).decrypt(nonce, ct, context).decode(); ok = plain == message
    except Exception: plain, ok = None, False
    bad = bytearray(ct); bad[0] ^= 1
    try: AESGCM(kb).decrypt(nonce, bytes(bad), context); caught = False
    except Exception: caught = True
    return dict(performed=True, cipher="AES-256-GCM", key_derivation="HKDF-SHA256 over the privacy-amplified key", security_strength_bits=int(min(len(key_a), 256)),
                ciphertext_hex=ct.hex(), nonce_hex=nonce.hex(), bob_decrypted=plain, bob_decrypted_matches=ok, tamper_rejected=caught, key_fingerprint=fingerprint(ka))

def bb84_run(n: int = 2048, *, eve: float = 0.0, noise: float = 0.0, noise_model: str = "depolarizing", loss_db: float = 0.0,
             detector_efficiency: float = 1.0, dark_count: float = 0.0, readout_error: float = 0.0, test_fraction: float = 0.25,
             seed: Optional[int] = 7, message: Optional[str] = None, trace: int = 512, postprocess: bool = True) -> dict:
    n = int(max(16, min(n, 20000))); eve = float(min(max(eve, 0), 1)); noise = float(min(max(noise, 0), 0.75))
    rng = np.random.default_rng(seed)
    ex = bb84_exchange(n, eve=eve, noise=noise, noise_model=noise_model, loss_db=loss_db, detector_efficiency=detector_efficiency, dark_count=dark_count, readout_error=readout_error, rng=rng)
    st = sift_and_estimate(ex, float(min(max(test_fraction, .05), .5)), rng)
    secure = st["tested"] > 0 and st["qber"] <= QBER_ABORT
    key_a = ex["a_bit"][st["key_idx"]]; key_b = ex["b_bit"][st["key_idx"]]
    post = distill(key_a, key_b, st["qber"], st["upper"], rng) if (secure and postprocess and len(key_a) >= 8) else None
    use = None
    if message is not None:
        use = aes_gcm_demo(post["_alice_key"], post["_bob_key"], message) if (post and post["confirmation_passed"] and post["final_length"] > 0) else dict(performed=False, reason="QBER gate failed or no distilled key; the key is discarded and no message is sent.")
    t = min(n, trace)
    rows = [dict(index=i, alice_bit=int(ex["a_bit"][i]), alice_basis="ZX"[int(ex["a_bas"][i])], eve_basis=("ZX"[int(ex["e_bas"][i])] if ex["e_mask"][i] else None),
                 bob_basis="ZX"[int(ex["b_bas"][i])], bob_bit=int(ex["b_bit"][i]) if ex["click"][i] else None, detected=bool(ex["click"][i]),
                 sifted=bool(ex["click"][i] and ex["a_bas"][i] == ex["b_bas"][i]), error=bool(ex["click"][i] and ex["a_bas"][i] == ex["b_bas"][i] and ex["a_bit"][i] != ex["b_bit"][i])) for i in range(t)]
    pub = None
    if post:
        pub = {k: v for k, v in post.items() if not k.startswith("_")}
    return dict(schema_version="qkd-core/v3", protocol="BB84", mode_label="software simulation (exact state-vector / Pauli-channel model)", simulation_only=True, seed=seed,
                config=dict(transmissions=n, eve_fraction=eve, noise=noise, noise_model=noise_model, loss_db=loss_db, detector_efficiency=detector_efficiency, dark_count=dark_count,
                            readout_error=readout_error, test_fraction=test_fraction, qber_abort_threshold=QBER_ABORT),
                stats=dict(sent=n, detected=int(ex["click"].sum()), eve_intercepted=int(ex["e_mask"].sum()), sifted=st["sifted"], tested=st["tested"], test_errors=st["test_errors"],
                           key_bits=int(len(key_a)), qber=st["qber"], qber_ci95=st["ci95"], qber_upper_bound=st["upper"], qber_upper_failure_prob=EPS_PE, qber_all_sifted_diagnostic=st["qber_sifted_all"],
                           qber_z_basis_diagnostic=st["qber_z_diagnostic"], qber_x_basis_diagnostic=st["qber_x_diagnostic"], theory_qber=theory_qber(noise, eve, noise_model) if loss_db == 0 and dark_count == 0 and readout_error == 0 else None,
                           secure=bool(secure), decision=("ABORT: QBER above threshold or no key" if not secure else ("RETAIN key" if (post or {}).get("final_length", 0) > 0 else "QBER OK but sample too small: finite-key bound leaves 0 secret bits; send more qubits")),
                           final_key_bits=(post or {}).get("final_length", 0), expected_detection_probability=10 ** (-loss_db / 10) * detector_efficiency),
                postprocessing=pub, key_use=use, rows=rows,
                events=[dict(stage="prepare", actor="Alice", detail=f"{n} random bits in random Z/X bases"), dict(stage="transmit", actor="Quantum channel / Eve", detail=f"Eve intercepted {int(ex['e_mask'].sum())}; {noise_model} noise p={noise}; detection probability {10 ** (-loss_db / 10) * detector_efficiency:.3g}"),
                        dict(stage="measure", actor="Bob", detail=f"{int(ex['click'].sum())} detections in random bases"), dict(stage="sift", actor="Alice <-> Bob", detail=f"{st['sifted']} matching-basis detections kept"),
                        dict(stage="qber", actor="Security check", detail=f"{st['test_errors']}/{st['tested']} sampled errors: QBER {st['qber']:.2%} (upper bound {st['upper']:.2%}, abort above {QBER_ABORT:.0%})"),
                        dict(stage="result", actor="Alice <-> Bob", detail=(f"Cascade leaked {pub['leaked_bits']} bits; privacy amplification -> {pub['final_length']} secret bits; identical={pub['keys_identical']}" if pub else "no key distilled"))],
                assumptions=["Eve intercept-resend on a random fraction of qubits, placed at Alice's output; channel noise acts after Eve.", "Single-photon source: no photon-number-splitting attack.", "Classical channel is authenticated (not modelled).",
                             "Key length uses a simplified finite-key bound (parameter-estimation failure 1e-4, hashing failure 1e-6); it is not a full composable security proof."],
                environment=environment(), _secret=dict(alice=post["_alice_key"], bob=post["_bob_key"]) if post else None)

def strip_secret(d: dict) -> dict:
    return {k: v for k, v in d.items() if k != "_secret"}

# ------------------------------------------------------------------ B92
def b92_run(n: int = 4000, *, eve: float = 0.0, noise: float = 0.0, noise_model: str = "depolarizing", test_fraction: float = 0.25, seed: Optional[int] = 7, trace: int = 256) -> dict:
    """B92: bit 0 -> |0>, bit 1 -> |+>. Bob measures in Z or X at random; a Z outcome '1' proves Alice sent |+> (bit 1), an X outcome '-' proves she sent |0> (bit 0)."""
    n = int(max(32, min(n, 40000))); rng = np.random.default_rng(seed)
    bit = rng.integers(0, 2, n); psi = np.where(bit[:, None] == 0, KET[0], KET[2])
    e_mask = rng.random(n) < eve
    if e_mask.any():
        idx = np.flatnonzero(e_mask); _, resent = measure(psi[idx], rng.integers(0, 2, len(idx)), rng); psi[idx] = resent
    psi = channel(psi, noise, noise_model, rng)
    bas = rng.integers(0, 2, n); out, _ = measure(psi, bas, rng)
    concl = out == 1                                        # Z->|1>, X->|-> : the only outcomes that exclude one of Alice's states
    inferred = np.where(bas == 0, 1, 0)
    k = int(concl.sum()); idx = np.flatnonzero(concl); err_all = int((inferred[idx] != bit[idx]).sum())
    m = max(1, round(k * test_fraction)) if k else 0; perm = rng.permutation(k) if k else np.zeros(0, int)
    t_idx = idx[perm[:m]]; k_idx = np.sort(idx[perm[m:]]); err_t = int((inferred[t_idx] != bit[t_idx]).sum()) if m else 0
    q = err_t / m if m else 0.0; up = wilson(err_t, m, Z_PE)["high"]
    secure = m > 0 and q <= QBER_ABORT
    post = distill(bit[k_idx].astype(np.int8), inferred[k_idx].astype(np.int8), q, up, rng) if (secure and len(k_idx) >= 8) else None
    rows = [dict(index=i, alice_bit=int(bit[i]), alice_state="|0>" if bit[i] == 0 else "|+>", bob_measurement="Z" if bas[i] == 0 else "X", bob_clicked=bool(concl[i]), inferred_bit=int(inferred[i]) if concl[i] else None,
                 error=bool(concl[i] and inferred[i] != bit[i])) for i in range(min(n, trace))]
    return dict(schema_version="qkd-core/v3", protocol="B92", mode_label="software simulation (exact state-vector model)", simulation_only=True, seed=seed,
                config=dict(transmissions=n, eve_fraction=eve, noise=noise, noise_model=noise_model, test_fraction=test_fraction),
                stats=dict(sent=n, conclusive=k, inconclusive=n - k, conclusive_rate=k / n, ideal_conclusive_rate=0.25, tested=m, test_errors=err_t, qber=q, qber_ci95=wilson(err_t, m), qber_upper_bound=up,
                           qber_all_conclusive_diagnostic=err_all / k if k else 0.0, secure=bool(secure), key_bits=int(len(k_idx)), final_key_bits=(post or {}).get("final_length", 0)),
                postprocessing={k_: v for k_, v in post.items() if not k_.startswith("_")} if post else None, rows=rows,
                comparison_with_bb84=[dict(aspect="States sent", bb84="4 (|0>,|1>,|+>,|->)", b92="2 non-orthogonal (|0>,|+>), overlap |<0|+>|^2 = 1/2"),
                                      dict(aspect="Ideal key yield per qubit", bb84="1/2 (matching bases) before testing", b92="1/4 (only exclusion outcomes are conclusive)"),
                                      dict(aspect="Ideal QBER", bb84="0", b92="0"), dict(aspect="Eve signature (full intercept-resend)", bb84="QBER = 25% of sifted bits", b92="QBER rises (≈ 1/3 of conclusive outcomes are wrong under full intercept-resend)"),
                                      dict(aspect="Loss handling", bb84="loss only lowers rate", b92="needs care: loss must not be confused with an inconclusive outcome (unmodelled here)")],
                assumptions=["Ideal single-photon source and projective detectors; lossless channel; Eve = projective intercept-resend in a random Z/X basis.", "The classical channel is authenticated."],
                environment=environment(), _secret=dict(alice=post["_alice_key"], bob=post["_bob_key"]) if post else None)

# ------------------------------------------------------------------ E91
def _ang_basis(theta: np.ndarray) -> np.ndarray:
    c, s = np.cos(theta), np.sin(theta); return np.stack([np.stack([c, s], -1), np.stack([-s, c], -1)], 1)    # (n, outcome, component)

def e91_run(n: int = 6000, *, eve: float = 0.0, noise: float = 0.0, noise_model: str = "depolarizing", seed: Optional[int] = 7, trace: int = 256) -> dict:
    """E91 with the singlet |psi-> = (|01>-|10>)/sqrt2. Alice measures at {0, 22.5, 45} deg, Bob at {22.5, 45, 67.5} deg (Hilbert-space angles).
    CHSH uses (a0,b0),(a0,b2),(a2,b0),(a2,b2); the key comes from the matching settings (22.5,22.5) and (45,45) where outcomes are perfectly anti-correlated.
    Eve intercept-resends Bob's qubit (random Z/X projective measurement on a fraction `eve` of pairs); noise is a one-qubit Pauli channel on Bob's qubit."""
    n = int(max(300, min(n, 60000))); rng = np.random.default_rng(seed)
    psi = np.zeros((n, 2, 2), dtype=complex); psi[:, 0, 1] = _S2; psi[:, 1, 0] = -_S2
    eve_mask = rng.random(n) < eve
    if eve_mask.any():
        idx = np.flatnonzero(eve_mask); eb = _ang_basis(np.where(rng.integers(0, 2, len(idx)) == 0, 0.0, math.pi / 4))
        amp = np.einsum("nkl,nol->nok", psi[idx], eb)                       # (n, eve outcome, alice component)
        p1 = (np.abs(amp[:, 1, :]) ** 2).sum(-1); o = (rng.random(len(idx)) < p1).astype(int)
        a_state = amp[np.arange(len(idx)), o]; a_state = a_state / np.linalg.norm(a_state, axis=1, keepdims=True)
        psi[idx] = np.einsum("nk,nl->nkl", a_state, eb[np.arange(len(idx)), o])
    if noise > 0:
        hit = rng.random(n) < noise
        w = np.where(hit, rng.integers(1, 4, n) if noise_model == "depolarizing" else (1 if noise_model == "bitflip" else 3), 0)
        psi = np.einsum("nkl,nml->nkm", psi, PAULI[w])
    ang_a = np.array([0.0, math.pi / 8, math.pi / 4]); ang_b = np.array([math.pi / 8, math.pi / 4, 3 * math.pi / 8])
    ia = rng.integers(0, 3, n); ib = rng.integers(0, 3, n)
    va, vb = _ang_basis(ang_a[ia]), _ang_basis(ang_b[ib])
    amp = np.einsum("nik,njl,nkl->nij", va, vb, psi); pr = (np.abs(amp) ** 2).reshape(n, 4); cdf = np.cumsum(pr / pr.sum(1, keepdims=True), 1)
    j = (rng.random(n)[:, None] > cdf).sum(1).clip(0, 3); a_out = np.where(j // 2 == 0, 1, -1); b_out = np.where(j % 2 == 0, 1, -1)
    rows = []; Es = {}
    for (x, y) in [(0, 0), (0, 2), (2, 0), (2, 2)]:
        m = (ia == x) & (ib == y); N = int(m.sum()); E = float((a_out[m] * b_out[m]).mean()) if N else 0.0
        Es[(x, y)] = (E, N, -math.cos(2 * (ang_a[x] - ang_b[y])))
        rows.append(dict(pair=f"A:{math.degrees(ang_a[x]):g}°, B:{math.degrees(ang_b[y]):g}°", pairs=N, E_observed=round(E, 4), E_ideal_singlet=round(Es[(x, y)][2], 4)))
    S = Es[(0, 0)][0] - Es[(0, 2)][0] + Es[(2, 0)][0] + Es[(2, 2)][0]
    sig = math.sqrt(sum((1 - e ** 2) / max(N, 1) for e, N, _ in Es.values()))
    km = ((ia == 1) & (ib == 0)) | ((ia == 2) & (ib == 1)); ka = (a_out[km] == -1).astype(np.int8); kb = (b_out[km] == 1).astype(np.int8)
    K = int(km.sum()); err = int((ka != kb).sum()); q = err / K if K else 0.0
    secure = abs(S) > 2.0 and q <= QBER_ABORT
    post = distill(ka, kb, q, wilson(err, K, Z_PE)["high"], rng) if (secure and K >= 64) else None
    return dict(schema_version="qkd-core/v3", protocol="E91", mode_label="software simulation (exact two-qubit state-vector model)", simulation_only=True, seed=seed,
                config=dict(pairs=n, eve_fraction=eve, noise=noise, noise_model=noise_model),
                stats=dict(pairs=n, S=S, abs_S=abs(S), S_sigma=sig, violation_sigma=(abs(S) - 2.0) / sig if sig else None, bell_violated=bool(abs(S) > 2.0), lhv_bound=2.0, tsirelson_bound=2 * math.sqrt(2),
                           sifted_key_bits=K, key_errors=err, qber=q, qber_ci95=wilson(err, K), secure=bool(secure), final_key_bits=(post or {}).get("final_length", 0),
                           decision="RETAIN key (Bell test passed and QBER below threshold)" if secure else "ABORT: no Bell violation or QBER too high"),
                chsh_rows=rows, postprocessing={k: v for k, v in post.items() if not k.startswith("_")} if post else None,
                rows=[dict(pair=i, alice_angle_deg=float(math.degrees(ang_a[ia[i]])), bob_angle_deg=float(math.degrees(ang_b[ib[i]])), alice_out=int(a_out[i]), bob_out=int(b_out[i]), key_pair=bool(km[i])) for i in range(min(n, trace))],
                assumptions=["Ideal singlet source and projective detectors; every pair detected (no detection-efficiency or locality loophole analysis: this is a Bell *screening* statistic, not device-independent QKD).",
                             "Eve = intercept-resend on Bob's qubit; she breaks entanglement, so |S| falls to about 1.41 < 2 under full interception.", "The classical channel is authenticated."],
                comparison_with_bb84=[dict(aspect="Security witness", bb84="QBER of a sampled subset", e91="CHSH |S| > 2 plus QBER of the matched-angle key"), dict(aspect="Source", bb84="Alice prepares states", e91="untrusted/ trusted pair source in the middle"),
                                      dict(aspect="Key yield", bb84="1/2 before testing", e91="2/9 of pairs (matching angle pairs)")],
                environment=environment(), _secret=dict(alice=post["_alice_key"], bob=post["_bob_key"]) if post else None)

# ------------------------------------------------------------------ QRNG and NIST SP 800-22 tests
_SP = {}
def _sp():
    if not _SP:
        from scipy.special import gammaincc; from scipy.stats import norm; _SP.update(gammaincc=gammaincc, norm=norm)
    return _SP
def _igamc(a, x): return float(_sp()['gammaincc'](a, x))
def _erfc(x): return math.erfc(x)

def nist_tests(bits: np.ndarray) -> dict:
    """Subset of NIST SP 800-22 rev1a: frequency (monobit), block frequency, runs, longest run of ones, cumulative sums, approximate entropy, serial.
    p >= 0.01 passes. Bits are a 0/1 array. n should be >= 1000 for meaningful results."""
    n = len(bits); out = {}; eps = bits.astype(int)
    s = int(2 * eps.sum() - n); out["monobit"] = _erfc(abs(s) / math.sqrt(n) / math.sqrt(2))
    M = 128; N = n // M
    if N >= 1: pi = eps[:N * M].reshape(N, M).mean(1); out["block_frequency"] = _igamc(N / 2, 4 * M * ((pi - .5) ** 2).sum() / 2)
    pi1 = eps.mean()
    if abs(pi1 - .5) < 2 / math.sqrt(n):
        v = 1 + int((eps[1:] != eps[:-1]).sum()); out["runs"] = _erfc(abs(v - 2 * n * pi1 * (1 - pi1)) / (2 * math.sqrt(2 * n) * pi1 * (1 - pi1)))
    else: out["runs"] = 0.0
    if n >= 6272: M, K, pis, vmin = 128, 5, [0.1174, 0.2430, 0.2493, 0.1752, 0.1027, 0.1124], 4
    elif n >= 128: M, K, pis, vmin = 8, 3, [0.2148, 0.3672, 0.2305, 0.1875], 1
    else: M = 0
    if M:
        N = n // M; blocks = eps[:N * M].reshape(N, M); counts = np.zeros(K + 1)
        for r in blocks:
            d = np.diff(np.concatenate([[0], r, [0]])); st = np.flatnonzero(d == 1); en = np.flatnonzero(d == -1)
            best = int((en - st).max()) if len(st) else 0
            counts[min(max(best, vmin) - vmin, K)] += 1
        chi = sum((counts[i] - N * pis[i]) ** 2 / (N * pis[i]) for i in range(K + 1)); out["longest_run_ones"] = _igamc(K / 2, chi / 2)
    x = 2 * eps - 1; z = np.abs(np.cumsum(x)).max()
    norm = _sp()['norm']
    ks = np.arange(int((-n / z + 1) // 4), int((n / z - 1) // 4) + 1); k2 = np.arange(int((-n / z - 3) // 4), int((n / z - 1) // 4) + 1)
    out["cumulative_sums"] = float(1 - (norm.cdf((4 * ks + 1) * z / math.sqrt(n)) - norm.cdf((4 * ks - 1) * z / math.sqrt(n))).sum() + (norm.cdf((4 * k2 + 3) * z / math.sqrt(n)) - norm.cdf((4 * k2 + 1) * z / math.sqrt(n))).sum())
    def psi2(m):
        if m == 0: return 0.0
        ext = np.concatenate([eps, eps[:m - 1]]); idx = np.zeros(n, int)
        for i in range(m): idx = idx * 2 + ext[i:i + n]
        c = np.bincount(idx, minlength=2 ** m); return float((2 ** m / n) * (c.astype(float) ** 2).sum() - n)
    m = 3; d1 = psi2(m) - psi2(m - 1); d2 = psi2(m) - 2 * psi2(m - 1) + psi2(m - 2)
    out["serial_1"] = _igamc(2 ** (m - 2), d1 / 2); out["serial_2"] = _igamc(2 ** (m - 3), d2 / 2)
    def phi(m):
        ext = np.concatenate([eps, eps[:m - 1]]); idx = np.zeros(n, int)
        for i in range(m): idx = idx * 2 + ext[i:i + n]
        c = np.bincount(idx, minlength=2 ** m) / n; c = c[c > 0]; return float((c * np.log(c)).sum())
    ap = phi(2) - phi(3); chi = 2 * n * (math.log(2) - ap); out["approximate_entropy"] = _igamc(2 ** 1, chi / 2)
    return {k: dict(p_value=float(v), passed=bool(v >= 0.01)) for k, v in out.items()}

def min_entropy_mcv(bits: np.ndarray) -> float:
    """NIST SP 800-90B most-common-value min-entropy estimate (bits per bit), 99% upper bound on the max probability."""
    n = len(bits); p = max(bits.mean(), 1 - bits.mean()); pu = min(1.0, p + 2.576 * math.sqrt(p * (1 - p) / (n - 1))); return -math.log2(pu)

def qrng_source(n: int, source: str, seed: Optional[int]) -> np.ndarray:
    rng = np.random.default_rng(seed if seed is not None else secrets.randbits(63))
    if source == "aer_hadamard":
        from qiskit import QuantumCircuit; from qiskit_aer import AerSimulator
        w = 8; qc = QuantumCircuit(w, w); qc.h(range(w)); qc.measure(range(w), range(w)); shots = math.ceil(n / w)
        mem = AerSimulator().run(qc, shots=shots, memory=True, seed_simulator=int(rng.integers(1, 2 ** 31 - 1))).result().get_memory()
        return np.array([int(c) for s in mem for c in s.replace(" ", "")][:n], dtype=np.int8)
    if source == "ideal_prng": return rng.integers(0, 2, n).astype(np.int8)
    if source == "biased_control": return (rng.random(n) < 0.55).astype(np.int8)                       # negative control: 55% ones
    if source == "correlated_control":                                                                    # negative control: sticky Markov chain
        b = np.empty(n, np.int8); b[0] = rng.integers(0, 2); stay = rng.random(n) < 0.6
        for i in range(1, n): b[i] = b[i - 1] if stay[i] else 1 - b[i - 1]
        return b
    raise ValueError("unknown QRNG source")

@_cached
def qrng_run(bits: int = 4096, *, source: str = "aer_hadamard", seed: Optional[int] = 7, streams: int = 100, stream_bits: int = 1024, extract: bool = True) -> dict:
    n = int(max(1000, min(bits, 200000)))
    raw = qrng_source(n, source, seed); tests = nist_tests(raw)
    ext = None
    if extract:
        r = np.random.default_rng((seed or 0) + 99); ell = int(max(0, math.floor(n * min_entropy_mcv(raw)) - 64)); ell = min(ell, 8192)
        out = toeplitz_hash(raw[:n if n <= 12000 else 12000], ell, r.integers(0, 2, min(n, 12000) + ell - 1).astype(np.int8)) if ell >= 1000 else None
        ext = dict(performed=out is not None, method="Toeplitz two-universal hashing of the raw bits to the 90B min-entropy bound minus 64 bits", output_bits=int(len(out)) if out is not None else 0,
                   tests=nist_tests(out) if out is not None else None)
    pass_prop = {}; alpha = 0.01
    streams = int(max(10, min(streams, 300))); stream_bits = int(max(512, min(stream_bits, 4096))); res = {}
    allbits = qrng_source(streams * stream_bits, source, (seed or 0) * 100003 + 1)          # one simulator call for every stream
    for s_ in range(streams):
        sb = allbits[s_ * stream_bits:(s_ + 1) * stream_bits]
        for k, v in nist_tests(sb).items(): res.setdefault(k, []).append(v["p_value"] >= alpha)
    ph = 1 - alpha; lo = ph - 3 * math.sqrt(ph * (1 - ph) / streams)
    for k, v in res.items(): pass_prop[k] = dict(proportion_passed=float(np.mean(v)), acceptable_min=lo, ok=bool(np.mean(v) >= lo))
    labels = {"aer_hadamard": "simulated quantum measurement (Qiskit Aer, H|0> on 8 qubits)", "ideal_prng": "classical PRNG (control)", "biased_control": "defective control: 55% ones", "correlated_control": "defective control: sticky Markov chain"}
    ones = int(raw.sum())
    return dict(schema_version="qkd-core/v3", protocol="QRNG", mode_label="software simulation; NOT a physical entropy source" if source == "aer_hadamard" else "negative/positive control", simulation_only=True, seed=seed,
                config=dict(bits=n, source=source, streams=streams, stream_bits=stream_bits), source_description=labels[source],
                stats=dict(bits=n, ones=ones, zeros=n - ones, ones_ratio=ones / n, min_entropy_per_bit_mcv=min_entropy_mcv(raw), all_tests_passed=bool(all(v["passed"] for v in tests.values())), tests_passed=int(sum(v["passed"] for v in tests.values())), tests_total=len(tests)),
                nist_tests=tests, pass_proportions=pass_prop, extraction=ext, random_bits_preview="".join(map(str, raw[:512].tolist())),
                limitations=["Aer samples the ideal H|0> distribution with a classical PRNG: bits are statistically uniform by construction. The tests validate the pipeline and expose defective sources (see controls); they cannot certify physical randomness.",
                             "A physical QRNG would need a real entropy source and a 90B-style entropy assessment; none is claimed here.", "NIST SP 800-22 p-values are screening evidence, not certification."],
                environment=environment())

# ------------------------------------------------------------------ QBER study (noise vs eavesdropping)
@_cached
def qber_study(n: int = 2000, trials: int = 100, noises=(0, .01, .03, .05, .08, .11, .15), eves=(0, .25, .5, .75, 1.0), noise_model: str = "depolarizing", seed: int = 7, calib_bits: int = 100000, include_raw: bool = False) -> dict:
    """Monte-Carlo grid of (channel noise x Eve fraction). Each cell = `trials` independent BB84 exchanges with distinct seeds.
    Alice and Bob observe only the sampled QBER; the per-basis QBERs below are an omniscient diagnostic showing which error signatures differ."""
    trials = int(max(10, min(trials, 1000))); n = int(max(200, min(n, 20000))); cells = []; raw = []
    for pn, p in enumerate(noises):
        for fe, f in enumerate(eves):
            rng = np.random.default_rng([seed, pn, fe]); ex = bb84_exchange(n * trials, eve=f, noise=p, noise_model=noise_model, rng=rng)        # all trials of a cell in one vectorised batch
            sh = lambda a: a.reshape(trials, n)
            sift = sh(ex["click"] & (ex["a_bas"] == ex["b_bas"])); err = sh(ex["a_bit"] != ex["b_bit"]) & sift; za = sh(ex["a_bas"] == 0) & sift; xa = sift & ~za
            test = sift & (rng.random((trials, n)) < 0.25); tn = test.sum(1); te = (err & test).sum(1)
            qs = np.where(tn > 0, te / np.maximum(tn, 1), 0.0); qz = (err & za).sum(1) / np.maximum(za.sum(1), 1); qx = (err & xa).sum(1) / np.maximum(xa.sum(1), 1); ab = int((qs > QBER_ABORT).sum())
            if include_raw:
                for t in range(trials): raw.append(dict(noise=p, eve=f, trial=t, qber_sample=float(qs[t]), qber_z=float(qz[t]), qber_x=float(qx[t]), sifted=int(sift[t].sum()), aborted=int(qs[t] > QBER_ABORT)))
            m, sd = float(np.mean(qs)), float(np.std(qs, ddof=1)); th = theory_qber(p, f, noise_model)
            cells.append(dict(noise=p, eve=f, trials=trials, mean_qber=m, std_qber=sd, ci95=1.96 * sd / math.sqrt(trials), min_qber=float(min(qs)), max_qber=float(max(qs)), theory_qber=th,
                              abort_rate=ab / trials, mean_qber_z=float(np.mean(qz)), mean_qber_x=float(np.mean(qx)), asymmetry=abs(float(np.mean(qz)) - float(np.mean(qx)))))
    # calibration: characterise the channel noise on a no-Eve run, then test whether a later run exceeds it
    sep = []
    for p in noises:
        rng = np.random.default_rng([seed, 999, int(p * 1e4)]); cal = sift_and_estimate(bb84_exchange(calib_bits, eve=0, noise=p, noise_model=noise_model, rng=rng), 1.0, rng); q0 = cal["qber"]
        for f in eves:
            rng = np.random.default_rng([seed, 998, int(p * 1e4), int(f * 100)]); obs = sift_and_estimate(bb84_exchange(n, eve=f, noise=p, noise_model=noise_model, rng=rng), .25, rng)
            kk, mm = obs["test_errors"], obs["tested"]; se = math.sqrt(max(q0 * (1 - q0), 1e-9) / max(mm, 1)); zst = (obs["qber"] - q0) / se if se else 0.0
            pval = float(1 - _sp()['norm'].cdf(zst)); fh = max(0.0, (obs["qber"] - q0) / (0.25 * (1 - 2 * q0))) if q0 < .5 else None
            sep.append(dict(noise=p, eve_true=f, calibrated_noise_qber=q0, observed_qber=obs["qber"], z=zst, p_value_excess=pval, eve_detected_at_1pct=bool(pval < 0.01), eve_fraction_estimate=fh))
    tp = [dict(noise_only=pn, eve_only_equivalent=min(1.0, 4 * (theory_qber(pn, 0, noise_model))), qber=theory_qber(pn, 0, noise_model)) for pn in noises]
    return dict(schema_version="qkd-core/v3", protocol="BB84-QBER-study", mode_label="software simulation (Monte Carlo)", simulation_only=True, seed=seed,
                config=dict(transmissions_per_trial=n, trials_per_cell=trials, noises=list(noises), eve_fractions=list(eves), noise_model=noise_model, calibration_bits=calib_bits, rng="numpy PCG64, seed sequence [seed, noise_index, eve_index, trial]"),
                cells=cells, separation=sep, iso_qber=tp, raw=raw if include_raw else None, raw_rows=len(raw),
                conclusions=["QBER alone cannot tell channel noise from an eavesdropper: the same QBER arises from noise-only and from Eve-only settings (see iso_qber). BB84 security therefore ATTRIBUTES ALL ERRORS TO EVE; noise only costs key rate.",
                             "Full intercept-resend adds ~25% QBER; the abort threshold (11%) is crossed for Eve fractions above roughly 44% on a clean channel.",
                             "Asymmetric channel noise (bit-flip or dephasing) shows different Z- and X-basis QBERs, while intercept-resend and depolarizing noise are symmetric; a calibrated baseline lets Alice and Bob test for an EXCESS error rate and estimate the interception fraction.",
                             "Excess-error detection needs a trusted calibration of the channel noise; a noise level an eavesdropper can hide under is not distinguishable from her presence."],
                environment=environment())
