
from tests.test_config import INGESTION_SCRIPT, make_test_root

import os
import json
import shutil
import uuid
import importlib.util

from pyspark.sql import SparkSession


MODULE_PATH = str(INGESTION_SCRIPT)

spec = importlib.util.spec_from_file_location(
    "conflict_ingestion", MODULE_PATH
)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

TEST_ROOT = str(make_test_root("test_recovery_scenarios"))

spark = (
    SparkSession.builder
    .appName("FINTECH360-Recovery-Scenarios-Test")
    .getOrCreate()
)
spark.sparkContext.setLogLevel("ERROR")


def write_metadata(directory, metadata):
    os.makedirs(directory, exist_ok=True)
    path = os.path.join(directory, "_BATCH_METADATA.json")

    with open(path, "w") as file:
        json.dump(metadata, file, indent=4)


try:
    # Redirect all module paths to isolated test folders.
    module.OUTPUT_PATH = f"{TEST_ROOT}/output"
    module.QUARANTINE_PATH = f"{TEST_ROOT}/quarantine"
    module.STAGING_PATH = f"{TEST_ROOT}/staging"

    os.makedirs(module.OUTPUT_PATH, exist_ok=True)
    os.makedirs(module.QUARANTINE_PATH, exist_ok=True)
    os.makedirs(module.STAGING_PATH, exist_ok=True)

    checksum = "test-checksum-123"

    # -------------------------------------------------
    # SCENARIO 1:
    # Quarantine committed, valid output not committed.
    # -------------------------------------------------
    batch_id = "recovery_quarantine_first"

    quarantine_path = (
        f"{module.QUARANTINE_PATH}/batch_id={batch_id}"
    )

    spark.createDataFrame(
        [("Q1",)],
        ["transaction_id"]
    ).write.mode("errorifexists").parquet(quarantine_path)

    quarantine_metadata = {
    "batch_id": batch_id,
    "input_file": "test_recovery_quarantine.csv",
    "checksum": checksum,
    "input_records": 3,
    "unique_records": 3,
    "new_records": 2,
    "duplicates_skipped": 1,
    "output_records": 2,
    "quarantine_records": 1,
    "status": "QUARANTINE_COMMITTED",
    "completed_at": "2026-12-03T00:00:00",
}


    write_metadata(quarantine_path, quarantine_metadata)

    result = module.recover_completed_batch(
        spark, batch_id, checksum
    )

    assert result is None
    assert os.path.isdir(quarantine_path)

    # Create abandoned staging directories for this same batch.
    stale_valid = (
        f"{module.STAGING_PATH}/"
        f"valid_{batch_id}_{uuid.uuid4().hex}"
    )

    stale_quarantine = (
        f"{module.STAGING_PATH}/"
        f"quarantine_{batch_id}_{uuid.uuid4().hex}"
    )

    # Create another batch's staging directory; it must survive.
    other_batch_staging = (
        f"{module.STAGING_PATH}/"
        f"valid_other_batch_{uuid.uuid4().hex}"
    )

    for directory in (
        stale_valid,
        stale_quarantine,
        other_batch_staging,
    ):
        os.makedirs(directory, exist_ok=True)

    # Recovery returned None, so clean only this batch's staging.
    module.cleanup_batch_staging(batch_id)

    assert not os.path.exists(stale_valid)
    assert not os.path.exists(stale_quarantine)
    assert os.path.isdir(other_batch_staging)

    # The committed quarantine output must remain untouched.
    assert os.path.isdir(quarantine_path)

    print(
        "PASS: Scenario 1 - committed quarantine preserved; "
        "same-batch abandoned staging removed; "
        "other batch staging preserved."
    )

    # -------------------------------------------------
    # SCENARIO 2:
    # Both outputs committed, manifest not updated.
    # -------------------------------------------------
    batch_id = "recovery_both_outputs"

    valid_path = (
        f"{module.OUTPUT_PATH}/batch_id={batch_id}"
    )

    quarantine_path = (
        f"{module.QUARANTINE_PATH}/batch_id={batch_id}"
    )

    spark.createDataFrame(
        [("V1",), ("V2",)],
        ["transaction_id"]
    ).write.mode("errorifexists").parquet(valid_path)

    spark.createDataFrame(
        [("Q2",)],
        ["transaction_id"]
    ).write.mode("errorifexists").parquet(quarantine_path)

    valid_metadata = {
    "batch_id": batch_id,
    "input_file": "test_recovery_both_outputs.csv",
    "checksum": checksum,
    "input_records": 3,
    "unique_records": 3,
    "new_records": 2,
    "duplicates_skipped": 1,
    "output_records": 2,
    "quarantine_records": 1,
    "status": "COMPLETED",
    "completed_at": "2026-12-03T00:00:00",
}


    quarantine_metadata = {
    "batch_id": batch_id,
    "input_file": "test_recovery_both_outputs.csv",
    "checksum": checksum,
    "input_records": 3,
    "unique_records": 3,
    "new_records": 2,
    "duplicates_skipped": 1,
    "output_records": 2,
    "quarantine_records": 1,
    "status": "QUARANTINE_COMMITTED",
    "completed_at": "2026-12-03T00:00:00",
}


    write_metadata(valid_path, valid_metadata)
    write_metadata(quarantine_path, quarantine_metadata)

    result = module.recover_completed_batch(
        spark, batch_id, checksum
    )

    assert result is not None
    assert result["batch_id"] == batch_id
    assert result["output_records"] == 2
    assert result["quarantine_records"] == 1

    print(
        "PASS: Scenario 2 - both outputs verified; "
        "completed metadata can be restored."
    )

    # -------------------------------------------------
    # SCENARIO 3:
    # Incomplete staging directory after interruption.
    # -------------------------------------------------
    batch_id = "recovery_orphan_staging"

    stale_staging_path = (
        f"{module.STAGING_PATH}/"
        f"valid_{batch_id}_{uuid.uuid4().hex}"
    )

    os.makedirs(stale_staging_path, exist_ok=True)

    with open(
        os.path.join(stale_staging_path, "partial-file.tmp"),
        "w"
    ) as file:
        file.write("incomplete test data")

    result = module.recover_completed_batch(
        spark, batch_id, checksum
    )

    assert result is None
    assert os.path.isdir(stale_staging_path)

    module.cleanup_batch_staging(batch_id)

    assert not os.path.exists(stale_staging_path)

    print(
        "PASS: Scenario 3 - recovery identifies no committed output; "
        "cleanup removes the abandoned staging directory."
    )

    print("\nRECOVERY SCENARIO TESTS FINISHED.")

finally:
    try:
        spark.stop()
    finally:
        shutil.rmtree(TEST_ROOT, ignore_errors=True)
