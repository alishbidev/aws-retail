# Module 0 · Environment Setup and Verification

**Audience:** you, the learner. **Goal:** know exactly which tools are on this machine, which ones work, and where every command runs.

## Learning objectives

- Tell apart the different places a command runs: PowerShell, Python, the Python shell, SQL editors and the browser.
- Confirm that Python, SQLite, Git and VS Code work.
- Choose and install a professional SQL tool.
- Run the existing demo and its verification yourself.

## 1. Verification report (checked 2026-12-20)

| Component | Status | Evidence |
| --- | --- | --- |
| Python | ✅ Works | `C:\Users\yunus\AppData\Local\Python\bin\python.exe` exists and reports **Python 3.15.2**. It launches `C:\Users\yunus\AppData\Local\Python\pythoncore-3.15-64\python.exe`. |
| `python` command | ✅ Works | `python --version` prints 3.15.2. A WindowsApps alias appears first in `Get-Command python -All` but resolves to the same interpreter. |
| SQLite engine | ✅ Works | Python's built-in `sqlite3` module reports **SQLite 3.53.4**. No separate install is needed. |
| `sqlite3.exe` (official CLI) | ❌ Not installed | `Get-Command sqlite3` finds nothing. Not required: use `scripts/run_sql.py` or a GUI tool. |
| Git | ✅ Works | **git 2.56.1.windows.1** at `C:\Program Files\Git\cmd\git.exe`. |
| VS Code | ✅ Installed | `code` is on PATH. It has the Python, Pylance, Jupyter and Rainbow CSV extensions, but **no SQLite extension**. |
| DBeaver | ✅ Installed 2026-12-21 | **DBeaver Community 26.3.0**, installed per user with winget (`DBeaver.DBeaver.Community`; installer hash verified by winget). Program: `C:\Users\yunus\AppData\Local\DBeaver\dbeaver.exe`. Start menu: **DBeaver Community → DBeaver**. |
| DB Browser for SQLite | ❌ Not installed | Available as `DBBrowserForSQLite.DBBrowserForSQLite` (3.13.1). |
| Docker | ❌ Not installed | Not needed until Module 11. |
| Repository | ✅ Present | `aws-retail` is a Git repository on branch `main` with **no commits yet**. Every file is untracked. |
| Practice database | ✅ Healthy | `retail-practice.sqlite`: 3 tables, 5 / 9 / 9 rows, integrity check `ok`, no foreign key violations. Its rows match `sql/seed.sql` exactly. |
| Reference result | ✅ Reproduced | `python scripts/run_demo.py` exits 0 with the SEA 30.00% and BOS 20.00% rows. |
| API and dashboard | ✅ Reproduced | The dashboard returns HTTP 200, the API returns HTTP 200 with 2 rows, the failed-load scenario returns HTTP 500 at stage `seed_load`, an unknown scenario returns HTTP 400, and `run_demo.py --api` exits 0. |

## 2. Where commands run

Every instruction in these modules is labelled with one of these environments.

| Label | What it is | How to open it | What the prompt looks like |
| --- | --- | --- | --- |
| **PowerShell** | The Windows command line | Start menu → "Terminal", or VS Code → Terminal → New Terminal | `PS C:\Users\yunus\...>` |
| **Python script** | A `.py` file run *from* PowerShell | Type `python path\to\script.py` in PowerShell | Same PowerShell prompt |
| **Python shell** | Interactive Python, one line at a time | Type `python` in PowerShell; type `exit()` to leave | `>>>` |
| **SQL editor** | Where you type and run SQL | DBeaver (recommended) or `scripts/run_sql.py` | An editor tab, no prompt |
| **Git** | Version control commands, typed in PowerShell | PowerShell inside the repo folder | `PS ...\aws-retail>` |
| **Browser** | Chrome, Edge or Firefox | Open the URL | Address bar |

> **The most common beginner mistake:** typing SQL into PowerShell, or PowerShell commands into the Python shell. If you see `>>>`, you are in Python. Type `exit()` to return to PowerShell.

## 3. SQL tool recommendation

