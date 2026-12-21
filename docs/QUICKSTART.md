# Quickstart · Store Return Rates

Use Python 3.10 or later with its standard `sqlite3` module and a browser. The demo requires no cloud resources, credentials, network downloads, or persistent database. Run the commands below from the `aws-retail` repository root.

If your installation exposes Python as `python3`, substitute `python3` for `python`. On Windows with the Python launcher installed, use `py -3`. If a WindowsApps alias shadows an installed interpreter, run `Get-Command python -All` in PowerShell and invoke the working executable by its full path.

## 1. Start and open the dashboard

```sh
python scripts/serve_demo.py
```

Keep the server terminal open and visit [the local dashboard](http://127.0.0.1:8765/). It runs the report on opening and displays Seattle Downtown and Boston Back Bay. [The API response](http://127.0.0.1:8765/api/return-rates) contains those same rows as JSON, plus a run ID.

Each API request opens a fresh in-memory SQLite database. It loads [the seed](../sql/seed.sql) in a transaction, switches the connection to query-only mode, then executes [the reference SQL](../sql/store_return_rates.sql). The browser displays the JSON result from the API. The server closes the database at the end of the request, so each run starts from the same fixtures.

## 2. Verify the result

In a second terminal, verify both the direct query and the API against the same [expected CSV](../expected/store_return_rates.csv).

```sh
python scripts/run_demo.py
python scripts/run_demo.py --api
```

Both commands exit with status `0` and print the following output when they match the CSV.

```csv
store_id,store_name,sold_units,returned_units,return_rate_pct
SEA,Seattle Downtown,200,60,30.00
BOS,Boston Back Bay,100,20,20.00
```

A mismatch prints a diff and exits with status `1`. If the direct query differs, inspect the seed, the metric rules, and the reference SQL. If the direct query matches but the API check fails, inspect the request and server logs. If both checks match but the screen differs, inspect the browser’s Network and Console panels for the API response and rendering errors.

## 3. Debug a failed load and recover

1. Select **Simulate failed load**. The dashboard clears the previous result and shows **Report unavailable**, the `seed_load` stage, and a run ID.
2. In the browser’s Network panel, inspect `GET /api/return-rates?scenario=failed-load`. The API returns HTTP `500`, the run ID, and the failed stage. In PowerShell, `curl.exe -i 'http://127.0.0.1:8765/api/return-rates?scenario=failed-load'` runs the same drill from the terminal.
3. Find that run ID in the server terminal. Its log includes `stage=seed_load status=failed error=FOREIGN KEY constraint failed`. [The failure fixture](../sql/failed_load.sql) references sale line `9999`, which is absent from the normal sales seed. SQLite rejects the insert and the API rolls back the seed transaction. There is no `reference_query` entry for that run because the query was skipped.
4. Select **Run report**. A new run loads the valid fixture and restores the two rows. Its logs show `stage=seed_load status=ok` followed by `stage=reference_query status=ok rows=2`. Rerun `python scripts/run_demo.py --api` to confirm recovery independently of the dashboard.

Stop the server with Ctrl+C. If port `8765` is already taken, start the server with `--port 8766`, open `http://127.0.0.1:8766/`, and use `--api --port 8766` for verification.

## Metric contract

| Field | Rule |
| --- | --- |
| Reporting window | March 1, 2026 inclusive through April 1, 2026 exclusive. Fixtures use date-only ISO values. |
| Denominator | Units from completed sales in the reporting window, grouped by the original selling store. Each sale line belongs to one store. |
| Numerator | Accepted return units recorded on or after the original sale date and before the reporting window closes, linked to eligible sale lines. A sale line can have multiple partial return events. The fixtures assume accepted returns never exceed the quantity sold. |
| Flag | Include stores with at least 50 eligible units and at least a 20% return rate. Compare against the unrounded rate and display it to two decimal places. |
| Order | Sort by unrounded rate descending, then store ID ascending. |

## Why these stores qualify

- Seattle returns total **60 of 200 units**. Two partial returns against one sale line count toward the numerator while the sale line contributes its units only once. A pending return, an April return, a March return linked to a February sale, and a canceled sale are excluded.
- Boston returns **20 of 100 units** and qualifies at the inclusive 20% threshold. Its March 1 sale verifies the inclusive start date.
- Chicago returns **19 of 100 eligible units**, below the threshold. An April 1 sale is excluded from its denominator.
- Austin returns **10 of 40 units**. The 25% rate clears the rate threshold, but the store falls below the 50-unit minimum. Denver has no eligible sales and produces no rate.
