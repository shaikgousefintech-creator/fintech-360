from pyspark.sql import SparkSession
from pyspark.sql import functions as F

BASE_PATH = "/workspace/fintech-360/data/big_data"
SILVER_PATH = f"{BASE_PATH}/silver/cash_loans"
GOLD_PATH = f"{BASE_PATH}/gold/cash_loans"

spark = (
    SparkSession.builder
    .appName("FINTECH360_CashLoans_Gold")
    .getOrCreate()
)

spark.sparkContext.setLogLevel("WARN")


def read_silver(dataset):
    return spark.read.parquet(f"{SILVER_PATH}/{dataset}")


def write_gold(df, dataset):
    output = f"{GOLD_PATH}/{dataset}"
    df.write.mode("overwrite").parquet(output)
    count = spark.read.parquet(output).count()
    print(f"{dataset}: {count:,} records written")
    return count


customers = read_silver("customers")
products = read_silver("products")
applications = read_silver("applications")
disbursements = read_silver("disbursements")
repayments = read_silver("repayments")

print("\nBuilding Cash Loans Gold analytics...")

# 1. Application funnel by date, product and status
application_funnel = (
    applications
    .groupBy(
        "application_date",
        "product_id",
        "application_status"
    )
    .agg(
        F.countDistinct("application_id").alias("application_count"),
        F.sum("requested_amount").alias("total_requested_amount"),
        F.sum("approved_amount").alias("total_approved_amount"),
        F.avg("credit_score").alias("average_credit_score")
    )
)

write_gold(application_funnel, "application_funnel")

# 2. Customer-level loan portfolio summary
customer_applications = (
    applications
    .groupBy("customer_id")
    .agg(
        F.countDistinct("application_id").alias("total_applications"),
        F.sum(
            F.when(F.col("application_status") == "APPROVED", 1)
            .otherwise(0)
        ).alias("approved_applications"),
        F.sum("requested_amount").alias("total_requested_amount"),
        F.sum("approved_amount").alias("total_approved_amount")
    )
)

customer_disbursements = (
    disbursements
    .filter(F.col("disbursement_status") == "SUCCESS")
    .join(
        applications.select("application_id", "customer_id"),
        "application_id",
        "inner"
    )
    .groupBy("customer_id")
    .agg(
        F.countDistinct("disbursement_id").alias("successful_disbursements"),
        F.sum("disbursed_amount").alias("total_disbursed_amount")
    )
)

customer_loan_summary = (
    customers
    .join(customer_applications, "customer_id", "left")
    .join(customer_disbursements, "customer_id", "left")
    .fillna(0)
)

write_gold(customer_loan_summary, "customer_loan_summary")

# 3. Disbursement analytics
disbursement_analytics = (
    disbursements
    .groupBy("disbursement_date", "disbursement_status")
    .agg(
        F.countDistinct("disbursement_id").alias("disbursement_count"),
        F.sum("disbursed_amount").alias("total_disbursed_amount"),
        F.avg("disbursed_amount").alias("average_disbursed_amount")
    )
)

write_gold(disbursement_analytics, "disbursement_analytics")

# 4. Repayment and collection analytics
repayment_analytics = (
    repayments
    .groupBy("due_date", "repayment_status")
    .agg(
        F.countDistinct("repayment_id").alias("repayment_count"),
        F.sum("total_due_amount").alias("total_due_amount"),
        F.sum("amount_paid").alias("total_amount_paid"),
        F.sum(
            F.when(
                F.col("amount_paid") < F.col("total_due_amount"),
                F.col("total_due_amount") - F.col("amount_paid")
            ).otherwise(0)
        ).alias("outstanding_amount"),
        F.avg("late_days").alias("average_late_days")
    )
)

write_gold(repayment_analytics, "repayment_analytics")

# 5. Product performance
product_applications = (
    applications
    .groupBy("product_id")
    .agg(
        F.countDistinct("application_id").alias("application_count"),
        F.sum(
            F.when(F.col("application_status") == "APPROVED", 1)
            .otherwise(0)
        ).alias("approved_application_count"),
        F.sum("requested_amount").alias("requested_amount"),
        F.sum("approved_amount").alias("approved_amount")
    )
)

product_disbursements = (
    disbursements
    .filter(F.col("disbursement_status") == "SUCCESS")
    .join(
        applications.select("application_id", "product_id"),
        "application_id",
        "inner"
    )
    .groupBy("product_id")
    .agg(
        F.countDistinct("disbursement_id").alias("successful_disbursement_count"),
        F.sum("disbursed_amount").alias("disbursed_amount")
    )
)

product_performance = (
    products
    .join(product_applications, "product_id", "left")
    .join(product_disbursements, "product_id", "left")
    .fillna(0)
)

write_gold(product_performance, "product_performance")

# 6. Delinquency and repayment risk
delinquency_analytics = (
    repayments
    .withColumn(
        "overdue_amount",
        F.when(
            (F.col("late_days") > 0) &
            (F.col("amount_paid") < F.col("total_due_amount")),
            F.col("total_due_amount") - F.col("amount_paid")
        ).otherwise(0)
    )
    .groupBy("repayment_status")
    .agg(
        F.countDistinct("repayment_id").alias("repayment_count"),
        F.sum("overdue_amount").alias("total_overdue_amount"),
        F.sum(
            F.when(F.col("late_days") > 0, 1).otherwise(0)
        ).alias("late_repayment_count"),
        F.avg("late_days").alias("average_late_days"),
        F.max("late_days").alias("maximum_late_days")
    )
)

write_gold(delinquency_analytics, "delinquency_analytics")

print("\nCASH LOANS GOLD LAYER BUILD COMPLETED")

spark.stop()