| Option | Strengths | Weaknesses | Verdict |
| --- | --- | --- | --- |
| **DBeaver Community** | Free and open source (Apache 2.0). The same tool works later for PostgreSQL, DuckDB, Snowflake and Athena. It has an ER diagram viewer, a schema browser, script execution, CSV export, and a manual commit and rollback mode. Widely used in industry. | A larger install that bundles its own Java runtime. The first launch downloads the SQLite JDBC driver. | **Recommended primary tool** |
| `scripts/run_sql.py` (in this repo) | Needs no install. Read-only by default, runs a whole file and prints tables. Repeatable, and usable from CI later. | No GUI, no autocomplete, no diagrams. | **Recommended fallback** and for repeatable runs |
| Python's `python -m sqlite3` | Built in. | No column headers and no `.tables` or `.schema` commands (tested). Poor for learning. | Not recommended |
| VS Code SQLite extension | Stays inside the editor you already use. | Feature depth varies by extension, and the skills don't carry over to other databases. | Optional later |
| DB Browser for SQLite | Simple and SQLite-specific, with a good table editor. | SQLite only, so the skills don't carry over to the cloud tools. | Fine, but less career-relevant |

**Why DBeaver:** you will connect to PostgreSQL, DuckDB and a cloud warehouse later in this project. Learning one tool now means the connection, script, transaction and export skills carry straight over.

### Install DBeaver (done on 2026-12-21; kept here for a new machine)

**Environment: PowerShell** (any folder)

```powershell
winget install --id DBeaver.DBeaver.Community -e
```

Expected output: winget downloads the installer, may show a Windows permission prompt, and ends with `Successfully installed`. Then open **DBeaver** from the Start menu. If winget is blocked, download the installer from dbeaver.io. Choose the **Community** edition.

## 4. Run the existing demo yourself

**Environment: PowerShell.** Open a terminal and go to the repository folder.

```powershell
cd "C:\Users\yunus\Desktop\Data Engineering\aws-retail"
```

**Check 1: the Python version.**

```powershell
python --version
```

Expected output: `Python 3.15.2`. If `python` is not found, use the full path `C:\Users\yunus\AppData\Local\Python\bin\python.exe` everywhere instead.

**Check 2: the SQLite version inside Python.**

```powershell
python -c "import sqlite3; print(sqlite3.sqlite_version)"
```

Expected output: `3.53.4`.

**Check 3: the reference result.**

```powershell
python scripts/run_demo.py
```

Expected output: the CSV rows below, and no error.

```text
store_id,store_name,sold_units,returned_units,return_rate_pct
SEA,Seattle Downtown,200,60,30.00
BOS,Boston Back Bay,100,20,20.00
```

Confirm the exit code with `$LASTEXITCODE`. It should print `0`.

**Check 4: the API and dashboard.** Use two PowerShell windows.

Window 1 starts the server. Leave it running.

```powershell
python scripts/serve_demo.py
```

Browser: open `http://127.0.0.1:8765/`. You should see the two flagged stores.

Window 2 verifies the API.

```powershell
python scripts/run_demo.py --api
```

Stop the server with **Ctrl+C** in window 1.

## 5. What could go wrong

| Symptom | Likely cause | How to fix it |
| --- | --- | --- |
| `python : The term 'python' is not recognized` | Python is not on PATH | Use the full path from the table in section 1. |
| Running `python` opens the Microsoft Store | The WindowsApps alias is active but Python is missing | Settings → Apps → Advanced app settings → App execution aliases → turn off "python.exe". |
| `can't open file ...run_demo.py` | You are in the wrong folder | Run `cd` to the `aws-retail` folder first. Check with `Get-Location`. |
| `OSError: [WinError 10048]` when starting the server | Port 8765 is already in use | Run `python scripts/serve_demo.py --port 8766`. |
| `run_demo.py --api` prints `Could not load report` | The server is not running | Start it in another window first. |

## Interview angle

*"How do you make a data project reproducible on a new machine?"* Pin the runtime version, use only the standard library where possible, keep fixtures and expected outputs in version control, and provide a one-command verification that exits non-zero on mismatch. This repo already follows that pattern with `run_demo.py`.

## Completion checklist

- [ ] I can open PowerShell in the repo folder and run `python --version`.
- [ ] I ran `python scripts/run_demo.py` and saw exit code 0.
- [ ] I started the server, saw the dashboard, and stopped it with Ctrl+C.
- [ ] DBeaver Community is installed (or I chose `scripts/run_sql.py` for now).
