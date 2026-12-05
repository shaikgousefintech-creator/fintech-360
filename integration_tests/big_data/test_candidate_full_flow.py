import csv
import importlib.util
import json
import shutil
import tempfile
from pathlib import Path

from pyspark.sql import SparkSession


ROOT = Path(__file__).resolve().parents[2]
CANDIDATE = (
    ROOT / "src" / "big_data" / "ingestion"
    / "10_incremental_upi_ingestion_candidate.py"
)

spec = importlib.util.spec_from_file_location("upi_candidate", CANDIDATE)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

shared_test_root = ROOT / "data" / "big_data"
shared_test_root.mkdir(parents=True, exist_ok=True)
test_root = Path(tempfile.mkdtemp(
    prefix="upi_candidate_full_flow_",
    dir=shared_test_root
))

# Redirect every project-data path before processing.
module.BASE_PATH = str(test_root)
module.INPUT_PATH = str(test_root / "input")
module.OUTPUT_PATH = str(test_root / "output")
module.QUARANTINE_PATH = str(test_root / "quarantine")
module.STAGING_PATH = str(test_root / "staging")
module.SNAPSHOT_PATH = str(test_root / "snapshots")
module.STATE_PATH = str(test_root / "state")
module.MANIFEST_PATH = str(test_root / "state" / "ingestion_manifest.json")
module.LOCK_PATH = str(test_root / "state" / "ingestion.lock")

for path in [
    module.INPUT_PATH,
    module.OUTPUT_PATH,
    module.QUARANTINE_PATH,
    module.STAGING_PATH,
    module.SNAPSHOT_PATH,
    module.STATE_PATH,
]:
    Path(path).mkdir(parents=True, exist_ok=True)


def transaction(
    transaction_id,
    amount="100.00",
    payer_id="P001",
    payee_id="P002",
    timestamp="2026-11-20 10:30:00.123456",
):
    return {
        "transaction_id": transaction_id,
        "payer_id": payer_id,
        "payee_id": payee_id,
        "transaction_type": "P2P",
        "amount": amount,
        "currency": "INR",
        "transaction_timestamp": timestamp,
        "status": "SUCCESS",
        "payer_bank": "HDFC",
        "payee_bank": "ICICI",
        "payment_app": "PhonePe",
        "failure_reason": "",
        "merchant_name": "",
    }


def write_batch(filename, rows):
    path = Path(module.INPUT_PATH) / filename
    with path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(
            file,
            fieldnames=module.EXPECTED_COLUMNS
        )
        writer.writeheader()
        writer.writerows(rows)


# Batch 001:
# 1 exact duplicate pair, 1 conflicting ID pair,
# 2 new transactions, and 1 invalid amount.
batch_001 = [
    transaction("T100"),
    transaction("T100"),
    transaction("C900", amount="20.00"),
    transaction("C900", amount="25.00", payee_id="P999"),
    transaction("T101", amount="50.00"),
    transaction("BAD001", amount="INVALID"),
]

# Batch 002:
# 1 exact historical duplicate, 1 changed historical record,
# 1 new transaction, and 1 invalid amount.
batch_002 = [
    transaction("T100"),
    transaction("T101", amount="60.00"),
    transaction("T200", amount="75.00"),
    transaction("BAD002", amount="0"),
]

write_batch("upi_batch_001.csv", batch_001)
write_batch("upi_batch_002.csv", batch_002)

spark = (
    SparkSession.builder
    .appName("UPI-Candidate-Full-Flow-Test")
    .master("spark://spark-master:7077")
    .getOrCreate()
)

try:
    print("\n========== FIRST INGESTION RUN ==========")
    module.process_batches(spark)

    manifest = module.load_manifest()
    first = manifest["batches"]["upi_batch_001"]
    second = manifest["batches"]["upi_batch_002"]

    assert first["input_records"] == 6
    assert first["new_records"] == 2
    assert first["exact_duplicates_skipped"] == 1
    assert first["within_batch_conflicts"] == 2
    assert first["quality_rejected_records"] == 1
    assert first["quarantine_records"] == 3

    assert second["input_records"] == 4
    assert second["new_records"] == 1
    assert second["exact_duplicates_skipped"] == 1
    assert second["existing_data_conflicts"] == 1
    assert second["quality_rejected_records"] == 1
    assert second["quarantine_records"] == 2

    valid_df = spark.read.parquet(module.OUTPUT_PATH)
    quarantine_df = spark.read.parquet(module.QUARANTINE_PATH)

    assert valid_df.count() == 3
    assert valid_df.select("transaction_id").distinct().count() == 3

    assert quarantine_df.count() == 5

    conflict_count = quarantine_df.filter(
        quarantine_df.rejection_reason == "CONFLICTING_TRANSACTION_ID"
    ).count()

    quality_count = quarantine_df.filter(
        quarantine_df.rejection_reason != "CONFLICTING_TRANSACTION_ID"
    ).count()

    assert conflict_count == 3
    assert quality_count == 2

    print("\nPASS: Batch-level metrics")
    print("PASS: Three unique valid transactions committed")
    print("PASS: Five quarantine records committed")
    print("PASS: Three conflict records and two quality rejects")

    # Verify the manifest records both batches as completed.
    assert first["status"] == "COMPLETED"
    assert second["status"] == "COMPLETED"

    manifest_before = json.dumps(manifest, sort_keys=True)

    print("\n========== IDEMPOTENCY RUN ==========")
    module.process_batches(spark)

    manifest_after = json.dumps(
        module.load_manifest(),
        sort_keys=True
    )

    assert manifest_before == manifest_after
    assert spark.read.parquet(module.OUTPUT_PATH).count() == 3
    assert spark.read.parquet(module.QUARANTINE_PATH).count() == 5

    print("\nPASS: Completed batches were skipped on rerun")
    print("PASS: No duplicate valid or quarantine records created")
    print("\nALL CANDIDATE FULL-FLOW TESTS PASSED.")

finally:
    spark.stop()
    shutil.rmtree(test_root, ignore_errors=True)
    print("Temporary test data cleaned up.")
