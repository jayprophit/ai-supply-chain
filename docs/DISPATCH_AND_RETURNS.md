# WP-004 · Stock dispatch and linked returns

This change applies to the Python service. The offline demonstration uses synthetic data. Its lifecycle panel shows a snapshot and does not run the Python transactions.

## Proposed rules for review

- Treat the existing warehouse hold and later per-lot reservations as separate commitments. At each warehouse the limit is the smaller of free inventory and eligible lot units. Free inventory is on-hand stock less the warehouse hold and all lot reservations. If historic imports include the same hold in both places, reconcile them before adopting this rule. No migration is included.
- Without any batches, an open recall blocks warehouse dispatch for the product because the warehouse cannot distinguish lots. When batches exist, a recall for a single lot leaves other eligible lots available. A whole-product recall removes all offers from the sales recommendation.
- A stock choice names a warehouse. If it becomes ineligible, require another choice. For tracked dispatch consume the earliest expiry first and leave reserved units in place. Reservations have no owner-to-sales-line link yet. This implementation cannot redeem a reservation automatically.
- Treat the lot quantity as physical stock remaining. Record the warehouse, stock movement, selected batch IDs, lot codes, serials where present, expiry dates and consumed quantities in the saved sales line and its dispatch audit record. The inventory identifier is the canonical link.
- Treat return requests against a sales line as whole requests. Completed and pending returns count towards the line quantity. If a request exceeds the balance, preserve a rejected record and return HTTP 409 with code `RETURN_QUANTITY_EXCEEDED`. The original request quantity remains visible for audit. The rejected row creates no refund, stock receipt, quarantine or listing. A later, corrected request needs a new idempotency key. Reports must exclude rejected rows from totals of returned units.

## Boundaries

Dispatch of one stock line updates the selected lots, warehouse, movement, optional shipment, sales line and dispatch audit record in one SQLite transaction. A failed final audit insert rolls back those writes. Other lines, order summaries, non-stock routes and later events remain separate. A sales order can be partially processed.

The linked return check bounds quantity by the recorded **ordered** amount. A verified delivery, payment or physical receipt is still a separate prerequisite for a production returns system. Product-only returns have no source line cap. The existing approval workflow and post-commit disposition need a separate recovery and concurrency review. Restocking does not reconstruct original lots. Earlier inventory or refund records are unchanged.

The general inventory and reorder summaries retain the existing warehouse accounting. Use the fulfilment quote for sales eligibility. Surplus disposal, adjustments and supplier receipts need the same lot accounting in a later package. A product recall must also be reconciled with previously scheduled deliveries. Policy profiles remain demonstrations. No external transactions, settlements or regulatory claims are part of this change.

## Reproduce the checks

From the repository root with Python 3.12 and Node available, run

```sh
python3 -m unittest discover -s backend/tests -v
node tools/test_lifecycle_view.js
python3 tools/build_panel.py
```

The release's 113 JavaScript checks were reported historically. The workflow at 72f670c runs JavaScript syntax checks. Its log does not establish those historical results. The Node lifecycle view test is a separate test with its own named assertions.
