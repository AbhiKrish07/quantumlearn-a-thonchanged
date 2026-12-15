# Communication Lab — Phase 0 Architecture

This feature extends Qubit Research without replacing the existing circuit
simulator. Gate circuits and communication protocols share the application
shell, run storage, slash-command entry point, and result renderer, but use
different simulation engines.

## Scope for the problem statement

The first communication milestone is a reproducible, educational BB84
simulation. It must show Alice's preparation, the channel, Bob's measurement,
basis comparison, sifting, QBER estimation, and an accept/abort decision.
Channel noise and deliberate intercept-resend activity are separate inputs.
Every run is simulation-only and must expose its assumptions.

The later milestones are a secure-message demonstration, QRNG or one secondary
protocol, and a small trusted-node network. Hardware execution is outside this
feature's first scope.

## Application boundary

```text
qra/ui/app.js
  /communicate ...
        |
        v
qra/server.py  POST /api/communication/run
        |
        +--> qra/communication.py       protocol engine
        +--> qra/communication_bb84.py   Phase 2 BB84 implementation
        +--> qra/communication_network.py later trusted-node engine
        |
        v
versioned communication run result
        |
        +--> result timeline and metrics
        +--> saved/replayable run
        +--> JSON/CSV experiment export
```

The IBM QUANT and BioShield frontends are not dependencies of this boundary.
Their backend algorithms may be evaluated as references, but their UI, routes,
branding, and application stacks are not imported into Qubit Research.

## Shared run contract

Requests use a protocol-specific configuration while keeping common fields
stable:

```json
{
  "protocol": "bb84",
  "transmissions": 4096,
  "channel": {"error_rate": 0.02},
  "eve": {"mode": "intercept_resend", "rate": 1.0},
  "seed": 7
}
```

Every result must include:

```json
{
  "schema_version": "communication-run/v1",
  "protocol": "bb84",
  "simulation_only": true,
  "seed": 7,
  "config": {},
  "stats": {},
  "events": [],
  "limitations": []
}
```

Protocol-specific fields belong inside `stats`, `events`, or `config`; they
must not change the top-level contract. A run is reproducible when the same
protocol, configuration, seed, engine version, and dependency versions produce
the same raw result.

## Phase 0 acceptance checklist

- [x] Existing circuit simulator remains unchanged.
- [x] `/communicate` is the communication entry point.
- [x] Communication runs have a versioned result shape.
- [x] The current basic channel scaffold is explicitly simulation-only.
- [x] Agree on BB84 field names with the backend owner.
- [x] Add a BB84 engine without copying any IBM/BioShield frontend.
- [x] Add ideal-link, noise, and Eve reference cases before UI polish.
- [x] Preserve raw configuration, seed, events, and result metrics for replay.

## Definition of done for Phase 0

The team can implement the BB84 backend and UI independently against the
request/result contract above. A review can identify whether a future result
comes from the basic scaffold, BB84, or a network engine without guessing from
the UI.
