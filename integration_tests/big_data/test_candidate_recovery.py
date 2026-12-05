import importlib.util
import json
import shutil
import tempfile
from pathlib import Path

from pyspark.sql import SparkSession
from pyspark.sql import functions as F

script = Path(
    "src/big_data/ingestion/10_incremental_upi_ingestion_candidate.py"
).resolve()

spec = importlib.util.spec_from_file_location("candidate_ingestion", script)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

root = Path(tempfile.mkdtemp(prefix="fintech360_recovery_test_"))
module.OUTPUT_PATH = str(root / "valid")
module.QUARANTINE_PATH = str(root / "quarantine")

Path(module.OUTPUT_PATH).mkdir(parents=True)
Path(module.QUARANTINE_PATH).mkdir(parents=True)

spark = (
    SparkSession.builder
    .appName("CandidateRecoveryScenarios")
    .master("local[*]")
    .getOrCreate()
)

def write_output(path, rows, metadata):
    df = spark.createDataFrame(rows, ["transaction_id", "amount"])
    df.write.mode("error").parquet(str(path))
    module.write_metadata_file(spark, str(path), metadata)

def expect_error(label, fn, expected_text):
    try:
        fn()
    except RuntimeError as exc:
        assert expected_text in str(exc), (
            f"{label}: unexpected error: {exc}"
        )
        print(f"PASS: {label}")
    else:
        raise AssertionError(f"{label}: expected RuntimeError")

try:
    # Case 1: Both outputs exist and metadata matches.
    batch = "TEST_BOTH_001"
    checksum = "checksum_both_001"
    valid_path = Path(module.OUTPUT_PATH) / f"batch_id={batch}"
    quarantine_path = Path(module.QUARANTINE_PATH) / f"batch_id={batch}"

    common = {
    "batch_id": batch,
    "input_file": "test_batch.csv",
    "checksum": checksum,
    "input_records": 2,
    "unique_records": 2,
    "new_records": 1,
    "duplicates_skipped": 1,
    "output_records": 1,
    "quarantine_records": 1,
    "status": "COMPLETED",
    "completed_at": "2026-12-03T00:00:00",
    }



    valid_meta = {**common, "status": "COMPLETED"}
    quarantine_meta = {**common, "status": "QUARANTINE_COMMITTED"}

    write_output(valid_path, [("V001", 100)], valid_meta)
    write_output(quarantine_path, [("Q001", 0)], quarantine_meta)

    result = module.recover_completed_batch(spark, batch, checksum)
    assert result["batch_id"] == batch
    print("PASS: matching valid and quarantine recovery")

    # Case 2: Checksum mismatch.
    expect_error(
        "checksum mismatch rejection",
        lambda: module.recover_completed_batch(
            spark, batch, "wrong_checksum"
        ), 
       "Legacy checksum mismatch",
    )

    # Case 3: Valid output expects quarantine, but quarantine is missing.
    batch = "TEST_MISSING_Q_001"
    checksum = "checksum_missing_q"
    valid_path = Path(module.OUTPUT_PATH) / f"batch_id={batch}"

    metadata = {
    "batch_id": batch,
    "input_file": "test_missing_quarantine.csv",
    "checksum": checksum,
    "input_records": 2,
    "unique_records": 2,
    "new_records": 1,
    "duplicates_skipped": 1,
    "output_records": 1,
    "quarantine_records": 1,
    "status": "COMPLETED",
    "completed_at": "2026-12-03T00:00:00",
    }


    write_output(valid_path, [("V002", 200)], metadata)

    expect_error(
        "missing quarantine rejection",
        lambda: module.recover_completed_batch(spark, batch, checksum),
        "missing quarantine data",
    )

    # Case 4: Quarantine-only batch, no valid records.
    batch = "TEST_QUARANTINE_ONLY_001"
    checksum = "checksum_quarantine_only"
    quarantine_path = Path(module.QUARANTINE_PATH) / f"batch_id={batch}"
    
    metadata = {
    "batch_id": batch,
    "input_file": "test_quarantine_only.csv",
    "checksum": checksum,
    "input_records": 2,
    "unique_records": 2,
    "new_records": 0,
    "duplicates_skipped": 2,
    "output_records": 0,
    "quarantine_records": 2,
    "status": "COMPLETED",
    "completed_at": "2026-12-03T00:00:00",
    }

    write_output(
        quarantine_path,
        [("Q002", 0), ("Q003", 0)],
        metadata,
    )

    result = module.recover_completed_batch(spark, batch, checksum)
    assert result["status"] == "COMPLETED"
    print("PASS: quarantine-only recovery")

    print("\nALL FOUR CANDIDATE RECOVERY SCENARIOS PASSED.")

finally:
    spark.stop()
    shutil.rmtree(root, ignore_errors=True)
