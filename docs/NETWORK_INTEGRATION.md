# QLT d2 networking integration

The application backend now carries the networking contract from `QLT d2` into
`POST /api/communication/run` with `mode: "network"`. The UI keeps the existing
communication command and renders the per-link QBER, end-to-end status, AES-GCM
delivery, and tamper result.

Supported request fields are `link1_channel_error`, `link1_eve_probability`,
`link2_channel_error`, and `link2_eve_probability`; the existing shared
`channel_error` and `eve_probability` values remain the defaults. A failed hop
blocks the payload and records a security incident. A successful run derives
hop keys from the reconciled BB84 link results, wraps a session key with a
link-specific XOR forwarding mask, then authenticates the payload with
AES-256-GCM. Secret link bits are not returned by the QRA API.

The source networking project remains a simulation: trusted relays are trusted,
the classical channel is assumed authenticated, and no deployed optical link is
claimed. QLT's own `verify_all_processes.py` was run after inspection and passed
12/12 checks.
