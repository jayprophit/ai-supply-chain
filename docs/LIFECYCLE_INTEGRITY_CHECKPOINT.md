# Stock lifecycle integrity checkpoint (local candidate)

The stock lifecycle API now evaluates lot availability consistently for allocation,
fulfilment quotes and lot display. An open recall overrides an available label,
including a newly registered matching lot. Recall updates and release of affected
reservations are committed together. Quantity/date validation rejects malformed
records before adding stock; invalid legacy expiry/quantity data fails closed.
The API serializes requests sharing its SQLite connection; this does not claim
multi-host concurrency or production qualification.

The Inventory view adds read-only lot/reservation/recall evidence. Missing data
is explicit; offline seed snapshots never represent current sellable quantities
or claim recall clearance. Demo stock edits do not synchronize the lifecycle
snapshot. The browser view does not raise orders or change recalls.

Local checks:
```
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=backend python -m unittest discover -s backend/tests -v
node tools/test_lifecycle_view.js
```

Neither this candidate nor the tests contact suppliers, make purchases,
deploy software, or execute financial transactions. Existing audit/event emission
after the database transaction remains an integration consideration.

Decentralised roadmap only (not implemented): a privacy-preserving, independently
reviewed audit commitment may bind approved event summaries to a local append-only
log and optionally publish an aggregate commitment through an explicitly authorised
Nostr/blockchain adapter. Keep supplier, customer, order and inventory details
off-chain and out of public relay events. Key custody, consent, retention,
reconciliation, remote interoperability and actual independent verification remain
separate qualification gates. No live relay or blockchain transaction was used.

### Dashboard qualification addendum

The lifecycle section exposes semantic headings and list roles. Open recall records
are shown first, exact fractional quantities are preserved, unavailable or malformed
values are explicit, and mixed live/seed responses cannot display as authoritative.
The built-in Node test covers these checks, including synthetic network failure.
A full browser-based accessibility/layout evaluation remains separate; the local
Chromium executable was unavailable. Do not claim WCAG conformance.
