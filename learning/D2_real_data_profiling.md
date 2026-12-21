# Module D2 · Real Data: Download, Land and Profile Online Retail II

**Goal:** bring about one million real retail transactions into Databricks the way a production pipeline would: verified, reproducible and traceable. Then discover for yourself what is wrong with them.

**Prerequisite:** D1 is done (the `workspace.retail` schema and `raw` volume exist). **Time:** about 1.5 hours, including about 3 minutes of download and conversion.

## 1. Learning objectives

- Ingest an external dataset reproducibly: pinned URL, checksum, atomic file writes, idempotent cells.
- Explain the **bronze** layer: raw values, standardised names, lineage columns.
- Profile data with Spark SQL: types, completeness, duplicates, overlaps, business validity and outliers.
- Turn profiling findings into data-quality rules, which is the input for D3.

## 2. Why real data now

The 9-row seed proved the **logic** is right, because the answer was known. Real data shows what the logic will meet in production. The seed stays as the correctness test suite; this dataset adds realism and scale. The sources, license and limitations are recorded in [docs/DATA_SOURCES.md](../docs/DATA_SOURCES.md).

## 3. Data flow

```mermaid
flowchart LR
    uci["UCI repository<br/>online_retail_ii.zip<br/>(CC BY 4.0)"]
    subgraph vol["Volume workspace.retail.raw / online_retail_ii"]
        zip["online_retail_ii.zip<br/>SHA-256 verified"]
        csv1["..._2009_2010.csv"]
        csv2["..._2010_2011.csv"]
    end
    bronze[("bronze_online_retail_ii<br/>Delta, all strings<br/>+ _source_file, _ingested_at, _run_id")]
    prof["Profile P1–P8<br/>+ CHECK 4 asserts"]
    d3["D3: silver rules"]
    uci -->|"Step 1: urllib + checksum"| zip
    zip -->|"Step 2: pandas + openpyxl"| csv1 & csv2
    csv1 & csv2 -->|"Step 3: spark.read.csv"| bronze
    bronze --> prof --> d3
```

## 4. Run it

1. **Workspace → your folder → ⋮ → Import → File**, then choose `C:\Users\yunus\Desktop\Data Engineering\aws-retail\learning\databricks\D2_online_retail_ingest_and_profile.py`.
2. Connect the notebook to **Serverless** compute.
3. Run the cells one at a time with **Shift+Enter**.
4. In the Step 4 profiling cells, **write down your guess before running each one**. The surprises are the lesson.

| Cell | Expected result |
| --- | --- |
| Step 0 | The landing folder and bronze table names |
| Step 1 | `Downloaded and verified.`, then `45,622,418 bytes, sha256 OK` |
| Step 2 | `Year 2009-2010: 525,461 rows`, `Year 2010-2011: 541,910 rows` (about 1–2 minutes) |
| Step 3 | A run ID and 5 sample rows |
| CHECK 3 | ✅ Bronze holds every source row (1,067,371) |
| P1–P8 | Profiling results. The full measured table is in [docs/DATA_SOURCES.md](../docs/DATA_SOURCES.md#measured-profile-2026-12-21-pyspark-430-on-the-verified-archive). Try not to read it first. |
| CHECK 4 | ✅ All profile figures match the independent measurement |

Run Steps 1 and 2 a second time. They print "skipped" because the cells are idempotent. Run Step 3 again: you get a new `run_id` and the same row count.

## 5. What was verified before you run it

On 2026-12-21 Claude ran this exact notebook on your PC with PySpark 4.3.0, pandas 3.1.2 and openpyxl 3.1.5, starting from an empty folder. The download, checksum, conversion, bronze load and every profile query ran, and CHECK 3 and CHECK 4 passed. Converting twice produced byte-identical CSV files.

Not tested: the volume paths and the Delta `saveAsTable`, which exist only in Databricks, and whether Free Edition serverless can reach the UCI website. If the download cell fails with a network error, use the manual upload described in the notebook.

## 6. Troubleshooting

| Error | Cause | Fix |
| --- | --- | --- |
| `URLError`, `timed out` or `Name or service not known` in Step 1 | Serverless compute can't reach the internet, or UCI is down | Download the zip on your PC, upload it to `raw/online_retail_ii/` in Catalog, then rerun Step 1 |
| `Checksum mismatch` | The download was cut off, or UCI changed the file | Rerun once. If it persists, the source changed: **stop**. Every expected number would be stale. |
| `No module named 'openpyxl'` | The serverless environment lacks the Excel library | Add a cell with `%pip install openpyxl`, run it, then rerun Step 2 |
| CHECK 3 shows fewer rows | A CSV parsing problem with multi-line descriptions | Make sure the `multiLine` and `escape` options are present in Step 3 |
| CHECK 4 differs on one metric | The query was edited, or a different pandas version wrote values differently | Compare the printed dictionary with `docs/DATA_SOURCES.md` and investigate before D3 |
| The notebook disconnects during Step 2 | Free Edition limits or an idle timeout | Rerun. Completed steps are skipped. |

## 7. Production and AWS equivalent

| Here | Production on AWS |
| --- | --- |
| `urllib` download in a notebook cell | An ingestion job (Lambda, ECS or a Databricks Job) writes to an S3 landing bucket |
| SHA-256 check | Checksum or ETag validation, plus a manifest file from the source system |
| `.part` file, then rename | Write to a temporary prefix and commit atomically. Never expose a half-written object. |
| Bronze Delta table | A bronze table on an S3 external location, with append-only history |
| Profile cells with asserts | Data-quality expectations in Lakeflow Declarative Pipelines, or Great Expectations or Soda, with alerts |
| `_run_id` column | Job run ID, linked to a pipeline run metadata table (Module P2) |

## 8. Interview questions

1. Why keep a bronze copy with every column as a string?
2. What does the checksum protect against, and what would happen to your metrics without it?
3. You found 22,202 rows present in both source files. How do you handle the overlap, and how would you *detect* it if you didn't know about it?
4. 22.8% of lines have no customer. What is your recommendation for revenue reporting and for customer-retention reporting?
5. How would you explain the 80,995-unit order to a business stakeholder?

<details><summary>Answers</summary>

1. So you can reprocess. If a silver rule is wrong you rebuild from bronze, with no re-download and no loss. Typing at landing would also silently turn bad values into NULLs or failures before you could see them.
2. It protects against truncated downloads, tampering and silent upstream changes. Without it, a changed file would quietly change every downstream number, and nobody could reproduce last month's report.
3. Deduplicate on the full business key during silver (or keep one sheet as authoritative for the overlapping dates), and document the rule. Detect overlaps generically by comparing each file's date range with the others' (P3), and by counting rows that appear in more than one file (P4).
4. Keep those lines for revenue, since they are real sales. Exclude them from customer metrics, and state that customer metrics cover about 77% of lines. Never invent customer IDs.
5. It was an order immediately cancelled (C581484, 12 minutes later), most likely a data-entry error. Net revenue is unaffected if cancellations are netted, but gross revenue and "largest orders" reports are badly distorted unless cancellations are applied.

</details>

## 9. Completion checklist

- [ ] CHECK 3 and CHECK 4 printed ✅ in Databricks.
- [ ] I recorded my guesses vs actual results for P1–P8.
- [ ] I answered the five Step 5 questions at the end of the notebook. These define the D3 silver rules.
- [ ] I can explain bronze, lineage columns, checksum and idempotency in an interview.
