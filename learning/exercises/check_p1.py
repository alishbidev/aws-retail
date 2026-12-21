"""Check your Exercise P1 solution. Run from the aws-retail folder (PowerShell):

    python learning/exercises/check_p1.py

Each check prints PASS or FAIL with a hint. Work through them in order: the
later checks depend on the earlier functions. Exit code 0 means every check
passed. Nothing here touches retail-practice.sqlite: all test databases are
created in a temporary folder and deleted afterwards.
"""

import argparse
import csv
import importlib.util
import logging
import shutil
import sqlite3
import sys
import tempfile
import traceback
from contextlib import closing
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[2]
SAMPLE_DIR = REPO_ROOT / "data" / "sample"
EXPECTED_CSV = REPO_ROOT / "expected" / "store_return_rates.csv"
REFERENCE_SQL = REPO_ROOT / "sql" / "store_return_rates.sql"
SEED_SQL = REPO_ROOT / "sql" / "seed.sql"


class LogCapture(logging.Handler):
    def __init__(self):
        super().__init__(level=logging.DEBUG)
        self.lines: list[str] = []

    def emit(self, record):
        self.lines.append(f"{record.levelname} {record.getMessage()}")


def load_module(path: Path):
    spec = importlib.util.spec_from_file_location("p1_solution", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def table_counts(db_path: Path) -> dict[str, int]:
    with closing(sqlite3.connect(db_path)) as connection:
        return {table: connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                for table in ("stores", "sales_lines", "return_events")}


def copy_fixtures(destination: Path) -> Path:
    shutil.copytree(SAMPLE_DIR, destination)
    return destination


def append_line(csv_path: Path, line: str) -> None:
    with csv_path.open("a", encoding="utf-8", newline="") as file:
        file.write(line + "\n")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--module", type=Path, default=Path(__file__).with_name("p1_csv_loader.py"),
                        help="Solution file to check (default: p1_csv_loader.py).")
    args = parser.parse_args()

    try:
        solution = load_module(args.module)
    except Exception:  # A syntax error in the solution should be reported, not crash the checker.
        print("FAIL  The solution file could not be imported. Fix this error first:\n")
        traceback.print_exc()
        return 1

    capture = LogCapture()
    logging.getLogger().addHandler(capture)
    logging.getLogger().setLevel(logging.INFO)
    work = Path(tempfile.mkdtemp(prefix="check_p1_"))
    results: list[bool] = []

    def check(name: str, test, hint: str) -> None:
        try:
            test()
        except NotImplementedError as error:
            print(f"TODO  {name}\n      Not written yet ({error}).")
            results.append(False)
        except AssertionError as error:
            print(f"FAIL  {name}\n      {error}\n      Hint: {hint}")
            results.append(False)
        except Exception as error:
            print(f"FAIL  {name}\n      Unexpected {type(error).__name__}: {error}\n      Hint: {hint}")
            results.append(False)
        else:
            print(f"PASS  {name}")
            results.append(True)

    # ---- TODO 1 -----------------------------------------------------------
    def t_read_csv():
        rows = solution.read_csv(SAMPLE_DIR / "stores.csv")
        assert isinstance(rows, list), f"expected a list, got {type(rows).__name__}"
        assert len(rows) == 5, f"expected 5 rows (header excluded), got {len(rows)}"
        assert rows[0] == {"store_id": "AUS", "store_name": "Austin Central"}, f"first row was {rows[0]!r}"
        sales = solution.read_csv(SAMPLE_DIR / "sales_lines.csv")
        assert sales[0]["quantity"] == "100" and isinstance(sales[0]["quantity"], str), \
            "values should still be strings after read_csv"

    check("1  read_csv returns 5 store dictionaries with string values", t_read_csv,
          "with open(path, encoding='utf-8', newline='') as file: return list(csv.DictReader(file))")

    # ---- TODO 2 -----------------------------------------------------------
    def t_parse():
        assert solution.parse_positive_int("100", "quantity") == 100, "'100' should become 100"
        assert solution.parse_positive_int(" 7 ", "quantity") == 7, "' 7 ' should become 7"
        for bad in ("0", "-5", "abc", "2.5", ""):
            try:
                solution.parse_positive_int(bad, "quantity")
            except ValueError as error:
                message = str(error)
                assert "quantity" in message and repr(bad) in message, \
                    f"error for {bad!r} should name the column and show {repr(bad)}, got: {message!r}"
            else:
                raise AssertionError(f"{bad!r} should raise ValueError but did not")

    check("2  parse_positive_int accepts positive integers and rejects everything else", t_parse,
          "number = int(value.strip()); if number <= 0: raise ValueError(...). "
          "Catch the ValueError from int() and raise your own message: f\"{column} must be a positive integer, got {value!r}\"")

    # ---- TODO 3 -----------------------------------------------------------
    def t_tuple():
        result = solution.to_row_tuple({"store_id": " SEA ", "store_name": "Seattle Downtown"}, ("store_id", "store_name"))
        assert result == ("SEA", "Seattle Downtown"), f"got {result!r}"
        row = {"sale_line_id": "101", "store_id": "SEA", "sold_on": "2026-03-04", "quantity": "100", "status": "completed"}
        result = solution.to_row_tuple(row, ("sale_line_id", "store_id", "sold_on", "quantity", "status"))
        assert result == (101, "SEA", "2026-03-04", 100, "completed"), f"got {result!r}"
        assert isinstance(result, tuple), f"expected a tuple, got {type(result).__name__}"

    check("3  to_row_tuple orders, strips and converts values", t_tuple,
          "loop over columns; if column in INTEGER_COLUMNS use parse_positive_int(row[column], column), else row[column].strip()")

    # ---- TODO 4 -----------------------------------------------------------
    good_db = work / "out" / "good.sqlite"

    def t_load_counts():
        capture.lines.clear()
        counts = solution.run_load(SAMPLE_DIR, good_db, "testrun1")
        assert counts == {"stores": 5, "sales_lines": 9, "return_events": 9}, f"returned {counts!r}"
        assert good_db.exists(), "the database file was not created (did you create the parent folder?)"
        assert table_counts(good_db) == counts, f"rows in the file: {table_counts(good_db)}"

    check("4a run_load creates the file and loads 5 / 9 / 9 rows", t_load_counts,
          "db_path.parent.mkdir(parents=True, exist_ok=True) before sqlite3.connect(db_path)")

    def t_matches_seed():
        assert good_db.exists(), "skipped: check 4a must pass first"
        reference = sqlite3.connect(":memory:")
        reference.executescript(SEED_SQL.read_text(encoding="utf-8"))
        with closing(sqlite3.connect(good_db)) as loaded:
            for table in ("stores", "sales_lines", "return_events"):
                expected = reference.execute(f"SELECT * FROM {table} ORDER BY 1").fetchall()
                actual = loaded.execute(f"SELECT * FROM {table} ORDER BY 1").fetchall()
                assert actual == expected, f"{table} differs from sql/seed.sql: first difference " \
                    f"{next(((a, e) for a, e in zip(actual, expected) if a != e), 'row count')}"
                types = loaded.execute(f"SELECT DISTINCT typeof(quantity) FROM {table}").fetchall() \
                    if table != "stores" else [("integer",)]
                assert types == [("integer",)], f"{table}.quantity stored as {types}"

    check("4b loaded rows are identical to sql/seed.sql", t_matches_seed,
          "compare a loaded row with data/sample/*.csv. Values must be converted and stripped by to_row_tuple")

    def t_reference_query():
        assert good_db.exists(), "skipped: check 4a must pass first"
        with closing(sqlite3.connect(good_db)) as connection:
            rows = connection.execute(REFERENCE_SQL.read_text(encoding="utf-8")).fetchall()
        lines = ["store_id,store_name,sold_units,returned_units,return_rate_pct"]
        lines += [f"{a},{b},{c},{d},{e:.2f}" for a, b, c, d, e in rows]
        actual = "\n".join(lines) + "\n"
        expected = EXPECTED_CSV.read_text(encoding="utf-8")
        assert actual == expected, f"reference query output:\n{actual}\nexpected:\n{expected}"

    check("4c the reference return-rate query gives the expected SEA and BOS rows", t_reference_query,
          "if 4b passes this should too. Otherwise compare your data with expected/store_return_rates.csv")

    def t_idempotent():
        counts = solution.run_load(SAMPLE_DIR, good_db, "testrun2")
        assert table_counts(good_db) == {"stores": 5, "sales_lines": 9, "return_events": 9}, \
            f"after a second run the file holds {table_counts(good_db)}. Rows were added twice"
        assert counts == {"stores": 5, "sales_lines": 9, "return_events": 9}, f"returned {counts!r}"

    check("4d running twice gives the same result (idempotent)", t_idempotent,
          "db_path.unlink(missing_ok=True) at the start of run_load")

    def t_logs():
        capture.lines.clear()
        solution.run_load(SAMPLE_DIR, good_db, "logrun42")
        wanted = [
            "INFO run=logrun42 stage=load table=stores status=ok rows=5",
            "INFO run=logrun42 stage=load table=sales_lines status=ok rows=9",
            "INFO run=logrun42 stage=load table=return_events status=ok rows=9",
        ]
        missing = [line for line in wanted if line not in capture.lines]
        assert not missing, f"missing log lines: {missing}\n      logged: {capture.lines}"

    check("4e logs one INFO line per table with the run ID and row count", t_logs,
          "LOGGER.info('run=%s stage=load table=%s status=ok rows=%d', run_id, table, len(rows))")

    def t_apostrophe():
        fixtures = copy_fixtures(work / "apostrophe")
        append_line(fixtures / "stores.csv", "ORD,O'Hare Terminal")
        counts = solution.run_load(fixtures, work / "apostrophe.sqlite", "quote")
        assert counts["stores"] == 6, f"expected 6 stores, got {counts}"

    check("4f a store named O'Hare loads (values use ? placeholders)", t_apostrophe,
          "build the SQL with ?, and pass the values separately to executemany. Never use f-strings for values")

    def t_orphan_rollback():
        fixtures = copy_fixtures(work / "orphan")
        append_line(fixtures / "return_events.csv", "100,9999,2026-03-30,1,accepted")
        db = work / "orphan.sqlite"
        capture.lines.clear()
        try:
            solution.run_load(fixtures, db, "orphan1")
        except solution.LoadError as error:
            assert error.stage == "insert", f"stage should be 'insert', got {error.stage!r}"
        else:
            raise AssertionError("an orphan return (sale_line_id 9999) loaded without error. Are foreign keys ON?")
        assert db.exists(), "the database file should exist (with empty tables) after a failed insert"
        assert table_counts(db) == {"stores": 0, "sales_lines": 0, "return_events": 0}, \
            f"after the failure the tables hold {table_counts(db)}. The transaction did not roll back"
        assert any(line.startswith("ERROR run=orphan1 stage=insert status=failed") for line in capture.lines), \
            f"expected an ERROR log line for the failed insert, logged: {capture.lines}"

    check("4g an orphan return fails at 'insert' and leaves every table empty", t_orphan_rollback,
          "PRAGMA foreign_keys = ON; put all executemany calls inside ONE `with connection:` block; "
          "catch sqlite3.Error OUTSIDE that block, log it and raise LoadError('insert', str(error)) from error")

    def t_bad_quantity():
        fixtures = copy_fixtures(work / "badqty")
        append_line(fixtures / "sales_lines.csv", "999,SEA,2026-03-10,abc,completed")
        db = work / "badqty.sqlite"
        try:
            solution.run_load(fixtures, db, "badqty1")
        except solution.LoadError as error:
            assert error.stage == "parse", f"stage should be 'parse', got {error.stage!r}"
            assert "abc" in str(error), f"the error should show the bad value 'abc': {error}"
        else:
            raise AssertionError("quantity 'abc' loaded without error")
        if db.exists():
            assert table_counts(db) == {"stores": 0, "sales_lines": 0, "return_events": 0}, \
                f"nothing should be inserted when parsing fails, but tables hold {table_counts(db)}"

    check("4h a bad quantity fails at 'parse' before anything is inserted", t_bad_quantity,
          "parse every table into tuples first; catch (ValueError, KeyError) and raise LoadError('parse', str(error))")

    def t_missing_file():
        fixtures = copy_fixtures(work / "missing")
        (fixtures / "return_events.csv").unlink()
        try:
            solution.run_load(fixtures, work / "missing.sqlite", "missing1")
        except solution.LoadError as error:
            assert error.stage == "read", f"stage should be 'read', got {error.stage!r}"
        else:
            raise AssertionError("a missing return_events.csv did not raise LoadError")

    check("4i a missing CSV file fails at 'read'", t_missing_file,
          "wrap read_csv calls: except OSError as error: raise LoadError('read', str(error)) from error")

    shutil.rmtree(work, ignore_errors=True)
    passed = sum(results)
    print(f"\n{passed}/{len(results)} checks passed.")
    if passed == len(results):
        print("Exercise P1 complete. Run the loader for real: python learning/exercises/p1_csv_loader.py")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
