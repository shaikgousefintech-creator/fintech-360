from pyspark.sql import SparkSession, functions as F

BASE_PATH = "/workspace/fintech-360/data/big_data"
BRONZE_PATH = f"{BASE_PATH}/bronze/mutual_funds"
SILVER_PATH = f"{BASE_PATH}/silver/mutual_funds"
QUARANTINE_PATH = f"{BASE_PATH}/quarantine/mutual_funds"

PRIMARY_KEYS = {
    "investors": "investor_id",
    "schemes": "scheme_id",
    "nav_history": "nav_id",
    "transactions": "investment_id",
}


def count_rows(df, condition):
    return df.filter(condition).count()


def validate_dataset(name, df):
    key = PRIMARY_KEYS[name]
    failures = []

    print(f"\n========== {name.upper()} VALIDATION ==========")

    total = df.count()
    print(f"Silver records: {total}")

    null_keys = count_rows(
        df,
        F.col(key).isNull() | (F.trim(F.col(key)) == "")
    )
    duplicate_keys = (
        df.groupBy(key)
        .count()
        .filter(F.col("count") > 1)
        .count()
    )

    print(f"Null primary keys: {null_keys}")
    print(f"Duplicate primary keys: {duplicate_keys}")

    if null_keys:
        failures.append("NULL_PRIMARY_KEYS")

    if duplicate_keys:
        failures.append("DUPLICATE_PRIMARY_KEYS")

    if name == "investors":
        checks = {
            "INVALID_AGE": F.col("age").isNull() | (F.col("age") <= 0),
            "MISSING_NAME": F.col("investor_name").isNull(),
            "MISSING_REGISTRATION_DATE": F.col("registration_date").isNull(),
            "MISSING_GENDER": F.col("gender").isNull(),
            "MISSING_CITY": F.col("city").isNull(),
            "MISSING_SEGMENT": F.col("investor_segment").isNull(),
        }

    elif name == "schemes":
        checks = {
            "INVALID_CATEGORY": ~F.col("fund_category").isin(
                "EQUITY", "DEBT", "HYBRID", "INDEX"
            ) | F.col("fund_category").isNull(),
            "INVALID_RISK_LEVEL": ~F.col("risk_level").isin(
                "HIGH", "LOW", "MODERATE"
            ) | F.col("risk_level").isNull(),
            "INVALID_EXPENSE_RATIO": F.col("expense_ratio").isNull()
            | (F.col("expense_ratio") < 0),
            "MISSING_SCHEME_NAME": F.col("scheme_name").isNull(),
            "MISSING_FUND_HOUSE": F.col("fund_house").isNull(),
            "MISSING_LAUNCH_DATE": F.col("launch_date").isNull(),
        }

    elif name == "nav_history":
        checks = {
            "INVALID_NAV_VALUE": F.col("nav_value").isNull()
            | (F.col("nav_value") <= 0),
            "MISSING_NAV_DATE": F.col("nav_date").isNull(),
            "MISSING_SCHEME_REFERENCE": F.col("scheme_id").isNull(),
        }

    else:
        checks = {
            "INVALID_AMOUNT": F.col("amount").isNull()
            | (F.col("amount") <= 0),
            "INVALID_NAV": F.col("nav").isNull() | (F.col("nav") <= 0),
            "INVALID_UNITS": F.col("units").isNull() | (F.col("units") <= 0),
            "INVALID_STATUS": ~F.col("transaction_status").isin(
                "SUCCESS", "FAILED"
            ) | F.col("transaction_status").isNull(),
            "INVALID_TRANSACTION_TYPE": ~F.col("transaction_type").isin(
                "PURCHASE", "REDEMPTION"
            ) | F.col("transaction_type").isNull(),
            "INVALID_INVESTMENT_MODE": ~F.col("investment_mode").isin(
                "SIP", "LUMP_SUM", "NOT_APPLICABLE"
            ) | F.col("investment_mode").isNull(),
            "SUCCESS_WITH_FAILURE_REASON": (
                (F.col("transaction_status") == "SUCCESS")
                & F.col("failure_reason").isNotNull()
            ),
            "FAILED_WITHOUT_FAILURE_REASON": (
                (F.col("transaction_status") == "FAILED")
                & F.col("failure_reason").isNull()
            ),
            "AMOUNT_NAV_UNITS_MISMATCH": F.abs(
                F.col("amount").cast("double")
                - F.col("nav").cast("double")
                * F.col("units").cast("double")
            ) > 0.02,
            "MISSING_INVESTOR_REFERENCE": F.col("investor_id").isNull(),
            "MISSING_SCHEME_REFERENCE": F.col("scheme_id").isNull(),
            "MISSING_TRANSACTION_DATE": F.col("transaction_date").isNull(),
        }

    for rule, condition in checks.items():
        invalid_count = count_rows(df, condition)
        print(f"{rule}: {invalid_count}")

        if invalid_count:
            failures.append(rule)

    return total, failures


