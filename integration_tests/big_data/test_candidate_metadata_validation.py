
from datetime import datetime, timezone
from pathlib import Path
import importlib.util


# ---------------------------------------------------------
# LOAD CANDIDATE SCRIPT
# ---------------------------------------------------------

PROJECT_ROOT = Path(__file__).resolve().parents[2]

script = (
    PROJECT_ROOT
    / "src"
    / "big_data"
    / "ingestion"
    / "10_incremental_upi_ingestion_candidate.py"
)

if not script.is_file():
    raise FileNotFoundError(
        f"Candidate ingestion script not found: {script}"
    )

spec = importlib.util.spec_from_file_location(
    "candidate_ingestion",
    script
)

candidate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(candidate)

validate_batch_metadata = candidate.validate_batch_metadata


# ---------------------------------------------------------
# TEST HELPERS
# ---------------------------------------------------------

passed = 0
failed = 0


def run_valid_test(name, metadata, **kwargs):
    global passed, failed

    try:
        result = validate_batch_metadata(metadata, **kwargs)

        if result == metadata:
            print(f"PASS: {name}")
            passed += 1
        else:
            print(f"FAIL: {name} - returned unexpected metadata")
            failed += 1

    except Exception as exc:
        print(f"FAIL: {name} - {type(exc).__name__}: {exc}")
        failed += 1


def run_invalid_test(name, metadata, expected_error=None, **kwargs):
    global passed, failed

    try:
        validate_batch_metadata(metadata, **kwargs)

        print(f"FAIL: {name} - validation unexpectedly succeeded")
        failed += 1

    except RuntimeError as exc:
        if expected_error and expected_error not in str(exc):
            print(
                f"FAIL: {name} - unexpected error: {exc}"
            )
            failed += 1
        else:
            print(f"PASS: {name}")
            passed += 1

    except Exception as exc:
        print(
            f"FAIL: {name} - unexpected exception "
            f"{type(exc).__name__}: {exc}"
        )
        failed += 1


# ---------------------------------------------------------
# VALID METADATA FIXTURE
# ---------------------------------------------------------

def make_valid_metadata():
    return {
        "batch_id": "upi_batch_001",
        "input_file": "upi_batch_001.csv",
        "checksum": "abc123checksum",

        "input_records": 10,
        "valid_records": 9,
        "unique_records": 6,
        "rejected_records": 1,
        "quality_rejected_records": 1,

        "within_batch_conflicts": 2,
        "existing_data_conflicts": 1,
        "conflicting_records": 3,

        "exact_duplicates_within_batch": 1,
        "exact_duplicates_against_existing": 2,
        "exact_duplicates_skipped": 3,

        "quarantine_records": 4,
        "quarantine_output_path": (
            "data/big_data/quarantine/upi_transactions/"
            "upi_batch_001"
        ),

        "new_records": 3,
        "duplicates_skipped": 3,
        "output_records": 3,

        "status": "QUARANTINE_COMMITTED",
        "completed_at": datetime.now(timezone.utc).isoformat(),
    }


# ---------------------------------------------------------
# TEST 1: VALID METADATA
# ---------------------------------------------------------

print("\n--- VALID METADATA TESTS ---")

metadata = make_valid_metadata()

run_valid_test(
    "Valid QUARANTINE_COMMITTED metadata",
    metadata
)


# Valid COMPLETED metadata with no quarantine records
metadata = make_valid_metadata()
metadata.update({
    "input_records": 3,
    "valid_records": 3,
    "unique_records": 3,
    "rejected_records": 0,
    "quality_rejected_records": 0,

    "within_batch_conflicts": 0,
    "existing_data_conflicts": 0,
    "conflicting_records": 0,

    "exact_duplicates_within_batch": 0,
    "exact_duplicates_against_existing": 0,
    "exact_duplicates_skipped": 0,

    "quarantine_records": 0,
    "quarantine_output_path": None,

    "new_records": 3,
    "duplicates_skipped": 0,
    "output_records": 3,

    "status": "COMPLETED",
})

run_valid_test(
    "Valid COMPLETED metadata without quarantine",
    metadata
)


# ---------------------------------------------------------
# TEST 2: REQUIRED FIELD VALIDATION
# ---------------------------------------------------------

print("\n--- REQUIRED FIELD TESTS ---")

