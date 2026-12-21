# 0003: Silver cleaning rules for Online Retail II

**Status:** accepted, 2026-12-21. Based on the measured profile in `docs/DATA_SOURCES.md`.

| # | Rule | Why | Effect on the full dataset |
| --- | --- | --- | --- |
| 1 | Rows of the 2009-2010 sheet dated on or after 2010-12-01 are removed (`sheet_overlap`); the 2010-2011 sheet is the source for those days | Both sheets contain 1–9 December 2010; summing both double counts it | Part of 34,335 removed rows |
| 2 | Rows identical in all 8 business columns keep one copy (`exact_duplicate`) | Repeated identical lines are source duplicates. Lines differing in any value, such as quantity, are kept. | Rest of the 34,335 removed rows |
| 3 | Quarantine with a reason: unparseable value, missing key, invoice not 6 digits or `C` + 6 digits, `TEST*` stock codes, negative price, zero quantity, cancellation with positive quantity, non-service cancellation at zero price | These rows can't be trusted as sales or returns, and must not be silently "fixed" | 24 rows: 17 test records, 6 bad-debt `A` invoices, 1 positive-quantity cancellation |
| 4 | Classify every kept row as `sale`, `cancellation`, `stock_adjustment`, `zero_price` or `service_charge` (see `docs/BUSINESS_KPIS.md`) | Gold chooses explicitly what counts as sales | 1,003,434 / 17,916 / 3,393 / 2,594 / 5,675 |
| 5 | Missing customer IDs are kept as NULL with `has_customer = false`; never imputed | 22.8% of lines are real sales without a known customer | Customer metrics cover identified customers only |

**Rejected alternatives:** dropping all rows without a customer (would remove about 23% of revenue); treating negative quantities on ordinary invoices as returns (they are stock adjustments, mostly at zero price with no customer).

**Open risk:** rule 2 can't tell a genuine repeat line (the same item entered twice on one invoice) from a duplicate record. The source gives no line number, so this is accepted and documented.
