from tests.test_config import INGESTION_SCRIPT, make_test_root

import os
import json
import shutil
import uuid
import importlib.util

from pyspark.sql import SparkSession

MODULE_PATH = str(INGESTION_SCRIPT)

spec = importlib.util.spec_from_file_location(
    "conflict_ingestion_cross_metadata_test",
    MODULE_PATH
)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

TEST_ROOT = str(make_test_root("test_recovery_cross_metadata_count"))

spark = (
    SparkSession.builder
    .appName("FINTECH360-Cross-Metadata-Count-Test")
    .getOrCreate()
)
spark.sparkContext.setLogLevel("ERROR")


def write_metadata(directory, metadata):
    with open(
        os.path.join(directory, "_BATCH_METADATA.json"),
        "w"
    ) as file:
        json.dump(metadata, file, indent=4)


try:
    module.OUTPUT_PATH = f"{TEST_ROOT}/output"
    module.QUARANTINE_PATH = f"{TEST_ROOT}/quarantine"
    module.STAGING_PATH = f"{TEST_ROOT}/staging"

    os.makedirs(module.OUTPUT_PATH, exist_ok=True)
    os.makedirs(module.QUARANTINE_PATH, exist_ok=True)
    os.makedirs(module.STAGING_PATH, exist_ok=True)

    batch_id = "cross_metadata_count_mismatch"
    checksum = "correct-test-checksum"

    valid_path = (
        f"{module.OUTPUT_PATH}/batch_id={batch_id}"
    )
    quarantine_path = (
        f"{module.QUARANTINE_PATH}/batch_id={batch_id}"
    )

    spark.createDataFrame(
        [("V1",)],
        ["transaction_id"]
    ).write.mode("errorifexists").parquet(valid_path)

    spark.createDataFrame(
        [("Q1",)],
        ["transaction_id"]
    ).write.mode("errorifexists").parquet(quarantine_path)

    # Valid metadata expects 1 quarantine record.
    write_metadata(
        valid_path,

        {
           "batch_id": batch_id,
           "input_file": "test_cross_metadata.csv",
           "checksum": checksum,
           "input_records": 2,
           "unique_records": 2,
           "new_records": 1,
           "duplicates_skipped": 1,
           "output_records": 1,
           "quarantine_records": 2,
           "status": "COMPLETED",
           "completed_at": "2026-12-03T00:00:00",
       }


    )

    # Quarantine metadata deliberately reports 2.
    write_metadata(
        quarantine_path,

        {
           "batch_id": batch_id,
           "input_file": "test_cross_metadata.csv",
           "checksum": checksum,
           "input_records": 2,
           "unique_records": 2,
           "new_records": 1,
           "duplicates_skipped": 1,
           "output_records": 1,
           "quarantine_records": 1,
           "status": "QUARANTINE_COMMITTED",
           "completed_at": "2026-12-03T00:00:00",
}

    )

    try:
        module.recover_completed_batch(
            spark,
            batch_id,
            checksum
        )
    except RuntimeError as error:
        expected = "Quarantine metadata count mismatch"

        assert expected in str(error), (
            f"Unexpected error: {error}"
        )

        print(
            "PASS: Recovery rejected inconsistent "
            "valid and quarantine metadata counts."
        )
    else:
        raise AssertionError(
            "Recovery accepted inconsistent metadata counts."
        )

    print(
        "\nPASS: Cross-metadata count integrity test passed."
    )

finally:
    spark.stop()
    shutil.rmtree(TEST_ROOT, ignore_errors=True)
