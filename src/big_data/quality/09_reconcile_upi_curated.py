
from pyspark.sql import SparkSession
from pyspark.sql import functions as F


BASE_PATH = "/workspace/fintech-360/data/big_data"

SOURCE_PATH = f"{BASE_PATH}/parquet/upi_transactions"
CURATED_PATH = f"{BASE_PATH}/curated"


def get_source_metrics(df):
    """Calculate the expected metrics directly from source transactions."""

    row = df.agg(
        F.count("*").alias("total_transactions"),
        F.sum("amount").alias("total_value"),

        F.sum(
            F.when(F.col("status") == "SUCCESS", 1).otherwise(0)
        ).alias("successful_transactions"),

        F.sum(
            F.when(F.col("status") == "FAILED", 1).otherwise(0)
        ).alias("failed_transactions"),

        F.sum(
            F.when(F.col("status") == "PENDING", 1).otherwise(0)
        ).alias("pending_transactions"),

        F.sum(
            F.when(
                F.col("status") == "FAILED",
                F.col("amount")
            ).otherwise(F.lit(0).cast("decimal(18,2)"))
        ).alias("failed_value")
    ).first()

    return row.asDict()


def get_summary_metrics(df):
    """Calculate totals from a curated summary dataset."""

    return df.agg(
        F.sum("total_transactions").alias("total_transactions"),
        F.sum("total_transaction_value").alias("total_value"),
        F.sum("successful_transactions").alias("successful_transactions"),
        F.sum("failed_transactions").alias("failed_transactions"),
        F.sum(
            F.col("total_transactions")
            - F.col("successful_transactions")
            - F.col("failed_transactions")
        ).alias("pending_transactions")
    ).first().asDict()


def count_nulls(df, columns):
    """Count null values in required columns."""

    expressions = [
        F.sum(
            F.when(F.col(column).isNull(), 1).otherwise(0)
        ).alias(column)
        for column in columns
    ]

    row = df.agg(*expressions).first()

    return sum(value or 0 for value in row)


def count_duplicate_keys(df, keys):
    """Count duplicate aggregation keys."""

    return (
        df.groupBy(*keys)
        .count()
        .filter(F.col("count") > 1)
        .count()
    )


