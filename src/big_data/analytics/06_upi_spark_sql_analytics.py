
from pyspark.sql import SparkSession


# ============================================================
# 1. CREATE SPARK SESSION
# ============================================================

spark = (
    SparkSession.builder
    .appName("FINTECH360_UPI_Spark_SQL_Analytics")
    .getOrCreate()
)

spark.sparkContext.setLogLevel("WARN")


# ============================================================
# 2. DEFINE INPUT PATH
# ============================================================

parquet_path = (
    "/workspace/fintech-360/"
    "data/big_data/parquet/upi_transactions"
)

print("\n========== FINTECH 360 UPI SPARK SQL ANALYTICS ==========")


# ============================================================
# 3. READ TRANSFORMED PARQUET DATA
# ============================================================

df = spark.read.parquet(parquet_path)

total_records = df.count()

print(f"\nTotal records loaded: {total_records}")


# ============================================================
# 4. REGISTER TEMPORARY SQL VIEW
# ============================================================

df.createOrReplaceTempView("upi_transactions")

print("\nTemporary SQL view created: upi_transactions")


# ============================================================
# 5. OVERALL TRANSACTION SUMMARY
# ============================================================

print("\n1. OVERALL TRANSACTION SUMMARY")

spark.sql("""
    SELECT
        COUNT(*) AS total_transactions,
        COUNT(DISTINCT transaction_id) AS unique_transactions,
        ROUND(SUM(amount), 2) AS total_transaction_value,
        ROUND(AVG(amount), 2) AS average_transaction_value
    FROM upi_transactions
""").show(truncate=False)


# ============================================================
# 6. TRANSACTION STATUS ANALYSIS
# Optimized to avoid an unpartitioned window operation
# ============================================================

print("\n2. TRANSACTION STATUS ANALYSIS")

spark.sql("""
    WITH status_counts AS (
        SELECT
            status,
            COUNT(*) AS transaction_count
        FROM upi_transactions
        GROUP BY status
    ),

    total_count AS (
        SELECT
            COUNT(*) AS total_transactions
        FROM upi_transactions
    )

    SELECT
        s.status,
        s.transaction_count,
        ROUND(
            s.transaction_count * 100.0 /
            t.total_transactions,
            2
        ) AS percentage
    FROM status_counts s
    CROSS JOIN total_count t
    ORDER BY s.transaction_count DESC
""").show(truncate=False)


# ============================================================
# 7. PAYMENT APPLICATION PERFORMANCE
# ============================================================

print("\n3. PAYMENT APP PERFORMANCE")

spark.sql("""
    SELECT
        payment_app,
        COUNT(*) AS total_transactions,
        ROUND(SUM(amount), 2) AS transaction_value,
        ROUND(AVG(amount), 2) AS average_transaction_value
    FROM upi_transactions
    GROUP BY payment_app
    ORDER BY total_transactions DESC
""").show(truncate=False)


# ============================================================
# 8. P2P VS P2M ANALYSIS
# ============================================================

print("\n4. P2P VS P2M ANALYSIS")

spark.sql("""
    SELECT
        transaction_type,
        COUNT(*) AS total_transactions,
        ROUND(SUM(amount), 2) AS total_transaction_value,
        ROUND(AVG(amount), 2) AS average_transaction_value
    FROM upi_transactions
    GROUP BY transaction_type
    ORDER BY total_transactions DESC
""").show(truncate=False)


# ============================================================
# 9. PAYER BANK ANALYSIS
# ============================================================

print("\n5. PAYER BANK ANALYSIS")

spark.sql("""
    SELECT
        payer_bank,
        COUNT(*) AS total_transactions,
        ROUND(SUM(amount), 2) AS total_transaction_value
    FROM upi_transactions
    GROUP BY payer_bank
    ORDER BY total_transactions DESC
""").show(truncate=False)


# ============================================================
# 10. DAILY TRANSACTION TREND
# ============================================================

print("\n6. DAILY TRANSACTION TREND")

spark.sql("""
    SELECT
        transaction_date,
        COUNT(*) AS total_transactions,
        ROUND(SUM(amount), 2) AS daily_transaction_value
    FROM upi_transactions
    GROUP BY transaction_date
    ORDER BY transaction_date
""").show(15, truncate=False)


# ============================================================
# 11. PAYMENT FAILURE ANALYSIS
# ============================================================

print("\n7. PAYMENT FAILURE ANALYSIS")

spark.sql("""
    SELECT
        payment_app,
        COUNT(*) AS total_transactions,
        SUM(
            CASE
                WHEN status = 'FAILED' THEN 1
                ELSE 0
            END
        ) AS failed_transactions,
        ROUND(
            SUM(
                CASE
                    WHEN status = 'FAILED' THEN 1
                    ELSE 0
                END
            ) * 100.0 / COUNT(*),
            2
        ) AS failure_rate_percentage
    FROM upi_transactions
    GROUP BY payment_app
    ORDER BY failure_rate_percentage DESC
""").show(truncate=False)


# ============================================================
# 12. COMPLETION
# ============================================================

print("\n========== SPARK SQL ANALYTICS COMPLETED ==========")

spark.stop()
