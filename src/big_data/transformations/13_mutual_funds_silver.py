from pathlib import Path

from pyspark.sql import SparkSession, functions as F
from pyspark.sql.types import DecimalType
from pyspark.sql.window import Window


PROJECT_ROOT = Path("/workspace/fintech-360")
BRONZE_PATH = PROJECT_ROOT / "data/big_data/bronze/mutual_funds"
SILVER_PATH = PROJECT_ROOT / "data/big_data/silver/mutual_funds"
QUARANTINE_PATH = PROJECT_ROOT / "data/big_data/quarantine/mutual_funds"


PRIMARY_KEYS = {
    "investors": "investor_id",
    "schemes": "scheme_id",
    "nav_history": "nav_id",
    "transactions": "investment_id",
}


def standardize_strings(df):
    for column, dtype in df.dtypes:
        if dtype == "string":
            df = df.withColumn(
                column,
                F.when(
                    F.trim(F.col(column)) == "",
                    F.lit(None).cast("string")
                ).otherwise(F.trim(F.col(column)))
            )
    return df


def add_rejection_reasons(df, rules):
    """
    Each rule is a tuple: (condition, reason).
    All matching reasons are retained for each rejected record.
    """
    reason_expressions = [
        F.when(condition, F.lit(reason))
        for condition, reason in rules
    ]

    return (
        df.withColumn(
            "rejection_reason",
            F.concat_ws(
                "; ",
                F.filter(
                    F.array(*reason_expressions),
                    lambda x: x.isNotNull()
                )
            )
        )
    )


def validate_primary_key(df, key):
    duplicate_keys = (
        df.groupBy(key)
        .count()
        .filter(F.col("count") > 1)
        .select(key)
        .withColumn("_duplicate_key", F.lit(True))
    )

    return (
        df.join(duplicate_keys, on=key, how="left")
        .withColumn(
            "_duplicate_key",
            F.coalesce(F.col("_duplicate_key"), F.lit(False))
        )
    )


def write_layer(df, dataset):
    valid = df.filter(F.col("rejection_reason") == "").drop(
        "rejection_reason",
        "_duplicate_key"
    )

    rejected = (
        df.filter(F.col("rejection_reason") != "")
        .drop("_duplicate_key")
    )

    valid_path = SILVER_PATH / dataset
    quarantine_path = QUARANTINE_PATH / dataset

    valid.write.mode("overwrite").parquet(str(valid_path))
    rejected.write.mode("overwrite").parquet(str(quarantine_path))

    return valid.count(), rejected.count()