def main():
    spark = (
        SparkSession.builder
        .appName("FINTECH360_UPI_Curated_Reconciliation")
        .getOrCreate()
    )

    try:
        print("\n========== UPI CURATED DATA RECONCILIATION ==========")

        # Load source and curated datasets
        source = spark.read.parquet(SOURCE_PATH)

        daily = spark.read.parquet(
            f"{CURATED_PATH}/upi_daily_summary"
        )

        app = spark.read.parquet(
            f"{CURATED_PATH}/upi_payment_app_summary"
        )

        failure = spark.read.parquet(
            f"{CURATED_PATH}/upi_failure_analysis"
        )

        bank = spark.read.parquet(
            f"{CURATED_PATH}/upi_bank_summary"
        )

        source_metrics = get_source_metrics(source)
        daily_metrics = get_summary_metrics(daily)
        app_metrics = get_summary_metrics(app)
        bank_metrics = get_summary_metrics(bank)

        failure_row = failure.agg(
            F.sum("failed_transactions").alias("failed_transactions"),
            F.sum("failed_transaction_value").alias("failed_value")
        ).first()

        failure_metrics = failure_row.asDict()

        checks = []

        def add_check(name, passed, detail):
            checks.append((name, bool(passed), detail))

        # 1. Total transaction count reconciliation
        expected_total = source_metrics["total_transactions"]

        add_check(
            "Daily summary transaction count",
            daily_metrics["total_transactions"] == expected_total,
            f"Source={expected_total}, Curated={daily_metrics['total_transactions']}"
        )

        add_check(
            "Payment app transaction count",
            app_metrics["total_transactions"] == expected_total,
            f"Source={expected_total}, Curated={app_metrics['total_transactions']}"
        )

        add_check(
            "Bank summary transaction count",
            bank_metrics["total_transactions"] == expected_total,
            f"Source={expected_total}, Curated={bank_metrics['total_transactions']}"
        )

        # 2. Daily status count reconciliation
        for status in [
            "successful_transactions",
            "failed_transactions",
            "pending_transactions"
        ]:
            add_check(
                f"Daily {status} reconciliation",
                daily_metrics[status] == source_metrics[status],
                f"Source={source_metrics[status]}, Curated={daily_metrics[status]}"
            )

        # 3. App and bank status reconciliation
        # Pending is inferred because these summaries do not
        # have a separate pending_transactions column.
        for label, metrics in [
            ("Payment app", app_metrics),
            ("Bank", bank_metrics)
        ]:
            for status in [
                "successful_transactions",
                "failed_transactions",
                "pending_transactions"
            ]:
                add_check(
                    f"{label} {status} reconciliation",
                    metrics[status] == source_metrics[status],
                    f"Source={source_metrics[status]}, Curated={metrics[status]}"
                )

        # 4. Transaction value reconciliation
        for label, metrics in [
            ("Daily summary", daily_metrics),
            ("Payment app summary", app_metrics),
            ("Bank summary", bank_metrics)
        ]:
            add_check(
                f"{label} total transaction value",
                metrics["total_value"] == source_metrics["total_value"],
                f"Source={source_metrics['total_value']}, "
                f"Curated={metrics['total_value']}"
            )

        # 5. Failure count and failed value reconciliation
        add_check(
            "Failure analysis transaction count",
            failure_metrics["failed_transactions"]
            == source_metrics["failed_transactions"],
            f"Source={source_metrics['failed_transactions']}, "
            f"Curated={failure_metrics['failed_transactions']}"
        )

        add_check(
            "Failure analysis transaction value",
            failure_metrics["failed_value"] == source_metrics["failed_value"],
            f"Source={source_metrics['failed_value']}, "
            f"Curated={failure_metrics['failed_value']}"
        )

        # 6. Required-column null checks
        null_checks = [
            (
                "Daily summary required columns",
                daily,
                [
                    "transaction_date",
                    "total_transactions",
                    "successful_transactions",
                    "failed_transactions",
                    "pending_transactions",
                    "total_transaction_value",
                    "average_transaction_value"
                ]
            ),
            (
                "Payment app required columns",
                app,
                [
                    "payment_app",
                    "total_transactions",
                    "total_transaction_value",
                    "average_transaction_value",
                    "successful_transactions",
                    "failed_transactions",
                    "failure_rate_percentage"
                ]
            ),
            (
                "Failure analysis required columns",
                failure,
                [
                    "payment_app",
                    "failure_reason",
                    "failed_transactions",
                    "failed_transaction_value",
                    "average_failed_transaction_value"
                ]
            ),
            (
                "Bank summary required columns",
                bank,
                [
                    "payer_bank",
                    "total_transactions",
                    "total_transaction_value",
                    "average_transaction_value",
                    "successful_transactions",
                    "failed_transactions",
                    "failure_rate_percentage"
                ]
            )
        ]

        for label, df, columns in null_checks:
            null_count = count_nulls(df, columns)

            add_check(
                f"{label} null validation",
                null_count == 0,
                f"Required-column null count={null_count}"
            )

        # 7. Duplicate aggregation key checks
        duplicate_checks = [
            ("Daily summary", daily, ["transaction_date"]),
            ("Payment app summary", app, ["payment_app"]),
            (
                "Failure analysis",
                failure,
                ["payment_app", "failure_reason"]
            ),
            ("Bank summary", bank, ["payer_bank"])
        ]

        for label, df, keys in duplicate_checks:
            duplicate_count = count_duplicate_keys(df, keys)

            add_check(
                f"{label} duplicate key validation",
                duplicate_count == 0,
                f"Duplicate groups={duplicate_count}"
            )

        # 8. Display final results
        print("\n========== RECONCILIATION RESULTS ==========")

        for name, passed, detail in checks:
            status = "PASS" if passed else "FAIL"

            print(f"[{status}] {name}")
            print(f"       {detail}")

        passed_count = sum(1 for _, passed, _ in checks if passed)
        failed_count = len(checks) - passed_count

        print("\n========== FINAL QUALITY GATE ==========")
        print(f"Total checks : {len(checks)}")
        print(f"Passed       : {passed_count}")
        print(f"Failed       : {failed_count}")

        if failed_count == 0:
            print("\nALL RECONCILIATION CHECKS PASSED")
        else:
            print("\nRECONCILIATION FAILED - INVESTIGATION REQUIRED")
            raise RuntimeError(
                f"{failed_count} reconciliation check(s) failed."
            )

    finally:
        spark.stop()


if __name__ == "__main__":
    main()
