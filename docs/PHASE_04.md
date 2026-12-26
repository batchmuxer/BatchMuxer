# Checkpoint 04 — Persistence, scheduler and API

Implemented SQLAlchemy SQLite storage and Alembic migrations (0001 schema, 0002 active destination reservations), persistent inspections/templates/plans/approvals, idempotent queue submission, atomic job claims, progress, cancellation, crash recovery, output reservation, OS-level single-scheduler lock, job result/artifact persistence and CLI queue controls.

FastAPI now exposes authenticated tools, acquisition, sessions, templates, preview, metadata, plan/review/approve/enqueue and job status/cancel/log routes. Authorized filesystem roots and a separate state directory are required; network access needs both server and request consent. Approval is created server-side only after explicit confirmation and exact stored digest review. No execution route accepts arbitrary commands or caller-issued approval.

Verification: all 7 Phase 4 tests passed, including SQLite reopen/migration, duplicate destination reservation, scheduler lock and interrupted state recovery, real probe + authenticated API plan generation and mocked worker cancellation. Worker execution and real external tool coverage remain subject to Phase 3 limitations. Single-operator service, not a hardened multi-tenant host; local filesystem race and remote TLS/security hardening remain.

Final checkpoint follow-up: the persistent queue and authenticated API also completed the full real React-driven mux, publication and log retrieval in Phase 5.
