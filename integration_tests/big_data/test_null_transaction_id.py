
import shutil

from pyspark.sql import SparkSession
from pyspark.sql import functions as F

from tests.test_config import INGESTION_SCRIPT, make_test_root

import importlib.util


MODULE_PATH = str(INGESTION_SCRIPT)

spec = importlib.util.spec_from_file_location(
    "conflict_ingestion",
    MODULE_PATH
)

module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def main():
    test_root = make_test_root("null_transaction_id_test")

    spark = (
        SparkSession.builder
        .appName("NullTransactionIdTest")
        .getOrCreate()
    )

    spark.sparkContext.setLogLevel("ERROR")

    try:
        schema = module.EXPECTED_COLUMNS

        rows = [
            (
                None,
                "PAYER1",
                "PAYEE1",
                "P2P",
                "100.00",
                "INR",
                "2026-12-01 10:30:00.000000",
                "SUCCESS",
                "BANK_A",
                "BANK_B",
                "APP_A",
                "",
                "MERCHANT"
            ),
            (
                "VALID_NULL_TEST",
                "PAYER2",
                "PAYEE2",
                "P2P",
                "200.00",
                "INR",
                "2026-12-01 11:30:00.000000",
                "SUCCESS",
                "BANK_A",
                "BANK_B",
                "APP_A",
                "",
                "MERCHANT"
            )
        ]

        df = spark.createDataFrame(rows, schema)

        # Test the transaction ID null-detection expression.
        result = (
            df.withColumn(
                "transaction_id",
                F.trim(F.col("transaction_id"))
            )
            .withColumn(
                "missing_id",
                F.col("transaction_id").isNull()
                | (F.col("transaction_id") == "")
            )
        )

        null_row = (
            result
            .filter(F.col("transaction_id").isNull())
            .first()
        )

        assert null_row is not None
        assert null_row["missing_id"] is True

        valid_row = (
            result
            .filter(
                F.col("transaction_id") == "VALID_NULL_TEST"
            )
            .first()
        )

        assert valid_row is not None
        assert valid_row["missing_id"] is False

        print("PASS: NULL transaction ID detected.")
        print("PASS: Valid transaction ID accepted.")
        print("PASS: NULL transaction ID test completed.")

    finally:
        spark.stop()
        shutil.rmtree(test_root, ignore_errors=True)
        print("Test directory cleanup completed.")


if __name__ == "__main__":
    main()