metadata = make_valid_metadata()
del metadata["batch_id"]

run_invalid_test(
    "Missing required batch_id",
    metadata
)


# ---------------------------------------------------------
# TEST 3: COUNT VALIDATION
# ---------------------------------------------------------

print("\n--- COUNT VALIDATION TESTS ---")

metadata = make_valid_metadata()
metadata["input_records"] = -1

run_invalid_test(
    "Negative input_records",
    metadata
)


metadata = make_valid_metadata()
metadata["input_records"] = "10"

run_invalid_test(
    "String instead of integer count",
    metadata
)


metadata = make_valid_metadata()
metadata["input_records"] = True

run_invalid_test(
    "Boolean instead of integer count",
    metadata
)


# ---------------------------------------------------------
# TEST 4: COUNT RELATIONSHIP VALIDATION
# ---------------------------------------------------------

print("\n--- COUNT RELATIONSHIP TESTS ---")

metadata = make_valid_metadata()
metadata["valid_records"] = 8

run_invalid_test(
    "Invalid input and valid record relationship",
    metadata
)


metadata = make_valid_metadata()
metadata["conflicting_records"] = 2

run_invalid_test(
    "Invalid conflict record relationship",
    metadata
)


metadata = make_valid_metadata()
metadata["quarantine_records"] = 3

run_invalid_test(
    "Invalid quarantine record relationship",
    metadata
)


# ---------------------------------------------------------
# TEST 5: BATCH ID AND CHECKSUM VALIDATION
# ---------------------------------------------------------

print("\n--- BATCH ID AND CHECKSUM TESTS ---")

metadata = make_valid_metadata()

run_invalid_test(
    "Incorrect expected batch ID",
    metadata,
    expected_batch_id="upi_batch_999"
)


metadata = make_valid_metadata()

run_invalid_test(
    "Incorrect expected checksum",
    metadata,
    expected_checksum="different_checksum"
)


# ---------------------------------------------------------
# TEST 6: TIMESTAMP VALIDATION
# ---------------------------------------------------------

print("\n--- TIMESTAMP TESTS ---")

metadata = make_valid_metadata()
metadata["completed_at"] = "not-a-valid-timestamp"

run_invalid_test(
    "Invalid completed_at timestamp",
    metadata
)


# ---------------------------------------------------------
# TEST 7: STATUS VALIDATION
# ---------------------------------------------------------

print("\n--- STATUS TESTS ---")

metadata = make_valid_metadata()
metadata["status"] = "FAILED"

run_invalid_test(
    "Invalid batch status",
    metadata
)


# ---------------------------------------------------------
# TEST 8: QUARANTINE PATH VALIDATION
# ---------------------------------------------------------

print("\n--- QUARANTINE PATH TESTS ---")

metadata = make_valid_metadata()
metadata["quarantine_output_path"] = None

run_invalid_test(
    "Missing quarantine path when quarantine records exist",
    metadata
)


# ---------------------------------------------------------
# TEST 9: QUARANTINE-ONLY COMPLETED BATCH
# ---------------------------------------------------------

print("\n--- QUARANTINE-ONLY BATCH TEST ---")

metadata = make_valid_metadata()

metadata.update({
    "input_records": 2,
    "valid_records": 0,
    "unique_records": 0,
    "rejected_records": 2,
    "quality_rejected_records": 2,

    "within_batch_conflicts": 0,
    "existing_data_conflicts": 0,
    "conflicting_records": 0,

    "exact_duplicates_within_batch": 0,
    "exact_duplicates_against_existing": 0,
    "exact_duplicates_skipped": 0,

    "quarantine_records": 2,
    "quarantine_output_path": (
        "data/big_data/quarantine/upi_transactions/"
        "upi_batch_002"
    ),

    "new_records": 0,
    "duplicates_skipped": 0,
    "output_records": 0,

    "status": "COMPLETED",
})

run_valid_test(
    "Valid quarantine-only completed batch",
    metadata
)


# ---------------------------------------------------------
# FINAL RESULTS
# ---------------------------------------------------------

print("\n======================================")
print("METADATA VALIDATION TEST RESULTS")
print("======================================")
print(f"Passed: {passed}")
print(f"Failed: {failed}")
print(f"Total : {passed + failed}")

if failed:
    raise SystemExit(1)

print("\nALL METADATA VALIDATION TESTS PASSED")
