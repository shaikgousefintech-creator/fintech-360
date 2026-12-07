import json
import sys
from pathlib import Path

import pyarrow.parquet as pq


PROJECT_ROOT = Path(__file__).resolve().parents[3]
BIG_DATA_ROOT = PROJECT_ROOT / "data" / "big_data"

BIG_DATA_SRC = PROJECT_ROOT / "src" / "big_data"
if str(BIG_DATA_SRC) not in sys.path:
    sys.path.insert(0, str(BIG_DATA_SRC))

from monitoring.pipeline_log_parser import get_pipeline_runs


def get_layer_inventory():
    """Read physical Parquet metadata across Bronze, Silver and Gold."""
    inventory = []

    for layer in ["bronze", "silver", "gold"]:
        layer_root = BIG_DATA_ROOT / layer

        if not layer_root.exists():
            continue

        for file in sorted(layer_root.rglob("*.parquet")):
            try:
                metadata = pq.ParquetFile(file).metadata

                inventory.append({
                    "layer": layer.title(),
                    "dataset": str(file.parent.relative_to(layer_root)),
                    "file": file.name,
                    "rows": metadata.num_rows,
                    "size_mb": round(file.stat().st_size / (1024 * 1024), 3),
                    "status": "Available",
                })
            except Exception as exc:
                inventory.append({
                    "layer": layer.title(),
                    "dataset": str(file.parent.relative_to(layer_root)),
                    "file": file.name,
                    "rows": None,
                    "size_mb": None,
                    "status": f"Read error: {exc}",
                })

    upi_root = BIG_DATA_ROOT / "parquet" / "upi_transactions"

    if upi_root.exists():
        for file in sorted(upi_root.rglob("*.parquet")):
            try:
                metadata = pq.ParquetFile(file).metadata

                inventory.append({
                    "layer": "UPI Parquet",
                    "dataset": "upi_transactions",
                    "file": file.name,
                    "rows": metadata.num_rows,
                    "size_mb": round(file.stat().st_size / (1024 * 1024), 3),
                    "status": "Available",
                })
            except Exception as exc:
                inventory.append({
                    "layer": "UPI Parquet",
                    "dataset": "upi_transactions",
                    "file": file.name,
                    "rows": None,
                    "size_mb": None,
                    "status": f"Read error: {exc}",
                })

    return inventory


def get_incremental_summary():
    """Read UPI incremental batch metrics from the ingestion manifest."""
    manifest_path = BIG_DATA_ROOT / "state" / "ingestion_manifest.json"

    if not manifest_path.exists():
        return {"available": False, "batches": [], "totals": {}}

    with manifest_path.open("r", encoding="utf-8") as file:
        manifest = json.load(file)

    batches = list(manifest.get("batches", {}).values())

    fields = [
        "input_records",
        "new_records",
        "output_records",
        "duplicates_skipped",
        "rejected_records",
        "quarantine_records",
    ]

    totals = {
        field: sum(int(batch.get(field, 0) or 0) for batch in batches)
        for field in fields
    }

    return {
        "available": True,
        "batches": batches,
        "totals": totals,
    }
