# Score parameters

| Parameter | Value | Why |
|---|---|---|
| Plan used | `final` plan lines for the chosen month | Drafts aren't commitments |
| "Ready" for a part | In usable stock, or booked in after the last snapshot and passed QC | Material can't be used until it's in stores and passed QC |
| Stock | Latest snapshot on or before the as-of date, summed across rows | Snapshots are weekly; older ones are superseded |
| Receipts | Only those booked in after that snapshot, using QC-passed qty | Earlier receipts are already in the stock count |
| Inbound credit | Approved POs promised by month-end, outstanding qty × vendor on-time rate (0.60 if no history) | Month-start score would otherwise ignore trucks due in-month |
| BOM | Approved only; no approved BOM means 0% | Pending BOM means parts aren't confirmed |
| Allocation | FIFO by build date per part | Earlier builds get material first |
| Build readiness | Lowest part readiness across the build | The weakest part limits the build |
| Built units | Already-built qty (same order, product, month) counts as done; the rest is scored | Past production shouldn't count as at risk |
| Month score | Quantity-weighted: (built + readiness × remaining) / planned | One honest number |
| Chase impact | deficit × unit price / max(1, days to build) | Bigger, sooner shortages first |
| Severity | Critical ≤ 7 days, Warning ≤ 14, otherwise Watch | Simple triage bands |
