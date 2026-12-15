# Phase 6: QRNG secondary protocol

Phase 6 adds a QRNG lab mode to the communication endpoint and slash command.
It reports the generated bit stream, zeros/ones balance, bias, min-entropy
estimate, and entropy-source provenance. A seeded run is replayable for tests;
an unseeded run uses the operating system entropy source.

The result explicitly says that OS entropy is not a measured quantum device.
Production QRNG claims require a certified quantum entropy source and its
measurement record.
