# Example AI-assisted review: synthetic batch

This is a sample advisory review prepared with ChatGPT using only the generated aggregate metrics. No model call is part of ETL execution and none of the following proposals is implemented or approved.

## Observed evidence

15 total source rows; 2 accepted, 4 corrected, 2 exact duplicates, 7 quarantined, 6 verified. Quarantine reasons: cross-source conflict (2), invalid/ambiguous date (2), invalid price (1), invalid quantity (1), unknown SKU (1). Reason counts are not necessarily exclusive for future datasets.

## Review proposals

| Signal | Recommendation | Evidence / acceptance test |
|---|---|---|
| Cross-source conflict | Keep both competing records in quarantine. Establish source authority only with the data owner. | Require documented ownership and conflict-specific tests, including reversed file order. |
| Invalid or ambiguous dates | Do not guess a date. Verify source date contract and supported formats. | Test leap-day validity, impossible dates, unknown source identifiers and ambiguous day/month strings. |
| Invalid quantity and price | Do not coerce invalid values to zero. Confirm business treatment of returns, credits and precision. | Test negative, blank, fractional or overflowing integers, plus precision and currency constraints. |
| Unknown SKU | Request an authoritative mapping; do not fuzzy-match a product automatically. | Test approved aliases, an unknown product, and two aliases with an ambiguous mapping. |
| High exception share | Use quarantine as a feedback loop, not as a target to conceal. | Track reason trends and compare old/new batch reconciliations after a reviewed change. |

## Release gate

Data steward approves mapping and semantics. Engineering reviewer verifies the new rule, failure-mode tests and expected reconciliation. Record the rule revision and rerun on synthetic fixtures before changing any deployment. AI recommendations remain advisory and cannot write to verified output.
