"""Find days whose sales are far from normal. Plain statistics: the same data always gives the same answer.

A day is judged only against days before it, so the result does not change when later data arrives.

    normal = the middle value of the last ten trading days, adjusted for the weekday
    range  = normal, plus or minus ``sensitivity`` times the usual day-to-day error (both on a log scale)

Middle values (medians) are used throughout, so one odd day does not distort what counts as normal afterwards.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import date, timedelta
from statistics import median

from retail_ai.clients import Warehouse

LEVEL_DAYS = 10            # trading days that set the current level
WEEKDAY_DAYS = 60          # trading days used to learn the weekday pattern and the usual error
MIN_HISTORY = 30           # judge nothing before this many trading days
MIN_SPREAD = 0.10          # never treat day-to-day variation as smaller than about 10%
CANCELLED_SHARE = 0.25     # cancellations worth this share of a normal day's sales are unusual
OPEN_WEEKS = (6, 8)        # a weekday is normally open if it traded in 6 of the last 8 weeks
SENSITIVITY = {"Fewer alerts": 3.5, "Normal": 3.0, "More alerts": 2.5}

MEASURES = {"sales": "Sales", "orders": "Orders"}


@dataclass(frozen=True)
class Day:
    date: date
    sales: float
    orders: int
    cancelled: float = 0.0


@dataclass(frozen=True)
class Normal:
    expected: float
    low: float
    high: float


@dataclass
class Finding:
    start: date
    kind: str                       # "sales", "orders", "cancellations" or "closed"
    direction: str                  # "high", "low" or "none"
    actual: float
    normal: Normal
    end: date | None = None         # last day of a run of closed days
    detail: str = ""

    @property
    def text(self) -> str:
        n = self.normal
        if self.kind == "closed":
            return "No sales on a day that is normally open. A public holiday, or missing data?"
        if self.kind == "cancellations":
            return f"£{self.actual:,.0f} cancelled, {100 * self.actual / n.expected:.0f}% of a normal day's sales."
        money = "£" if self.kind == "sales" else ""
        change = 100 * (self.actual / n.expected - 1)
        side = "above" if change > 0 else "below"
        return (f"{MEASURES[self.kind]} were {money}{self.actual:,.0f}, {abs(change):.0f}% {side} normal "
                f"({money}{n.expected:,.0f}; usual range {money}{n.low:,.0f} to {money}{n.high:,.0f}).")


@dataclass
class Watch:
    """Every day with its normal range, and the days that fall outside it."""
    days: list[Day]
    normal: dict[str, dict[date, Normal]] = field(default_factory=lambda: {name: {} for name in MEASURES})
    findings: list[Finding] = field(default_factory=list)


def _forecast(past: list[tuple[int, float]], weekday: int) -> float:
    """The normal log value for ``weekday``, from earlier (weekday, log value) pairs, oldest first."""
    past = past[-WEEKDAY_DAYS:]
    middle = median(value for _, value in past)
    effect = {}
    for day in {w for w, _ in past} | {weekday}:
        own = [value for w, value in past if w == day]
        effect[day] = median(own) - middle if len(own) >= 4 else 0.0
    return median(value - effect[w] for w, value in past[-LEVEL_DAYS:]) + effect[weekday]


def normal_ranges(days: list[Day], measure: str, sensitivity: float = SENSITIVITY["Normal"]) -> dict[date, Normal]:
    past: list[tuple[int, float]] = []
    errors: list[float] = []
    ranges = {}
    for day in days:
        value = math.log(max(getattr(day, measure), 1.0))
        weekday = day.date.weekday()
        if len(past) >= MIN_HISTORY // 2:
            forecast = _forecast(past, weekday)
            if len(past) >= MIN_HISTORY:
                recent = errors[-WEEKDAY_DAYS:]
                spread = max(1.4826 * median(abs(e) for e in recent), MIN_SPREAD)
                ranges[day.date] = Normal(math.exp(forecast), math.exp(forecast - sensitivity * spread),
                                          math.exp(forecast + sensitivity * spread))
            errors.append(value - forecast)
        past.append((weekday, value))
    return ranges


def judge(day: Day, sales: Normal, orders: Normal) -> list[Finding]:
    """What is unusual about one day, given its normal ranges."""
    found = []
    for kind, normal in (("sales", sales), ("orders", orders)):
        actual = getattr(day, kind)
        if actual < normal.low or actual > normal.high:
            found.append(Finding(day.date, kind, "low" if actual < normal.low else "high", actual, normal))
    if day.cancelled >= CANCELLED_SHARE * sales.expected:
        found.append(Finding(day.date, "cancellations", "high", day.cancelled, sales))
    return found


def closed_days(days: list[Day]) -> list[Finding]:
    """Days without any sales on a weekday that is normally open. Neighbouring days are reported once."""
    traded = {day.date for day in days}
    if not traded:
        return []
    first, last = min(traded), max(traded)
    need, weeks = OPEN_WEEKS
    found: list[Finding] = []
    for offset in range((last - first).days + 1):
        current = first + timedelta(days=offset)
        history = [current - timedelta(weeks=n) for n in range(1, weeks + 1)]
        if current in traded or history[-1] < first or sum(d in traded for d in history) < need:
            continue
        if found and not any(found[-1].end < d < current for d in traded):
            found[-1].end = current
        else:
            found.append(Finding(current, "closed", "none", 0.0, Normal(0.0, 0.0, 0.0), end=current))
    return found


def watch(days: list[Day], sensitivity: float = SENSITIVITY["Normal"]) -> Watch:
    days = sorted(days, key=lambda day: day.date)
    result = Watch(days, {name: normal_ranges(days, name, sensitivity) for name in MEASURES})
    for day in days:
        if day.date in result.normal["sales"]:
            result.findings += judge(day, result.normal["sales"][day.date], result.normal["orders"][day.date])
    result.findings = sorted(result.findings + closed_days(days), key=lambda f: f.start)
    return result


def load_days(warehouse: Warehouse, schema: str = "workspace.retail") -> list[Day]:
    rows = warehouse.run("SELECT invoice_date, SUM(gross_sales), SUM(orders), SUM(cancelled_value) "
                         f"FROM {schema}.gold_daily_sales GROUP BY invoice_date ORDER BY invoice_date").rows
    if len(rows) >= 1000:  # the warehouse client returns at most 1,000 rows
        raise ValueError("More than 1,000 days: load a shorter period.")
    return [Day(date.fromisoformat(r[0][:10]), r[1], r[2], r[3]) for r in rows]


def add_details(warehouse: Warehouse, findings: list[Finding], schema: str = "workspace.retail") -> None:
    """Say when a single order or cancellation explains much of an unusually high day."""
    high = {"sales": "sale", "cancellations": "cancellation"}
    wanted = [f for f in findings if f.direction == "high" and f.kind in high]
    if not wanted:
        return
    dates = ", ".join(sorted({f"DATE'{f.start}'" for f in wanted}))
    rows = warehouse.run(
        "SELECT invoice_date, line_type, MAX(value), MAX_BY(country, value) FROM (SELECT invoice_date, line_type, invoice, "
        f"MAX(country) AS country, SUM(ABS(line_value)) AS value FROM {schema}.silver_sales_lines "
        f"WHERE line_type IN ('sale', 'cancellation') AND invoice_date IN ({dates}) GROUP BY 1, 2, 3) GROUP BY 1, 2").rows
    largest = {(r[0][:10], r[1]): (r[2], r[3]) for r in rows}
    for finding in wanted:
        value, country = largest.get((finding.start.isoformat(), high[finding.kind]), (0.0, ""))
        if value >= 0.4 * finding.actual:
            what = "order" if finding.kind == "sales" else "cancellation"
            finding.detail = f"One {what} from {country} makes up £{value:,.0f} of this."
