from pyspark.sql import SparkSession
from pyspark.sql import functions as F
from functools import reduce

spark = (
    SparkSession.builder
    .appName("FINTECH360_CashLoans_Silver_Transformation")
    .getOrCreate()
)

spark.sparkContext.setLogLevel("WARN")

BASE = "/workspace/fintech-360/data/big_data"
BRONZE = f"{BASE}/bronze/cash_loans"
SILVER = f"{BASE}/silver/cash_loans"
QUARANTINE = f"{BASE}/quarantine/cash_loans"

print("\n========== CASH LOANS SILVER TRANSFORMATION ==========\n")


def clean_strings(df):
    for column, dtype in df.dtypes:
        if dtype == "string":
            df = df.withColumn(
                column,
                F.when(
                    F.trim(F.col(column)) == "",
                    F.lit(None)
                ).otherwise(F.trim(F.col(column)))
            )
    return df


def transform_dataset(name, primary_key, conditions):
    df = spark.read.parquet(f"{BRONZE}/{name}")
    df = clean_strings(df)

    # Normalize categorical text fields.
    for column in [
        "gender", "city", "customer_segment", "loan_type",
        "employment_type", "application_status",
        "rejection_reason", "disbursement_status",
        "failure_reason", "repayment_status"
    ]:
        if column in df.columns:
            df = df.withColumn(
                column,
                F.when(
                    F.col(column).isNotNull(),
                    F.upper(F.col(column))
                ).otherwise(F.lit(None))
            )

    duplicate_keys = (
        df.groupBy(primary_key)
        .count()
        .filter(F.col("count") > 1)
        .select(primary_key)
    )

    df = df.join(
        duplicate_keys.withColumn("_duplicate_key", F.lit(True)),
        primary_key,
        "left"
    )

    checks = [
        F.when(
            F.col(primary_key).isNull(),
            F.lit(f"NULL_{primary_key.upper()}")
        )
    ]

    for condition, reason in conditions:
        checks.append(
            F.when(~condition, F.lit(reason))
        )

    checks.append(
        F.when(
            F.col("_duplicate_key").isNotNull(),
            F.lit("DUPLICATE_PRIMARY_KEY")
        )
    )

    df = df.withColumn(
        "reject_reason",
        F.concat_ws("|", *checks)
    )

    valid = df.filter(F.col("reject_reason") == "").drop(
        "reject_reason", "_duplicate_key"
    )

    rejected = (
        df.filter(F.col("reject_reason") != "")
        .drop("_duplicate_key")
    )

    valid.write.mode("overwrite").parquet(
        f"{SILVER}/{name}"
    )

    rejected.write.mode("overwrite").parquet(
        f"{QUARANTINE}/{name}"
    )

    valid_count = valid.count()
    rejected_count = rejected.count()

    print(
        f"{name}: Silver={valid_count} | "
        f"Quarantine={rejected_count} | "
        f"Source={valid_count + rejected_count}"
    )

    return valid


# 1. CUSTOMERS
customers = transform_dataset(
    "customers",
    "customer_id",
    [
        (F.col("customer_name").isNotNull(), "NULL_CUSTOMER_NAME"),
        (F.col("age") > 0, "INVALID_AGE"),
        (F.col("registration_date").isNotNull(), "NULL_REGISTRATION_DATE"),
    ]
)

# 2. PRODUCTS
products = transform_dataset(
    "products",
    "product_id",
    [
        (F.col("product_name").isNotNull(), "NULL_PRODUCT_NAME"),
        (F.col("min_loan_amount") > 0, "INVALID_MIN_LOAN_AMOUNT"),
        (
            F.col("max_loan_amount") >= F.col("min_loan_amount"),
            "INVALID_LOAN_AMOUNT_RANGE"
        ),
        (F.col("annual_interest_rate") >= 0, "INVALID_INTEREST_RATE"),
        (
            F.col("min_tenure_months") > 0,
            "INVALID_MIN_TENURE"
        ),
        (
            F.col("max_tenure_months") >= F.col("min_tenure_months"),
            "INVALID_TENURE_RANGE"
        ),
        (F.col("processing_fee_percentage") >= 0, "INVALID_PROCESSING_FEE"),
        (F.col("launch_date").isNotNull(), "NULL_LAUNCH_DATE"),
    ]
)

