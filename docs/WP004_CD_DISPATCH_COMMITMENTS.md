# WP004-B hardening + WP004-C — dispatch, proof and receipt (bounded addendum)

Local candidate on `review/wp004-candidate-v3`. Main unchanged (`72f670c`). Hosted CI still outstanding
(PR not created: token lacks Pull requests: write; github_api body-as-string 422).

## Track B hardening (ASC-COM-F001..F005)
- `add_commitment_overlap` is atomic (`BEGIN IMMEDIATE`), validates bounds inside the transaction and supports
  `idempotency_key` (UNIQUE partial index → replay returns the same overlap; concurrent duplicate keys cannot double-count).
- New `POST /api/inventory/{id}/hold` sets the warehouse hold; new `_reconcile_overlaps()` trims/releases active
  overlaps (newest first, partial trim recorded, released overlaps evented `CommitmentOverlapAdjusted`) after hold
  reduction, reservation release (`POST /api/reservations/{id}/release` returns `overlap_adjustments`) and explicit
  reconciliation. Verified overlap can never exceed min(warehouse hold, lot reservations).

## Track C — atomic multi-line dispatch, proof of dispatch, receipt reconciliation
- `POST /api/dispatch` {reference, dispatched_by, evidence_ref, strategy, idempotency_key, lines:[{inventory_id, qty}]}:
  validates and allocates every line (FEFO/FIFO/LIFO over eligible lots; unbatched inventory falls back to
  warehouse-free stock) **before any write**; any failing line rejects the whole dispatch with `errors` and zero
  stock changes. On success (one `BEGIN IMMEDIATE` txn): batch qty consumed (`qty` = physical remaining, reserved kept),
  inventory on_hand decremented, stock movement per line, `dispatch_proofs` row with lines/lots/serials/expiry,
  dispatcher identity, evidence ref and SHA-256 `payload_hash`. `idempotency_key` prevents double consumption.
- `POST /api/dispatches/{id}/receipt` {received_qty, damaged_qty, missing_qty, condition, received_by, evidence_ref, notes}:
  requires received + damaged + missing == dispatched total (422 otherwise), writes `receipt_proofs`; status
  `received` or `discrepancy`; second receipt on the same dispatch refused (409).
- `GET /api/dispatches` lists proofs with latest receipt.
- Tables 46 → 48; endpoints 99 → 103; backend version 1.7.2.

## Local evidence
- **257/257 Python tests pass** (247 + 10 new in `backend/tests/test_dispatch.py`, including a two-connection
  threaded concurrent-overlap race: exactly one of two 15-unit overlapping requests (hold 20) succeeds).
- Frontend unchanged since last verified 113 in-app JS checks; Node lifecycle assertions still pending hosted CI.

## Not covered
Order-linked allocations as first-class commitments, historical checkpoint reconstruction (WP004-D), opening-balance
migration, proof-of-receipt restocking into destination lots, auth/tenancy, deployment, OD-001 licence.
