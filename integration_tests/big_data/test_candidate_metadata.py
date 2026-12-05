import importlib.util
import json
import shutil
import tempfile
from pathlib import Path

from pyspark.sql import SparkSession

script = Path(
    "src/big_data/ingestion/10_incremental_upi_ingestion_candidate.py"
).resolve()

spec = importlib.util.spec_from_file_location("candidate_ingestion", script)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

spark = (
    SparkSession.builder
    .appName("CandidateMetadataTest")
    .master("local[*]")
    .getOrCreate()
)

test_dir = tempfile.mkdtemp(prefix="fintech360_metadata_test_")

try:
    expected = {
        "batch_id": "TEST_BATCH_001",
        "input_file": "test_input.csv",
        "checksum": "test_checksum_123",
        "input_records": 5,
        "valid_records": 3,
        "unique_records": 3,
        "rejected_records": 2,
        "quality_rejected_records": 2,
        "within_batch_conflicts": 0,
        "existing_data_conflicts": 0,
        "conflicting_records": 0,
        "exact_duplicates_within_batch": 0,
        "exact_duplicates_against_existing": 0,
        "exact_duplicates_skipped": 0,
        "quarantine_records": 2,
        "new_records": 3,
        "duplicates_skipped": 0,
        "output_records": 3,
        "quarantine_output_path": "test_quarantine",
        "status": "COMPLETED",
        "completed_at": "2026-12-04T17:00:00",
    }

    module.write_metadata_file(spark, test_dir, expected)
    actual = module.read_batch_metadata(
        spark, test_dir, "Test output"
    )

    assert actual == expected, (
        f"Metadata mismatch. Expected {expected}, got {actual}"
    )

    print("PASS: Hadoop metadata write/read round trip.")
    print(json.dumps(actual, indent=2))

finally:
    spark.stop()
    shutil.rmtree(test_dir, ignore_errors=True)
