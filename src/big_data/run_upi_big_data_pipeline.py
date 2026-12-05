
import logging
import subprocess
import sys
import time
import uuid

from datetime import datetime
from pathlib import Path


# --------------------------------------------------
# PROJECT CONFIGURATION
# --------------------------------------------------

PROJECT_ROOT = Path(__file__).resolve().parents[2]

COMPOSE_FILE = (
    PROJECT_ROOT / "docker/spark/docker-compose.yml"
)

LOG_DIRECTORY = PROJECT_ROOT / "logs/big_data"


PIPELINE_STAGES = [
    (
        "Spark Smoke Test",
        "src/big_data/spark/01_spark_smoke_test.py",
    ),
    (
        "Raw Data Quality Inspection",
        "src/big_data/quality/02_inspect_upi_quality.py",
    ),
    (
        "Optional Field Profiling",
        "src/big_data/quality/03_profile_optional_fields.py",
    ),
    (
        "Business Rule Validation",
        "src/big_data/quality/04_validate_upi_business_rules.py",
    ),
    (
        "PySpark Transformation and Parquet",
        "src/big_data/transformations/05_transform_upi_data.py",
    ),
    (
        "Spark SQL Analytics",
        "src/big_data/analytics/06_upi_spark_sql_analytics.py",
    ),
    (
        "Curated Analytics Layer",
        "src/big_data/analytics/07_build_upi_curated_layer.py",
    ),
    (
        "Curated Reconciliation Quality Gate",
        "src/big_data/quality/09_reconcile_upi_curated.py",
    ),
]


# --------------------------------------------------
# LOGGING CONFIGURATION
# --------------------------------------------------

def configure_logging(run_id):

    LOG_DIRECTORY.mkdir(parents=True, exist_ok=True)

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

    log_file = LOG_DIRECTORY / (
        f"upi_pipeline_{timestamp}_{run_id[:8]}.log"
    )

    logger = logging.getLogger("FINTECH360_BIG_DATA")

    logger.setLevel(logging.INFO)
    logger.handlers.clear()
    logger.propagate = False

    formatter = logging.Formatter(
        "%(asctime)s | %(levelname)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    file_handler = logging.FileHandler(
        log_file,
        encoding="utf-8",
    )

    console_handler = logging.StreamHandler(sys.stdout)

    file_handler.setFormatter(formatter)
    console_handler.setFormatter(formatter)

    logger.addHandler(file_handler)
    logger.addHandler(console_handler)

    return logger, log_file


# --------------------------------------------------
# SPARK STAGE EXECUTION
# --------------------------------------------------

def execute_stage(logger, stage_number, stage_name, script_path):

    command = [
        "docker",
        "compose",
        "-f",
        str(COMPOSE_FILE),
        "exec",
        "-T",
        "spark-master",
        "/opt/spark/bin/spark-submit",
        "--master",
        "spark://spark-master:7077",
        "--deploy-mode",
        "client",
        f"/workspace/fintech-360/{script_path}",
    ]

    logger.info("=" * 65)
    logger.info(
        "STAGE %s/%s: %s",
        stage_number,
        len(PIPELINE_STAGES),
        stage_name,
    )
    logger.info("Script: %s", script_path)

    stage_start = time.monotonic()

    try:
        process = subprocess.Popen(
            command,
            cwd=PROJECT_ROOT,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
        )

        if process.stdout is not None:
            for line in process.stdout:
                logger.info("%s", line.rstrip())

        return_code = process.wait()

        elapsed = time.monotonic() - stage_start

        if return_code != 0:
            logger.error(
                "STAGE FAILED: %s | Exit code: %s | Duration: %.2f seconds",
                stage_name,
                return_code,
                elapsed,
            )
            return False

        logger.info(
            "STAGE PASSED: %s | Duration: %.2f seconds",
            stage_name,
            elapsed,
        )

        return True

    except OSError:
        logger.exception("Unable to start stage: %s", stage_name)
        return False


# --------------------------------------------------
# MAIN PIPELINE ORCHESTRATOR
# --------------------------------------------------

def run_pipeline():

    run_id = str(uuid.uuid4())

    logger, log_file = configure_logging(run_id)

    pipeline_start = time.monotonic()
    started_at = datetime.now()

    passed_stages = 0
    failed_stage = None

    logger.info("=" * 65)
    logger.info("FINTECH 360 BIG DATA - UPI PIPELINE")
    logger.info("=" * 65)

    logger.info("Pipeline Run ID: %s", run_id)
    logger.info("Started At: %s", started_at.isoformat())
    logger.info("Project Root: %s", PROJECT_ROOT)
    logger.info("Total Stages: %s", len(PIPELINE_STAGES))
    logger.info("Log File: %s", log_file)

    for index, (stage_name, script_path) in enumerate(
        PIPELINE_STAGES,
        start=1,
    ):

        success = execute_stage(
            logger,
            index,
            stage_name,
            script_path,
        )

        if not success:
            failed_stage = stage_name
            break

        passed_stages += 1

    total_elapsed = time.monotonic() - pipeline_start
    finished_at = datetime.now()

    logger.info("=" * 65)
    logger.info("PIPELINE EXECUTION SUMMARY")
    logger.info("=" * 65)

    logger.info("Pipeline Run ID: %s", run_id)
    logger.info("Started At: %s", started_at.isoformat())
    logger.info("Finished At: %s", finished_at.isoformat())
    logger.info("Total Stages: %s", len(PIPELINE_STAGES))
    logger.info("Stages Passed: %s", passed_stages)
    logger.info("Stages Failed: %s", 1 if failed_stage else 0)
    logger.info("Total Runtime: %.2f seconds", total_elapsed)

    if failed_stage:

        logger.error("Pipeline Status: FAILED")
        logger.error("Failed Stage: %s", failed_stage)
        logger.error("Remaining stages were skipped.")

        return 1

    logger.info("Pipeline Status: SUCCESS")
    logger.info("ALL PIPELINE STAGES COMPLETED SUCCESSFULLY")

    return 0


if __name__ == "__main__":
    sys.exit(run_pipeline())
