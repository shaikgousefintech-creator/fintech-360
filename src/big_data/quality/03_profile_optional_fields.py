
from pyspark.sql import SparkSession
from pyspark.sql.functions import col, count, when

spark = (
    SparkSession.builder
    .appName("FINTECH360_UPI_Optional_Field_Profiling")
    .getOrCreate()
)

spark.sparkContext.setLogLevel("WARN")

file_path = (
    "/workspace/fintech-360/"
    "data/raw/upi/upi_transactions.csv"
)

df = (
    spark.read
    .option("header", "true")
    .option("inferSchema", "true")
    .csv(file_path)
)

print("\n========== OPTIONAL FIELD PROFILING ==========")

# 1. Failure reason analysis by transaction status
print("\n1. FAILURE REASON BY STATUS")

failure_profile = (
    df.groupBy("status")
    .agg(
        count("*").alias("total_records"),
        count(
            when(col("failure_reason").isNull(), 1)
        ).alias("null_failure_reasons"),
        count(
            when(col("failure_reason").isNotNull(), 1)
        ).alias("available_failure_reasons")
    )
    .orderBy("status")
)

failure_profile.show(truncate=False)

# 2. Merchant name analysis by transaction type
print("\n2. MERCHANT NAME BY TRANSACTION TYPE")

merchant_profile = (
    df.groupBy("transaction_type")
    .agg(
        count("*").alias("total_records"),
        count(
            when(col("merchant_name").isNull(), 1)
        ).alias("null_merchant_names"),
        count(
            when(col("merchant_name").isNotNull(), 1)
        ).alias("available_merchant_names")
    )
    .orderBy("transaction_type")
)

merchant_profile.show(truncate=False)

# 3. Status and merchant name relationship
print("\n3. MERCHANT NAME BY STATUS")

df.groupBy("status") \
    .agg(
        count("*").alias("total_records"),
        count(
            when(col("merchant_name").isNull(), 1)
        ).alias("null_merchant_names")
    ) \
    .orderBy("status") \
    .show(truncate=False)

print("\n========== PROFILING COMPLETED ==========")

spark.stop()
