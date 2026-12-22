import pandas as pd

from retail_ai.charts import ChartChoice, choose_chart, label


def test_chart_choice():
    months = pd.DataFrame({"year_month": ["2011-01", "2011-02", "2011-03"], "net_sales": [1.0, 2.0, 3.0]})
    assert choose_chart(months) == ChartChoice("line", "year_month", "net_sales")
    products = pd.DataFrame({"stock_code": ["A", "B", "C"], "description": ["a", "b", "c"], "return_rate_pct": [3., 2., 1.]})
    assert choose_chart(products) == ChartChoice("bar", "description", "return_rate_pct")
    assert choose_chart(months.head(1)) is None                                  # a single number needs no chart
    assert choose_chart(months.assign(orders=[1, 2, 3])) is None                 # two measures, two scales
    assert choose_chart(months.assign(country=["x", "y", "z"])) is None          # two dimensions


def test_labels():
    assert (label("net_sales"), label("return_rate_pct")) == ("Net sales", "Return rate (%)")
