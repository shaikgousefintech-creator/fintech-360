from pyspark.sql import SparkSession
from pyspark.sql import functions as F

BASE_PATH = "/workspace/fintech-360/data/big_data"

spark = (
    SparkSession.builder
    .appName("FINTECH360_DigitalGold_Gold_Validation")
    .getOrCreate()
)

spark.sparkContext.setLogLevel("WARN")

silver = f"{BASE_PATH}/silver/digital_gold"
gold = f"{BASE_PATH}/gold/digital_gold"

datasets = {
    "customer_summary": {
        "source": "transactions",
        "expected_key": "customer_id",
        "expected_count": 5000,
    },
    "daily_analytics": {
        "source": "transactions",
        "expected_key": None,
        "expected_count": 2192,
    },
    "status_analytics": {
        "source": "transactions",
        "expected_key": "transaction_status",
        "expected_count": 3,
    },
    "price_analytics": {
        "source": "price_history",
        "expected_key": "price_date",
        "expected_count": 700,
    },
    "wallet_summary": {
        "source": "wallet_ledger",
        "expected_key": "customer_id",
        "expected_count": 5000,
    },
}

failures = []

print("\n========== DIGITAL GOLD GOLD VALIDATION ==========\n")

for output, config in datasets.items():
    gold_df = spark.read.parquet(f"{gold}/{output}")
    source_df = spark.read.parquet(f"{silver}/{config['source']}")

    gold_count = gold_df.count()
    source_count = source_df.count()

    count_pass = gold_count == config["expected_count"]

    print(
        f"{'PASS' if count_pass else 'FAIL'} | "
        f"{output} record count: {gold_count} "
        f"(expected {config['expected_count']})"
    )

    if not count_pass:
        failures.append(f"{output}: unexpected record count")

    if config["expected_key"]:
        key = config["expected_key"]

        null_count = gold_df.filter(F.col(key).isNull()).count()
        duplicate_count = (
            gold_df.groupBy(key)
            .count()
            .filter(F.col("count") > 1)
            .count()
        )

        print(
            f"{'PASS' if null_count == 0 else 'FAIL'} | "
            f"{output} null {key}: {null_count}"
        )

        print(
            f"{'PASS' if duplicate_count == 0 else 'FAIL'} | "
            f"{output} duplicate {key}: {duplicate_count}"
        )

        if null_count:
            failures.append(f"{output}: null {key}")

        if duplicate_count:
            failures.append(f"{output}: duplicate {key}")

print("\n========== SOURCE RECONCILIATION ==========\n")

reconciliations = [
    ("customer_summary", "transactions"),
    ("daily_analytics", "transactions"),
    ("status_analytics", "transactions"),
    ("price_analytics", "price_history"),
    ("wallet_summary", "wallet_ledger"),
]

for output, source in reconciliations:
    output_df = spark.read.parquet(f"{gold}/{output}")
    source_df = spark.read.parquet(f"{silver}/{source}")

    output_count = output_df.count()
    source_count = source_df.count()

    print(
        f"INFO | {output} rows: {output_count} | "
        f"{source} source rows: {source_count}"
    )

print("\n================================================")

if failures:
    print("DIGITAL GOLD GOLD VALIDATION FAILED")
    for failure in failures:
        print(f"FAILURE: {failure}")
else:
    print("DIGITAL GOLD GOLD VALIDATION PASSED")
    print("All configured count and key checks passed.")

print("================================================\n")

spark.stop()
