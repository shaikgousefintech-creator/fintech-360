
from pyspark.sql import SparkSession
from pyspark.sql.functions import (
    col,
    count,
    trim,
    when,
    sum as spark_sum
)

spark = (
    SparkSession.builder
    .appName("FINTECH360_UPI_Data_Quality_Inspection")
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

print("\n========== UPI DATA QUALITY INSPECTION ==========")

# 1. Total records
print("\n1. TOTAL RECORDS")
print(f"Total records: {df.count()}")

# 2. Inspect exact status values
print("\n2. RAW STATUS VALUES")

raw_statuses = (
    df.groupBy("status")
    .count()
    .orderBy(col("count").desc())
    .collect()
)

for row in raw_statuses:
    print(f"Status: {repr(row['status'])} | Count: {row['count']}")

# 3. Check whitespace-normalized status values
print("\n3. TRIMMED STATUS VALUES")

df_trimmed = df.withColumn(
    "status",
    trim(col("status"))
)

df_trimmed.groupBy("status") \
    .count() \
    .orderBy(col("count").desc()) \
    .show()

# 4. Null value analysis
print("\n4. NULL VALUE ANALYSIS")

null_counts = df.select([
    spark_sum(
        when(col(column).isNull(), 1).otherwise(0)
    ).alias(column)
    for column in df.columns
])

null_counts.show(truncate=False)

# 5. Duplicate transaction ID check
print("\n5. DUPLICATE TRANSACTION ID CHECK")

duplicate_count = (
    df.groupBy("transaction_id")
    .count()
    .filter(col("count") > 1)
    .count()
)

print(f"Duplicate transaction IDs: {duplicate_count}")

# 6. Invalid amount check
print("\n6. INVALID AMOUNT CHECK")

invalid_amounts = df.filter(
    col("amount").isNull() | (col("amount") <= 0)
).count()

print(f"Null or non-positive amounts: {invalid_amounts}")

print("\n========== INSPECTION COMPLETED ==========")

spark.stop()
