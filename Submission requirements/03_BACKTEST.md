# Back-test: 1 November 2026

## Method
I scored the `2026-11 final` plan (208 builds, 21,800 units) as of 1 Nov 2026, using only data known by then:
- Stock: latest inventory snapshot on or before 1 Nov (26 Oct, 6 days old).
- Receipts: QC-passed receipts booked after that snapshot and by 1 Nov.
- Inbound: approved POs promised by 30 Nov, weighted by vendor on-time reliability.

"Actual" = units in `production_actuals` for November, matched to plan lines by
order + product + month and capped at the planned quantity.

## Result
| | |
|---|---|
| Predicted readiness (1 Nov) | 9.89% |
| Actually built in November | 45.96% (10,020 / 21,800 units) |
| Gap | 36.07 points (score too low) |

## Why the gap: what I verified
Every November shortfall traces to four parts.

| Part | Builds | Finding |
|---|---|---|
| RM-SCR-0408 | 208 (all) | Needs 216,800 units; stock on 26 Oct was 22,731. No PO lines exist for this part. Its weekly stock moves between about 22k and 57k with no receipts, so it appears to be restocked outside the PO system. |
| RM-MTB-75 | 76 | No stock. Vendor V12 on-time rate calculated as 9%. |
| RM-ICH-0001 | 59 | No stock. Vendor V03 calculated as 4%. |
| RM-GLS-75B | 45 | Little stock. Vendor V25 calculated as 8%. |

RM-SCR-0408 alone limits the whole month: 22,731 / 216,800 is about 10.5%, close to the
9.89% score. My model treats stock as a one-off pile, but this part seems to be replenished continuously.

Not yet verified: whether the very low vendor reliability figures are correct, or
a fault in how I calculate reliability. [Fill in after hand-checking one vendor.]

## What I changed
- Added credit for promised inbound deliveries (discounted by reliability).
- Review found three logic bugs, now fixed: only one stock row per part was read,
  old receipts were added on top of stock, and units already built were ignored.
  Fixing them changed the December score (19.02% to 24.23%) but not the November back-test.

## What I'd do next
Treat parts with no POs and a moving stock level as replenished, then re-test against
this back-test. I have not done this yet. Test the vendor reliability formula by hand.