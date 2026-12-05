import ast
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path

import pytest


CANDIDATE_PATH = (
    Path(__file__).resolve().parents[1]
    / "src/big_data/ingestion/10_incremental_upi_ingestion_candidate.py"
)

source = CANDIDATE_PATH.read_text()
tree = ast.parse(source)

validator_nodes = [
    node for node in tree.body
    if isinstance(node, ast.FunctionDef)
    and node.name in (
        "validate_legacy_batch_metadata",
        "validate_batch_metadata",
    )
]

module = ast.Module(
    body=validator_nodes,
    type_ignores=[],
)


namespace = {
    "datetime": datetime,
}

exec(compile(module, str(CANDIDATE_PATH), "exec"), namespace)

validate_batch_metadata = namespace["validate_batch_metadata"]


def valid_metadata():
    return {
        "batch_id": "batch_001",
        "input_file": "upi_batch_001.csv",
        "checksum": "abc123checksum",
        "input_records": 5,
        "valid_records": 4,
        "unique_records": 3,
        "rejected_records": 1,
        "quality_rejected_records": 1,
        "within_batch_conflicts": 0,
        "existing_data_conflicts": 0,
        "conflicting_records": 0,
        "exact_duplicates_within_batch": 1,
        "exact_duplicates_against_existing": 0,
        "exact_duplicates_skipped": 1,
        "quarantine_records": 1,
        "new_records": 3,
        "duplicates_skipped": 1,
        "output_records": 3,
        "quarantine_output_path": "/test/quarantine/batch_001",
        "status": "COMPLETED",
        "completed_at": "2026-12-02T10:30:00+00:00",
    }


def test_valid_completed_metadata():
    metadata = valid_metadata()

    assert validate_batch_metadata(metadata) == metadata


def test_valid_quarantine_committed_metadata():
    metadata = valid_metadata()
    metadata["status"] = "QUARANTINE_COMMITTED"

    assert validate_batch_metadata(metadata) == metadata


def test_missing_required_field_is_rejected():
    metadata = valid_metadata()
    del metadata["checksum"]

    with pytest.raises(RuntimeError, match="missing required fields"):
        validate_batch_metadata(metadata)

def test_incomplete_modern_metadata_is_rejected():
    metadata = valid_metadata()

    del metadata["exact_duplicates_against_existing"]

    with pytest.raises(
        RuntimeError,
        match="Incomplete modern batch metadata"
    ):
        validate_batch_metadata(metadata)



@pytest.mark.parametrize("invalid_count", [-1, True, 1.5, "3", None])
def test_invalid_count_is_rejected(invalid_count):
    metadata = valid_metadata()
    metadata["new_records"] = invalid_count

    with pytest.raises(RuntimeError, match="Invalid batch metadata count"):
        validate_batch_metadata(metadata)


def test_inconsistent_count_relationship_is_rejected():
    metadata = valid_metadata()
    metadata["output_records"] = 99

    with pytest.raises(RuntimeError, match="count relationship failed"):
        validate_batch_metadata(metadata)


def test_invalid_quarantine_path_is_rejected():
    metadata = valid_metadata()
    metadata["quarantine_output_path"] = None

    with pytest.raises(RuntimeError, match="Quarantine output path is required"):
        validate_batch_metadata(metadata)


def test_quarantine_path_must_be_none_when_no_quarantine_records():
    metadata = valid_metadata()
    metadata["quality_rejected_records"] = 0
    metadata["rejected_records"] = 0
    metadata["input_records"] = 4
    metadata["valid_records"] = 4
    metadata["unique_records"] = 4
    metadata["exact_duplicates_within_batch"] = 0
    metadata["exact_duplicates_skipped"] = 0
    metadata["duplicates_skipped"] = 0
    metadata["new_records"] = 4
    metadata["output_records"] = 4
    metadata["quarantine_records"] = 0
    metadata["quarantine_output_path"] = "/test/quarantine/batch_001"

    with pytest.raises(RuntimeError, match="must be None"):
        validate_batch_metadata(metadata)


def test_invalid_timestamp_is_rejected():
    metadata = valid_metadata()
    metadata["completed_at"] = "not-a-timestamp"

    with pytest.raises(RuntimeError, match="completed_at timestamp"):
        validate_batch_metadata(metadata)


def test_invalid_status_is_rejected():
    metadata = valid_metadata()
    metadata["status"] = "IN_PROGRESS"

    with pytest.raises(RuntimeError, match="Invalid batch metadata status"):
        validate_batch_metadata(metadata)


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"expected_batch_id": "wrong_batch"}, "ID mismatch"),
        ({"expected_checksum": "wrong_checksum"}, "checksum mismatch"),
        ({"expected_status": "QUARANTINE_COMMITTED"}, "Unexpected batch metadata status"),
    ],
)
def test_expected_metadata_values_are_enforced(kwargs, message):
    with pytest.raises(RuntimeError, match=message):
        validate_batch_metadata(valid_metadata(), **kwargs)


def test_quarantine_committed_requires_new_records():
    metadata = valid_metadata()
    metadata["input_records"] = 5
    metadata["rejected_records"] = 5
    metadata["valid_records"] = 0
    metadata["quality_rejected_records"] = 5
    metadata["within_batch_conflicts"] = 0
    metadata["existing_data_conflicts"] = 0
    metadata["conflicting_records"] = 0
    metadata["exact_duplicates_within_batch"] = 0
    metadata["exact_duplicates_against_existing"] = 0
    metadata["exact_duplicates_skipped"] = 0
    metadata["duplicates_skipped"] = 0
    metadata["quarantine_records"] = 5
    metadata["new_records"] = 0
    metadata["output_records"] = 0
    metadata["unique_records"] = 0
    metadata["status"] = "QUARANTINE_COMMITTED"

    with pytest.raises(RuntimeError, match="no new records remain"):
        validate_batch_metadata(metadata)
