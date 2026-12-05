
import importlib.util
import os
import shutil
from decimal import Decimal
from datetime import datetime

from pyspark.sql import SparkSession
from pyspark.sql import functions as F
from pyspark.sql.types import (
    StructType,
    StructField,
    StringType,
    DecimalType,
    TimestampType,
)

from tests.test_config import INGESTION_SCRIPT, make_test_root


# ---------------------------------------------------------
# 1. LOAD THE INGESTION MODULE
# ---------------------------------------------------------

MODULE_PATH = str(INGESTION_SCRIPT)

spec = importlib.util.spec_from_file_location(
    "conflict_ingestion",
    MODULE_PATH
)

module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


# ---------------------------------------------------------
# 2. CREATE AN ISOLATED TEST ENVIRONMENT
# ---------------------------------------------------------

TEST_ROOT = str(make_test_root("conflict_handling_test"))

spark = (
    SparkSession.builder
    .appName("FINTECH360-Conflict-Handling-Test")
    .getOrCreate()
)

spark.sparkContext.setLogLevel("ERROR")


try:
    # Redirect the module to isolated temporary test data.
    module.OUTPUT_PATH = f"{TEST_ROOT}/existing_output"

    fields = []

    for column in module.BUSINESS_COLUMNS:
        if column == "amount":
            fields.append(
                StructField(column, DecimalType(18, 2), True)
            )
        elif column == "transaction_timestamp":
            fields.append(
                StructField(column, TimestampType(), True)
            )
        else:
            fields.append(
                StructField(column, StringType(), True)
            )

    fields.extend([
        StructField("original_amount", StringType(), True),
        StructField(
            "original_transaction_timestamp",
            StringType(),
            True
        ),
    ])

    schema = StructType(fields)

    def make_row(transaction_id, amount, payee_id="PAYEE1"):
        timestamp = datetime(2026, 12, 1, 10, 30, 0)

        values = {
            "transaction_id": transaction_id,
            "payer_id": "PAYER1",
            "payee_id": payee_id,
            "transaction_type": "P2M",
            "amount": Decimal(amount),
            "currency": "INR",
            "transaction_timestamp": timestamp,
            "status": "SUCCESS",
            "payer_bank": "BANK_A",
            "payee_bank": "BANK_B",
            "payment_app": "APP_A",
            "failure_reason": None,
            "merchant_name": "TEST_MERCHANT",
            "original_amount": str(amount),
            "original_transaction_timestamp":
                "2026-12-01 10:30:00.000000",
        }

        return tuple(
            values[field.name] for field in schema.fields
        )

    # -----------------------------------------------------
    # 3. SEED PREVIOUSLY COMMITTED TRANSACTIONS
    # -----------------------------------------------------

    seed_rows = [
        make_row("EXACT_EXISTING", "100.00"),
        make_row("CONFLICT_EXISTING", "200.00"),
    ]

    seed_df = spark.createDataFrame(seed_rows, schema)

    seed_df.select(*module.BUSINESS_COLUMNS).write.mode(
        "overwrite"
    ).parquet(
        f"{module.OUTPUT_PATH}/batch_id=seed"
    )

    # -----------------------------------------------------
    # 4. CREATE INCOMING TRANSACTION SCENARIOS
    # -----------------------------------------------------

    incoming_rows = [
        make_row("NEW_1", "10.00"),
        make_row("EXACT_IN_BATCH", "20.00"),
        make_row("EXACT_IN_BATCH", "20.00"),
        make_row("CONFLICT_IN_BATCH", "30.00", "PAYEE_A"),
        make_row("CONFLICT_IN_BATCH", "31.00", "PAYEE_B"),
        make_row("EXACT_EXISTING", "100.00"),
        make_row("CONFLICT_EXISTING", "999.00"),
        make_row("NEW_2", "40.00"),
    ]

    batch_df = spark.createDataFrame(incoming_rows, schema)

    # Add one deliberately invalid transaction to test
    # quality quarantine.
    quality_rejected_df = (
        batch_df
        .filter(F.col("transaction_id") == "NEW_1")
        .withColumn(
            "transaction_id",
            F.lit("QUALITY_BAD_1")
        )
        .withColumn(
            "amount",
            F.lit(None).cast("decimal(18,2)")
        )
        .withColumn(
            "original_amount",
            F.lit("INVALID")
        )
        .withColumn(
            "rejection_reason",
            F.lit("INVALID_AMOUNT")
        )
    )

    # -----------------------------------------------------
    # 5. EXECUTE CONFLICT CLASSIFICATION
    # -----------------------------------------------------

    result = module.classify_transaction_records(
        spark,
        batch_df,
        quality_rejected_df
    )

    # -----------------------------------------------------
    # 6. VALIDATE EXPECTED COUNTS
    # -----------------------------------------------------

    expected = {
        "new_records": 3,
        "within_batch_conflict_records": 2,
        "existing_data_conflict_records": 1,
        "exact_duplicates_within_batch": 1,
        "exact_duplicates_against_existing": 1,
        "exact_duplicates_skipped": 2,
        "conflict_records": 3,
        "quarantine_records": 4,
    }

    print("\n--- CONFLICT-HANDLING TEST RESULTS ---")

    for key, expected_value in expected.items():
        actual_value = result[key]

        print(
            f"{key}: actual={actual_value}, "
            f"expected={expected_value}"
        )

        assert actual_value == expected_value, (
            f"{key} failed: expected {expected_value}, "
            f"got {actual_value}"
        )

    # -----------------------------------------------------
    # 7. VALIDATE QUARANTINE CONFLICT SCOPES
    # -----------------------------------------------------

    quarantine_counts = {
        row["conflict_scope"]: row["count"]
        for row in (
            result["quarantine_df"]
            .groupBy("conflict_scope")
            .count()
            .collect()
        )
    }

    print("\nQuarantine conflict scopes:", quarantine_counts)

    assert quarantine_counts.get("WITHIN_BATCH") == 2
    assert quarantine_counts.get("EXISTING_DATASET") == 1

    # -----------------------------------------------------
    # 8. VALIDATE QUALITY REJECTION
    # -----------------------------------------------------

    quality_row = (
        result["quarantine_df"]
        .filter(
            F.col("transaction_id") == "QUALITY_BAD_1"
        )
        .select(
            "original_amount",
            "rejection_reason"
        )
        .first()
    )

    print("\nQuality rejection in quarantine:", quality_row)

    assert quality_row is not None
    assert quality_row["original_amount"] == "INVALID"
    assert quality_row["rejection_reason"] == "INVALID_AMOUNT"

    # -----------------------------------------------------
    # 9. VALIDATE NEW TRANSACTION IDS
    # -----------------------------------------------------

    new_ids = {
        row["transaction_id"]
        for row in (
            result["new_df"]
            .select("transaction_id")
            .collect()
        )
    }

    print("\nNew transaction IDs:", sorted(new_ids))

    assert new_ids == {
        "NEW_1",
        "EXACT_IN_BATCH",
        "NEW_2"
    }

    print("\nPASS: All conflict-handling assertions passed.")

finally:
    spark.stop()
    shutil.rmtree(TEST_ROOT, ignore_errors=True)
