from tests.test_config import INGESTION_SCRIPT, make_test_root

import os
import json
import shutil
import uuid
import importlib.util

from pyspark.sql import SparkSession

MODULE_PATH = str(INGESTION_SCRIPT)

spec = importlib.util.spec_from_file_location(
    "conflict_ingestion_metadata_test",
    MODULE_PATH
)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

TEST_ROOT = str(make_test_root("test_recovery_metadata_integrity"))

spark = (
    SparkSession.builder
    .appName("FINTECH360-Recovery-Metadata-Integrity-Test")
    .getOrCreate()
)
spark.sparkContext.setLogLevel("ERROR")


def write_metadata(directory, metadata):
    os.makedirs(directory, exist_ok=True)

    with open(
        os.path.join(directory, "_BATCH_METADATA.json"),
        "w"
    ) as file:
        json.dump(metadata, file, indent=4)


def expect_recovery_failure(batch_id, expected_message):
    try:
        module.recover_completed_batch(
            spark,
            batch_id,
            "correct-test-checksum"
        )
    except RuntimeError as error:
        assert expected_message in str(error), (
            f"Unexpected error for {batch_id}: {error}"
        )
        print(f"PASS: {expected_message}")
    else:
        raise AssertionError(
            f"Recovery did not reject invalid metadata: {batch_id}"
        )


try:
    # Use isolated directories only.
    module.OUTPUT_PATH = f"{TEST_ROOT}/output"
    module.QUARANTINE_PATH = f"{TEST_ROOT}/quarantine"
    module.STAGING_PATH = f"{TEST_ROOT}/staging"

    os.makedirs(module.OUTPUT_PATH, exist_ok=True)
    os.makedirs(module.QUARANTINE_PATH, exist_ok=True)
    os.makedirs(module.STAGING_PATH, exist_ok=True)

    checksum = "correct-test-checksum"

    # -------------------------------------------------
    # SCENARIO 1: Quarantine metadata has wrong batch ID.
    # -------------------------------------------------
    batch_id = "metadata_wrong_batch_id"

    quarantine_path = (
        f"{module.QUARANTINE_PATH}/batch_id={batch_id}"
    )

    spark.createDataFrame(
        [("Q1",)],
        ["transaction_id"]
    ).write.mode("errorifexists").parquet(quarantine_path)

    write_metadata(
    quarantine_path,
    {
        "batch_id": "different_batch_id",
        "input_file": "test_wrong_batch_id.csv",
        "checksum": checksum,
        "input_records": 1,
        "unique_records": 1,
        "new_records": 0,
        "duplicates_skipped": 1,
        "output_records": 0,
        "quarantine_records": 1,
        "status": "COMPLETED",
        "completed_at": "2026-12-03T00:00:00",
    }
)


    expect_recovery_failure(
        batch_id,
        "Legacy batch ID mismatch"
    )

    # -------------------------------------------------
    # SCENARIO 2: Valid output record-count mismatch.
    # -------------------------------------------------
    batch_id = "metadata_valid_count_mismatch"

    valid_path = (
        f"{module.OUTPUT_PATH}/batch_id={batch_id}"
    )

    spark.createDataFrame(
        [("V1",), ("V2",)],
        ["transaction_id"]
    ).write.mode("errorifexists").parquet(valid_path)

    write_metadata(
    valid_path,
    {
        "batch_id": batch_id,
        "input_file": "test_valid_count.csv",
        "checksum": checksum,
        "input_records": 3,
        "unique_records": 3,
        "new_records": 3,
        "duplicates_skipped": 0,
        "output_records": 3,
        "quarantine_records": 0,
        "status": "COMPLETED",
        "completed_at": "2026-12-03T00:00:00",
    }
)


    expect_recovery_failure(
        batch_id,
        "Valid output record-count mismatch"
    )

    # -------------------------------------------------
    # SCENARIO 3: Quarantine record-count mismatch.
    # -------------------------------------------------
    batch_id = "metadata_quarantine_count_mismatch"

    quarantine_path = (
        f"{module.QUARANTINE_PATH}/batch_id={batch_id}"
    )

    spark.createDataFrame(
        [("Q1",), ("Q2",)],
        ["transaction_id"]
    ).write.mode("errorifexists").parquet(quarantine_path)

    write_metadata(
    quarantine_path,
        {
            "batch_id": batch_id,
            "input_file": "test_quarantine_count.csv",
            "checksum": checksum,
            "input_records": 2,
            "unique_records": 2,
            "new_records": 0,
            "duplicates_skipped": 2,
            "output_records": 0,
            "quarantine_records": 1,
            "status": "COMPLETED",
            "completed_at": "2026-12-03T00:00:00",
        }
    )

    expect_recovery_failure(
        batch_id,
        "Quarantine record-count mismatch"
    )


    print(
        "\nPASS: All three recovery metadata integrity "
        "scenarios passed."
    )

finally:
    spark.stop()
    shutil.rmtree(TEST_ROOT, ignore_errors=True)
