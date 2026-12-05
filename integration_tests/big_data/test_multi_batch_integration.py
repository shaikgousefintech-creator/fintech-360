from tests.test_config import INGESTION_SCRIPT, make_test_root

import csv
import importlib.util
import json
import os
import shutil
import uuid

from pyspark.sql import SparkSession


# ---------------------------------------------------------
# 1. LOAD THE ACTUAL INGESTION MODULE
# ---------------------------------------------------------

MODULE_PATH = str(INGESTION_SCRIPT)

spec = importlib.util.spec_from_file_location(
    "conflict_aware_ingestion",
    MODULE_PATH
)

module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


# ---------------------------------------------------------
# 2. CREATE AN ISOLATED TEST ENVIRONMENT
# ---------------------------------------------------------

TEST_ID = uuid.uuid4().hex

TEST_ROOT = str(make_test_root("test_multi_batch_integration"))

module.INPUT_PATH = f"{TEST_ROOT}/input"
module.OUTPUT_PATH = f"{TEST_ROOT}/output"
module.QUARANTINE_PATH = f"{TEST_ROOT}/quarantine"
module.STAGING_PATH = f"{TEST_ROOT}/staging"
module.SNAPSHOT_PATH = f"{TEST_ROOT}/snapshots"
module.STATE_PATH = f"{TEST_ROOT}/state"
module.MANIFEST_PATH = f"{module.STATE_PATH}/ingestion_manifest.json"
module.LOCK_PATH = f"{module.STATE_PATH}/ingestion.lock"

for directory in [
    module.INPUT_PATH,
    module.OUTPUT_PATH,
    module.QUARANTINE_PATH,
    module.STAGING_PATH,
    module.SNAPSHOT_PATH,
    module.STATE_PATH,
]:
    os.makedirs(directory, exist_ok=True)


# ---------------------------------------------------------
# 3. SYNTHETIC DATA HELPERS
# ---------------------------------------------------------

HEADERS = module.EXPECTED_COLUMNS


def make_row(
    transaction_id,
    amount="100.00",
    timestamp="2026-11-01 10:15:30.123456",
    payer_id=None,
    payee_id=None,
):
    return {
        "transaction_id": transaction_id,
        "payer_id": payer_id or f"PAYER_{transaction_id}",
        "payee_id": payee_id or f"PAYEE_{transaction_id}",
        "transaction_type": "P2P",
        "amount": amount,
        "currency": "INR",
        "transaction_timestamp": timestamp,
        "status": "SUCCESS",
        "payer_bank": "HDFC",
        "payee_bank": "ICICI",
        "payment_app": "UPI",
        "failure_reason": "",
        "merchant_name": "",
    }


def write_batch(filename, rows):
    file_path = os.path.join(module.INPUT_PATH, filename)

    with open(
        file_path,
        "w",
        newline="",
        encoding="utf-8"
    ) as file:
        writer = csv.DictWriter(file, fieldnames=HEADERS)
        writer.writeheader()
        writer.writerows(rows)

    print(f"Created synthetic input: {filename}")


# ---------------------------------------------------------
# 4. CREATE THREE BATCHES
# ---------------------------------------------------------

def create_test_batches():

    # Batch 001: Three new valid transactions.
    batch_001 = [
        make_row("MB001_TXN001"),
        make_row("MB001_TXN002"),
        make_row("MB001_TXN003"),
    ]

    # Batch 002:
    # 1 new valid record
    # 1 exact duplicate from batch 001
    # 1 conflicting version of an existing transaction
    # 2 different payloads for the same new transaction ID

    batch_002 = [
        make_row("MB002_TXN001"),

        # Exact duplicate of batch 001.
        make_row("MB001_TXN001"),

        # Existing transaction ID, changed business details.
        make_row(
            "MB001_TXN002",
            amount="999.00"
        ),

        # Same transaction ID, different payload versions.
        make_row(
            "MB002_CONFLICT",
            amount="200.00"
        ),
        make_row(
            "MB002_CONFLICT",
            amount="300.00"
        ),
    ]

    # Batch 003:
    # 2 new valid records
    # 1 invalid amount
    # 1 non-positive amount

    batch_003 = [
        make_row("MB003_TXN001"),
        make_row("MB003_TXN002"),
        make_row("MB003_INVALID", amount="INVALID"),
        make_row("MB003_ZERO", amount="0"),
    ]

    write_batch("upi_batch_001.csv", batch_001)
    write_batch("upi_batch_002.csv", batch_002)
    write_batch("upi_batch_003.csv", batch_003)


