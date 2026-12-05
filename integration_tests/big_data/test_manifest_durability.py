
import importlib.util
import json
import os
import shutil

from tests.test_config import INGESTION_SCRIPT, make_test_root

spec = importlib.util.spec_from_file_location(
    "ingestion_module",
    INGESTION_SCRIPT
)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

TEST_ROOT = str(make_test_root("manifest_durability_test"))

try:
    module.MANIFEST_PATH = os.path.join(TEST_ROOT, "manifest.json")

    first_manifest = {
        "batches": {
            "batch_001": {
                "status": "COMPLETED",
                "output_records": 100
            }
        }
    }

    module.save_manifest(first_manifest)

    assert os.path.isfile(module.MANIFEST_PATH)

    with open(module.MANIFEST_PATH) as file:
        saved_first = json.load(file)

    assert saved_first == first_manifest
    print("PASS: Initial manifest created and verified.")

    second_manifest = {
        "batches": {
            "batch_001": {
                "status": "COMPLETED",
                "output_records": 100
            },
            "batch_002": {
                "status": "COMPLETED",
                "output_records": 200
            }
        }
    }

    module.save_manifest(second_manifest)

    with open(module.MANIFEST_PATH) as file:
        saved_second = json.load(file)

    assert saved_second == second_manifest
    print("PASS: Existing manifest atomically replaced and verified.")

    assert not os.path.exists(module.MANIFEST_PATH + ".tmp")
    print("PASS: No temporary manifest file left behind.")

finally:
    shutil.rmtree(TEST_ROOT, ignore_errors=True)
