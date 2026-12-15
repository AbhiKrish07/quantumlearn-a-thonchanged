# Phase 2: BB84 backend

The communication endpoint now runs a dependency-free BB84 protocol engine while retaining the Phase 1 route and core fields (`sent`, `received`, `mismatches`, `observed_error_rate`, and `events`). It models Alice's random bits and bases, Bob's measurements, optional intercept-resend Eve, channel flips, basis sifting, test sampling, QBER, and abort/key-retain decisions.

`eve_probability`, `test_fraction`, and `channel_error` are optional request parameters. A fixed seed makes every run replayable for debugging and judging.

The simulator is still an educational model, not a claim of hardware security. The current tests validate protocol invariants and the standard 11% asymptotic QBER abort bound. Hardware/field benchmark data should be added as a separately versioned fixture with its source, device, date, and calibration metadata before presenting it as real-world validation.
