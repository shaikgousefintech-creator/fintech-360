from pyspark.sql import SparkSession
from pyspark.sql import functions as F

BASE_PATH = "/workspace/fintech-360/data/big_data"
SILVER_PATH = f"{BASE_PATH}/silver/cash_loans"
GOLD_PATH = f"{BASE_PATH}/gold/cash_loans"

spark = (
    SparkSession.builder
    .appName("FINTECH360_CashLoans_Gold_Validation")
    .getOrCreate()
)
spark.sparkContext.setLogLevel("WARN")

failures = 0


def read_parquet(base, dataset):
    return spark.read.parquet(f"{base}/{dataset}")


def total(df, column):
    value = df.agg(F.sum(F.col(column))).first()[0]
    return float(value or 0)


def check_equal(label, actual, expected):
    global failures
    passed = actual == expected
    print(f"{'PASS' if passed else 'FAIL'} | {label} | actual={actual}, expected={expected}")
    if not passed:
        failures += 1


def check_close(label, actual, expected, tolerance=0.01):
    global failures
    passed = abs(float(actual or 0) - float(expected or 0)) <= tolerance
    print(
        f"{'PASS' if passed else 'FAIL'} | {label} | "
        f"actual={actual}, expected={expected}, tolerance={tolerance}"
    )
    if not passed:
        failures += 1


def check_unique(df, dataset, key_columns):
    global failures
    null_condition = None
    for column in key_columns:
        condition = F.col(column).isNull()
        null_condition = condition if null_condition is None else null_condition | condition

    null_count = df.filter(null_condition).count()
    duplicate_count = (
        df.groupBy(*key_columns)
        .count()
        .filter(F.col("count") > 1)
        .count()
    )

    check_equal(f"{dataset} null key count", null_count, 0)
    check_equal(f"{dataset} duplicate key count", duplicate_count, 0)


print("\nCASH LOANS GOLD VALIDATION STARTED")

# Read Silver source datasets
customers = read_parquet(SILVER_PATH, "customers")
products = read_parquet(SILVER_PATH, "products")
applications = read_parquet(SILVER_PATH, "applications")
disbursements = read_parquet(SILVER_PATH, "disbursements")
repayments = read_parquet(SILVER_PATH, "repayments")

# Read Gold datasets
application_funnel = read_parquet(GOLD_PATH, "application_funnel")
customer_summary = read_parquet(GOLD_PATH, "customer_loan_summary")
disbursement_analytics = read_parquet(GOLD_PATH, "disbursement_analytics")
repayment_analytics = read_parquet(GOLD_PATH, "repayment_analytics")
product_performance = read_parquet(GOLD_PATH, "product_performance")
delinquency_analytics = read_parquet(GOLD_PATH, "delinquency_analytics")

# 1. Application funnel
print("\n1. APPLICATION FUNNEL")

check_equal(
    "Application count reconciliation",
    int(total(application_funnel, "application_count")),
    applications.count()
)
check_close(
    "Requested amount reconciliation",
    total(application_funnel, "total_requested_amount"),
    total(applications, "requested_amount")
)
check_close(
    "Approved amount reconciliation",
    total(application_funnel, "total_approved_amount"),
    total(applications, "approved_amount")
)

# 2. Customer loan summary
print("\n2. CUSTOMER LOAN SUMMARY")

check_equal("Customer summary row count", customer_summary.count(), customers.count())
check_unique(customer_summary, "Customer summary", ["customer_id"])

check_equal(
    "Customer application count reconciliation",
    int(total(customer_summary, "total_applications")),
    applications.count()
)

approved_applications = applications.filter(
    F.col("application_status") == "APPROVED"
).count()

check_equal(
    "Approved application count reconciliation",
    int(total(customer_summary, "approved_applications")),
    approved_applications
)

check_close(
    "Customer requested amount reconciliation",
    total(customer_summary, "total_requested_amount"),
    total(applications, "requested_amount")
)
check_close(
    "Customer approved amount reconciliation",
    total(customer_summary, "total_approved_amount"),
    total(applications, "approved_amount")
)

