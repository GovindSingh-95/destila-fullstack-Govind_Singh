# Data notes — problems found and fixes

Every problem below was handled **visibly** (logged, not silently dropped). The ETL (`app/backend/app/etl.py`) logs shapes, null counts and duplicates on every load.

## 1. Missing GRN dates — 346 receipts (`receipts.gate_date` also missing in places)
- Where: `receipts.csv` — 346 rows have `grn_date` empty (truck not yet booked in); `gate_date` missing on some rows too.
- Meaning: the part hasn't been received into stock, so it can't count toward readiness.


## 2. Draft purchase orders without approval — 65 POs
- Where: `purchase_orders.csv` — 65 rows have `status='draft'` and no `approved_at`.
- Fix: excluded draft POs from inbound credit and from chase-list ownership. A draft PO is not a commitment.

## 3. Pending BOMs
- Where: `bom.csv` — some `bom_status='pending'`.
- Fix: only approved BOMs explode into parts; a build with no approved BOM gets readiness 0 and reason "BOM not approved" (visible in the drill-down).

## 4. Split deliveries (multiple receipts per PO line)
- Where: `receipts.csv` — several `po_line_id`s have multiple receipt rows (e.g. PO-4003-1 split across two GRNs).
- Fix: summed all QC-passed receipts per PO line; a part counts as received only when the cumulative booked-in qty clears QC. No row dropped.

## 5. Quality rejections
- Where: `quality_checks.csv` — ~1.6% mean reject rate; some `qty_rejected > 0`.
- Fix: usable inbound = `qty_passed` only (not gross `qty`). Rejected qty never counts toward readiness.

## 6. Missing unit prices on some builds
- Where: `sales_order_lines.csv` — some (so_id, fg_code) combos a build references have no line / missing `unit_price`.
- Fix: value = planned_qty × unit_price; if no price, value = null and value-at-risk is excluded for that build (flagged, not silently zeroed).

## 7. Currency mix (INR / USD / CNY)
- Where: `purchase_orders.currency` — INR 1,160 / USD 202 / CNY 196.
- Fix: `unit_price` in `sales_order_lines` is already INR (per the data dictionary); PO `currency` only describes supplier billing. Dropped currency conversion (see parameters — dropped).

## 8. Inventory snapshots only on Mondays (+ 15 Dec)
- Where: `inventory_snapshots.csv` — 12 snapshot dates, 2026-10-05 → 2026-12-15.
- Fix: readiness uses the latest snapshot on/before the "as of" date, so stock between snapshots is assumed unchanged (staleness flagged visually).

## 9. Over-receipts (`qty_received` > `qty`)
- Where: `purchase_order_lines.qty_received` occasionally exceeds `qty`.
- Fix: outstanding qty = `qty − qty_received`, floored at 0 (never negative).

## 10. Duplicate rows
- Where: several CSVs contained exact duplicate rows.
- Fix: ETL drops exact duplicates and logs how many per table.

## 11. Dates that disagree
- Where: e.g. PO promised_date earlier than PO created_at; receipt grn_date before gate_date in places.
- Fix: dates parsed with `errors='coerce'`; unparseable → null and handled as missing rather than crashing.

## What I left as-is (did not "fix" by guessing)
- Missing `unit_price` and missing stock records are exposed as nulls in the UI, not imputed. Guessing would hide risk.
- No PO → chase-list owner falls back to "Procurement team."