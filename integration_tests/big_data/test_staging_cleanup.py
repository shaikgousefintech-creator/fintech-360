
import importlib.util
import os
import shutil
import uuid

from tests.test_config import INGESTION_SCRIPT, make_test_root

spec = importlib.util.spec_from_file_location(
    "ingestion_module",
    INGESTION_SCRIPT
)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

TEST_ROOT = str(make_test_root("staging_cleanup_test"))

module.STAGING_PATH = TEST_ROOT

batch_id = "test_batch_001"
other_batch = "test_batch_002"


def create_staging(name):
    path = os.path.join(TEST_ROOT, name)
    os.makedirs(path)
    with open(os.path.join(path, "partial.tmp"), "w") as file:
        file.write("test")
    return path


try:
    # Target batch: both abandoned staging directories.
    valid_target = create_staging(
        f"valid_{batch_id}_{uuid.uuid4().hex}"
    )
    quarantine_target = create_staging(
        f"quarantine_{batch_id}_{uuid.uuid4().hex}"
    )

    # Other batch: must remain untouched.
    other_target = create_staging(
        f"valid_{other_batch}_{uuid.uuid4().hex}"
    )

    # Similar batch name: must remain untouched.
    similar_target = create_staging(
        f"valid_{batch_id}_extra_{uuid.uuid4().hex}"
    )

    # Invalid UUID suffix: must remain untouched.
    malformed_target = create_staging(
        f"valid_{batch_id}_not_a_valid_uuid"
    )

    # Ordinary file: must remain untouched.
    ordinary_file = os.path.join(TEST_ROOT, "ordinary.tmp")
    with open(ordinary_file, "w") as file:
        file.write("keep")

    removed = module.cleanup_batch_staging(batch_id)

    assert len(removed) == 2, removed
    assert not os.path.exists(valid_target)
    assert not os.path.exists(quarantine_target)

    assert os.path.isdir(other_target)
    assert os.path.isdir(similar_target)
    assert os.path.isdir(malformed_target)
    assert os.path.isfile(ordinary_file)

    print("PASS: Target batch staging directories removed.")
    print("PASS: Other batch staging directory preserved.")
    print("PASS: Similar batch name preserved.")
    print("PASS: Invalid UUID directory preserved.")
    print("PASS: Ordinary file preserved.")

    try:
        module.cleanup_batch_staging("../unsafe")
        raise AssertionError("Unsafe batch ID was accepted.")
    except ValueError:
        print("PASS: Unsafe batch ID rejected.")

finally:
    shutil.rmtree(TEST_ROOT, ignore_errors=True)
