# Phase 4: Real-world readiness

The BB84 run contract now accepts hardware-style calibration parameters:
channel loss in dB, detector efficiency, and dark-count rate. Results expose an
expected detection rate and preserve those parameters in the benchmark block so
an experimental run can be compared with the same configuration.

The current engine remains a parameterized simulation. It does not label these
values as measured data. Before the hackathon presentation, add versioned
fixtures for the selected real device or published experiment with source URL,
device/backend name, acquisition date, shots, calibration settings, and raw
observations. The judge-facing report should then show simulated and measured
curves separately.
