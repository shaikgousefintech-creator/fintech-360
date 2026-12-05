
import csv
import importlib.util
import os

from tests.test_config import INGESTION_SCRIPT, make_test_root


# ---------------------------------------------------------
# 1. LOAD THE INGESTION MODULE
# ---------------------------------------------------------

MODULE_PATH = str(INGESTION_SCRIPT)

spec = importlib.util.spec_from_file_location(
    "conflict_ingestion",
    MODULE_PATH
)

module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

EXPECTED_COLUMNS = module.EXPECTED_COLUMNS


# ---------------------------------------------------------
# 2. CSV TEST HELPERS
# ---------------------------------------------------------

def create_csv(directory, filename, header):
    path = os.path.join(directory, filename)

    with open(path, "w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(header)
        writer.writerow(["TEST_VALUE"] * len(header))

    return path


def expect_rejection(path, expected_message):
    try:
        module.validate_input_schema(path)

    except ValueError as error:
        assert expected_message in str(error), (
            f"Expected '{expected_message}', got: {error}"
        )

    else:
        raise AssertionError(
            f"Expected validation failure containing: {expected_message}"
        )


# ---------------------------------------------------------
# 3. EXECUTE SCHEMA VALIDATION TESTS
# ---------------------------------------------------------

def main():

    test_root = make_test_root("schema_validation_test")

    try:
        test_dir = str(test_root)

        # 1. Correct schema.
        path = create_csv(
            test_dir,
            "valid.csv",
            EXPECTED_COLUMNS
        )

        module.validate_input_schema(path)
        print("PASS: Correct schema accepted.")

        # 2. Different column order.
        reordered = list(reversed(EXPECTED_COLUMNS))

        path = create_csv(
            test_dir,
            "reordered.csv",
            reordered
        )

        module.validate_input_schema(path)
        print("PASS: Reordered columns accepted.")

        # 3. Whitespace around column names.
        whitespace_header = [
            f"  {column}  " for column in EXPECTED_COLUMNS
        ]

        path = create_csv(
            test_dir,
            "whitespace.csv",
            whitespace_header
        )

        module.validate_input_schema(path)
        print("PASS: Header whitespace accepted.")

        # 4. UTF-8 BOM.
        path = os.path.join(test_dir, "bom.csv")

        with open(
            path,
            "w",
            encoding="utf-8-sig",
            newline=""
        ) as file:
            writer = csv.writer(file)
            writer.writerow(EXPECTED_COLUMNS)
            writer.writerow(
                ["TEST_VALUE"] * len(EXPECTED_COLUMNS)
            )

        module.validate_input_schema(path)
        print("PASS: UTF-8 BOM accepted.")

        # 5. Missing required column.
        missing_header = EXPECTED_COLUMNS[:-1]

        path = create_csv(
            test_dir,
            "missing.csv",
            missing_header
        )

        expect_rejection(path, "Missing columns:")
        print("PASS: Missing column rejected.")

        # 6. Unexpected column.
        unexpected_header = EXPECTED_COLUMNS + ["extra_column"]

        path = create_csv(
            test_dir,
            "unexpected.csv",
            unexpected_header
        )

        expect_rejection(path, "Unexpected columns:")
        print("PASS: Unexpected column rejected.")

        # 7. Duplicate column.
        duplicate_header = EXPECTED_COLUMNS + [
            EXPECTED_COLUMNS[0]
        ]

        path = create_csv(
            test_dir,
            "duplicate.csv",
            duplicate_header
        )

        expect_rejection(path, "Duplicate columns:")
        print("PASS: Duplicate column rejected.")

        # 8. Empty file.
        path = os.path.join(test_dir, "empty.csv")

        with open(path, "w", encoding="utf-8"):
            pass

        expect_rejection(
            path,
            "Input file is empty or has no header:"
        )

        print("PASS: Empty file rejected.")

        print("\nPASS: All 8 schema-validation tests passed.")

    finally:
        # Remove only this test's unique directory.
        import shutil
        shutil.rmtree(test_root, ignore_errors=True)

        print("Temporary test files cleaned up.")


if __name__ == "__main__":
    main()
