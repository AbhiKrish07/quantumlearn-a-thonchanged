# QKD Judge Evidence Bundle

## Reproducible run

- Run ID: `qkd-7-128-100`
- Command: `python3 -m communication_evidence`
- Seed: `7`
- Transmissions: `128`
- Repeated QBER trials: `100`
- Expected: baseline QBER near 0, Eve QBER near 25%, secure showcase retains a key below threshold.

## End-to-end showcase

Objective: Show a complete QKD path from Alice preparation to authenticated key use.

1. **Alice prep** — Prepared 128 random bits and bases
2. **Channel / Eve** — Transmitted 128 encoded qubits
3. **Bob measurement** — Measured 128 qubits with random bases
4. **Basis comparison and sifting** — Kept 68 matching-basis positions
5. **QBER and security check** — Sample QBER 0.00% (abort threshold 11.00%)
6. **Key use** — Secure key retained

### Actual output

```json
{
  "sifted_bits": 68,
  "qber": 0.0,
  "qber_interval": {
    "low": 0.0,
    "high": 0.18432366037156456,
    "estimate": 0.0,
    "confidence": 0.95
  },
  "secure": true,
  "key_use": {
    "ciphertext_b64": "xLFim7I13G2Ou1XdHRmek66oBLVKdBqTdSA=",
    "bytes": 26,
    "key_exposed": false,
    "scheme": "educational_hash_stream_cipher",
    "verification": {
      "sha256": "38bd6b3dfb0b16cf152a5695c1c330be4e3b32047895830bd8642002364323fc",
      "verified": true
    }
  }
}
```

## Finite-key disclosure

The BB84 output includes sample size, sample errors, Wilson QBER interval, error-correction leakage, smooth-min-entropy estimate, privacy-amplification output length, and failure probability. This is an estimate only; no composable finite-key proof is claimed.

## Protocol comparison

| Protocol | Yield | QBER | Eve signal | Loss sensitivity | Assumptions |
|---|---:|---:|---|---|---|
| BB84 | 0.398 | 0.00% | sample QBER | basis sifting and detector loss | parameterized simulation; measured device data not claimed |
| B92 | 0.586 | 0.00% | conclusive-outcome QBER | non-orthogonal measurement loss | idealized POVM model |
| E91 | 1.000 | 0.00% | CHSH/Bell statistic | coincidence and detector loss | idealized entangled-pair source |

## Raw evidence

`judge_bundle.json`, `comparison.json`, `showcase.json`, `qber_sweep.json`, `qber_sweep.csv`, `qber_plot.txt`, `environment.json`, and `requirements.lock.txt`.
