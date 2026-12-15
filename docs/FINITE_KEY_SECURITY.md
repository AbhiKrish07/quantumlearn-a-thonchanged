# Finite-key security calculation

This project uses BB84 with random basis selection, parameter estimation on a
public sample, and an authenticated classical channel. For a sample of `m`
bits with `k` observed errors, the reported QBER is `q=k/m`. The Wilson 95%
interval is reported for estimation, while the conservative one-sided bound is

`q_upper = q + sqrt(log(2/delta)/(2m))`, with `delta = 1e-9`.

The raw key has `n_key` remaining bits. Error-correction leakage is estimated as
`leak_EC = ceil(1.2 * n_key * h2(q))`, where `h2` is binary entropy and 1.2 is
an explicit efficiency assumption. The estimated extractable length is

`ell = floor(n_key * (1 - h2(q_upper)) - leak_EC)`.

The implementation caps the SHA-256 demonstration extractor at 256 bits and
reports `epsilon_PA = 1e-9`. This is a conservative educational estimate, not
a composable security proof: no interactive LDPC/CASCADE transcript, universal
hash family proof, or device-independent bound is claimed.