successful_disbursements = disbursements.filter(
    F.col("disbursement_status") == "SUCCESS"
)

check_equal(
    "Customer successful disbursement count reconciliation",
    int(total(customer_summary, "successful_disbursements")),
    successful_disbursements.count()
)
check_close(
    "Customer successful disbursement amount reconciliation",
    total(customer_summary, "total_disbursed_amount"),
    total(successful_disbursements, "disbursed_amount")
)

# 3. Disbursement analytics
print("\n3. DISBURSEMENT ANALYTICS")

check_equal(
    "Disbursement count reconciliation",
    int(total(disbursement_analytics, "disbursement_count")),
    disbursements.count()
)
check_close(
    "Disbursement amount reconciliation",
    total(disbursement_analytics, "total_disbursed_amount"),
    total(disbursements, "disbursed_amount")
)

# 4. Repayment analytics
print("\n4. REPAYMENT ANALYTICS")

check_equal(
    "Repayment count reconciliation",
    int(total(repayment_analytics, "repayment_count")),
    repayments.count()
)
check_close(
    "Total due amount reconciliation",
    total(repayment_analytics, "total_due_amount"),
    total(repayments, "total_due_amount")
)
check_close(
    "Total amount paid reconciliation",
    total(repayment_analytics, "total_amount_paid"),
    total(repayments, "amount_paid")
)

expected_outstanding = repayments.withColumn(
    "outstanding",
    F.when(
        F.col("amount_paid") < F.col("total_due_amount"),
        F.col("total_due_amount") - F.col("amount_paid")
    ).otherwise(0)
)

check_close(
    "Outstanding amount reconciliation",
    total(repayment_analytics, "outstanding_amount"),
    total(expected_outstanding, "outstanding")
)

# 5. Product performance
print("\n5. PRODUCT PERFORMANCE")

check_equal("Product performance row count", product_performance.count(), products.count())
check_unique(product_performance, "Product performance", ["product_id"])

check_equal(
    "Product application count reconciliation",
    int(total(product_performance, "application_count")),
    applications.count()
)
check_equal(
    "Product approved application count reconciliation",
    int(total(product_performance, "approved_application_count")),
    approved_applications
)
check_close(
    "Product requested amount reconciliation",
    total(product_performance, "requested_amount"),
    total(applications, "requested_amount")
)
check_close(
    "Product approved amount reconciliation",
    total(product_performance, "approved_amount"),
    total(applications, "approved_amount")
)
check_equal(
    "Product successful disbursement count reconciliation",
    int(total(product_performance, "successful_disbursement_count")),
    successful_disbursements.count()
)
check_close(
    "Product successful disbursement amount reconciliation",
    total(product_performance, "disbursed_amount"),
    total(successful_disbursements, "disbursed_amount")
)

# 6. Delinquency analytics
print("\n6. DELINQUENCY ANALYTICS")

expected_delinquency = repayments.withColumn(
    "overdue_amount",
    F.when(
        (F.col("late_days") > 0) &
        (F.col("amount_paid") < F.col("total_due_amount")),
        F.col("total_due_amount") - F.col("amount_paid")
    ).otherwise(0)
)

check_equal(
    "Delinquency repayment count reconciliation",
    int(total(delinquency_analytics, "repayment_count")),
    repayments.count()
)
check_unique(delinquency_analytics, "Delinquency analytics", ["repayment_status"])

check_close(
    "Total overdue amount reconciliation",
    total(delinquency_analytics, "total_overdue_amount"),
    total(expected_delinquency, "overdue_amount")
)

expected_late_count = repayments.filter(F.col("late_days") > 0).count()

check_equal(
    "Late repayment count reconciliation",
    int(total(delinquency_analytics, "late_repayment_count")),
    expected_late_count
)

print("\n" + "=" * 60)
print(f"TOTAL VALIDATION FAILURES: {failures}")

if failures == 0:
    print("CASH LOANS GOLD VALIDATION PASSED")
else:
    print("CASH LOANS GOLD VALIDATION FAILED")

print("=" * 60)

spark.stop()

if failures > 0:
    raise SystemExit(1)
