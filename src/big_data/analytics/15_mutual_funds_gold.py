from pyspark.sql import SparkSession, functions as F

spark = SparkSession.builder.appName("MutualFundsGoldLayer").getOrCreate()

BASE = "/workspace/fintech-360/data/big_data"
SILVER = f"{BASE}/silver/mutual_funds"
GOLD = f"{BASE}/gold/mutual_funds"

transactions = spark.read.parquet(f"{SILVER}/transactions")
schemes = spark.read.parquet(f"{SILVER}/schemes")
investors = spark.read.parquet(f"{SILVER}/investors")
nav = spark.read.parquet(f"{SILVER}/nav_history")

# 1. Scheme-level investment performance
scheme_performance = (
    transactions.filter(F.col("transaction_status") == "SUCCESS")
    .groupBy("scheme_id")
    .agg(
        F.count("*").alias("successful_transactions"),
        F.sum("amount").alias("total_investment_amount"),
        F.sum("units").alias("total_units"),
        F.countDistinct("investor_id").alias("unique_investors")
    )
    .join(schemes, "scheme_id", "left")
)

# 2. Investor-level investment summary
investor_summary = (
    transactions.filter(F.col("transaction_status") == "SUCCESS")
    .groupBy("investor_id")
    .agg(
        F.count("*").alias("successful_transactions"),
        F.sum("amount").alias("total_invested"),
        F.sum("units").alias("total_units")
    )
    .join(investors, "investor_id", "left")
)

# 3. Daily transaction analytics
daily_analytics = (
    transactions.groupBy("transaction_date", "transaction_type", "transaction_status")
    .agg(
        F.count("*").alias("transaction_count"),
        F.sum("amount").alias("transaction_amount")
    )
)

# 4. Fund category analytics
category_analytics = (
    scheme_performance.groupBy("fund_category")
    .agg(
        F.countDistinct("scheme_id").alias("scheme_count"),
        F.sum("total_investment_amount").alias("total_investment_amount"),
        F.sum("successful_transactions").alias("successful_transactions"),
        F.sum("unique_investors").alias("scheme_investor_count")
    )
)

# 5. Transaction failure analytics
failure_analytics = (
    transactions.filter(F.col("transaction_status") == "FAILED")
    .groupBy("failure_reason")
    .agg(
        F.count("*").alias("failed_transactions"),
        F.sum("amount").alias("failed_transaction_amount")
    )
)

outputs = {
    "scheme_performance": scheme_performance,
    "investor_summary": investor_summary,
    "daily_analytics": daily_analytics,
    "category_analytics": category_analytics,
    "failure_analytics": failure_analytics
}

for name, dataframe in outputs.items():
    dataframe.write.mode("overwrite").parquet(f"{GOLD}/{name}")
    print(f"{name}: {dataframe.count()} records written")

print("MUTUAL FUNDS GOLD LAYER COMPLETED")
spark.stop()
