from tests.test_config import INGESTION_SCRIPT, make_test_root

import os
import json
import shutil
import uuid
import importlib.util

from pyspark.sql import SparkSession

MODULE_PATH = str(INGESTION_SCRIPT)

spec = importlib.util.spec_from_file_location(
    "conflict_ingestion_checksum_test",
    MODULE_PATH
)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

TEST_ROOT = str(make_test_root("test_recovery_checksum"))

spark = (
    SparkSession.builder
    .appName("FINTECH360-Checksum-Recovery-Test")
    .getOrCreate()
)
spark.sparkContext.setLogLevel("ERROR")


def write_metadata(directory, metadata):
    os.makedirs(directory, exist_ok=True)

    path = os.path.join(
        directory,
        "_BATCH_METADATA.json"
    )

    with open(path, "w") as file:
        json.dump(metadata, file, indent=4)


def assert_checksum_rejected(batch_id, expected_message):
    try:
        module.recover_completed_batch(
            spark,
            batch_id,
            "expected-correct-checksum"
        )
    except RuntimeError as error:
        assert expected_message in str(error), (
            f"Unexpected error: {error}"
        )
        print(f"PASS: {expected_message}")
    else:
        raise AssertionError(
            f"Recovery accepted an incorrect checksum: {batch_id}"
        )


try:
    # Redirect module paths to isolated test folders.
    module.OUTPUT_PATH = f"{TEST_ROOT}/output"
    module.QUARANTINE_PATH = f"{TEST_ROOT}/quarantine"
    module.STAGING_PATH = f"{TEST_ROOT}/staging"

    os.makedirs(module.OUTPUT_PATH, exist_ok=True)
    os.makedirs(module.QUARANTINE_PATH, exist_ok=True)
    os.makedirs(module.STAGING_PATH, exist_ok=True)

    wrong_checksum = "incorrect-checksum"

    # -------------------------------------------------
    # SCENARIO 1: Valid output checksum mismatch.
    # -------------------------------------------------
    batch_id = "checksum_valid_mismatch"

    valid_path = (
        f"{module.OUTPUT_PATH}/batch_id={batch_id}"
    )

    spark.createDataFrame(
        [("V1",)],
        ["transaction_id"]
    ).write.mode("errorifexists").parquet(valid_path)

    write_metadata(
    valid_path,
    {
        "batch_id": batch_id,
        "input_file": "test_valid_checksum.csv",
        "checksum": wrong_checksum,
        "input_records": 1,
        "unique_records": 1,
        "new_records": 1,
        "duplicates_skipped": 0,
        "output_records": 1,
        "quarantine_records": 0,
        "status": "COMPLETED",
        "completed_at": "2026-12-03T00:00:00",
    }
    )

    assert_checksum_rejected(
        batch_id,
     "Legacy checksum mismatch"        
    )

    # -------------------------------------------------
    # SCENARIO 2: Quarantine output checksum mismatch.
    # -------------------------------------------------
    batch_id = "checksum_quarantine_mismatch"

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
        "batch_id": batch_id,
        "input_file": "test_quarantine_checksum.csv",
        "checksum": wrong_checksum,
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


    assert_checksum_rejected(
        batch_id,
        "Legacy checksum mismatch"
    )

    print(
        "\nPASS: Both checksum mismatch recovery scenarios passed."
    )

finally:
    spark.stop()
    shutil.rmtree(TEST_ROOT, ignore_errors=True)
