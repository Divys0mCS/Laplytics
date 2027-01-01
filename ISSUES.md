# Current telemetry validation backlog

The older research-focused issue assessment is superseded by this backlog.
Use Git history for the previous analysis. Items below are open acceptance
work, not claims that previously implemented features are broken.

| Priority | Item | Required evidence |
| --- | --- | --- |
| P0 | Historical source integration | Authorized source examples, schema and identity validation, repeatable imports, measured coverage |
| P0 | Processed versus raw data | Preserve source classification; never infer independent observation timestamps from processed lap-relative values |
| P0 | Historical explorer | Real lap comparison with correct units, missing channels, delta boundaries and CSV outputs |
| P1 | Active-provider qualification | Actual approved session access, source/receipt semantics, packet quality and reconnect evidence |
| P1 | Real-time streaming integration | Bounded stream state and browser updates sourced from qualified real observations |
| P1 | Sustained reliability | Session-length and host-duration observations, disconnect recovery, resource limits and alerts |
| P2 | Public release | Rights, access control, upstream rate budget, backups, TLS, deployment and rollback review |

Synthetic fixtures are valuable regression checks but cannot close the
real-source or hosting acceptance items by themselves.
