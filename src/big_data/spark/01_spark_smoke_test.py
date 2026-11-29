from pyspark.sql import SparkSession
from pyspark.sql.functions import col, count

spark = (
    SparkSession.builder
    .appName("FINTECH360_UPI_Spark_Test")
    .getOrCreate()
)

spark.sparkContext.setLogLevel("WARN")

file_path = (
    "/workspace/fintech-360/"
    "data/raw/upi/upi_transactions.csv"
)

print("\n========== FINTECH 360 BIG DATA ==========")
print("UPI TRANSACTION PROCESSING USING APACHE SPARK")

df = (
    spark.read
    .option("header", "true")
    .option("inferSchema", "true")
    .csv(file_path)
)

print("\n--- DATA SCHEMA ---")
df.printSchema()

print("\n--- TOTAL TRANSACTIONS ---")
print(df.count())

print("\n--- TRANSACTION STATUS ANALYSIS ---")

status_summary = (
    df.groupBy("status")
    .agg(count("*").alias("transaction_count"))
    .orderBy(col("transaction_count").desc())
)

status_summary.show()

print("\n========== SPARK JOB COMPLETED ==========")

spark.stop()