# ---------------------------------------------------------
# 5. ASSERTION HELPERS
# ---------------------------------------------------------

EXPECTED_BATCH_METADATA = {
    "upi_batch_001": {
        "input_records": 3,
        "new_records": 3,
        "quarantine_records": 0,
        "within_batch_conflicts": 0,
        "existing_data_conflicts": 0,
        "exact_duplicates_skipped": 0,
    },
    "upi_batch_002": {
        "input_records": 5,
        "new_records": 1,
        "quarantine_records": 3,
        "within_batch_conflicts": 2,
        "existing_data_conflicts": 1,
        "exact_duplicates_skipped": 1,
    },
    "upi_batch_003": {
        "input_records": 4,
        "new_records": 2,
        "quarantine_records": 2,
        "within_batch_conflicts": 0,
        "existing_data_conflicts": 0,
        "exact_duplicates_skipped": 0,
    },
}


def load_test_manifest():
    with open(module.MANIFEST_PATH, "r") as file:
        return json.load(file)


def verify_manifest():
    manifest = load_test_manifest()
    batches = manifest["batches"]

    assert len(batches) == 3, (
        f"Expected 3 manifest batches, found {len(batches)}"
    )

    for batch_id, expected in EXPECTED_BATCH_METADATA.items():

        assert batch_id in batches, (
            f"Missing manifest entry: {batch_id}"
        )

        actual = batches[batch_id]

        assert actual["status"] == "COMPLETED", (
            f"{batch_id} is not COMPLETED"
        )

        for field, expected_value in expected.items():
            actual_value = actual[field]

            assert actual_value == expected_value, (
                f"{batch_id}: {field} expected "
                f"{expected_value}, found {actual_value}"
            )

    print("PASS: Manifest metadata assertions passed.")

    return manifest


def verify_parquet_outputs():

    spark = (
        SparkSession.builder
        .appName("FINTECH360-MultiBatch-Verification")
        .getOrCreate()
    )

    try:
        valid_count = (
            spark.read
            .parquet(module.OUTPUT_PATH)
            .count()
        )

        quarantine_count = (
            spark.read
            .parquet(module.QUARANTINE_PATH)
            .count()
        )

        assert valid_count == 6, (
            f"Expected 6 valid records, found {valid_count}"
        )

        assert quarantine_count == 5, (
            f"Expected 5 quarantine records, found {quarantine_count}"
        )

        print(f"Verified valid Parquet records: {valid_count}")
        print(f"Verified quarantine records: {quarantine_count}")

        return valid_count, quarantine_count

    finally:
        spark.stop()


# ---------------------------------------------------------
# 6. RUN THE END-TO-END TEST
# ---------------------------------------------------------

try:
    print("\n========================================")
    print("MULTI-BATCH INTEGRATION TEST")
    print("========================================")

    create_test_batches()

    print("\n========== FIRST PIPELINE RUN ==========")

    # Calls the real main() function:
    # Spark session + single-writer lock + process_batches().
    module.main()

    first_manifest = verify_manifest()
    first_counts = verify_parquet_outputs()

    assert first_counts == (6, 5), (
        f"Unexpected first-run output counts: {first_counts}"
    )

    print("\n========== SECOND PIPELINE RUN ==========")

    # All batches should be skipped because their checksums
    # match the already-completed manifest entries.
    module.main()

    second_manifest = verify_manifest()
    second_counts = verify_parquet_outputs()

    assert first_manifest == second_manifest, (
        "Manifest changed during the idempotency run."
    )

    assert first_counts == second_counts, (
        "Output counts changed during the idempotency run."
    )

    print("\n========================================")
    print("PASS: MULTI-BATCH INTEGRATION TEST")
    print("========================================")
    print("Input records: 12")
    print("New valid records: 6")
    print("Exact duplicates skipped: 1")
    print("Conflicting records quarantined: 3")
    print("Quality-rejected records: 2")
    print("Total quarantine records: 5")
    print("Completed batches: 3")
    print("Idempotency: PASSED")

finally:
    shutil.rmtree(TEST_ROOT, ignore_errors=True)
    print(f"\nTest directory cleaned: {TEST_ROOT}")
