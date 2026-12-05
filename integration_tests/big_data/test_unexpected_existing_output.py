from tests.test_config import INGESTION_SCRIPT, make_test_root

import os
import json
import shutil
import uuid
import importlib.util

MODULE_PATH = str(INGESTION_SCRIPT)

spec = importlib.util.spec_from_file_location(
    "conflict_ingestion_unexpected_output",
    MODULE_PATH
)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

TEST_ROOT = str(make_test_root("test_unexpected_existing_output"))

try:
    # -------------------------------------------------
    # 1. Redirect every pipeline path to isolated folders.
    # -------------------------------------------------
    module.INPUT_PATH = f"{TEST_ROOT}/input"
    module.OUTPUT_PATH = f"{TEST_ROOT}/output"
    module.QUARANTINE_PATH = f"{TEST_ROOT}/quarantine"
    module.STAGING_PATH = f"{TEST_ROOT}/staging"
    module.SNAPSHOT_PATH = f"{TEST_ROOT}/snapshots"
    module.STATE_PATH = f"{TEST_ROOT}/state"
    module.MANIFEST_PATH = f"{module.STATE_PATH}/manifest.json"
    module.LOCK_PATH = f"{module.STATE_PATH}/ingestion.lock"

    for directory in (
        module.INPUT_PATH,
        module.OUTPUT_PATH,
        module.QUARANTINE_PATH,
        module.STAGING_PATH,
        module.SNAPSHOT_PATH,
        module.STATE_PATH,
    ):
        os.makedirs(directory, exist_ok=True)

    # -------------------------------------------------
    # 2. Create a synthetic input batch.
    # -------------------------------------------------
    batch_id = "upi_batch_unexpected_output"
    input_file = os.path.join(
        module.INPUT_PATH,
        f"{batch_id}.csv"
    )

    with open(input_file, "w") as file:
        file.write(",".join(module.EXPECTED_COLUMNS) + "\n")
        file.write(
            "UNEXPECTED_TEST_001,"
            "PAYER_001,"
            "PAYEE_001,"
            "P2P,"
            "100.00,"
            "INR,"
            "2026-12-01 10:00:00.000000,"
            "SUCCESS,"
            "BANK_A,"
            "BANK_B,"
            "UPI_APP,"
            ","
            "TEST_MERCHANT\n"
        )

    # -------------------------------------------------
    # 3. Create an unexpected final output directory.
    # -------------------------------------------------
    unexpected_output = os.path.join(
        module.OUTPUT_PATH,
        f"batch_id={batch_id}"
    )
    os.makedirs(unexpected_output, exist_ok=True)

    marker_path = os.path.join(
        unexpected_output,
        "do_not_overwrite.marker"
    )

    marker_content = "PRESERVE_EXISTING_OUTPUT"
    with open(marker_path, "w") as file:
        file.write(marker_content)

    # -------------------------------------------------
    # 4. Execute the real pipeline and expect rejection.
    # -------------------------------------------------
    expected_error = (
        f"Valid output exists without metadata: "
        f"{unexpected_output}"
    )

    try:
        module.main()
    except RuntimeError as error:
        assert str(error) == expected_error, (
            f"Unexpected RuntimeError: {error}"
        )
        print("PASS: Unexpected existing output was rejected.")
    else:
        raise AssertionError(
            "Pipeline accepted an unexpected existing output."
        )

    # -------------------------------------------------
    # 5. Verify the existing output was not modified.
    # -------------------------------------------------
    assert os.path.isdir(unexpected_output)
    assert os.path.isfile(marker_path)

    with open(marker_path, "r") as file:
        assert file.read() == marker_content

    print("PASS: Existing output directory was preserved.")
    print("PASS: Existing marker content remained unchanged.")

    # -------------------------------------------------
    # 6. Verify processing stopped before snapshot/manifest.
    # -------------------------------------------------
    assert not os.path.exists(module.MANIFEST_PATH)
    assert not os.path.exists(module.MANIFEST_PATH + ".tmp")

    assert os.listdir(module.SNAPSHOT_PATH) == []

    print("PASS: No manifest was created or updated.")
    print("PASS: No input snapshot was created.")

    print("\nPASS: UNEXPECTED EXISTING OUTPUT TEST")

finally:
    shutil.rmtree(TEST_ROOT, ignore_errors=True)

    if os.path.exists(TEST_ROOT):
        raise RuntimeError(
            f"Test directory cleanup failed: {TEST_ROOT}"
        )

    print("Temporary test directory cleaned up.")
