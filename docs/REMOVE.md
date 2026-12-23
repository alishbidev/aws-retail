# Remove the project

**Audience:** the owner of the Databricks workspace. **This permanently deletes the project's tables.** All of them can be rebuilt from the public source, except the run history in `pipeline_runs`.

Run these commands from the folder you deployed from.

## 1. Check what will go

```powershell
databricks bundle summary -t dev
databricks tables list workspace retail
databricks tables list workspace retail_daily
```

If you see a table you made yourself, copy it elsewhere first. Step 3 deletes everything in both schemas.

## 2. Remove the jobs and dashboard

```powershell
databricks bundle destroy -t dev
```

It lists what it will delete and asks you to confirm. This removes both jobs, their run history, the dashboard and the uploaded code. **The tables stay**, so continue with step 3.

## 3. Delete the tables and downloaded files

`--force` is needed because the schemas are not empty. There is no further question.

```powershell
databricks schemas delete workspace.retail --force
databricks schemas delete workspace.retail_daily --force
```

## 4. Delete the app's login

Skip this if you never set it up.

```powershell
.venv\Scripts\python -m retail_ai.app_login remove
```

Then delete the `[retail-app]` section from `%USERPROFILE%\.databrickscfg`.

## 5. Delete the test history

Skip this if you never recorded a test run, or if you are practising on a copy: there is only one history for both. In Databricks, open **Experiments**, select **retail-evaluations** and delete it. The result files in `evals/results/` are not affected.

## 6. Check that it's gone

```powershell
databricks schemas list workspace
databricks jobs list
```

Neither `retail` schema and neither `retail-` job should be listed. The dashboard moves to your Databricks trash.

## On your PC

Delete the project folder. The Databricks sign-in is stored outside it: `databricks auth logout` removes that.

## Practise on a copy first

These settings make a second, separate copy. In `databricks.yml`, change `name: retail-platform` to another name, then add this to **every** `bundle` command, including `destroy`:

```powershell
--var schema=retail_test --var daily_schema=retail_test_daily
```

**Tested this way on 2026-12-22:** a copy made from the public repository was deployed, both jobs ran, and its totals equalled the original's (1,067,371 source lines, £18,929,085.677 net sales). Steps 2, 3 and 6 then removed it, and the original was untouched. Steps 4 and 5 were added later and have not been run on Databricks.
