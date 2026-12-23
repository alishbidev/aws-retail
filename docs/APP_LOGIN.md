# The app's own login

**Audience:** the owner of the Databricks workspace. The web app signs in as `retail-app`, a separate login that can read what its pages need. Databricks itself refuses if it tries to change the retail data, even if the app's own checks fail.

## Set it up once

You need the tables and jobs from [Deploying to Databricks](DEPLOY_DATABRICKS.md), and to be a workspace admin.

```powershell
.venv\Scripts\python -m retail_ai.app_login setup
.venv\Scripts\python -m retail_ai.app_login key
.venv\Scripts\python -m retail_ai.app_login check
```

`setup` creates the login. `key` creates its key and saves it as `[retail-app]` in `%USERPROFILE%\.databrickscfg`, outside the project. It never shows the key. `check` should print only lines that start with `OK`. Restart the app afterwards.

**The key is stored unencrypted in that file and works for 365 days.** Don't share the file.

## What it can do

| Can read | Used by |
| --- | --- |
| The four gold tables | Ask your sales data, Sales drops, Unusual days |
| `silver_sales_lines` (includes customer numbers, no names or addresses) | Sales drops, Unusual days, Suggested checks |
| `pipeline_runs` in `retail` and `retail_daily`; status and logs of the two jobs | Failed runs |

It also has general workspace access, because Databricks requires it for the AI model and the job logs.

| Tested on 2026-12-22 | Databricks' answer |
| --- | --- |
| Delete, change or add rows in a gold table; delete cleaned sales lines | Refused |
| Create a table in `retail`, or a new schema | Refused |
| Read the raw table, the rejected rows or the landed files | Refused |
| Create a table, view, volume or function in the `default` schema | Refused, after the step below |

**Close the `default` schema in your own workspace.** A new Databricks workspace lets every login create things there, and `setup` does not change that, because it affects all users. The project keeps nothing in it. In Catalog Explorer, open `workspace.default`, then **Permissions**, and remove the `CREATE` permissions from the workspace users group. Keep `USE SCHEMA`. Admins can still create things there. To undo it, grant the same permissions again.

## Good to know

- **The app never switches to your own login by itself.** Without a key it stops and says what to do. To use your own login on purpose, set `RETAIL_APP_PROFILE=DEFAULT` before starting it.
- **Other commands still use your login:** the scorers, `setup`, `key`, `remove` and deployment.
- **It doesn't make the app ready to share.** There is still no sign-in page, so anyone who can open the app sees everything it can read.
- **If you delete and redeploy the jobs or tables,** run `setup` again.

## Replace or remove the key

Before the key expires, or if someone may have seen it, delete the login. Its key stops working.

```powershell
.venv\Scripts\python -m retail_ai.app_login remove
```

Then delete the `[retail-app]` section from `%USERPROFILE%\.databrickscfg`. To get a new key, repeat the three setup commands.
