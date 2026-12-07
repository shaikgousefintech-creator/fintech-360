from pyspark.sql import SparkSession
from pyspark.sql import functions as F
from pyspark.sql.types import DoubleType

spark = (
    SparkSession.builder
    .appName("FINTECH360_DigitalGold_Silver")
    .getOrCreate()
)

BASE_PATH = "/workspace/fintech-360/data/big_data"

BRONZE_PATH = f"{BASE_PATH}/bronze/digital_gold"
SILVER_PATH = f"{BASE_PATH}/silver/digital_gold"
QUARANTINE_PATH = f"{BASE_PATH}/quarantine/digital_gold"

DATASETS = {
    "customers": {
        "primary_key": "customer_id",
        "required": [
            "customer_id", "customer_name", "age",
            "gender", "city", "registration_date",
            "customer_segment"
        ]
    },
    "price_history": {
        "primary_key": "price_id",
        "required": [
            "price_id", "price_date",
            "gold_price_per_gram", "buy_price_per_gram",
            "sell_price_per_gram"
        ]
    },
    "transactions": {
        "primary_key": "transaction_id",
        "required": [
            "transaction_id", "customer_id",
            "transaction_date", "transaction_type",
            "investment_mode", "gold_quantity_grams",
            "gold_price_per_gram", "amount",
            "transaction_status"
        ]
    },
    "wallet_ledger": {
        "primary_key": "ledger_id",
        "required": [
            "ledger_id", "customer_id", "transaction_id",
            "entry_date", "transaction_type",
            "gold_quantity_grams", "balance_after_grams"
        ]
    }
}

def clean_dataset(name, config):
    print(f"\nProcessing: {name}")

    df = spark.read.parquet(f"{BRONZE_PATH}/{name}")

    # Normalize string fields
    for column, dtype in df.dtypes:
        if dtype == "string":
            df = df.withColumn(
                column,
                F.trim(F.col(column))
            )

    # Convert date fields
    date_columns = {
        "customers": ["registration_date"],
        "price_history": ["price_date"],
        "transactions": ["transaction_date"],
        "wallet_ledger": ["entry_date"]
    }

    for column in date_columns[name]:
        df = df.withColumn(
            column,
            F.to_date(F.col(column), "yyyy-MM-dd")
        )

    # Convert numeric fields safely
    numeric_columns = {
        "customers": ["age"],
        "price_history": [
            "gold_price_per_gram",
            "buy_price_per_gram",
            "sell_price_per_gram"
        ],
        "transactions": [
            "gold_quantity_grams",
            "gold_price_per_gram",
            "amount"
        ],
        "wallet_ledger": [
            "gold_quantity_grams",
            "balance_after_grams"
        ]
    }

    for column in numeric_columns[name]:
        df = df.withColumn(
            column,
            F.col(column).cast(DoubleType())
        )

    # Normalize categorical fields
    categorical_columns = {
        "customers": ["gender", "customer_segment"],
        "transactions": [
            "transaction_type",
            "investment_mode",
            "transaction_status"
        ],
        "wallet_ledger": ["transaction_type"]
    }

    for column in categorical_columns.get(name, []):
        df = df.withColumn(
            column,
            F.upper(F.col(column))
        )

    # Build validation conditions
    invalid = F.lit(False)

    for column in config["required"]:
        invalid = invalid | (
            F.col(column).isNull() |
            (F.trim(F.col(column).cast("string")) == "")
        )

    primary_key = config["primary_key"]

    invalid = invalid | F.col(primary_key).isNull()

    if name == "customers":
        invalid = invalid | (
            (F.col("age") < 18) |
            (F.col("age") > 100) |
            F.col("registration_date").isNull()
        )

    elif name == "price_history":
        invalid = invalid | (
            (F.col("gold_price_per_gram") <= 0) |
            (F.col("buy_price_per_gram") <= 0) |
            (F.col("sell_price_per_gram") <= 0) |
            (F.col("buy_price_per_gram") < F.col("sell_price_per_gram")) |
            F.col("price_date").isNull()
        )

    elif name == "transactions":
        invalid = invalid | (
            (~F.col("transaction_type").isin("BUY", "SELL")) |
            (~F.col("transaction_status").isin("SUCCESS", "FAILED", "PENDING")) |
            (F.col("gold_quantity_grams") <= 0) |
            (F.col("gold_price_per_gram") <= 0) |
            (F.col("amount") <= 0) |
            F.col("transaction_date").isNull()
        )

    elif name == "wallet_ledger":
        invalid = invalid | (
            (~F.col("transaction_type").isin("CREDIT", "DEBIT")) |
            (F.col("gold_quantity_grams") <= 0) |
            (F.col("balance_after_grams") < 0) |
            F.col("entry_date").isNull()
        )

    # Detect duplicate primary keys
    duplicate_keys = (
        df.groupBy(primary_key)
        .count()
        .filter(F.col("count") > 1)
        .select(primary_key)
        .withColumn("duplicate_key", F.lit(True))
    )

    df = df.join(duplicate_keys, on=primary_key, how="left")

    invalid = invalid | F.coalesce(
        F.col("duplicate_key"),
        F.lit(False)
    )

    valid_df = (
        df.filter(~invalid)
        .drop("duplicate_key")
    )

    rejected_df = (
        df.filter(invalid)
        .drop("duplicate_key")
    )

    source_count = df.count()
    valid_count = valid_df.count()
    rejected_count = rejected_df.count()

    valid_df.write.mode("overwrite").parquet(
        f"{SILVER_PATH}/{name}"
    )

    rejected_df.write.mode("overwrite").parquet(
        f"{QUARANTINE_PATH}/{name}"
    )

    print(f"Source records: {source_count}")
    print(f"Silver records: {valid_count}")
    print(f"Quarantined records: {rejected_count}")

    if source_count != valid_count + rejected_count:
        raise RuntimeError(
            f"Record reconciliation failed for {name}"
        )

    return source_count, valid_count, rejected_count


print("\n========== DIGITAL GOLD SILVER TRANSFORMATION STARTED ==========")

total_source = 0
total_silver = 0
total_quarantine = 0

for dataset, config in DATASETS.items():
    source, silver, quarantine = clean_dataset(dataset, config)

    total_source += source
    total_silver += silver
    total_quarantine += quarantine

print("\n========== DIGITAL GOLD SILVER SUMMARY ==========")
print(f"Total source records: {total_source}")
print(f"Total Silver records: {total_silver}")
print(f"Total quarantined records: {total_quarantine}")

if total_source != total_silver + total_quarantine:
    raise RuntimeError("Overall record reconciliation failed")

print("\nDIGITAL GOLD SILVER TRANSFORMATION COMPLETED")

spark.stop()
