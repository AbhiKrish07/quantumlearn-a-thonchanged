# Communication Lab — Phase 1 Basic Simulation

Phase 1 provides the first working communication-lab slice while the BB84
backend is developed. It is intentionally a classical bit-channel scaffold;
it is not presented as a quantum protocol.

## Available now

- `/communicate basic` from the command box.
- Simulator navigation dropdown with Circuit simulator and Communication simulator.
- Communication simulator page with basic and noisy run buttons.
- `POST /api/communication/run` with transmission count, channel error, and seed.
- Versioned result containing configuration, statistics, ordered events, and limitations.
- Deterministic replay tests.

## Acceptance checks

- A clean run reports zero observed channel errors for its fixed seed.
- A noisy run reports the observed error rate and preserves its seed.
- The event order is Prepare → Transmit → Measure → Compare → Result.
- The result is labeled `simulation_only` and `basic-bit-channel`.
- No IBM QUANT or BioShield frontend code is imported.
- The UI makes the future BB84 path visible without claiming it is complete.

## Next implementation target

Keep the navigation and API contract stable. Add the BB84 engine behind the
same Communication simulator view, then expose basis choices, sifting, QBER,
Eve, and accept/abort decisions as protocol-specific fields.
