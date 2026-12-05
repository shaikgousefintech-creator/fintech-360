from pathlib import Path
import uuid

# Repository root: parent of the tests directory.
PROJECT_ROOT = Path(__file__).resolve().parent.parent

# Temporary conflict-aware ingestion script.
INGESTION_SCRIPT = (
    PROJECT_ROOT
    / "src" / "big_data" / "ingestion" / "10_incremental_upi_ingestion.py"
)

# Unique root for this test run.
TEST_DATA_ROOT = (
    PROJECT_ROOT
    / "data"
    / "big_data"
    / "staging"
    / f"automated_tests_{uuid.uuid4().hex}"
)


def make_test_root(test_name):
    """Create and return a unique, isolated directory for one test."""
    test_root = (
        TEST_DATA_ROOT
        / f"{test_name}_{uuid.uuid4().hex}"
    )
    test_root.mkdir(parents=True, exist_ok=False)
    return test_root
