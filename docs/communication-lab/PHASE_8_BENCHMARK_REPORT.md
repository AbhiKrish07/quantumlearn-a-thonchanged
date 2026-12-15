# Phase 8: Real-world benchmark report

Phase 8 adds a cited benchmark catalog and `/api/communication/benchmarks`.
The first fixture is a published 3.5 km deployed-fiber BB84 field measurement:
4.0 dB loss, 5.0% QBER, 585.9 bps secure-key rate, and 37.5% detector
efficiency. The fixture preserves its DOI, link/device description, and
measurement status so the UI can separate external measurements from local
simulation output.

This closes the provenance gap for the reference report, but does not turn the
local simulator into certified hardware. The secure-message demo remains
educational, and the trusted-node network remains trusted-relay QKD.
