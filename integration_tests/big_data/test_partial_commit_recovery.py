from tests.test_config import INGESTION_SCRIPT, make_test_root

import os
import csv
import json
import shutil
import uuid
import importlib.util

from pyspark.sql import SparkSession

MODULE_PATH = str(INGESTION_SCRIPT)

spec = importlib.util.spec_from_file_location(
    "conflict_ingestion_partial_commit_test",
    MODULE_PATH
)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

TEST_ROOT = str(make_test_root("test_partial_commit_recovery"))

spark = (
    SparkSession.builder
    .appName("FINTECH360-Partial-Commit-Recovery-Test")
    .getOrCreate()
)
spark.sparkContext.setLogLevel("ERROR")

original_atomic_rename = module.atomic_rename

def create_input_batch(directory):
    os.makedirs(directory, exist_ok=True)

    path = os.path.join(
        directory,
        "upi_batch_partial_failure.csv"
    )

    rows = [
        [
            "transaction_id", "payer_id", "payee_id",
            "transaction_type", "amount", "currency",
            "transaction_timestamp", "status", "payer_bank",
            "payee_bank", "payment_app", "failure_reason",
            "merchant_name"
        ],
        [
            "PC_VALID_001", "PAYER_001", "PAYEE_001",
            "P2M", "125.50", "INR",
            "2026-11-30 10:15:30.123456", "SUCCESS",
            "HDFC", "ICICI", "UPI_APP", "", "TEST_MERCHANT"
        ],
        [
            "PC_INVALID_001", "PAYER_002", "PAYEE_002",
            "P2P", "INVALID", "INR",
            "2026-11-30 10:20:30.123456", "SUCCESS",
            "SBI", "ICICI", "UPI_APP", "", ""
        ],
    ]

    with open(path, "w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        writer.writerows(rows)

    return path


def read_manifest():
    if not os.path.exists(module.MANIFEST_PATH):
        return {"batches": {}}

    with open(module.MANIFEST_PATH, "r") as file:
        return json.load(file)


try:
    # -------------------------------------------------
    # ISOLATE EVERY PIPELINE PATH.
    # -------------------------------------------------
    module.INPUT_PATH = f"{TEST_ROOT}/input"
    module.OUTPUT_PATH = f"{TEST_ROOT}/output"
    module.QUARANTINE_PATH = f"{TEST_ROOT}/quarantine"
    module.STAGING_PATH = f"{TEST_ROOT}/staging"
    module.SNAPSHOT_PATH = f"{TEST_ROOT}/snapshots"
    module.STATE_PATH = f"{TEST_ROOT}/state"
    module.MANIFEST_PATH = f"{TEST_ROOT}/state/manifest.json"
    module.LOCK_PATH = f"{TEST_ROOT}/state/ingestion.lock"

    for path in (
        module.INPUT_PATH,
        module.OUTPUT_PATH,
        module.QUARANTINE_PATH,
        module.STAGING_PATH,
        module.SNAPSHOT_PATH,
        module.STATE_PATH,
    ):
        os.makedirs(path, exist_ok=True)

    create_input_batch(module.INPUT_PATH)

    batch_id = "upi_batch_partial_failure"
    valid_path = (
        f"{module.OUTPUT_PATH}/batch_id={batch_id}"
    )
    quarantine_path = (
        f"{module.QUARANTINE_PATH}/batch_id={batch_id}"
    )

    # -------------------------------------------------
    # ATTEMPT 1: Commit quarantine, then inject failure.
    # -------------------------------------------------
    failure_injected = {"value": False}

    def fail_valid_commit(spark_session, source, target):
        if target == valid_path and not failure_injected["value"]:
            failure_injected["value"] = True
            raise RuntimeError(
                "SIMULATED_VALID_COMMIT_FAILURE"
            )

        return original_atomic_rename(
            spark_session,
            source,
            target
        )

    module.atomic_rename = fail_valid_commit

    try:
        module.process_batches(spark)
    except RuntimeError as error:
        assert "SIMULATED_VALID_COMMIT_FAILURE" in str(error), (
            f"Unexpected first-attempt failure: {error}"
        )
        print(
            "PASS: Valid-output commit failure was injected."
        )
    else:
        raise AssertionError(
            "Expected the first attempt to fail."
        )

    assert os.path.isdir(quarantine_path), (
        "Quarantine output was not committed."
    )
    assert not os.path.exists(valid_path), (
        "Valid output unexpectedly exists after injected failure."
    )

    manifest_after_failure = read_manifest()

    assert batch_id not in manifest_after_failure["batches"], (
        "Manifest incorrectly marked the failed batch completed."
    )

    print(
        "PASS: Quarantine committed; valid output absent; "
        "manifest not marked completed."
    )

    # -------------------------------------------------
    # ATTEMPT 2: Restore commit and retry the same batch.
    # -------------------------------------------------
    module.atomic_rename = original_atomic_rename

    module.process_batches(spark)

    assert os.path.isdir(quarantine_path)
    assert os.path.isdir(valid_path)

    valid_count = spark.read.parquet(valid_path).count()
    quarantine_count = spark.read.parquet(quarantine_path).count()

    assert valid_count == 1, (
        f"Expected 1 valid record, found {valid_count}"
    )
    assert quarantine_count == 1, (
        f"Expected 1 quarantine record, found {quarantine_count}"
    )

    final_manifest = read_manifest()
    batch_metadata = final_manifest["batches"][batch_id]

    assert batch_metadata["status"] == "COMPLETED"
    assert batch_metadata["output_records"] == 1
    assert batch_metadata["quarantine_records"] == 1

    print(
        "PASS: Retry reused quarantine and committed valid output."
    )
    print(
        "PASS: Final manifest records the batch as COMPLETED."
    )
    print(
        "PASS: Final output counts are valid=1, quarantine=1."
    )

    print(
        "\nPASS: Partial-commit recovery integration test passed."
    )

finally:
    module.atomic_rename = original_atomic_rename

    try:
        spark.stop()
    finally:
        shutil.rmtree(TEST_ROOT, ignore_errors=True)
