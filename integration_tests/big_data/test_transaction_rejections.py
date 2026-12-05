from tests.test_config import INGESTION_SCRIPT, make_test_root

import csv
import importlib.util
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


TEST_ROOT = str(make_test_root("test_transaction_rejections"))

os.makedirs(TEST_ROOT, exist_ok=True)


def write_test_csv(path):
    rows = [
        # Null transaction ID.
        {
            "transaction_id": "",
            "amount": "100.00",
            "transaction_timestamp": "2026-12-01 10:30:00.000000",
        },

        # Empty transaction ID.
        {
            "transaction_id": "",
            "amount": "200.00",
            "transaction_timestamp": "2026-12-01 10:30:00.000000",
        },

        # Whitespace-only transaction ID.
        {
            "transaction_id": "   ",
            "amount": "300.00",
            "transaction_timestamp": "2026-12-01 10:30:00.000000",
        },

        # Invalid timestamp.
        {
            "transaction_id": "BAD_TIMESTAMP",
            "amount": "400.00",
            "transaction_timestamp": "NOT_A_TIMESTAMP",
        },

        # Multiple rejection reasons.
        {
            "transaction_id": "",
            "amount": "INVALID",
            "transaction_timestamp": "NOT_A_TIMESTAMP",
        },

        # Valid control record.
        {
            "transaction_id": "VALID_001",
            "amount": "500.00",
            "transaction_timestamp": "2026-12-01 10:30:00.000000",
        },
    ]

    with open(path, "w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(
            file,
            fieldnames=module.EXPECTED_COLUMNS
        )
        writer.writeheader()

        for row in rows:
            complete_row = {
                column: "TEST_VALUE"
                for column in module.EXPECTED_COLUMNS
            }
            complete_row.update(row)
            complete_row["payer_id"] = "TEST_PAYER"
            complete_row["payee_id"] = "TEST_PAYEE"
            complete_row["transaction_type"] = "P2P"
            complete_row["currency"] = "INR"
            complete_row["status"] = "SUCCESS"
            writer.writerow(complete_row)


def main():
    spark = (
        SparkSession.builder
        .appName("FINTECH360-Transaction-Rejection-Test")
        .getOrCreate()
    )
    spark.sparkContext.setLogLevel("ERROR")

    try:
        input_path = os.path.join(TEST_ROOT, "rejection_test.csv")
        write_test_csv(input_path)

        valid_df, rejected_df, total_input, rejected_records = (
            module.transform_batch(spark, input_path)
        )

        assert total_input == 6, (
            f"Expected 6 input records, got {total_input}"
        )

        assert rejected_records == 5, (
            f"Expected 5 rejected records, got {rejected_records}"
        )

        assert valid_df.count() == 1, (
            "Expected exactly one valid record."
        )

        rejected = {
            row["transaction_id"]: row.asDict()
            for row in rejected_df.collect()
        }

        # Three missing/blank transaction IDs.
        missing_id_rows = [
            row for row in rejected_df.collect()
            if row["rejection_reason"] and
            "MISSING_TRANSACTION_ID" in row["rejection_reason"]
        ]

        assert len(missing_id_rows) == 4, (
            f"Expected 3 missing-ID rejections, got {len(missing_id_rows)}"
        )
        print("PASS: Blank and whitespace-only transaction IDs rejected.")

        # Invalid timestamp.
        timestamp_row = rejected["BAD_TIMESTAMP"]

        assert (
            "INVALID_TRANSACTION_TIMESTAMP"
            in timestamp_row["rejection_reason"]
        )
        assert (
            timestamp_row["original_transaction_timestamp"]
            == "NOT_A_TIMESTAMP"
        )
        print("PASS: Invalid timestamp rejected and original value preserved.")

        # Multiple rejection reasons.
        combined_rows = [
            row for row in rejected_df.collect()
            if row["original_amount"] == "INVALID"
        ]

        assert len(combined_rows) == 1

        combined_reason = combined_rows[0]["rejection_reason"]

        assert "MISSING_TRANSACTION_ID" in combined_reason
        assert "INVALID_AMOUNT" in combined_reason
        assert "INVALID_TRANSACTION_TIMESTAMP" in combined_reason
        assert (
            combined_rows[0]["original_transaction_timestamp"]
            == "NOT_A_TIMESTAMP"
        )
        print("PASS: Multiple rejection reasons recorded together.")

        # Original amount and timestamp preservation.
        assert timestamp_row["original_amount"] == "400.00"
        assert combined_rows[0]["original_amount"] == "INVALID"
        print("PASS: Original amount and timestamp values preserved.")

        valid_row = valid_df.first()
        assert valid_row["transaction_id"] == "VALID_001"
        print("PASS: Valid control record retained.")

        print("\nPASS: All transaction-rejection assertions passed.")
        print(f"Input records: {total_input}")
        print(f"Valid records: {valid_df.count()}")
        print(f"Rejected records: {rejected_records}")

    finally:
        spark.stop()
        shutil.rmtree(TEST_ROOT, ignore_errors=True)
        print("Temporary test directory cleaned up.")


if __name__ == "__main__":
    main()
