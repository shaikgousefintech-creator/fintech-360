
from pyspark.sql import SparkSession
from pyspark.sql.functions import (
    col,
    count,
    sum as spark_sum,
    avg,
    round as spark_round,
    when,
    max as spark_max
)


# ============================================================
# 1. CREATE SPARK SESSION
# ============================================================

spark = (
    SparkSession.builder
    .appName("FINTECH360_UPI_Curated_Analytics")
    .getOrCreate()
)

spark.sparkContext.setLogLevel("WARN")


# ============================================================
# 2. DEFINE INPUT AND OUTPUT PATHS
# ============================================================

input_path = (
    "/workspace/fintech-360/"
    "data/big_data/parquet/upi_transactions"
)

output_base_path = (
    "/workspace/fintech-360/"
    "data/big_data/curated"
)


print("\n========== FINTECH 360 UPI CURATED ANALYTICS ==========")


try:

    # ========================================================
    # 3. READ PROCESSED PARQUET DATA
    # ========================================================

    df = spark.read.parquet(input_path)

    total_records = df.count()

    print(f"\nInput records loaded: {total_records}")

    df.createOrReplaceTempView("upi_transactions")


    # ========================================================
    # 4. DAILY TRANSACTION SUMMARY
    # ========================================================

    print("\n1. BUILDING DAILY TRANSACTION SUMMARY")

    daily_summary = spark.sql("""
        SELECT
            transaction_date,
            COUNT(*) AS total_transactions,

            SUM(
                CASE WHEN status = 'SUCCESS'
                THEN 1 ELSE 0 END
            ) AS successful_transactions,

            SUM(
                CASE WHEN status = 'FAILED'
                THEN 1 ELSE 0 END
            ) AS failed_transactions,

            SUM(
                CASE WHEN status = 'PENDING'
                THEN 1 ELSE 0 END
            ) AS pending_transactions,

            ROUND(SUM(amount), 2) AS total_transaction_value,

            ROUND(AVG(amount), 2) AS average_transaction_value

        FROM upi_transactions

        GROUP BY transaction_date

        ORDER BY transaction_date
    """)

    daily_summary.write.mode("overwrite").parquet(
        f"{output_base_path}/upi_daily_summary"
    )

    print(f"Daily summary records: {daily_summary.count()}")


    # ========================================================
    # 5. PAYMENT APP SUMMARY
    # ========================================================

    print("\n2. BUILDING PAYMENT APP SUMMARY")

    app_summary = spark.sql("""
        SELECT
            payment_app,

            COUNT(*) AS total_transactions,

            ROUND(SUM(amount), 2) AS total_transaction_value,

            ROUND(AVG(amount), 2) AS average_transaction_value,

            SUM(
                CASE WHEN status = 'SUCCESS'
                THEN 1 ELSE 0 END
            ) AS successful_transactions,

            SUM(
                CASE WHEN status = 'FAILED'
                THEN 1 ELSE 0 END
            ) AS failed_transactions,

            ROUND(
                SUM(
                    CASE WHEN status = 'FAILED'
                    THEN 1 ELSE 0 END
                ) * 100.0 / COUNT(*),
                2
            ) AS failure_rate_percentage

        FROM upi_transactions

        GROUP BY payment_app

        ORDER BY total_transactions DESC
    """)

    app_summary.write.mode("overwrite").parquet(
        f"{output_base_path}/upi_payment_app_summary"
    )

    print(f"Payment app summary records: {app_summary.count()}")


    # ========================================================
    # 6. PAYMENT FAILURE ANALYSIS
    # ========================================================

    print("\n3. BUILDING PAYMENT FAILURE ANALYSIS")

    failure_summary = spark.sql("""
        SELECT
            payment_app,
            failure_reason,

            COUNT(*) AS failed_transactions,

            ROUND(SUM(amount), 2) AS failed_transaction_value,

            ROUND(AVG(amount), 2) AS average_failed_transaction_value

        FROM upi_transactions

        WHERE status = 'FAILED'

        GROUP BY payment_app, failure_reason

        ORDER BY failed_transactions DESC
    """)

    failure_summary.write.mode("overwrite").parquet(
        f"{output_base_path}/upi_failure_analysis"
    )

    print(f"Failure analysis records: {failure_summary.count()}")


    # ========================================================
    # 7. BANK-WISE TRANSACTION SUMMARY
    # ========================================================

    print("\n4. BUILDING BANK-WISE TRANSACTION SUMMARY")

    bank_summary = spark.sql("""
        SELECT
            payer_bank,

            COUNT(*) AS total_transactions,

            ROUND(SUM(amount), 2) AS total_transaction_value,

            ROUND(AVG(amount), 2) AS average_transaction_value,

            SUM(
                CASE WHEN status = 'SUCCESS'
                THEN 1 ELSE 0 END
            ) AS successful_transactions,

            SUM(
                CASE WHEN status = 'FAILED'
                THEN 1 ELSE 0 END
            ) AS failed_transactions,

            ROUND(
                SUM(
                    CASE WHEN status = 'FAILED'
                    THEN 1 ELSE 0 END
                ) * 100.0 / COUNT(*),
                2
            ) AS failure_rate_percentage

        FROM upi_transactions

        GROUP BY payer_bank

        ORDER BY total_transactions DESC
    """)

    bank_summary.write.mode("overwrite").parquet(
        f"{output_base_path}/upi_bank_summary"
    )

    print(f"Bank summary records: {bank_summary.count()}")


    # ========================================================
    # 8. VALIDATE CURATED OUTPUTS
    # ========================================================

    print("\n========== CURATED OUTPUT VALIDATION ==========")

    output_datasets = [
        "upi_daily_summary",
        "upi_payment_app_summary",
        "upi_failure_analysis",
        "upi_bank_summary"
    ]

    for dataset_name in output_datasets:

        dataset_path = f"{output_base_path}/{dataset_name}"

        curated_df = spark.read.parquet(dataset_path)

        print(
            f"{dataset_name}: "
            f"{curated_df.count()} records"
        )


    print("\n========== CURATED ANALYTICS COMPLETED ==========")


finally:

    spark.stop()
