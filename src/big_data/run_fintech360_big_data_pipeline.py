import logging
import subprocess
import sys
import time
import uuid
from datetime import datetime
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
COMPOSE_FILE = PROJECT_ROOT / "docker/spark/docker-compose.yml"
LOG_DIRECTORY = PROJECT_ROOT / "logs/big_data"

SPARK_SUBMIT = [
    "docker", "compose", "-f", str(COMPOSE_FILE),
    "exec", "-T", "spark-master",
    "/opt/spark/bin/spark-submit",
    "--master", "spark://spark-master:7077",
    "--deploy-mode", "client",
]

PIPELINE_STAGES = [
    {
        "name": "UPI Legacy Bronze-to-Gold Pipeline",
        "type": "python",
        "script": "src/big_data/run_upi_big_data_pipeline.py",
    },
    {
        "name": "UPI Incremental Ingestion",
        "type": "spark",
        "script": "src/big_data/ingestion/10_incremental_upi_ingestion.py",
    },
    {
        "name": "UPI Incremental Output Validation",
        "type": "spark",
        "script": "src/big_data/quality/11_validate_incremental_output.py",
    },
    {
        "name": "Mutual Funds Bronze Ingestion",
        "type": "spark",
        "script": "src/big_data/ingestion/12_mutual_funds_ingestion.py",
    },
    {
        "name": "Mutual Funds Silver Transformation",
        "type": "spark",
        "script": "src/big_data/transformations/13_mutual_funds_silver.py",
    },
    {
        "name": "Mutual Funds Silver Validation",
        "type": "spark",
        "script": "src/big_data/quality/14_validate_mutual_funds_silver.py",
    },
    {
        "name": "Mutual Funds Gold Analytics",
        "type": "spark",
        "script": "src/big_data/analytics/15_mutual_funds_gold.py",
    },
    {
        "name": "Mutual Funds Gold Validation",
        "type": "spark",
        "script": "src/big_data/quality/16_validate_mutual_funds_gold.py",
    },
    {
        "name": "Digital Gold Bronze Ingestion",
        "type": "spark",
        "script": "src/big_data/ingestion/17_digital_gold_ingestion.py",
    },
    {
        "name": "Digital Gold Silver Transformation",
        "type": "spark",
        "script": "src/big_data/transformations/18_digital_gold_silver.py",
    },
    {
        "name": "Digital Gold Gold Analytics",
        "type": "spark",
        "script": "src/big_data/analytics/19_digital_gold_gold.py",
    },
    {
        "name": "Digital Gold Gold Validation",
        "type": "spark",
        "script": "src/big_data/quality/20_validate_digital_gold_gold.py",
    },
    {
        "name": "Cash Loans Bronze Ingestion",
        "type": "spark",
        "script": "src/big_data/ingestion/21_cash_loans_ingestion.py",
    },
    {
        "name": "Cash Loans Silver Transformation",
        "type": "spark",
        "script": "src/big_data/transformations/22_cash_loans_silver.py",
    },
    {
        "name": "Cash Loans Silver Validation",
        "type": "spark",
        "script": "src/big_data/quality/23_validate_cash_loans_silver.py",
    },
    {
        "name": "Cash Loans Gold Analytics",
        "type": "spark",
        "script": "src/big_data/analytics/24_cash_loans_gold.py",
    },
    {
        "name": "Cash Loans Gold Validation",
        "type": "spark",
        "script": "src/big_data/quality/25_validate_cash_loans_gold.py",
    },
]


def configure_logging(run_id):
    LOG_DIRECTORY.mkdir(parents=True, exist_ok=True)
    log_file = LOG_DIRECTORY / f"fintech360_unified_{run_id}.log"

    logger = logging.getLogger("FINTECH360_UNIFIED")
    logger.setLevel(logging.INFO)
    logger.handlers.clear()

    formatter = logging.Formatter(
        "%(asctime)s | %(levelname)s | %(message)s"
    )

    file_handler = logging.FileHandler(log_file)
    file_handler.setFormatter(formatter)

    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setFormatter(formatter)

    logger.addHandler(file_handler)
    logger.addHandler(console_handler)

    return logger, log_file


def execute_stage(stage, logger):
    script_path = PROJECT_ROOT / stage["script"]

    if not script_path.is_file():
        logger.error("Script not found: %s", script_path)
        return False

    if stage["type"] == "python":
        command = [sys.executable, str(script_path)]
    else:
        container_script = f"/workspace/fintech-360/{stage['script']}"
        command = SPARK_SUBMIT + [container_script]

    logger.info("Executing: %s", " ".join(command))

    result = subprocess.run(
        command,
        cwd=PROJECT_ROOT,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        errors="replace",
    )

    if result.stdout:
        for line in result.stdout.splitlines():
            logger.info("%s", line)

    if result.returncode != 0:
        logger.error(
            "Stage failed with exit code %s",
            result.returncode,
        )
        return False

    logger.info("Stage completed successfully.")
    return True


def run_pipeline():
    run_id = str(uuid.uuid4())[:8]
    logger, log_file = configure_logging(run_id)

    start_time = time.time()
    results = []

    logger.info("=" * 65)
    logger.info("FINTECH 360 DEGREE - UNIFIED BIG DATA PIPELINE")
    logger.info("Run ID: %s", run_id)
    logger.info("Started: %s", datetime.now().isoformat(timespec="seconds"))
    logger.info("Project: %s", PROJECT_ROOT)
    logger.info("Total stages: %s", len(PIPELINE_STAGES))
    logger.info("Log file: %s", log_file)
    logger.info("=" * 65)

    for index, stage in enumerate(PIPELINE_STAGES, start=1):
        stage_start = time.time()

        logger.info(
            "STAGE %s/%s: %s",
            index,
            len(PIPELINE_STAGES),
            stage["name"],
        )

        success = execute_stage(stage, logger)
        duration = round(time.time() - stage_start, 2)

        results.append({
            "name": stage["name"],
            "status": "PASS" if success else "FAIL",
            "duration": duration,
        })

        logger.info(
            "Stage result: %s | Duration: %.2f seconds",
            results[-1]["status"],
            duration,
        )

        if not success:
            logger.error("Pipeline stopped after stage failure.")
            break

    total_duration = round(time.time() - start_time, 2)
    passed = sum(item["status"] == "PASS" for item in results)
    failed = sum(item["status"] == "FAIL" for item in results)

    logger.info("=" * 65)
    logger.info("UNIFIED PIPELINE EXECUTION SUMMARY")
    logger.info("Stages configured: %s", len(PIPELINE_STAGES))
    logger.info("Stages executed: %s", len(results))
    logger.info("Passed: %s", passed)
    logger.info("Failed: %s", failed)
    logger.info("Total duration: %.2f seconds", total_duration)

    for item in results:
        logger.info(
            "%s | %s | %.2f seconds",
            item["status"],
            item["name"],
            item["duration"],
        )

    complete = (
        len(results) == len(PIPELINE_STAGES)
        and failed == 0
    )

    logger.info(
        "FINAL STATUS: %s",
        "SUCCESS" if complete else "FAILED",
    )
    logger.info("=" * 65)

    return 0 if complete else 1


if __name__ == "__main__":
    sys.exit(run_pipeline())
