"""Work out what drove a change in net sales between two periods. All arithmetic is here; no AI is involved.

    change in net sales = trading days + orders per day + order value + cancellations

The first three split the change in gross sales with logarithmic mean weights (LMDI), which leaves no
remainder. Countries and products are separate views of the same total. If any view fails to add up to the
change, or the total differs from gold_daily_sales, ``analyse`` raises instead of returning a figure.
"""

from __future__ import annotations

import math
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import date, timedelta

from retail_ai.catalog import DATA_END, DATA_START
from retail_ai.clients import Warehouse

TOLERANCE = 0.05            # pounds; the figures themselves have three decimals
CONCENTRATED_SHARE = 0.5    # one part explains at least this share of the change ...
CONCENTRATED_LIFT = 2.0     # ... and moved at least twice as fast as everything else, in percent
SHOWN = 6

DRIVERS = {"trading_days": "Number of trading days", "orders_per_day": "Orders per trading day",
           "order_value": "Average order value", "cancellations": "Cancellations"}


class NotReconciled(RuntimeError):
    """The parts do not add up to the total, so no explanation may be shown."""


@dataclass(frozen=True)
class Period:
    start: date
    end: date

    @property
    def label(self) -> str:
        if self.start.day == 1 and (self.end + timedelta(days=1)).day == 1 and self.start.month == self.end.month:
            return f"{self.start:%B %Y}"
        return f"the week of {self.start.day} {self.start:%B %Y}"

    @property
    def complete(self) -> bool:
        return date.fromisoformat(DATA_START) <= self.start and self.end <= date.fromisoformat(DATA_END)

    def where(self) -> str:
        return f"invoice_date BETWEEN DATE'{self.start}' AND DATE'{self.end}'"


def week(monday: date) -> Period:
    return Period(monday, monday + timedelta(days=6))


