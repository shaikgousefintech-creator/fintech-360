from tests.test_config import INGESTION_SCRIPT, make_test_root

import os
import json
import shutil
import uuid
import importlib.util

from pyspark.sql import SparkSession

MODULE_PATH = str(INGESTION_SCRIPT)

spec = importlib.util.spec_from_file_location(
    "conflict_ingestion_missing_quarantine_test",
    MODULE_PATH
)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

TEST_ROOT = str(make_test_root("test_recovery_missing_quarantine"))

spark = (
    SparkSession.builder
    .appName("FINTECH360-Missing-Quarantine-Recovery-Test")
    .getOrCreate()
)
spark.sparkContext.setLogLevel("ERROR")


try:
    # Redirect all output paths to isolated test directories.
    module.OUTPUT_PATH = f"{TEST_ROOT}/output"
    module.QUARANTINE_PATH = f"{TEST_ROOT}/quarantine"
    module.STAGING_PATH = f"{TEST_ROOT}/staging"

    os.makedirs(module.OUTPUT_PATH, exist_ok=True)
    os.makedirs(module.QUARANTINE_PATH, exist_ok=True)
    os.makedirs(module.STAGING_PATH, exist_ok=True)

    batch_id = "missing_quarantine_output"
    checksum = "correct-test-checksum"

    valid_path = (
        f"{module.OUTPUT_PATH}/batch_id={batch_id}"
    )

    # Create valid output with one record.
    spark.createDataFrame(
        [("V1",)],
        ["transaction_id"]
    ).write.mode("errorifexists").parquet(valid_path)

    # Metadata expects two quarantine records.
    # Deliberately do not create the quarantine directory.


    metadata = {
    "batch_id": batch_id,
    "input_file": "test_missing_quarantine.csv",
    "checksum": checksum,
    "input_records": 3,
    "unique_records": 3,
    "new_records": 1,
    "duplicates_skipped": 2,
    "output_records": 1,
    "quarantine_records": 2,
    "status": "COMPLETED",
    "completed_at": "2026-12-03T00:00:00",
}




    metadata_path = os.path.join(
        valid_path,
        "_BATCH_METADATA.json"
    )

    with open(metadata_path, "w") as file:
        json.dump(metadata, file, indent=4)

    assert os.path.isdir(valid_path)
    assert not os.path.exists(
        f"{module.QUARANTINE_PATH}/batch_id={batch_id}"
    )

    try:
        module.recover_completed_batch(
            spark,
            batch_id,
            checksum
        )
    except RuntimeError as error:
        expected_message = (
            "Committed valid output is missing quarantine data"
        )

        assert expected_message in str(error), (
            f"Unexpected recovery error: {error}"
        )

        print(
            "PASS: Recovery rejected valid output "
            "with missing quarantine data."
        )
    else:
        raise AssertionError(
            "Recovery incorrectly accepted missing quarantine data."
        )

    print(
        "\nPASS: Missing-quarantine recovery scenario passed."
    )

finally:
    spark.stop()
    shutil.rmtree(TEST_ROOT, ignore_errors=True)
