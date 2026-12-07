from pyspark.sql import SparkSession
from pyspark.sql.types import (
    StructType, StructField, StringType,
    IntegerType, DoubleType
)

BASE_PATH = "/workspace/fintech-360"

RAW_PATH = f"{BASE_PATH}/data/raw/digital_gold"
BRONZE_PATH = f"{BASE_PATH}/data/big_data/bronze/digital_gold"

spark = (
    SparkSession.builder
    .appName("FINTECH360_DigitalGold_Bronze_Ingestion")
    .getOrCreate()
)

schemas = {
    "customers": StructType([
        StructField("customer_id", StringType(), False),
        StructField("customer_name", StringType(), True),
        StructField("age", IntegerType(), True),
        StructField("gender", StringType(), True),
        StructField("city", StringType(), True),
        StructField("registration_date", StringType(), True),
        StructField("customer_segment", StringType(), True)
    ]),

    "price_history": StructType([
        StructField("price_id", StringType(), False),
        StructField("price_date", StringType(), True),
        StructField("gold_price_per_gram", DoubleType(), True),
        StructField("buy_price_per_gram", DoubleType(), True),
        StructField("sell_price_per_gram", DoubleType(), True)
    ]),

    "transactions": StructType([
        StructField("transaction_id", StringType(), False),
        StructField("customer_id", StringType(), True),
        StructField("transaction_date", StringType(), True),
        StructField("transaction_type", StringType(), True),
        StructField("investment_mode", StringType(), True),
        StructField("gold_quantity_grams", DoubleType(), True),
        StructField("gold_price_per_gram", DoubleType(), True),
        StructField("amount", DoubleType(), True),
        StructField("transaction_status", StringType(), True),
        StructField("failure_reason", StringType(), True)
    ]),

    "wallet_ledger": StructType([
        StructField("ledger_id", StringType(), False),
        StructField("customer_id", StringType(), True),
        StructField("transaction_id", StringType(), True),
        StructField("entry_date", StringType(), True),
        StructField("transaction_type", StringType(), True),
        StructField("gold_quantity_grams", DoubleType(), True),
        StructField("balance_after_grams", DoubleType(), True)
    ])
}

datasets = {
    "customers": "digital_gold_customers.csv",
    "price_history": "digital_gold_price_history.csv",
    "transactions": "digital_gold_transactions.csv",
    "wallet_ledger": "digital_gold_wallet_ledger.csv"
}

total_records = 0

print("\n========== DIGITAL GOLD BRONZE INGESTION STARTED ==========\n")

for dataset, filename in datasets.items():

    input_file = f"{RAW_PATH}/{filename}"
    output_path = f"{BRONZE_PATH}/{dataset}"

    print(f"\nProcessing: {dataset}")

    df = (
        spark.read
        .format("csv")
        .option("header", "true")
        .option("mode", "FAILFAST")
        .schema(schemas[dataset])
        .load(input_file)
    )

    record_count = df.count()

    (
        df.write
        .mode("overwrite")
        .parquet(output_path)
    )

    total_records += record_count

    print(f"Dataset: {dataset}")
    print(f"Records ingested: {record_count}")
    print(f"Bronze output: {output_path}")

print("\n========== DIGITAL GOLD INGESTION SUMMARY ==========")
print(f"Total records ingested: {total_records}")
print("DIGITAL GOLD BRONZE INGESTION COMPLETED")

spark.stop()