def month(year: int, number: int) -> Period:
    first_of_next = date(year + number // 12, number % 12 + 1, 1)
    return Period(date(year, number, 1), first_of_next - timedelta(days=1))


def previous(period: Period) -> Period:
    if period.start.day == 1 and (period.end - period.start).days >= 27:
        end = period.start - timedelta(days=1)
        return Period(end.replace(day=1), end)
    return Period(period.start - timedelta(days=7), period.end - timedelta(days=7))


def year_earlier(period: Period) -> Period:
    """The same month last year, or the week 52 weeks earlier, so weekdays line up."""
    if period.start.day == 1 and (period.end - period.start).days >= 27:
        return month(period.start.year - 1, period.start.month)
    return Period(period.start - timedelta(days=364), period.end - timedelta(days=364))


@dataclass(frozen=True)
class Totals:
    gross: float = 0.0
    cancelled: float = 0.0
    orders: int = 0
    days: int = 0
    largest_order: float = 0.0

    @property
    def net(self) -> float:
        return self.gross - self.cancelled


@dataclass(frozen=True)
class Part:
    name: str
    before: float
    after: float
    code: str = ""

    @property
    def change(self) -> float:
        return self.after - self.before


@dataclass
class Analysis:
    current: Period
    baseline: Period
    after: Totals
    before: Totals
    drivers: dict[str, float]
    countries: list[Part] = field(default_factory=list)   # largest movements first
    products: list[Part] = field(default_factory=list)
    main_driver: str | None = None
    main_country: Part | None = None                      # only when the change is concentrated there
    main_product: Part | None = None
    one_large_order: bool = False
    last_year_pct: float | None = None                    # the same change one year earlier

    @property
    def change(self) -> float:
        return self.after.net - self.before.net

    @property
    def change_pct(self) -> float | None:
        return 100 * self.change / self.before.net if self.before.net > 0 else None


def split_gross(before: Totals, after: Totals) -> dict[str, float]:
    """Split the change in gross sales over days x orders per day x order value. Exact, whatever the order."""
    change = after.gross - before.gross
    if not (before.gross > 0 and after.gross > 0):
        return {"trading_days": change, "orders_per_day": 0.0, "order_value": 0.0}
    same = math.isclose(before.gross, after.gross, rel_tol=1e-12)
    weight = before.gross if same else change / math.log(after.gross / before.gross)
    days = weight * math.log(after.days / before.days)
    rate = weight * math.log((after.orders / after.days) / (before.orders / before.days))
    return {"trading_days": days, "orders_per_day": rate, "order_value": change - days - rate}


def _concentrated(parts: list[Part], change: float, base: float) -> Part | None:
    """The part that explains much of the change and moved much faster than everything else, if there is one."""
    same_way = [p for p in parts if p.change * change > 0]
    if not same_way:
        return None
    top = max(same_way, key=lambda p: abs(p.change))
    if top.change / change < CONCENTRATED_SHARE:
        return None
    rest_change, rest_base = change - top.change, base - top.before
    if rest_change * change <= 0 or top.before <= 0 or rest_base <= 0:
        return top  # everything else held steady or moved the other way, or the part is new
    return top if top.change / top.before / (rest_change / rest_base) >= CONCENTRATED_LIFT else None


def _facts_sql(source: str, periods: dict[str, Period]) -> str:
    cases = " ".join(f"WHEN {p.where()} THEN '{name}'" for name, p in periods.items())
    return (f"WITH s AS (SELECT CASE {cases} END AS period, invoice, stock_code, description, country, invoice_date, "
            f"CASE WHEN line_type = 'sale' THEN line_value ELSE 0 END AS gross, "
            f"CASE WHEN line_type = 'cancellation' THEN -line_value ELSE 0 END AS cancelled, "
            f"CASE WHEN line_type = 'sale' THEN invoice END AS sale_invoice FROM {source} "
            f"WHERE line_type IN ('sale', 'cancellation') AND ({' OR '.join(p.where() for p in periods.values())})) ")


def _moves_sql(facts: str, key: str, name: str) -> str:
    """The largest movements either way, plus the total over every row so that the view can be reconciled."""
    return (facts + f", m AS (SELECT {key} AS code, {name} AS name, "
            "SUM(CASE WHEN period = 'before' THEN gross - cancelled ELSE 0 END) AS before, "
            "SUM(CASE WHEN period = 'after' THEN gross - cancelled ELSE 0 END) AS after FROM s "
            f"WHERE period IN ('before', 'after') GROUP BY {key}), "
            "r AS (SELECT *, SUM(after - before) OVER () AS total, "
            "ROW_NUMBER() OVER (ORDER BY after - before, code) AS down, "
            "ROW_NUMBER() OVER (ORDER BY after - before DESC, code) AS up FROM m) "
            f"SELECT code, name, before, after, total FROM r WHERE down <= {SHOWN} OR up <= {SHOWN} "
            "ORDER BY ABS(after - before) DESC, code")


def analyse(warehouse: Warehouse, current: Period, baseline: Period, *, schema: str = "workspace.retail",
            source: str | None = None) -> Analysis:
    """``source`` replaces the sales table in tests with planted changes; gold is then not compared."""
    silver = source or f"{schema}.silver_sales_lines"
    periods = {"after": current, "before": baseline}
    earlier = {"after_ly": year_earlier(current), "before_ly": year_earlier(baseline)}
    if all(p.complete for p in earlier.values()):
        periods |= {name: p for name, p in earlier.items() if p not in periods.values()}
    facts = _facts_sql(silver, periods)
    queries = {
        "totals": facts + ", o AS (SELECT period, sale_invoice, SUM(gross) AS value FROM s WHERE sale_invoice IS NOT NULL "
                          "GROUP BY period, sale_invoice), "
                          "b AS (SELECT period, MAX(value) AS largest FROM o GROUP BY period) "
                          "SELECT s.period, SUM(gross), SUM(cancelled), COUNT(DISTINCT sale_invoice), "
                          "COUNT(DISTINCT CASE WHEN sale_invoice IS NOT NULL THEN invoice_date END), MAX(b.largest) "
                          "FROM s LEFT JOIN b ON b.period = s.period GROUP BY s.period",
        "countries": _moves_sql(facts, "country", "country"),
        "products": _moves_sql(facts, "stock_code", "MAX(description)")}
    if source is None:
        queries["gold"] = (f"SELECT SUM(CASE WHEN {current.where()} THEN net_sales ELSE 0 END), "
                           f"SUM(CASE WHEN {baseline.where()} THEN net_sales ELSE 0 END) FROM {schema}.gold_daily_sales")
    with ThreadPoolExecutor(4) as pool:
        rows = dict(zip(queries, pool.map(lambda q: warehouse.run(q).rows, queries.values()), strict=True))

    totals = {r[0]: Totals(r[1], r[2], r[3], r[4], r[5] or 0.0) for r in rows["totals"]}
    after, before = totals.get("after", Totals()), totals.get("before", Totals())
    drivers = split_gross(before, after) | {"cancellations": before.cancelled - after.cancelled}
    result = Analysis(current, baseline, after, before, drivers)
    change = result.change

    checks = {"drivers": sum(drivers.values())}
    checks |= {view: (rows[view][0][4] if rows[view] else 0.0) for view in ("countries", "products")}
    if "gold" in rows:
        checks["gold_daily_sales"] = (rows["gold"][0][0] or 0.0) - (rows["gold"][0][1] or 0.0)
    wrong = {name: value for name, value in checks.items() if abs(value - change) > TOLERANCE}
    if wrong:
        raise NotReconciled(f"The change is {change:.2f}, but these add up differently: {wrong}")

    result.countries, result.products = ([Part(r[1], r[2], r[3], r[0]) for r in rows[view]]
                                         for view in ("countries", "products"))
    if abs(change) > TOLERANCE:
        same_way = {name: value for name, value in drivers.items() if value * change > 0}
        result.main_driver = max(same_way, key=lambda name: abs(same_way[name]))
        result.main_country = _concentrated(result.countries, change, before.net)
        result.main_product = _concentrated(result.products, change, before.net)
        result.one_large_order = (before.largest_order - after.largest_order) / -change >= CONCENTRATED_SHARE
    if {"after_ly", "before_ly"} <= set(totals) and totals["before_ly"].net > 0:
        result.last_year_pct = 100 * (totals["after_ly"].net / totals["before_ly"].net - 1)
    return result


def list_drops(warehouse: Warehouse, by: str = "week",
               schema: str = "workspace.retail") -> list[tuple[Period, float, float]]:
    """Complete periods whose net sales fell on the one before: (period, change, percent), largest fall first."""
    unit = {"week": "week", "month": "month"}[by]
    rows = warehouse.run(f"SELECT CAST(date_trunc('{unit}', invoice_date) AS DATE) AS start, SUM(net_sales) "
                         f"FROM {schema}.gold_daily_sales GROUP BY 1 ORDER BY 1").rows
    sales = {}
    for start, net in rows:
        first = date.fromisoformat(start[:10])
        period = week(first) if by == "week" else month(first.year, first.month)
        if period.complete:
            sales[period] = net
    drops = [(p, net - sales[previous(p)], 100 * (net / sales[previous(p)] - 1))
             for p, net in sales.items() if previous(p) in sales and net < sales[previous(p)]]
    return sorted(drops, key=lambda drop: drop[1])
