from pyspark.sql import SparkSession
from pyspark.sql import functions as F
import sys

BASE_PATH = "/workspace/fintech-360/data/big_data"

GOLD_PATH = f"{BASE_PATH}/gold/mutual_funds"
SILVER_PATH = f"{BASE_PATH}/silver/mutual_funds"

EXPECTED_COUNTS = {
    "scheme_performance": 20,
    "investor_summary": 1000,
    "daily_analytics": 1238,
    "category_analytics": 4,
    "failure_analytics": 3,
}

def main():
    spark = (
        SparkSession.builder
        .appName("MutualFundsGoldValidation")
        .getOrCreate()
    )

    failures = []

    print("\n" + "=" * 60)
    print("MUTUAL FUNDS GOLD LAYER VALIDATION")
    print("=" * 60)

    # 1. Validate Gold table record counts
    for table, expected_count in EXPECTED_COUNTS.items():
        path = f"{GOLD_PATH}/{table}"

        try:
            df = spark.read.parquet(path)
            actual_count = df.count()

            status = actual_count == expected_count

            print(
                f"{'PASS' if status else 'FAIL'} | "
                f"{table} | Expected: {expected_count} | "
                f"Actual: {actual_count}"
            )

            if not status:
                failures.append(f"{table}: record count mismatch")

            if actual_count == 0:
                failures.append(f"{table}: empty Gold table")

        except Exception as exc:
            print(f"FAIL | {table} | {str(exc)}")
            failures.append(f"{table}: unable to read Gold output")

    # 2. Validate successful transaction reconciliation
    try:
        silver_transactions = spark.read.parquet(
            f"{SILVER_PATH}/transactions"
        )

        gold_scheme = spark.read.parquet(
            f"{GOLD_PATH}/scheme_performance"
        )

        gold_investors = spark.read.parquet(
            f"{GOLD_PATH}/investor_summary"
        )

        silver_success = silver_transactions.filter(
            F.col("transaction_status") == "SUCCESS"
        )

        source_count = silver_success.count()
        source_amount = silver_success.agg(
            F.sum("amount").alias("total")
        ).first()["total"] or 0.0

        scheme_count = gold_scheme.agg(
            F.sum("successful_transactions").alias("total")

        ).first()["total"] or 0

        scheme_amount = gold_scheme.agg(
            F.sum("total_investment_amount").alias("total")
        ).first()["total"] or 0.0

        investor_count = gold_investors.agg(
            F.sum("successful_transactions").alias("total")
        ).first()["total"] or 0

        investor_amount = gold_investors.agg(
            F.sum("total_invested").alias("total")
        ).first()["total"] or 0.0

        checks = {
            "Scheme transaction count reconciliation":
                source_count == scheme_count,
            "Scheme investment amount reconciliation":
                abs(source_amount - scheme_amount) < 0.01,
            "Investor transaction count reconciliation":
                source_count == investor_count,
            "Investor investment amount reconciliation":
                abs(source_amount - investor_amount) < 0.01,
        }

        print("\nRECONCILIATION CHECKS")

        for name, passed in checks.items():
            print(f"{'PASS' if passed else 'FAIL'} | {name}")

            if not passed:
                failures.append(name)

    except Exception as exc:
        print(f"\nFAIL | Reconciliation | {str(exc)}")
        failures.append("Transaction reconciliation failed")

    # 3. Final result
    print("\n" + "=" * 60)

    if failures:
        print("MUTUAL FUNDS GOLD VALIDATION FAILED")
        for failure in failures:
            print(f"- {failure}")
        print("=" * 60)
        spark.stop()
        sys.exit(1)

    print("MUTUAL FUNDS GOLD VALIDATION PASSED")
    print("All record-count and reconciliation checks passed.")
    print("=" * 60)

    spark.stop()


if __name__ == "__main__":
    main()
