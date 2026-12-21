# Data Sources

**Audience:** reviewers and engineers. It records where every dataset comes from, under what license, what it contains, and its known limitations.

| Dataset | Role | Location | License | In Git? |
| --- | --- | --- | --- | --- |
| Synthetic seed | Correctness fixtures with hand-computed expected results | `sql/seed.sql`, `data/sample/*.csv` | Project-owned | Yes |
| Online Retail II | Real, production-like source for ingestion, data quality and scale | Downloaded at run time into `workspace.retail.raw/online_retail_ii/` | CC BY 4.0 | **No.** Downloaded and verified by checksum. |

## 1. Synthetic seed

5 stores, 9 sales lines and 9 return events. Each row exists to exercise a business rule: date boundaries, canceled sales, pending returns, partial returns, and the 20% and 50-unit thresholds. The expected output is in `expected/store_return_rates.csv`. Use this data to **prove correctness**, not to show realism. `data/sample/*.csv` is an exact CSV export of the same rows, used by the Python and Databricks exercises.

## 2. Online Retail II

| Property | Value |
| --- | --- |
| Publisher | UCI Machine Learning Repository, dataset 502 (donor: Daqing Chen) |
| Citation | Chen, D. (2012). *Online Retail II* [Dataset]. UCI Machine Learning Repository. https://doi.org/10.24432/C5CG6D |
| License | Creative Commons Attribution 4.0 International (CC BY 4.0), as stated on the UCI page and checked 2026-12-21. Use and redistribution are allowed with attribution. |
| Download | `https://archive.ics.uci.edu/static/public/502/online+retail+ii.zip` |
| Archive | `online_retail_ii.zip`, 45,622,418 bytes, SHA-256 `572e36277c2390fbfde10664750731e0a86f55e33470d91919085f0408e67bfb` |
| Content | `online_retail_II.xlsx` with two sheets: `Year 2009-2010` (525,461 rows) and `Year 2010-2011` (541,910 rows). 1,067,371 rows in total, which matches UCI's published instance count. |
| Business | A UK-based, non-store online retailer of gift-ware. Many customers are wholesalers. |
| Period | 2009-12-01 07:45 to 2011-12-09 12:50 |
| Grain | One row per invoice line (invoice × stock code), with exceptions listed below |

### Schema (bronze names)

| Source column | Bronze column | Meaning | Intended type |
| --- | --- | --- | --- |
| Invoice | `invoice` | 6-digit invoice number. A leading `C` marks a cancellation. | string |
| StockCode | `stock_code` | Product code: 5 digits plus optional letters. Other codes are fees or adjustments. | string |
| Description | `description` | Product name | string |
| Quantity | `quantity` | Units per line. Negative for cancellations and adjustments. | int |
| InvoiceDate | `invoice_date` | Invoice timestamp, UK local time; no time zone is stated | timestamp |
| Price | `price` | Unit price in GBP | decimal(12,3) |
| Customer ID | `customer_id` | 5-digit customer number | string |
| Country | `country` | The customer's country | string |

Bronze also adds `_source_file`, `_ingested_at` and `_run_id` for lineage.

### Measured profile (2026-12-21, PySpark 4.3.0 on the verified archive)

The D2 notebook re-checks these figures on every run (`CHECK 4`).

| Finding | Count | Impact on metrics |
| --- | ---: | --- |
| Values that fail type conversion (quantity, price, timestamp) | 0 | None; every value converts cleanly |
| Missing `customer_id` | 243,007 (22.8%) | Customer metrics such as retention and lifetime value cover only about 77% of lines |
| Missing `description` | 4,382 | Mostly adjustment lines; check before product reporting |
| Rows present in **both** sheets (sheet overlap 2010-12-01 to 2010-12-09) | 22,202 distinct rows | December 2010 is **double counted** if both sheets are summed |
| Surplus duplicate rows overall (overlap plus repeated lines) | 34,335 | Revenue and units are inflated unless deduplicated |
| Cancellation lines (`C` invoices) | 19,494 | These are the dataset's returns and cancellations |
| Negative quantity, not a cancellation | 3,457 | Stock adjustments and write-offs, not customer returns |
| Cancellation with positive quantity | 1 | An anomaly to quarantine |
| Zero unit price | 6,202 | Free items or adjustments; they distort average price |
| Negative unit price | 5 | Bad-debt adjustments (stock code `B`) |
| Invoice formats other than 6 digits or `C`-prefixed | 6 | Adjustments; to quarantine |
| Non-product stock codes (`POST`, `DOT`, `M`, `AMAZONFEE`, `BANK CHARGES`, …) | 25+ codes | Fees and adjustments, which must be excluded from product sales |
| Extreme lines, for example invoice 581483 for 80,995 units cancelled 12 minutes later by C581484 | — | Outliers that dominate totals; cancellations must be netted |
| Distinct invoices / stock codes / customers / countries | 53,628 / 5,305 / 5,942 / 43 | — |
| United Kingdom share of lines | 91.94% | Regional analysis is dominated by the UK |

### Limitations

- **Returns are not linked to the original sale.** Unlike the seed's `return_events`, cancellations carry no reference to the original invoice and have no `pending` or `accepted` status. Return attribution must be inferred (customer, stock code and timing) and labelled as an approximation.
- **No stores, inventory, costs, promotions or payments.** Gross margin, stock-outs and promotion effectiveness need synthetic enrichment, which will be documented separately when it is added.
- **No time zone and no unit of measure.** Timestamps are assumed to be UK local time.
- **A single online business.** The "store" dimension of the seed has no direct equivalent; `country` is the closest regional attribute.
- **Historic data (2009–2011).** It is suitable for engineering practice, not for current market conclusions.

### Reproducing it

Run `learning/databricks/D2_online_retail_ingest_and_profile.py` in Databricks. It downloads the archive, verifies the SHA-256, converts both sheets to CSV (deterministic: repeated conversions produce byte-identical files), loads the bronze table, and asserts every count above.
