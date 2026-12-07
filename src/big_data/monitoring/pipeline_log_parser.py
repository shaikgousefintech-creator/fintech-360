import re
from pathlib import Path
from datetime import datetime


PROJECT_ROOT = Path(__file__).resolve().parents[3]
LOG_DIRECTORY = PROJECT_ROOT / "logs" / "big_data"

HEADER_PATTERN = re.compile(
    r"^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}),\d+ \| \w+ \| (.*)$"
)

STAGE_PATTERN = re.compile(r"^STAGE (\d+)/17: (.+)$")
RESULT_PATTERN = re.compile(
    r"^Stage result: (PASS|FAIL) \| Duration: ([\d.]+) seconds$"
)


def parse_pipeline_log(log_path):
    log_path = Path(log_path)

    result = {
        "run_id": None,
        "started_at": None,
        "log_file": str(log_path),
        "stages_configured": None,
        "stages_executed": None,
        "passed": None,
        "failed": None,
        "total_duration_seconds": None,
        "final_status": "INCOMPLETE",
        "stages": [],
    }

    current_stage = None

    with log_path.open("r", encoding="utf-8", errors="replace") as file:
        for raw_line in file:
            match = HEADER_PATTERN.match(raw_line.rstrip("\n"))
            if not match:
                continue

            timestamp_text, message = match.groups()

            if message.startswith("Run ID: "):
                result["run_id"] = message.split(":", 1)[1].strip()

            elif message.startswith("Started: "):
                value = message.split(":", 1)[1].strip()
                try:
                    result["started_at"] = datetime.fromisoformat(value)
                except ValueError:
                    pass

            stage_match = STAGE_PATTERN.match(message)
            if stage_match:
                current_stage = {
                    "number": int(stage_match.group(1)),
                    "name": stage_match.group(2),
                    "status": "PENDING",
                    "duration_seconds": None,
                }
                result["stages"].append(current_stage)
                continue

            stage_result = RESULT_PATTERN.match(message)
            if stage_result and current_stage is not None:
                current_stage["status"] = stage_result.group(1)
                current_stage["duration_seconds"] = float(
                    stage_result.group(2)
                )
                current_stage["completed_at"] = datetime.strptime(
                    timestamp_text, "%Y-%m-%d %H:%M:%S"
                )
                current_stage = None
                continue

            if message == "UNIFIED PIPELINE EXECUTION SUMMARY":
                continue

            summary_fields = {
                "Stages configured:": "stages_configured",
                "Stages executed:": "stages_executed",
                "Passed:": "passed",
                "Failed:": "failed",
            }

            for prefix, key in summary_fields.items():
                if message.startswith(prefix):
                    result[key] = int(message.split(":", 1)[1].strip())
                    break

            if message.startswith("Total duration:"):
                result["total_duration_seconds"] = float(
                    message.split(":", 1)[1]
                    .replace("seconds", "")
                    .strip()
                )

            elif message.startswith("FINAL STATUS:"):
                result["final_status"] = message.split(":", 1)[1].strip()

    return result


def get_pipeline_runs():
    if not LOG_DIRECTORY.exists():
        return []

    log_files = sorted(
        LOG_DIRECTORY.glob("fintech360_unified_*.log"),
        key=lambda path: path.stat().st_mtime,
        reverse=True,
    )

    return [parse_pipeline_log(path) for path in log_files]


if __name__ == "__main__":
    runs = get_pipeline_runs()

    if not runs:
        print("No unified pipeline logs found.")
    else:
        for run in runs:
            print("=" * 65)
            print(f"Run ID: {run['run_id']}")
            print(f"Started: {run['started_at']}")
            print(f"Final status: {run['final_status']}")
            print(
                f"Stages: {run['stages_executed']}/"
                f"{run['stages_configured']}"
            )
            print(f"Passed: {run['passed']} | Failed: {run['failed']}")
            print(
                "Duration: "
                f"{run['total_duration_seconds']} seconds"
            )

            print("\nStage details:")
            for stage in run["stages"]:
                print(
                    f"{stage['number']:02d}. {stage['name']} | "
                    f"{stage['status']} | "
                    f"{stage['duration_seconds']} seconds"
                )
