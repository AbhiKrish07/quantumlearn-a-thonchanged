# Phase 7: Auditable communication results

Communication runs now render their protocol result directly in the main run
view instead of only showing a completed step. BB84 displays sifted bits,
tested bits, QBER, threshold, Eve interceptions, and the retain/abort decision;
network runs display link counts and end-to-end status; QRNG runs display bit
count, bias, and entropy provenance.

This keeps the judge-facing behavior explainable while preserving the stable
API and navigation. Any hardware or published-data comparison must still carry
its source and calibration metadata.
