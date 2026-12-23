# Deploying to Databricks

**Audience:** the workspace owner. This deploys the pipeline as the job `retail-pipeline` in a Databricks Free Edition workspace. Serverless jobs are included in Free Edition, so this needs no paid resources. The job has no schedule; it runs only when started.

## One-time setup (needs you: sign-in)

1. Install the Databricks CLI:

   ```powershell
   winget install Databricks.DatabricksCLI
   ```

2. Sign in. This opens a browser; no token is stored in the repo.

   ```powershell
   databricks auth login --host https://<your-workspace-url>
   ```

   Use a PowerShell window opened *after* the install, so it finds `databricks`. Always pass `--host`: without it the CLI goes through `login.databricks.com`, and the browser approval may never reach the CLI. The login is saved in `%USERPROFILE%\.databrickscfg` (profile `DEFAULT`), outside the repo.

## Deploy and run (Claude can do this once you're signed in)

```powershell
.venv\Scripts\python -m build --wheel --outdir dist
databricks bundle validate
databricks bundle deploy -t dev
databricks bundle run retail_pipeline -t dev
```

`mode: development` prefixes the job name with your user name, so it never collides with anyone else's resources.

## What the job does

| Task | Runs | Expected result |
| --- | --- | --- |
| `land_and_bronze` | `retail-pipeline run --stages land,bronze` | Creates `workspace.retail` and the `raw` volume if missing; download verified; `bronze_online_retail_ii` = 1,067,371 rows |
| `silver` | `--stages silver` | 1,033,012 silver + 24 quarantine + 34,335 removed |
| `gold` | `--stages gold` | Four gold tables; totals equal silver |

These counts come from the local run on the same pinned file. The Databricks run on 2026-12-21 matched them exactly (see `docs/ARCHITECTURE.md`).

Then open `databricks/notebooks/10_explore_gold.py` in the workspace to look at the results and the run log (`workspace.retail.pipeline_runs`).

## Daily load job

`retail-daily` has two tasks. `deliver_files` plays the shop's system and writes the next trading day(s) of the history as files in `/Volumes/workspace/retail_daily/raw/daily_sales/`. `load_daily` loads every file that is new or changed into the `workspace.retail_daily` tables. The full job must have run once, because the files are cut from its landed source. The job has no schedule.

```powershell
databricks bundle run retail_daily -t dev
databricks bundle run retail_daily -t dev --params until=2010-11-30
```

The first command delivers and loads one day; the second does every day up to a date. After 2011-12-09 there is no history left, so the job succeeds without loading anything. With a real feed, remove `deliver_files` and have the shop's files arrive in the same folder.

## Failure alerts

Databricks emails `alert_email` (in `databricks.yml`) when either job fails, including when a quality check stops it or it runs longer than an hour. The default is the login of whoever deploys, so no address is stored in the repo. To use another one, add `--var alert_email=<address>` to `bundle deploy`.

To test the alert without touching any data, start the daily job with an invalid date. It fails in `deliver_files`, before anything is written:

```powershell
databricks bundle run retail_daily -t dev --params until=ALERT-TEST
```

Checks that only warn, such as the quarantine rate and the [checks added from suggestions](SUGGESTED_CHECKS.md#in-the-pipeline), do not send an email; they are recorded in `pipeline_runs`. There is also no alert for a job that never started.

## Dashboard

`bundle deploy` also publishes the dashboard **Online retail performance** (`databricks/dashboards/retail_overview.lvdash.json`). `databricks bundle summary -t dev` prints its URL. It reads the gold tables and the run log through the workspace's SQL warehouse (`warehouse_id` in `databricks.yml` looks up `Serverless Starter Warehouse` by name), which starts when the dashboard is opened and stops after 10 idle minutes.

The monthly charts and the headline numbers use complete months only, so December 2011 is excluded. The country chart covers the whole period.

If you edit the dashboard in the Databricks UI, run `databricks bundle generate dashboard --resource retail_overview --force` before the next deploy to bring the changes back into the repo.

## Web app

The [web app](ASK_YOUR_DATA.md#run-it) needs [its own login](APP_LOGIN.md), set up once after both jobs have run.

## Remove it

See [Remove the project](REMOVE.md). `bundle destroy` alone leaves the tables behind.

## If something fails

| Symptom | Fix |
| --- | --- |
| `land_and_bronze` fails with `URLError` | Serverless can't reach the UCI website. Upload `online_retail_ii.zip` to `/Volumes/workspace/retail/raw/online_retail_ii/` in Catalog Explorer and rerun. The task verifies the checksum and skips the download. |
| `No module named openpyxl` | The job environment didn't install it. Check the `dependencies` in `databricks/resources/retail_pipeline.job.yml`. |
| `QualityGateError` | A check failed. The message names it, and `pipeline_runs` holds the full check list. The previous tables are unchanged. |
| `environment_version` rejected | Set it to the version your workspace offers (Compute → Serverless → Environment). The job uses `"4"` (Python 3.12). |
| "An unexpected error occurred while importing the Python wheel" | The wheel must not depend on `pyspark`: serverless provides Spark, and a second copy breaks it. `pyspark` is only in the `local` and `dev` extras. |
| `NOT_SUPPORTED_WITH_SERVERLESS` on `PERSIST` | Serverless does not support `cache()`. Use `storage.cache()` / `storage.release()`, which skip caching on Databricks. |
| Notebook task fails with "notebook command received after detach" | Seen with the old `setup` notebook task, which also had a job environment attached. The job no longer has a notebook task; `00_setup.py` remains for manual use. |

**Verified 2026-12-21:** `bundle validate`, `deploy -t dev` and `run retail_pipeline -t dev` succeeded on Databricks Free Edition (CLI v1.32.0). The first two runs failed and were fixed (rows above).
