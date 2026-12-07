from pyspark.sql import SparkSession
from pyspark.sql import functions as F

BASE_PATH = "/workspace/fintech-360/data/big_data"
BRONZE_PATH = f"{BASE_PATH}/bronze/cash_loans"
SILVER_PATH = f"{BASE_PATH}/silver/cash_loans"
QUARANTINE_PATH = f"{BASE_PATH}/quarantine/cash_loans"

DATASETS = {
    "customers": ("customer_id",),
    "products": ("product_id",),
    "applications": ("application_id",),
    "disbursements": ("disbursement_id",),
    "repayments": ("repayment_id",),
}


def main():
    spark = (
        SparkSession.builder
        .appName("CashLoansSilverValidation")
        .getOrCreate()
    )

    print("\n========== CASH LOANS SILVER VALIDATION ==========\n")

    total_bronze = 0
    total_silver = 0
    total_quarantine = 0
    failures = []

    silver_frames = {}

    for dataset, keys in DATASETS.items():
        bronze = spark.read.parquet(f"{BRONZE_PATH}/{dataset}")
        silver = spark.read.parquet(f"{SILVER_PATH}/{dataset}")
        quarantine = spark.read.parquet(f"{QUARANTINE_PATH}/{dataset}")

        bronze_count = bronze.count()
        silver_count = silver.count()
        quarantine_count = quarantine.count()

        total_bronze += bronze_count
        total_silver += silver_count
        total_quarantine += quarantine_count

        print(
            f"{dataset}: Bronze={bronze_count} | "
            f"Silver={silver_count} | Quarantine={quarantine_count}"
        )

        if bronze_count != silver_count + quarantine_count:
            failures.append(f"{dataset}: record reconciliation failed")

        for key in keys:
            null_count = silver.filter(F.col(key).isNull()).count()
            duplicate_count = (
                silver.groupBy(key)
                .count()
                .filter(F.col("count") > 1)
                .count()
            )

            print(
                f"  {key}: nulls={null_count} | "
                f"duplicate groups={duplicate_count}"
            )

            if null_count > 0:
                failures.append(f"{dataset}: null {key}")

            if duplicate_count > 0:
                failures.append(f"{dataset}: duplicate {key}")

        silver_frames[dataset] = silver

    print("\n========== REFERENTIAL INTEGRITY VALIDATION ==========\n")

    reference_checks = [
        ("applications.customer_id", "applications", "customer_id",
         "customers", "customer_id"),
        ("applications.product_id", "applications", "product_id",
         "products", "product_id"),
        ("disbursements.application_id", "disbursements", "application_id",
         "applications", "application_id"),
        ("repayments.disbursement_id", "repayments", "disbursement_id",
         "disbursements", "disbursement_id"),
    ]

    for label, child_name, child_key, parent_name, parent_key in reference_checks:
        child = silver_frames[child_name]
        parent = silver_frames[parent_name].select(parent_key).distinct()

        orphans = (
            child.alias("child")
            .join(
                parent.alias("parent"),
                F.col(f"child.{child_key}") == F.col(f"parent.{parent_key}"),
                "left_anti",
            )
        )

        orphan_count = orphans.count()
        print(f"{label}: orphan records={orphan_count}")

        if orphan_count > 0:
            failures.append(f"{label}: orphan records found")

    print("\n========== BUSINESS RULE VALIDATION ==========\n")

    business_checks = {
        "customers": [
            ("age", F.col("age") > 0),
        ],
        "products": [
            ("min_loan_amount", F.col("min_loan_amount") > 0),
            ("max_loan_amount", F.col("max_loan_amount") >= F.col("min_loan_amount")),
            ("annual_interest_rate", F.col("annual_interest_rate") >= 0),
        ],
        "applications": [
            ("requested_amount", F.col("requested_amount") > 0),
            ("approved_amount", F.col("approved_amount").isNull() |
             (F.col("approved_amount") >= 0)),
            ("credit_score", F.col("credit_score").between(300, 900)),
            ("monthly_income", F.col("monthly_income").isNotNull() & F.when(F.col("employment_type") == "UNEMPLOYED", F.col("monthly_income") >= 0).otherwise(F.col("monthly_income") > 0)),
        ],
        "disbursements": [
            ("disbursed_amount", F.col("disbursed_amount") > 0),
        ],
        "repayments": [
            ("principal_amount", F.col("principal_amount") >= 0),
            ("interest_amount", F.col("interest_amount") >= 0),
            ("total_due_amount", F.col("total_due_amount") > 0),
            ("amount_paid", F.col("amount_paid") >= 0),
            ("late_days", F.col("late_days").isNull() | (F.col("late_days") >= 0)),
        ],
    }

    for dataset, checks in business_checks.items():
        df = silver_frames[dataset]

        for column, condition in checks:
            invalid_count = df.filter(~condition).count()
            print(f"{dataset}.{column}: invalid records={invalid_count}")

            if invalid_count > 0:
                failures.append(f"{dataset}.{column}: business rule failed")

    print("\n========== FINAL RECONCILIATION ==========\n")
    print(f"Total Bronze records:     {total_bronze}")
    print(f"Total Silver records:     {total_silver}")
    print(f"Total Quarantine records: {total_quarantine}")
    print(f"Total processed records:  {total_silver + total_quarantine}")

    if total_bronze != total_silver + total_quarantine:
        failures.append("Overall record reconciliation failed")

    if failures:
        print("\nCASH LOANS SILVER VALIDATION FAILED")
        for failure in failures:
            print(f"FAIL: {failure}")
        spark.stop()
        raise RuntimeError("Cash Loans Silver validation failed")

    print("\nCASH LOANS SILVER VALIDATION PASSED")
    spark.stop()


if __name__ == "__main__":
    main()
