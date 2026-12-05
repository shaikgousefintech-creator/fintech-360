
from pyspark.sql import SparkSession
from pyspark.sql.functions import (
    col,
    trim,
    upper,
    to_timestamp,
    to_date,
    hour,
    month,
    dayofmonth,
    year
)
from pyspark.sql.types import DecimalType

spark = (
    SparkSession.builder
    .appName("FINTECH360_UPI_Data_Transformation")
    .getOrCreate()
)

spark.sparkContext.setLogLevel("WARN")

input_path = (
    "/workspace/fintech-360/"
    "data/raw/upi/upi_transactions.csv"
)

output_path = (
    "/workspace/fintech-360/"
    "data/big_data/parquet/upi_transactions"
)

print("\n========== UPI DATA TRANSFORMATION ==========")

# 1. Read raw CSV data
df = (
    spark.read
    .option("header", "true")
    .option("inferSchema", "true")
    .csv(input_path)
)

print(f"\nRaw record count: {df.count()}")

# 2. Standardize text columns
df = (
    df
    .withColumn("transaction_type", upper(trim(col("transaction_type"))))
    .withColumn("status", upper(trim(col("status"))))
    .withColumn("currency", upper(trim(col("currency"))))
    .withColumn("payer_bank", upper(trim(col("payer_bank"))))
    .withColumn("payee_bank", upper(trim(col("payee_bank"))))
    .withColumn("transaction_id", trim(col("transaction_id")))
    .withColumn("payer_id", trim(col("payer_id")))
    .withColumn("payee_id", trim(col("payee_id")))
    .withColumn("payment_app", trim(col("payment_app")))
    .withColumn("merchant_name", trim(col("merchant_name")))
    .withColumn("failure_reason", trim(col("failure_reason")))
)

# 3. Convert amount to fixed-precision decimal
df = df.withColumn(
    "amount",
    col("amount").cast(DecimalType(18, 2))
)

# 4. Parse transaction timestamp
df = df.withColumn(
    "transaction_timestamp",
    to_timestamp(
        col("transaction_timestamp"),
        "yyyy-MM-dd HH:mm:ss.SSSSSS"
    )
)

# 5. Create analytical date and time columns
df = (
    df
    .withColumn(
        "transaction_date",
        to_date(col("transaction_timestamp"))
    )
    .withColumn(
        "transaction_hour",
        hour(col("transaction_timestamp"))
    )
    .withColumn(
        "transaction_day",
        dayofmonth(col("transaction_timestamp"))
    )
    .withColumn(
        "transaction_month",
        month(col("transaction_timestamp"))
    )
    .withColumn(
        "transaction_year",
        year(col("transaction_timestamp"))
    )
)

print("\n--- TRANSFORMED SCHEMA ---")
df.printSchema()

print("\n--- TRANSFORMED SAMPLE RECORDS ---")
df.show(5, truncate=False)

# 6. Verify record count
transformed_count = df.count()

print("\n--- RECORD COUNT VALIDATION ---")
print(f"Raw records: {df.count()}")
print(f"Transformed records: {transformed_count}")

if transformed_count != 10000:
    raise ValueError("Record count mismatch after transformation")

# 7. Write transformed data in Parquet format
(
    df.write
    .mode("overwrite")
    .parquet(output_path)
)

print("\n--- PARQUET OUTPUT ---")
print(f"Output location: {output_path}")

# 8. Read Parquet back to verify output
parquet_df = spark.read.parquet(output_path)

parquet_count = parquet_df.count()

print(f"Records written to Parquet: {parquet_count}")

if parquet_count != transformed_count:
    raise ValueError("Parquet record count verification failed")

print("\n========== TRANSFORMATION COMPLETED ==========")

spark.stop()
