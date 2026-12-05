from tests.test_config import INGESTION_SCRIPT, make_test_root

import os
import json
import shutil
import uuid
import importlib.util

from pyspark.sql import SparkSession

MODULE_PATH = str(INGESTION_SCRIPT)

spec = importlib.util.spec_from_file_location(
    "conflict_ingestion_quarantine_test",
    MODULE_PATH
)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

TEST_ROOT = str(make_test_root("test_quarantine_commit"))

spark = (
    SparkSession.builder
    .appName("FINTECH360-Quarantine-Commit-Test")
    .getOrCreate()
)
spark.sparkContext.setLogLevel("ERROR")


try:
    module.OUTPUT_PATH = f"{TEST_ROOT}/output"
    module.QUARANTINE_PATH = f"{TEST_ROOT}/quarantine"
    module.STAGING_PATH = f"{TEST_ROOT}/staging"

    for path in (
        module.OUTPUT_PATH,
        module.QUARANTINE_PATH,
        module.STAGING_PATH,
    ):
        os.makedirs(path, exist_ok=True)

    batch_id = "quarantine_commit_test"
    checksum = "checksum-original"

    rejected_df = spark.createDataFrame(
        [
            ("Q1", "INVALID_AMOUNT"),
            ("Q2", "INVALID_TIMESTAMP"),
        ],
        ["transaction_id", "rejection_reason"]
    )
    metadata = {
    "batch_id": batch_id,
    "input_file": "test_quarantine_commit.csv",
    "checksum": checksum,
    "input_records": 5,
    "unique_records": 5,
    "new_records": 3,
    "duplicates_skipped": 2,
    "output_records": 3,
    "quarantine_records": 2,
    "status": "COMPLETED",
    "completed_at": "2026-12-03T00:00:00",
    }



    # SCENARIO 1: Initial quarantine commit.
    result = module.commit_quarantine(
        spark,
        rejected_df,
        batch_id,
        checksum,
        2,
        metadata
    )

    assert os.path.isdir(result)
    assert spark.read.parquet(result).count() == 2

    print("PASS: Initial quarantine commit succeeded.")

    # SCENARIO 2: Repeated commit reuses existing output.
    second_result = module.commit_quarantine(
        spark,
        rejected_df,
        batch_id,
        checksum,
        2,
        metadata
    )

    assert second_result == result
    assert spark.read.parquet(second_result).count() == 2

    print("PASS: Existing quarantine output reused safely.")

    # SCENARIO 3: Changed checksum must be rejected.
    try:
        module.commit_quarantine(
            spark,
            rejected_df,
            batch_id,
            "different-checksum",
            2,
            metadata
        )
    except RuntimeError as error:
        assert "Existing quarantine checksum mismatch" in str(error)
        print("PASS: Changed checksum rejected.")
    else:
        raise AssertionError(
            "Changed checksum was incorrectly accepted."
        )

    print("\nPASS: All quarantine commit scenarios passed.")

finally:
    spark.stop()
    shutil.rmtree(TEST_ROOT, ignore_errors=True)
