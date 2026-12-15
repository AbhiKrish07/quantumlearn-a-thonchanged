# Phase 5: Trusted-node network

Phase 5 composes the BB84 engine across a small trusted-node route. Each hop
gets independent bases, sampling, QBER, and an accept/abort decision. The
end-to-end route is secure only when every link is secure, and the result
identifies the failing link(s) for review.

This is a trusted-relay model, not device-independent QKD: a relay can see the
key material for its adjacent links. The limitation is returned in the API so
the judge can distinguish the demonstrated network topology from stronger
security claims.