# 3. APPLICATIONS
applications = transform_dataset(
    "applications",
    "application_id",
    [
        (F.col("customer_id").isNotNull(), "NULL_CUSTOMER_ID"),
        (F.col("product_id").isNotNull(), "NULL_PRODUCT_ID"),
        (F.col("application_date").isNotNull(), "NULL_APPLICATION_DATE"),
        (F.col("requested_amount") > 0, "INVALID_REQUESTED_AMOUNT"),
        (
            F.col("approved_amount").isNull()
            | (F.col("approved_amount") >= 0),
            "INVALID_APPROVED_AMOUNT"
        ),
        (F.col("monthly_income") >= 0, "INVALID_MONTHLY_INCOME"),
    ]
)

# 4. DISBURSEMENTS
disbursements = transform_dataset(
    "disbursements",
    "disbursement_id",
    [
        (F.col("application_id").isNotNull(), "NULL_APPLICATION_ID"),
        (F.col("disbursement_date").isNotNull(), "NULL_DISBURSEMENT_DATE"),
        (F.col("disbursed_amount") > 0, "INVALID_DISBURSED_AMOUNT"),
        (F.col("disbursement_status").isNotNull(), "NULL_DISBURSEMENT_STATUS"),
    ]
)

# 5. REPAYMENTS
repayments = transform_dataset(
    "repayments",
    "repayment_id",
    [
        (F.col("disbursement_id").isNotNull(), "NULL_DISBURSEMENT_ID"),
        (F.col("installment_number") > 0, "INVALID_INSTALLMENT_NUMBER"),
        (F.col("due_date").isNotNull(), "NULL_DUE_DATE"),
        (F.col("principal_amount") >= 0, "INVALID_PRINCIPAL_AMOUNT"),
        (F.col("interest_amount") >= 0, "INVALID_INTEREST_AMOUNT"),
        (F.col("total_due_amount") >= 0, "INVALID_TOTAL_DUE"),
        (F.col("amount_paid") >= 0, "INVALID_AMOUNT_PAID"),
        (
            F.col("late_days").isNull() | (F.col("late_days") >= 0),
            "INVALID_LATE_DAYS"
        ),
    ]
)

print("\n========== REFERENTIAL INTEGRITY CHECKS ==========\n")


def quarantine_orphans(dataset, df, reference_df, reference_key, foreign_key):
    reference_ids = reference_df.select(
        F.col(reference_key).alias("_reference_id")
    ).dropDuplicates()

    checked = df.join(
        reference_ids,
        F.col(foreign_key) == F.col("_reference_id"),
        "left"
    )

    valid = checked.filter(
        F.col("_reference_id").isNotNull()
    ).drop("_reference_id")

    rejected = (
        checked.filter(F.col("_reference_id").isNull())
        .drop("_reference_id")
        .withColumn(
            "reject_reason",
            F.lit(f"INVALID_REFERENCE_{foreign_key.upper()}")
        )
    )

    valid.write.mode("overwrite").parquet(
        f"{SILVER}/{dataset}"
    )

    rejected.write.mode("append").parquet(
        f"{QUARANTINE}/{dataset}"
    )

    print(
        f"{dataset}: valid references={valid.count()} | "
        f"orphan records={rejected.count()}"
    )

    return valid


applications = quarantine_orphans(
    "applications", applications,
    customers, "customer_id", "customer_id"
)

# Product references are checked after customer references.
applications = quarantine_orphans(
    "applications", applications,
    products, "product_id", "product_id"
)

disbursements = quarantine_orphans(
    "disbursements", disbursements,
    applications, "application_id", "application_id"
)

repayments = quarantine_orphans(
    "repayments", repayments,
    disbursements, "disbursement_id", "disbursement_id"
)

print("\n========== CASH LOANS SILVER SUMMARY ==========\n")

total_silver = 0
total_quarantine = 0

for name in [
    "customers", "products", "applications",
    "disbursements", "repayments"
]:
    silver_count = spark.read.parquet(
        f"{SILVER}/{name}"
    ).count()

    quarantine_count = spark.read.parquet(
        f"{QUARANTINE}/{name}"
    ).count()

    total_silver += silver_count
    total_quarantine += quarantine_count

    print(
        f"{name}: Silver={silver_count} | "
        f"Quarantine={quarantine_count}"
    )

print("\n-----------------------------------------------")
print(f"TOTAL SILVER RECORDS: {total_silver}")
print(f"TOTAL QUARANTINE RECORDS: {total_quarantine}")
print(f"TOTAL PROCESSED: {total_silver + total_quarantine}")
print("CASH LOANS SILVER TRANSFORMATION COMPLETED")
print("-----------------------------------------------\n")

spark.stop()
