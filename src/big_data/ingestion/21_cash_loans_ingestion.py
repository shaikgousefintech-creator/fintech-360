from pyspark.sql import SparkSession
from pyspark.sql.types import (
    StructType, StructField, StringType,
    IntegerType, DoubleType, DateType
)

spark = (
    SparkSession.builder
    .appName("FINTECH360_CashLoans_Bronze_Ingestion")
    .getOrCreate()
)

spark.sparkContext.setLogLevel("WARN")

BASE_PATH = "/workspace/fintech-360/data"

RAW_PATH = f"{BASE_PATH}/raw/cash_loans"
BRONZE_PATH = f"{BASE_PATH}/big_data/bronze/cash_loans"

schemas = {
    "customers": StructType([
        StructField("customer_id", StringType(), True),
        StructField("customer_name", StringType(), True),
        StructField("age", IntegerType(), True),
        StructField("gender", StringType(), True),
        StructField("city", StringType(), True),
        StructField("registration_date", DateType(), True),
        StructField("customer_segment", StringType(), True),
    ]),

    "products": StructType([
        StructField("product_id", StringType(), True),
        StructField("product_name", StringType(), True),
        StructField("loan_type", StringType(), True),
        StructField("min_loan_amount", DoubleType(), True),
        StructField("max_loan_amount", DoubleType(), True),
        StructField("annual_interest_rate", DoubleType(), True),
        StructField("min_tenure_months", IntegerType(), True),
        StructField("max_tenure_months", IntegerType(), True),
        StructField("processing_fee_percentage", DoubleType(), True),
        StructField("launch_date", DateType(), True),
    ]),

    "applications": StructType([
        StructField("application_id", StringType(), True),
        StructField("customer_id", StringType(), True),
        StructField("product_id", StringType(), True),
        StructField("application_date", DateType(), True),
        StructField("requested_amount", DoubleType(), True),
        StructField("approved_amount", DoubleType(), True),
        StructField("credit_score", IntegerType(), True),
        StructField("employment_type", StringType(), True),
        StructField("monthly_income", DoubleType(), True),
        StructField("application_status", StringType(), True),
        StructField("rejection_reason", StringType(), True),
    ]),

    "disbursements": StructType([
        StructField("disbursement_id", StringType(), True),
        StructField("application_id", StringType(), True),
        StructField("disbursement_date", DateType(), True),
        StructField("disbursed_amount", DoubleType(), True),
        StructField("disbursement_status", StringType(), True),
        StructField("failure_reason", StringType(), True),
    ]),

    "repayments": StructType([
        StructField("repayment_id", StringType(), True),
        StructField("disbursement_id", StringType(), True),
        StructField("installment_number", IntegerType(), True),
        StructField("due_date", DateType(), True),
        StructField("payment_date", DateType(), True),
        StructField("principal_amount", DoubleType(), True),
        StructField("interest_amount", DoubleType(), True),
        StructField("total_due_amount", DoubleType(), True),
        StructField("amount_paid", DoubleType(), True),
        StructField("repayment_status", StringType(), True),
        StructField("late_days", IntegerType(), True),
    ]),
}

print("\n========== CASH LOANS BRONZE INGESTION STARTED ==========\n")

total_records = 0

for dataset, schema in schemas.items():

    input_file = f"{RAW_PATH}/cash_loan_{dataset}.csv"
    output_path = f"{BRONZE_PATH}/{dataset}"

    df = (
        spark.read
        .option("header", True)
        .option("dateFormat", "yyyy-MM-dd")
        .schema(schema)
        .csv(input_file)
    )

    record_count = df.count()

    (
        df.write
        .mode("overwrite")
        .parquet(output_path)
    )

    total_records += record_count

    print(
        f"SUCCESS | {dataset}: {record_count} records ingested"
    )

    print(f"OUTPUT: {output_path}")

print("\n========================================================")
print(f"TOTAL BRONZE RECORDS: {total_records}")
print("CASH LOANS BRONZE INGESTION COMPLETED")
print("========================================================\n")

spark.stop()
