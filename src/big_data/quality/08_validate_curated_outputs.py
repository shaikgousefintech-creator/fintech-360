
from pathlib import Path
from pyspark.sql import SparkSession

BASE_PATH = "/workspace/fintech-360/data/big_data/curated"

DATASETS = [
    "upi_daily_summary",
    "upi_payment_app_summary",
    "upi_failure_analysis",
    "upi_bank_summary",
]


def main():
    spark = (
        SparkSession.builder
        .appName("FINTECH360_Curated_Output_Inspection")
        .getOrCreate()
    )

    print("\n========== CURATED DATASET INSPECTION ==========")

    for dataset in DATASETS:
        path = f"{BASE_PATH}/{dataset}"

        print(f"\n========== {dataset.upper()} ==========")

        df = spark.read.parquet(path)

        print("\nSCHEMA:")
        df.printSchema()

        print("\nRECORD COUNT:")
        print(df.count())

        print("\nSAMPLE RECORDS:")
        df.show(5, truncate=False)

    print("\n========== INSPECTION COMPLETED ==========")

    spark.stop()


if __name__ == "__main__":
    main()
