from tests.test_config import INGESTION_SCRIPT, make_test_root

import csv
import importlib.util
import json
import os
import shutil
import uuid

from pyspark.sql import SparkSession


MODULE_PATH = str(INGESTION_SCRIPT)

spec = importlib.util.spec_from_file_location(
    "conflict_ingestion",
    MODULE_PATH
)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


TEST_ROOT = str(make_test_root("test_changed_input_checksum"))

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


BATCH_FILE = "upi_batch_001.csv"
BATCH_ID = "upi_batch_001"


def write_batch(amount):
    row = {
        "transaction_id": "CHECKSUM_TEST_001",
        "payer_id": "PAYER_001",
        "payee_id": "PAYEE_001",
        "transaction_type": "P2P",
        "amount": amount,
        "currency": "INR",
        "transaction_timestamp": "2026-12-01 10:30:00.000000",
        "status": "SUCCESS",
        "payer_bank": "HDFC",
        "payee_bank": "ICICI",
        "payment_app": "UPI",
        "failure_reason": "",
        "merchant_name": "",
    }

    path = os.path.join(module.INPUT_PATH, BATCH_FILE)

    with open(path, "w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(
            file,
            fieldnames=module.EXPECTED_COLUMNS
        )
        writer.writeheader()
        writer.writerow(row)

    return path


def read_committed_record():
    spark = (
        SparkSession.builder
        .appName("FINTECH360-Checksum-Integrity-Check")
        .getOrCreate()
    )
    spark.sparkContext.setLogLevel("ERROR")

    try:
        rows = (
            spark.read
            .parquet(module.OUTPUT_PATH)
            .select("transaction_id", "amount")
            .collect()
        )

        return [
            (row["transaction_id"], str(row["amount"]))
            for row in rows
        ]
    finally:
        spark.stop()


def main():
    try:
        print("\n========== FIRST PIPELINE RUN ==========")

        input_path = write_batch("100.00")
        original_checksum = module.file_checksum(input_path)

        module.main()

        with open(module.MANIFEST_PATH, "r") as file:
            original_manifest = json.load(file)

        batch_metadata = original_manifest["batches"][BATCH_ID]

        assert batch_metadata["status"] == "COMPLETED"
        assert batch_metadata["checksum"] == original_checksum

        original_manifest_bytes = open(
            module.MANIFEST_PATH, "rb"
        ).read()

        original_records = read_committed_record()

        assert original_records == [
            ("CHECKSUM_TEST_001", "100.00")
        ], f"Unexpected original records: {original_records}"

        print("PASS: Initial batch committed successfully.")
        print("PASS: Original checksum stored in manifest.")

        print("\n========== MODIFY SOURCE FILE ==========")

        write_batch("999.00")
        modified_checksum = module.file_checksum(input_path)

        assert modified_checksum != original_checksum

        print("PASS: Source checksum changed.")

        print("\n========== SECOND PIPELINE RUN ==========")

        try:
            module.main()
        except RuntimeError as error:
            expected_message = (
                f"Input file changed for existing batch ID: {BATCH_ID}"
            )

            assert expected_message in str(error), (
                f"Unexpected error: {error}"
            )

            print("PASS: Modified batch rejected.")
        else:
            raise AssertionError(
                "Pipeline accepted a modified input for an existing batch ID."
            )

        # Verify the manifest was not changed.
        current_manifest_bytes = open(
            module.MANIFEST_PATH, "rb"
        ).read()

        assert current_manifest_bytes == original_manifest_bytes, (
            "Manifest changed after modified input was rejected."
        )

        print("PASS: Original manifest remained unchanged.")

        # Verify committed Parquet data was not overwritten.
        current_records = read_committed_record()

        assert current_records == original_records, (
            f"Committed records changed: {current_records}"
        )

        print("PASS: Original committed Parquet data remained unchanged.")

        print("\n========================================")
        print("PASS: CHANGED INPUT CHECKSUM TEST")
        print("========================================")

    finally:
        shutil.rmtree(TEST_ROOT, ignore_errors=True)
        print("Temporary test directory cleaned up.")


if __name__ == "__main__":
    main()
