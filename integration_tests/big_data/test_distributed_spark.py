from pyspark.sql import SparkSession

spark = (
    SparkSession.builder
    .appName("FINTECH360-Distributed-Execution-Test")
    .master("spark://spark-master:7077")
    .getOrCreate()
)

sc = spark.sparkContext

print("\n========== SPARK CLUSTER DETAILS ==========")
print("Master:", sc.master)
print("Application ID:", sc.applicationId)

assert sc.master == "spark://spark-master:7077", (
    f"Expected cluster master, got {sc.master}"
)

def identify_partition(partition_id, records):
    values = list(records)
    yield {
        "partition_id": partition_id,
        "record_count": len(values),
        "executor_host": __import__("socket").gethostname()
    }

rdd = sc.parallelize(range(100), 4)

results = rdd.mapPartitionsWithIndex(
    identify_partition
).collect()

print("\n========== DISTRIBUTED TASK RESULTS ==========")

for result in results:
    print(result)

total_records = sum(
    result["record_count"] for result in results
)

assert total_records == 100
assert len(results) == 4

print("\nPASS: Spark cluster job completed.")
print("PASS: All 100 records processed across 4 partitions.")

spark.stop()