def main():
    spark = (
        SparkSession.builder
        .appName("FINTECH360_MutualFunds_Silver_Quality_Validation")
        .getOrCreate()
    )

    print("\n========== MUTUAL FUNDS SILVER QUALITY VALIDATION ==========")

    total_silver = 0
    total_quarantine = 0
    all_failures = []

    datasets = {}

    for name in PRIMARY_KEYS:
        silver = spark.read.parquet(f"{SILVER_PATH}/{name}")
        quarantine = spark.read.parquet(f"{QUARANTINE_PATH}/{name}")
        bronze = spark.read.parquet(f"{BRONZE_PATH}/{name}")

        datasets[name] = silver

        silver_count = silver.count()
        quarantine_count = quarantine.count()
        bronze_count = bronze.count()

        total_silver += silver_count
        total_quarantine += quarantine_count

        print(f"\n{name.upper()} RECONCILIATION")
        print(f"Bronze records: {bronze_count}")
        print(f"Silver records: {silver_count}")
        print(f"Quarantined records: {quarantine_count}")

        if bronze_count != silver_count + quarantine_count:
            all_failures.append(f"{name}:RECORD_RECONCILIATION_FAILED")

        if quarantine_count:
            all_failures.append(f"{name}:QUARANTINED_RECORDS_PRESENT")

        _, failures = validate_dataset(name, silver)
        all_failures.extend(
            [f"{name}:{failure}" for failure in failures]
        )

    # Referential integrity checks
    print("\n========== REFERENTIAL INTEGRITY ==========")

    valid_investors = datasets["investors"].select(
        "investor_id"
    ).distinct()

    valid_schemes = datasets["schemes"].select(
        "scheme_id"
    ).distinct()

    nav_invalid = (
        datasets["nav_history"]
        .join(valid_schemes, "scheme_id", "left_anti")
        .count()
    )

    transaction_invalid_investors = (
        datasets["transactions"]
        .join(valid_investors, "investor_id", "left_anti")
        .count()
    )

    transaction_invalid_schemes = (
        datasets["transactions"]
        .join(valid_schemes, "scheme_id", "left_anti")
        .count()
    )

    print(f"NAV records with invalid scheme references: {nav_invalid}")
    print(
        "Transactions with invalid investor references: "
        f"{transaction_invalid_investors}"
    )
    print(
        "Transactions with invalid scheme references: "
        f"{transaction_invalid_schemes}"
    )

    if nav_invalid:
        all_failures.append("INVALID_NAV_SCHEME_REFERENCES")

    if transaction_invalid_investors:
        all_failures.append("INVALID_TRANSACTION_INVESTOR_REFERENCES")

    if transaction_invalid_schemes:
        all_failures.append("INVALID_TRANSACTION_SCHEME_REFERENCES")

    print("\n========== FINAL QUALITY SUMMARY ==========")
    print(f"Total Silver records: {total_silver}")
    print(f"Total quarantined records: {total_quarantine}")
    print(f"Total validation failures: {len(all_failures)}")

    if all_failures:
        print("Pipeline quality status: FAILED")
        for failure in all_failures:
            print(f" - {failure}")
        spark.stop()
        raise RuntimeError("Mutual Funds Silver quality validation failed")

    print("Pipeline quality status: PASSED")

    spark.stop()


if __name__ == "__main__":
    main()
