from pathlib import Path
from pyspark.sql import SparkSession
from pyspark.sql.types import (
    StructType, StructField, StringType, IntegerType,
    DateType, DecimalType
)
from pyspark.sql import functions as F


PROJECT_ROOT = Path("/workspace/fintech-360")
RAW_PATH = PROJECT_ROOT / "data/raw/mutual_funds"
BRONZE_PATH = PROJECT_ROOT / "data/big_data/bronze/mutual_funds"


DATASETS = {
    "investors": {
        "file": "mutual_fund_investors.csv",
        "key": "investor_id",
        "schema": StructType([
            StructField("investor_id", StringType(), False),
            StructField("investor_name", StringType(), True),
            StructField("age", IntegerType(), True),
            StructField("gender", StringType(), True),
            StructField("city", StringType(), True),
            StructField("registration_date", DateType(), True),
            StructField("investor_segment", StringType(), True),
        ]),
    },
    "schemes": {
        "file": "mutual_fund_schemes.csv",
        "key": "scheme_id",
        "schema": StructType([
            StructField("scheme_id", StringType(), False),
            StructField("scheme_name", StringType(), True),
            StructField("fund_house", StringType(), True),
            StructField("fund_category", StringType(), True),
            StructField("risk_level", StringType(), True),
            StructField("benchmark", StringType(), True),
            StructField("expense_ratio", DecimalType(6, 2), True),
            StructField("launch_date", DateType(), True),
        ]),
    },
    "nav_history": {
        "file": "mutual_fund_nav_history.csv",
        "key": "nav_id",
        "schema": StructType([
            StructField("nav_id", StringType(), False),
            StructField("scheme_id", StringType(), True),
            StructField("nav_date", DateType(), True),
            StructField("nav_value", DecimalType(18, 4), True),
        ]),
    },
    "transactions": {
        "file": "mutual_fund_transactions.csv",
        "key": "investment_id",
        "schema": StructType([
            StructField("investment_id", StringType(), False),
            StructField("investor_id", StringType(), True),
            StructField("scheme_id", StringType(), True),
            StructField("transaction_date", DateType(), True),
            StructField("transaction_type", StringType(), True),
            StructField("investment_mode", StringType(), True),
            StructField("amount", DecimalType(18, 2), True),
            StructField("nav", DecimalType(18, 4), True),
            StructField("units", DecimalType(20, 6), True),
            StructField("transaction_status", StringType(), True),
            StructField("failure_reason", StringType(), True),
        ]),
    },
}


def main():
    spark = (
        SparkSession.builder
        .appName("FINTECH360-MutualFunds-Bronze-Ingestion")
        .getOrCreate()
    )

    spark.sparkContext.setLogLevel("WARN")

    total_records = 0

    try:
        print("\n========== MUTUAL FUNDS BRONZE INGESTION ==========")

        for name, config in DATASETS.items():
            source = RAW_PATH / config["file"]
            destination = BRONZE_PATH / name

            if not source.is_file():
                raise FileNotFoundError(f"Source file not found: {source}")

            print(f"\nProcessing dataset: {name}")

            df = (
                spark.read
                .option("header", True)
                .option("dateFormat", "yyyy-MM-dd")
                .option("mode", "FAILFAST")
                .schema(config["schema"])
                .csv(str(source))
            )

            count = df.count()
            key = config["key"]

            if count == 0:
                raise ValueError(f"{name}: source dataset is empty")

            if df.filter(
                F.col(key).isNull() | (F.trim(F.col(key)) == "")
            ).limit(1).count():
                raise ValueError(f"{name}: null or blank primary key found")

            if (
                df.groupBy(key)
                .count()
                .filter(F.col("count") > 1)
                .limit(1)
                .count()
            ):
                raise ValueError(f"{name}: duplicate primary key found")

            (
                df.write
                .mode("overwrite")
                .parquet(str(destination))
            )

            print(f"Records ingested: {count}")
            print(f"Primary key validation: PASSED")
            print(f"Bronze output: {destination}")

            total_records += count

        print("\n========== INGESTION SUMMARY ==========")
        print(f"Datasets processed: {len(DATASETS)}")
        print(f"Total records ingested: {total_records}")
        print("Pipeline status: SUCCESS")

    finally:
        spark.stop()


if __name__ == "__main__":
    main()
