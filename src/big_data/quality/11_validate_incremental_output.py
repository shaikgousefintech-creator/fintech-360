from pyspark.sql import SparkSession
from pyspark.sql.functions import (
    col,
    count,
    countDistinct,
    min,
    max
)

# --------------------------------------------------
# CONFIGURATION
# --------------------------------------------------

OUTPUT_PATH = (
    "/workspace/fintech-360/"
    "data/big_data/incremental/upi_transactions"
)

EXPECTED_TOTAL_RECORDS = 10005

EXPECTED_TEST_IDS = [
    "UPI_TEST_00001",
    "UPI_TEST_00002",
    "UPI_TEST_00003",
    "UPI_TEST_00004"
]

EXPECTED_BATCH_006_RECORDS = 1
EXPECTED_BATCH_007_RECORDS = 1
EXPECTED_BATCH_008_RECORDS = 1


# --------------------------------------------------
# SPARK SESSION
# --------------------------------------------------

spark = (
    SparkSession.builder
    .appName("FINTECH360_Incremental_Output_Validation")
    .getOrCreate()
)

spark.sparkContext.setLogLevel("WARN")


try:
    print("\n========== INCREMENTAL OUTPUT VALIDATION ==========")

    # --------------------------------------------------
    # READ INCREMENTAL PARQUET DATA
    # --------------------------------------------------

    df = spark.read.parquet(OUTPUT_PATH)

    total_records = df.count()

    metrics = df.agg(
        countDistinct("transaction_id").alias("unique_ids"),
        count("transaction_id").alias("non_null_ids"),
        min("transaction_date").alias("first_date"),
        max("transaction_date").alias("last_date")
    ).first()

    unique_ids = metrics["unique_ids"]
    non_null_ids = metrics["non_null_ids"]

    duplicate_count = total_records - unique_ids
    null_id_count = total_records - non_null_ids

    # --------------------------------------------------
    # CHECK NULL TRANSACTION DATES
    # --------------------------------------------------

    null_date_count = (
        df.filter(col("transaction_date").isNull())
        .count()
    )

    # --------------------------------------------------
    # VERIFY TEST TRANSACTION IDS
    # --------------------------------------------------

    test_id_counts = {
        row["transaction_id"]: row["record_count"]
        for row in (
            df.filter(
                col("transaction_id").isin(EXPECTED_TEST_IDS)
            )
            .groupBy("transaction_id")
            .agg(count("*").alias("record_count"))
            .collect()
        )
    }

    test_ids_valid = all(
        test_id_counts.get(test_id, 0) == 1
        for test_id in EXPECTED_TEST_IDS
    )

    # --------------------------------------------------
    # VERIFY BATCH OUTPUT COUNTS
    # --------------------------------------------------

    batch_006_records = (
        df.filter(col("batch_id") == "upi_batch_006")
        .count()
    )

    batch_007_records = (
        df.filter(col("batch_id") == "upi_batch_007")
        .count()
    )

    batch_008_records = (
        df.filter(col("batch_id") == "upi_batch_008")
        .count()
    )

    # --------------------------------------------------
    # DISPLAY SUMMARY
    # --------------------------------------------------

    print(f"\nTotal records: {total_records}")
    print(f"Unique transaction IDs: {unique_ids}")
    print(f"Duplicate transaction IDs: {duplicate_count}")
    print(f"Null transaction IDs: {null_id_count}")
    print(f"Null transaction dates: {null_date_count}")

    print(f"Batch 006 output records: {batch_006_records}")
    print(f"Batch 007 output records: {batch_007_records}")
    print(f"Batch 008 output records: {batch_008_records}")

    print(f"\nFirst transaction date: {metrics['first_date']}")
    print(f"Last transaction date: {metrics['last_date']}")

    print("\n--- OUTPUT SCHEMA ---")
    df.printSchema()

    print("\n--- SAMPLE RECORDS ---")

    df.select(
        "transaction_id",
        "transaction_type",
        "amount",
        "status",
        "transaction_date",
        "batch_id"
    ).show(10, truncate=False)

    # --------------------------------------------------
    # DISPLAY TEST TRANSACTION VERIFICATION
    # --------------------------------------------------

    print("\n--- TEST TRANSACTION VERIFICATION ---")

    df.filter(
        col("transaction_id").isin(EXPECTED_TEST_IDS)
    ).select(
        "transaction_id",
        "amount",
        "status",
        "batch_id"
    ).orderBy("transaction_id").show(truncate=False)

    print("\n--- TEST ID RECORD COUNTS ---")

    for test_id in EXPECTED_TEST_IDS:
        print(
            f"{test_id}: "
            f"{test_id_counts.get(test_id, 0)} record(s)"
        )

    # --------------------------------------------------
    # VALIDATION CHECKS
    # --------------------------------------------------

    checks = {
        "Total records equal 10005": (
            total_records == EXPECTED_TOTAL_RECORDS
        ),

        "All transaction IDs are unique": (
            duplicate_count == 0
        ),

        "No null transaction IDs": (
            null_id_count == 0
        ),

        "All records have transaction dates": (
            null_date_count == 0
        ),

        "All four test IDs exist exactly once": (
            test_ids_valid
        ),

        "Batch 006 contains exactly one output record": (
            batch_006_records == EXPECTED_BATCH_006_RECORDS
        ),

        "Batch 007 contains exactly one output record": (
            batch_007_records == EXPECTED_BATCH_007_RECORDS
        ),

        "Batch 008 contains exactly one output record": (
            batch_008_records == EXPECTED_BATCH_008_RECORDS
        )
    }

    # --------------------------------------------------
    # VALIDATION RESULTS
    # --------------------------------------------------

    print("\n--- VALIDATION RESULTS ---")

    passed_count = 0
    failed_count = 0

    for check_name, passed in checks.items():

        if passed:
            print(f"PASS: {check_name}")
            passed_count += 1
        else:
            print(f"FAIL: {check_name}")
            failed_count += 1

    print("\n========== VALIDATION SUMMARY ==========")

    print(f"Total checks: {len(checks)}")
    print(f"Passed: {passed_count}")
    print(f"Failed: {failed_count}")

    if failed_count > 0:
        raise ValueError(
            "Incremental output validation failed."
        )

    print("\nALL INCREMENTAL OUTPUT CHECKS PASSED")

finally:
    spark.stop()
