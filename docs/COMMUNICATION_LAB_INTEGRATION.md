# Communication Lab integration

The supplied `Communication_Lab_Final` simulator is available through the main
QRA backend at `POST /api/communication/run` with `mode: "lab"`. Select a
`lab_protocol` of `bb84`, `b92`, `e91`, `qrng`, `qber`, or `network`.

The frontend uses the existing communication result surface and styling. The
lab response keeps its richer output: Qiskit Aer circuit/QASM metadata, Bloch
vectors, per-shot traces, CHSH tables, repeated QBER grids, QRNG diagnostics,
and trusted-node hop records. It is therefore connected to the same API,
command flow, navigation, and result renderer instead of opening a separate
application.

All lab modes are explicitly labeled simulations. Qiskit Aer is a classical
simulator; the lab does not claim physical quantum-device measurements.
