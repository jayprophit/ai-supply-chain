# WP004-B — Inventory commitment accounting (bounded work package)

Commit adds an explicit commitment-reconciliation model on top of candidate v3's
"min(free warehouse inventory, eligible lot inventory)" rule. No change to existing bookings;
purely additive reconciliation ledger + report.

## Model

- **physical** = inventory.on_hand
- **warehouse_hold** = inventory.reserved (legacy warehouse-level hold)
- **lot_reserved** = Σ stock_batches.reserved for that warehouse line
- **verified_overlap** = Σ active `commitment_overlaps.qty` (explicit relationship records linking a warehouse hold and a specific lot's reservation)
- **distinct_committed** = warehouse_hold + lot_reserved − verified_overlap
- **uncommitted** = max(0, physical − distinct_committed); `oversold` flag + `oversold_by` when commitments exceed physical
- **eligible_lot_unreserved** = Σ (qty − reserved) over available, non-recalled, unexpired lots
- **saleable** = min(uncommitted, eligible_lot_unreserved) when lots exist; else uncommitted

Overlap constraints: per-batch verified overlap ≤ batch.reserved; per-warehouse verified overlap ≤ inventory.reserved;
batch must belong to the inventory item. Overlaps are append/release audited (event `CommitmentOverlapVerified` /
`CommitmentOverlapReleased`, audit actions `commitment.overlap`). Releases recompute; double release refused.

Illustrative example (test): physical 100, warehouse hold 20, lot reservation 30, verified overlap 10
→ distinct committed 40, uncommitted 60, saleable 60. Oversold example: physical 35, distinct 50 → oversold_by 15.

## API

- `GET /api/commitment-reconciliation` — per-warehouse report + totals
- `GET /api/inventory/{id}/commitments` — single warehouse line report
- `POST /api/commitment-overlaps` {inventory_id, batch_id, qty, note}
- `POST /api/commitment-overlaps/{id}/release`

## Qualification (local)

- 247 Python tests pass (240 candidate v3 + 7 new commitment tests in backend/tests/test_commitments.py)
- No frontend change; 113 in-app JS checks unaffected (last run: pass)
- Hosted CI still outstanding: PR creation remains blocked (token lacks Pull requests: write; github_api body-as-string 422)

## Not covered (still open)

Order/dispatch allocations are not yet first-class commitment entities; overlap records are operator-verified
relationships, not derived automatically; historical opening balances still not migrated; multi-line atomicity,
proof of dispatch/receipt, original-lot return identity and tenant/auth remain open. OD-001 licence open.
