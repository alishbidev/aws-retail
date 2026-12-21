# Databricks notebook source
# MAGIC %md
# MAGIC # Explore the gold tables
# MAGIC Run after the `retail-pipeline` job has succeeded.

# COMMAND ----------

# MAGIC %sql
# MAGIC SELECT * FROM workspace.retail.pipeline_runs ORDER BY started_at DESC LIMIT 10

# COMMAND ----------

# MAGIC %sql
# MAGIC SELECT year_month, net_sales, orders, active_customers, new_customers, average_order_value,
# MAGIC        unit_cancellation_rate_pct, net_sales_mom_pct, is_partial_month
# MAGIC FROM workspace.retail.gold_monthly_kpis ORDER BY year_month

# COMMAND ----------

# MAGIC %sql
# MAGIC SELECT * FROM workspace.retail.gold_product_return_rates
# MAGIC WHERE is_high_return AND rank_in_month <= 5 ORDER BY year_month DESC, rank_in_month

# COMMAND ----------

# MAGIC %sql
# MAGIC SELECT cohort_month, months_since_first, retention_pct FROM workspace.retail.gold_customer_cohorts
# MAGIC WHERE months_since_first <= 12 ORDER BY cohort_month, months_since_first
