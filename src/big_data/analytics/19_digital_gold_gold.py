
from pyspark.sql import SparkSession
from pyspark.sql import functions as F


BASE_PATH = "/workspace/fintech-360/data/big_data"

SILVER_PATH = f"{BASE_PATH}/silver/digital_gold"
GOLD_PATH = f"{BASE_PATH}/gold/digital_gold"


def main():
    spark = (
        SparkSession.builder
        .appName("FINTECH360_DigitalGold_Gold")
        .getOrCreate()
    )

    spark.sparkContext.setLogLevel("WARN")

    print("\n========== DIGITAL GOLD GOLD LAYER STARTED ==========\n")

    customers = spark.read.parquet(f"{SILVER_PATH}/customers")
    prices = spark.read.parquet(f"{SILVER_PATH}/price_history")
    transactions = spark.read.parquet(f"{SILVER_PATH}/transactions")
    wallet = spark.read.parquet(f"{SILVER_PATH}/wallet_ledger")

    successful = transactions.filter(
        F.col("transaction_status") == "SUCCESS"
    )

    # 1. Customer investment summary
    customer_summary = (
        successful.groupBy("customer_id")
        .agg(
            F.count("transaction_id").alias("successful_transactions"),
            F.sum("amount").alias("total_invested"),
            F.sum(
                F.when(F.col("transaction_type") == "BUY",
                       F.col("gold_quantity_grams")).otherwise(0)
            ).alias("total_gold_bought_grams"),
            F.sum(
                F.when(F.col("transaction_type") == "SELL",
                       F.col("gold_quantity_grams")).otherwise(0)
            ).alias("total_gold_sold_grams")
        )
        .join(customers, "customer_id", "left")
    )

    # 2. Daily transaction analytics
    daily_analytics = (
        transactions.groupBy(
            "transaction_date",
            "transaction_type",
            "transaction_status"
        )
        .agg(
            F.count("transaction_id").alias("transaction_count"),
            F.sum("amount").alias("total_amount"),
            F.sum("gold_quantity_grams").alias("total_gold_grams")
        )
    )

    # 3. Transaction status analytics
    status_analytics = (
        transactions.groupBy("transaction_status")
        .agg(
            F.count("transaction_id").alias("transaction_count"),
            F.sum("amount").alias("total_amount"),
            F.sum("gold_quantity_grams").alias("total_gold_grams")
        )
    )

    # 4. Gold price trends
    price_analytics = (
        prices.groupBy("price_date")
        .agg(
            F.avg("gold_price_per_gram").alias("average_gold_price"),
            F.avg("buy_price_per_gram").alias("average_buy_price"),
            F.avg("sell_price_per_gram").alias("average_sell_price"),
            F.max("gold_price_per_gram").alias("maximum_gold_price"),
            F.min("gold_price_per_gram").alias("minimum_gold_price")
        )
    )

    # 5. Wallet customer summary
    wallet_summary = (
        wallet.groupBy("customer_id")
        .agg(
            F.max_by(
                "balance_after_grams", "entry_date"
            ).alias("latest_recorded_balance_grams"),
            F.count("ledger_id").alias("ledger_entries"),
            F.sum(
                F.when(F.col("transaction_type") == "CREDIT",
                       F.col("gold_quantity_grams")).otherwise(0)
            ).alias("total_credited_grams"),
            F.sum(
                F.when(F.col("transaction_type") == "DEBIT",
                       F.col("gold_quantity_grams")).otherwise(0)
            ).alias("total_debited_grams")
        )
        .join(customers, "customer_id", "left")
    )

    outputs = {
        "customer_summary": customer_summary,
        "daily_analytics": daily_analytics,
        "status_analytics": status_analytics,
        "price_analytics": price_analytics,
        "wallet_summary": wallet_summary
    }

    total_records = 0

    for name, dataframe in outputs.items():
        count = dataframe.count()

        output_path = f"{GOLD_PATH}/{name}"

        (
            dataframe.write
            .mode("overwrite")
            .option("compression", "snappy")
            .parquet(output_path)
        )

        total_records += count

        print(f"{name}: {count} records written")

    print(f"\nTotal Gold records: {total_records}")
    print("\nDIGITAL GOLD GOLD LAYER COMPLETED")

    spark.stop()


if __name__ == "__main__":
    main()
