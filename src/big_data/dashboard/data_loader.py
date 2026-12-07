from pathlib import Path
import pandas as pd


PROJECT_ROOT = Path(__file__).resolve().parents[3]
BIG_DATA_ROOT = PROJECT_ROOT / "data" / "big_data"


def load_parquet_dataset(path: Path) -> pd.DataFrame:
    """Read all Parquet part-files from a dataset directory."""
    if not path.exists():
        return pd.DataFrame()

    parquet_files = sorted(path.glob("*.parquet"))

    if not parquet_files:
        return pd.DataFrame()

    frames = [pd.read_parquet(file) for file in parquet_files]
    if not frames:
        return pd.DataFrame()

    dataframe = pd.concat(frames, ignore_index=True)

    # Convert Spark Decimal/object columns to numeric where possible.
    for column in dataframe.columns:
        if dataframe[column].dtype == "object":
            converted = pd.to_numeric(dataframe[column], errors="coerce")
            if converted.notna().sum() == dataframe[column].notna().sum():
                dataframe[column] = converted

    return dataframe


def load_gold(domain: str, dataset: str) -> pd.DataFrame:
    """Load a domain Gold-layer dataset."""
    path = BIG_DATA_ROOT / "gold" / domain / dataset
    return load_parquet_dataset(path)


def load_upi_curated(dataset: str) -> pd.DataFrame:
    """Load a UPI curated analytics dataset."""
    path = BIG_DATA_ROOT / "curated" / dataset
    return load_parquet_dataset(path)


def load_upi_transactions() -> pd.DataFrame:
    """Load the UPI transaction Parquet dataset."""
    path = BIG_DATA_ROOT / "parquet" / "upi_transactions"
    return load_parquet_dataset(path)


def get_dataset_inventory() -> list:
    """Return available Gold and UPI curated dataset locations."""
    inventory = []

    folders = [
        BIG_DATA_ROOT / "gold",
        BIG_DATA_ROOT / "curated",
        BIG_DATA_ROOT / "parquet" / "upi_transactions",
    ]

    for folder in folders:
        if not folder.exists():
            continue

        for file in sorted(folder.rglob("*.parquet")):
            inventory.append({
                "dataset": str(file.parent.relative_to(BIG_DATA_ROOT)),
                "file": file.name,
                "size_kb": round(file.stat().st_size / 1024, 2),
            })

    return inventory


if __name__ == "__main__":
    print("FINTECH 360 BIG DATA — DATA LOADER CHECK")
    print(f"Project root: {PROJECT_ROOT}")

    checks = {
        "UPI bank summary": load_upi_curated("upi_bank_summary"),
        "UPI daily summary": load_upi_curated("upi_daily_summary"),
        "UPI failure analysis": load_upi_curated("upi_failure_analysis"),
        "UPI payment app summary": load_upi_curated("upi_payment_app_summary"),
        "UPI transactions": load_upi_transactions(),
        "Mutual Funds investors": load_gold("mutual_funds", "investor_summary"),
        "Digital Gold customers": load_gold("digital_gold", "customer_summary"),
        "Cash Loans customers": load_gold("cash_loans", "customer_loan_summary"),
    }

    for name, dataframe in checks.items():
        print(f"{name}: {len(dataframe):,} rows | {len(dataframe.columns)} columns")

    print(f"Parquet files discovered: {len(get_dataset_inventory())}")
