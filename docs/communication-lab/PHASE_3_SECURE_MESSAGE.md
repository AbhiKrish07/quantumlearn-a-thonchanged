# Phase 3: Secure-message demonstration

Phase 3 adds an optional message demonstration to the existing BB84 run. When
the sampled QBER is below the abort threshold, the engine derives a short
one-time-pad stream from the sifted Alice key and returns only base64
ciphertext. If the check fails, encryption is refused and the result explains
why. Raw key bits are never returned by the API.

This is a transparent educational demonstration. It does not claim production
cryptographic security, authenticated classical-channel guarantees, or
hardware validation. The next review milestone is adding versioned real-device
benchmark fixtures with provenance and calibration metadata.