def main():
    spark = (
        SparkSession.builder
        .appName("FINTECH360-MutualFunds-Silver-Transformation")
        .getOrCreate()
    )

    spark.sparkContext.setLogLevel("WARN")

    try:
        print("\n========== MUTUAL FUNDS SILVER TRANSFORMATION ==========")

        # Read Bronze datasets
        investors = standardize_strings(
            spark.read.parquet(str(BRONZE_PATH / "investors"))
        )

        schemes = standardize_strings(
            spark.read.parquet(str(BRONZE_PATH / "schemes"))
        )

        nav = standardize_strings(
            spark.read.parquet(str(BRONZE_PATH / "nav_history"))
        )

        transactions = standardize_strings(
            spark.read.parquet(str(BRONZE_PATH / "transactions"))
        )

        # Standardize categorical fields
        investors = investors.withColumn(
            "gender", F.upper("gender")
        ).withColumn(
            "investor_segment", F.upper("investor_segment")
        )

        schemes = schemes.withColumn(
            "fund_category", F.upper("fund_category")
        ).withColumn(
            "risk_level", F.upper("risk_level")
        )

        transactions = transactions.withColumn(
            "transaction_type", F.upper("transaction_type")
        ).withColumn(
            "investment_mode", F.upper("investment_mode")
        ).withColumn(
            "transaction_status", F.upper("transaction_status")
        ).withColumn(
            "failure_reason", F.upper("failure_reason")
        )

        # Primary key validation
        investors = validate_primary_key(
            investors, PRIMARY_KEYS["investors"]
        )

        schemes = validate_primary_key(
            schemes, PRIMARY_KEYS["schemes"]
        )

        nav = validate_primary_key(
            nav, PRIMARY_KEYS["nav_history"]
        )

        transactions = validate_primary_key(
            transactions, PRIMARY_KEYS["transactions"]
        )

        # Investors validation
        investors = add_rejection_reasons(
            investors,
            [
                (
                    F.col("investor_id").isNull()
                    | (F.col("investor_id") == ""),
                    "INVALID_INVESTOR_ID"
                ),
                (
                    F.col("investor_name").isNull()
                    | (F.col("investor_name") == ""),
                    "MISSING_INVESTOR_NAME"
                ),
                (
                    F.col("age").isNull() | (F.col("age") <= 0),
                    "INVALID_AGE"
                ),
                (
                    F.col("registration_date").isNull(),
                    "INVALID_REGISTRATION_DATE"
                ),
                (
                    F.col("gender").isNull(),
                    "MISSING_GENDER"
                ),
                (
                    F.col("city").isNull(),
                    "MISSING_CITY"
                ),
                (
                    F.col("investor_segment").isNull(),
                    "MISSING_INVESTOR_SEGMENT"
                ),
                (
                    F.col("_duplicate_key"),
                    "DUPLICATE_INVESTOR_ID"
                ),
            ]
        )

        # Schemes validation
        schemes = add_rejection_reasons(
            schemes,
            [
                (
                    F.col("scheme_id").isNull()
                    | (F.col("scheme_id") == ""),
                    "INVALID_SCHEME_ID"
                ),
                (
                    F.col("scheme_name").isNull(),
                    "MISSING_SCHEME_NAME"
                ),
                (
                    F.col("fund_house").isNull(),
                    "MISSING_FUND_HOUSE"
                ),
                (
                    ~F.col("fund_category").isin(
                        "EQUITY", "DEBT", "HYBRID", "INDEX"
                    ) | F.col("fund_category").isNull(),
                    "INVALID_FUND_CATEGORY"
                ),
                (
                    ~F.col("risk_level").isin(
                        "HIGH", "LOW", "MODERATE"
                    ) | F.col("risk_level").isNull(),
                    "INVALID_RISK_LEVEL"
                ),
                (
                    F.col("expense_ratio").isNull()
                    | (F.col("expense_ratio") < 0),
                    "INVALID_EXPENSE_RATIO"
                ),
                (
                    F.col("launch_date").isNull(),
                    "INVALID_LAUNCH_DATE"
                ),
                (
                    F.col("_duplicate_key"),
                    "DUPLICATE_SCHEME_ID"
                ),
            ]
        )

        # Build reference datasets from valid Silver dimensions
        valid_investor_ids = (
            investors
            .filter(F.col("rejection_reason") == "")
            .select("investor_id")
            .distinct()
        )

        valid_scheme_ids = (
            schemes
            .filter(F.col("rejection_reason") == "")
            .select("scheme_id")
            .distinct()
        )

        # NAV history validation
        nav = nav.join(
            valid_scheme_ids.withColumn("_scheme_exists", F.lit(True)),
            on="scheme_id",
            how="left"
        )

        nav = add_rejection_reasons(
            nav,
            [
                (
                    F.col("nav_id").isNull() | (F.col("nav_id") == ""),
                    "INVALID_NAV_ID"
                ),
                (
                    F.col("scheme_id").isNull()
                    | F.col("_scheme_exists").isNull(),
                    "INVALID_SCHEME_REFERENCE"
                ),
                (
                    F.col("nav_date").isNull(),
                    "INVALID_NAV_DATE"
                ),
                (
                    F.col("nav_value").isNull()
                    | (F.col("nav_value") <= 0),
                    "INVALID_NAV_VALUE"
                ),
                (
                    F.col("_duplicate_key"),
                    "DUPLICATE_NAV_ID"
                ),
            ]
        ).drop("_scheme_exists")

        # Transaction referential integrity
        transactions = transactions.join(
            valid_investor_ids.withColumn(
                "_investor_exists", F.lit(True)
            ),
            on="investor_id",
            how="left"
        )

        transactions = transactions.join(
            valid_scheme_ids.withColumn(
                "_scheme_exists", F.lit(True)
            ),
            on="scheme_id",
            how="left"
        )

        transactions = add_rejection_reasons(
            transactions,
            [
                (
                    F.col("investment_id").isNull()
                    | (F.col("investment_id") == ""),
                    "INVALID_INVESTMENT_ID"
                ),
                (
                    F.col("investor_id").isNull()
                    | F.col("_investor_exists").isNull(),
                    "INVALID_INVESTOR_REFERENCE"
                ),
                (
                    F.col("scheme_id").isNull()
                    | F.col("_scheme_exists").isNull(),
                    "INVALID_SCHEME_REFERENCE"
                ),
                (
                    F.col("transaction_date").isNull(),
                    "INVALID_TRANSACTION_DATE"
                ),
                (
                    ~F.col("transaction_type").isin(
                        "PURCHASE", "REDEMPTION"
                    ) | F.col("transaction_type").isNull(),
                    "INVALID_TRANSACTION_TYPE"
                ),
                (
                    ~F.col("investment_mode").isin(
                        "SIP", "LUMP_SUM", "NOT_APPLICABLE"
                    ) | F.col("investment_mode").isNull(),
                    "INVALID_INVESTMENT_MODE"
                ),
                (
                    F.col("amount").isNull() | (F.col("amount") <= 0),
                    "INVALID_AMOUNT"
                ),
                (
                    F.col("nav").isNull() | (F.col("nav") <= 0),
                    "INVALID_TRANSACTION_NAV"
                ),
                (
                    F.col("units").isNull() | (F.col("units") <= 0),
                    "INVALID_UNITS"
                ),
                (
                    ~F.col("transaction_status").isin(
                        "SUCCESS", "FAILED"
                    ) | F.col("transaction_status").isNull(),
                    "INVALID_TRANSACTION_STATUS"
                ),
                (
                    (F.col("transaction_status") == "SUCCESS")
                    & F.col("failure_reason").isNotNull(),
                    "SUCCESS_WITH_FAILURE_REASON"
                ),
                (
                    (F.col("transaction_status") == "FAILED")
                    & F.col("failure_reason").isNull(),
                    "FAILED_WITHOUT_FAILURE_REASON"
                ),
                (
                    F.abs(
                        F.col("amount").cast("double")
                        - (
                            F.col("nav").cast("double")
                            * F.col("units").cast("double")
                        )
                    ) > 0.02,
                    "AMOUNT_NAV_UNITS_MISMATCH"
                ),
                (
                    F.col("_duplicate_key"),
                    "DUPLICATE_INVESTMENT_ID"
                ),
            ]
        ).drop("_investor_exists", "_scheme_exists")

        # Write Silver and quarantine outputs
        results = {}

        for name, df in [
            ("investors", investors),
            ("schemes", schemes),
            ("nav_history", nav),
            ("transactions", transactions),
        ]:
            valid_count, rejected_count = write_layer(df, name)

            results[name] = (valid_count, rejected_count)

            print(f"\nDataset: {name}")
            print(f"Silver records: {valid_count}")
            print(f"Quarantined records: {rejected_count}")

        print("\n========== SILVER SUMMARY ==========")

        total_valid = sum(v for v, _ in results.values())
        total_rejected = sum(r for _, r in results.values())

        print(f"Total Silver records: {total_valid}")
        print(f"Total quarantined records: {total_rejected}")
        print("Pipeline status: SUCCESS")

    finally:
        spark.stop()


if __name__ == "__main__":
    main()
