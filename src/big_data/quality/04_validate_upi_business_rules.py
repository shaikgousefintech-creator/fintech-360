
from pyspark.sql import SparkSession
from pyspark.sql.functions import col, trim

spark = (
    SparkSession.builder
    .appName("FINTECH360_UPI_Business_Rule_Validation")
    .getOrCreate()
)

spark.sparkContext.setLogLevel("WARN")

file_path = (
    "/workspace/fintech-360/"
    "data/raw/upi/upi_transactions.csv"
)

df = (
    spark.read
    .option("header", "true")
    .option("inferSchema", "true")
    .csv(file_path)
)

print("\n========== UPI BUSINESS RULE VALIDATION ==========")

total_records = df.count()
print(f"\nTotal records: {total_records}")

# Rule 1: Transaction ID must not be NULL or blank
invalid_transaction_ids = df.filter(
    col("transaction_id").isNull()
    | (trim(col("transaction_id")) == "")
).count()

# Rule 2: Transaction IDs must be unique
duplicate_transaction_ids = (
    df.groupBy("transaction_id")
    .count()
    .filter(col("count") > 1)
    .count()
)

# Rule 3: Amount must be greater than zero
invalid_amounts = df.filter(
    col("amount").isNull() | (col("amount") <= 0)
).count()

# Rule 4: Status must belong to allowed values
invalid_statuses = df.filter(
    col("status").isNull()
    | (~col("status").isin("SUCCESS", "FAILED", "PENDING"))
).count()

# Rule 5: FAILED transactions must have a failure reason
invalid_failure_reasons = df.filter(
    (col("status") == "FAILED")
    & (
        col("failure_reason").isNull()
        | (trim(col("failure_reason")) == "")
    )
).count()

# Rule 6: P2M transactions must have a merchant name
invalid_p2m_merchants = df.filter(
    (col("transaction_type") == "P2M")
    & (
        col("merchant_name").isNull()
        | (trim(col("merchant_name")) == "")
    )
).count()

# Rule 7: P2P transactions should not have a merchant name
invalid_p2p_merchants = df.filter(
    (col("transaction_type") == "P2P")
    & (
        col("merchant_name").isNotNull()
        & (trim(col("merchant_name")) != "")
    )
).count()

validation_results = [
    ("Transaction ID NULL or blank", invalid_transaction_ids),
    ("Duplicate transaction IDs", duplicate_transaction_ids),
    ("Invalid transaction amounts", invalid_amounts),
    ("Invalid transaction statuses", invalid_statuses),
    ("FAILED transactions missing failure reason", invalid_failure_reasons),
    ("P2M transactions missing merchant name", invalid_p2m_merchants),
    ("P2P transactions with merchant name", invalid_p2p_merchants)
]

print("\n--- VALIDATION RESULTS ---")

for rule_name, failed_records in validation_results:
    result = "PASS" if failed_records == 0 else "FAIL"
    print(
        f"{rule_name}: {result} "
        f"| Violations: {failed_records}"
    )

total_violations = sum(
    failed_records for _, failed_records in validation_results
)

print("\n--- FINAL VALIDATION SUMMARY ---")
print(f"Total records: {total_records}")
print(f"Total validation violations: {total_violations}")

if total_violations == 0:
    print("OVERALL RESULT: ALL BUSINESS RULES PASSED")
else:
    print("OVERALL RESULT: DATA QUALITY ISSUES DETECTED")

print("\n========== VALIDATION COMPLETED ==========")

spark.stop()
