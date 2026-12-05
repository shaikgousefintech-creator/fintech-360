import os
import glob
import shutil
import json
import uuid
import hashlib
import fcntl
import csv

from datetime import datetime, timezone

from pyspark.sql import SparkSession
from pyspark.sql import functions as F


# ---------------------------------------------------------
# 1. CONFIGURATION
# ---------------------------------------------------------

BASE_PATH = "/workspace/fintech-360"
INPUT_PATH = f"{BASE_PATH}/data/big_data/input"

OUTPUT_PATH = (
    f"{BASE_PATH}/data/big_data/incremental/upi_transactions"
)

QUARANTINE_PATH = (
    f"{BASE_PATH}/data/big_data/quarantine/upi_transactions"
)

STAGING_PATH = (
    f"{BASE_PATH}/data/big_data/staging/incremental_upi"
)

SNAPSHOT_PATH = (
    f"{BASE_PATH}/data/big_data/staging/input_snapshots"
)

STATE_PATH = f"{BASE_PATH}/data/big_data/state"

MANIFEST_PATH = f"{STATE_PATH}/ingestion_manifest.json"

LOCK_PATH = f"{STATE_PATH}/ingestion.lock"

EXPECTED_COLUMNS = [
    "transaction_id",
    "payer_id",
    "payee_id",
    "transaction_type",
    "amount",
    "currency",
    "transaction_timestamp",
    "status",
    "payer_bank",
    "payee_bank",
    "payment_app",
    "failure_reason",
    "merchant_name",
]

# Fields that define the business identity of a transaction.
# Derived date fields and pipeline metadata are intentionally excluded.
BUSINESS_COLUMNS = EXPECTED_COLUMNS.copy()

DERIVED_COLUMNS = [
    "transaction_date",
    "transaction_hour",
    "transaction_day",
    "transaction_month",
    "transaction_year",
]

def validate_legacy_batch_metadata(
    metadata,
    expected_batch_id=None,
    expected_checksum=None,
    expected_status=None,
):
    """Validate metadata written by the earlier ingestion pipeline."""

    if not isinstance(metadata, dict):
        raise RuntimeError("Invalid legacy metadata object.")

    required_fields = [
        "batch_id", "input_file", "checksum",
        "input_records", "unique_records", "new_records",
        "duplicates_skipped", "output_records",
        "status", "completed_at",
    ]

    missing = [field for field in required_fields if field not in metadata]
    if missing:
        raise RuntimeError(f"Legacy metadata missing fields: {missing}")

    for field in ("batch_id", "input_file", "checksum"):
        if not isinstance(metadata[field], str) or not metadata[field].strip():
            raise RuntimeError(f"Invalid legacy metadata field: {field}")

    if expected_batch_id is not None and metadata["batch_id"] != expected_batch_id:
        raise RuntimeError("Legacy batch ID mismatch.")

    if expected_checksum is not None and metadata["checksum"] != expected_checksum:
        raise RuntimeError("Legacy checksum mismatch.")

    count_fields = [
        "input_records", "unique_records", "new_records",
        "duplicates_skipped", "output_records",
        "valid_records", "rejected_records", "quarantine_records",
    ]

    for field in count_fields:
        if field in metadata:
            value = metadata[field]
            if type(value) is not int or value < 0:
                raise RuntimeError(f"Invalid legacy count: {field}={value!r}")

    if metadata["unique_records"] > metadata["input_records"]:
        raise RuntimeError("Legacy unique record count exceeds input count.")

    if metadata["new_records"] > metadata["unique_records"]:
        raise RuntimeError("Legacy new record count exceeds unique record count.")

    if metadata["output_records"] != metadata["new_records"]:
        raise RuntimeError("Legacy output record count mismatch.")

    if metadata["duplicates_skipped"] != (
        metadata["unique_records"] - metadata["new_records"]
    ):
        raise RuntimeError("Legacy duplicate count mismatch.")

    if "valid_records" in metadata and "rejected_records" in metadata:
        if metadata["valid_records"] != (
            metadata["input_records"] - metadata["rejected_records"]
        ):
            raise RuntimeError("Legacy valid/rejected count mismatch.")

    if "quarantine_records" in metadata and "rejected_records" in metadata:
        if metadata["quarantine_records"] != metadata["rejected_records"]:
            raise RuntimeError("Legacy quarantine count mismatch.")

    status = metadata["status"]
    if status not in ("COMPLETED", "QUARANTINE_COMMITTED"):
        raise RuntimeError(f"Invalid legacy status: {status!r}")

    if expected_status is not None and status != expected_status:
        raise RuntimeError("Unexpected legacy metadata status.")

    timestamp = metadata["completed_at"]
    if not isinstance(timestamp, str) or not timestamp.strip():
        raise RuntimeError("Invalid legacy completion timestamp.")

    try:
        datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
    except ValueError as exc:
        raise RuntimeError("Invalid legacy completion timestamp.") from exc

    return metadata


def validate_batch_metadata(
    metadata,
    expected_batch_id=None,
    expected_checksum=None,
    expected_status=None,
):
    """
    Validate the structure, types, status and count relationships
    of incremental ingestion batch metadata.
    """

    if not isinstance(metadata, dict):
        raise RuntimeError("Invalid batch metadata: expected a JSON object.")

    
    modern_fields = {
        "quality_rejected_records",
        "within_batch_conflicts",
        "existing_data_conflicts",
        "conflicting_records",
        "exact_duplicates_within_batch",
        "exact_duplicates_against_existing",
        "exact_duplicates_skipped",
    }

    present_modern_fields = modern_fields.intersection(metadata)

    # Genuine legacy metadata contains none of the modern fields.
    if not present_modern_fields:
        return validate_legacy_batch_metadata(
            metadata,
            expected_batch_id=expected_batch_id,
            expected_checksum=expected_checksum,
            expected_status=expected_status,
        )

    # Partially populated modern metadata must be rejected.
    if not modern_fields.issubset(metadata):
        missing_fields = modern_fields - metadata.keys()
        raise RuntimeError(
            f"Incomplete modern batch metadata. Missing fields: "
            f"{sorted(missing_fields)}"
        )


    required_fields = [
        "batch_id",
        "input_file",
        "checksum",
        "input_records",
        "valid_records",
        "unique_records",
        "rejected_records",
        "quality_rejected_records",
        "within_batch_conflicts",
        "existing_data_conflicts",
        "conflicting_records",
        "exact_duplicates_within_batch",
        "exact_duplicates_against_existing",
        "exact_duplicates_skipped",
        "quarantine_records",
        "new_records",
        "duplicates_skipped",
        "output_records",
        "quarantine_output_path",
        "status",
        "completed_at",
    ]

    missing_fields = [
        field for field in required_fields
        if field not in metadata
    ]

    if missing_fields:
        raise RuntimeError(
            f"Batch metadata missing required fields: {missing_fields}"
        )

    # Validate batch identity.
    for field in ("batch_id", "input_file", "checksum"):
        value = metadata[field]

        if not isinstance(value, str) or not value.strip():
            raise RuntimeError(
                f"Invalid batch metadata field: {field}"
            )

    if (
        expected_batch_id is not None
        and metadata["batch_id"] != expected_batch_id
    ):
        raise RuntimeError("Batch metadata ID mismatch.")

    if (
        expected_checksum is not None
        and metadata["checksum"] != expected_checksum
    ):
        raise RuntimeError("Batch metadata checksum mismatch.")

    # Validate all count fields. bool is deliberately rejected.
    count_fields = [
        "input_records",
        "valid_records",
        "unique_records",
        "rejected_records",
        "quality_rejected_records",
        "within_batch_conflicts",
        "existing_data_conflicts",
        "conflicting_records",
        "exact_duplicates_within_batch",
        "exact_duplicates_against_existing",
        "exact_duplicates_skipped",
        "quarantine_records",
        "new_records",
        "duplicates_skipped",
        "output_records",
    ]

    for field in count_fields:
        value = metadata[field]

        if type(value) is not int or value < 0:
            raise RuntimeError(
                f"Invalid batch metadata count: {field}={value!r}"
            )

    # Validate count relationships.
    expected_relationships = {
        "valid_records": (
            metadata["input_records"] - metadata["rejected_records"]
        ),
        "conflicting_records": (
            metadata["within_batch_conflicts"]
            + metadata["existing_data_conflicts"]
        ),
        "quarantine_records": (
            metadata["quality_rejected_records"]
            + metadata["conflicting_records"]
        ),
        "output_records": metadata["new_records"],
        "exact_duplicates_skipped": (
            metadata["exact_duplicates_within_batch"]
            + metadata["exact_duplicates_against_existing"]
        ),
        "duplicates_skipped": metadata["exact_duplicates_skipped"],
        "unique_records": (
            metadata["new_records"]
            + metadata["existing_data_conflicts"]
            + metadata["exact_duplicates_against_existing"]
        ),
    }

    for field, expected_value in expected_relationships.items():
        if metadata[field] != expected_value:
            raise RuntimeError(
                f"Batch metadata count relationship failed: {field}; "
                f"expected {expected_value}, found {metadata[field]}"
            )

    expected_valid_records = (
        metadata["within_batch_conflicts"]
        + metadata["exact_duplicates_within_batch"]
        + metadata["unique_records"]
    )

    if metadata["valid_records"] != expected_valid_records:
        raise RuntimeError(
            "Batch metadata count relationship failed: valid_records; "
            f"expected {expected_valid_records}, "
            f"found {metadata['valid_records']}"
        )

    # Validate quarantine output path.
    quarantine_path = metadata["quarantine_output_path"]

    if quarantine_path is not None and (
        not isinstance(quarantine_path, str)
        or not quarantine_path.strip()
    ):
        raise RuntimeError("Invalid quarantine_output_path.")

    if metadata["quarantine_records"] == 0 and quarantine_path is not None:
        raise RuntimeError(
            "Quarantine output path must be None when quarantine_records is zero."
        )

    if metadata["quarantine_records"] > 0 and quarantine_path is None:
        raise RuntimeError(
            "Quarantine output path is required when quarantine records exist."
        )

    # Validate completion timestamp.
    completed_at = metadata["completed_at"]

    if not isinstance(completed_at, str) or not completed_at.strip():
        raise RuntimeError("Invalid batch metadata completed_at.")

    try:
        datetime.fromisoformat(completed_at.replace("Z", "+00:00"))
    except ValueError as exc:
        raise RuntimeError(
            "Invalid batch metadata completed_at timestamp."
        ) from exc

    # Validate commit-stage status.
    status = metadata["status"]

    if status not in ("COMPLETED", "QUARANTINE_COMMITTED"):
        raise RuntimeError(
            f"Invalid batch metadata status: {status!r}"
        )

    if status == "QUARANTINE_COMMITTED" and metadata["new_records"] == 0:
        raise RuntimeError(
            "QUARANTINE_COMMITTED is invalid when no new records remain."
        )

    if status == "COMPLETED" and metadata["new_records"] > 0:
        # A completed batch with new records must have valid output.
        # Its actual Parquet output is verified separately during recovery.
        pass

    if expected_status is not None and status != expected_status:
        raise RuntimeError(
            f"Unexpected batch metadata status: expected "
            f"{expected_status}, found {status}"
        )

    return metadata



def cleanup_batch_staging(batch_id):
    """
    Remove abandoned staging directories for one batch only.

    This function must run while the single-writer lock is held.
    Committed output directories are outside STAGING_PATH and are
    never touched.
    """

    if (
        not batch_id
        or not all(
            character.isalnum() or character in "_-"
            for character in batch_id
        )
    ):
        raise ValueError(f"Unsafe batch ID for staging cleanup: {batch_id}")

    os.makedirs(STAGING_PATH, exist_ok=True)

    staging_root = os.path.realpath(STAGING_PATH)
    removed_directories = []

    with os.scandir(staging_root) as entries:
        for entry in entries:

            if not entry.is_dir(follow_symlinks=False):
                continue

            for output_type in ("valid", "quarantine"):

                prefix = f"{output_type}_{batch_id}_"

                if not entry.name.startswith(prefix):
                    continue

                uuid_suffix = entry.name[len(prefix):]

                if (
                    len(uuid_suffix) != 32
                    or any(
                        character not in "0123456789abcdef"
                        for character in uuid_suffix.lower()
                    )
                ):
                    continue

                candidate_path = os.path.realpath(entry.path)

                if os.path.dirname(candidate_path) != staging_root:
                    raise RuntimeError(
                        f"Staging path escaped staging root: {entry.path}"
                    )

                shutil.rmtree(candidate_path)
                removed_directories.append(entry.name)

    if removed_directories:
        print(
            f"Removed {len(removed_directories)} abandoned staging "
            f"directory/directories for {batch_id}: "
            f"{removed_directories}"
        )
    else:
        print(f"No abandoned staging directories found for {batch_id}.")

    return removed_directories


# ---------------------------------------------------------
# 2. FILE CHECKSUM AND INPUT SNAPSHOT
# ---------------------------------------------------------

def file_checksum(file_path):
    """Calculate SHA-256 checksum for an input batch."""

    sha256 = hashlib.sha256()

    with open(file_path, "rb") as file:
        for chunk in iter(lambda: file.read(1024 * 1024), b""):
            sha256.update(chunk)

    return sha256.hexdigest()


def create_input_snapshot(file_path, batch_id):
    """
    Create an immutable snapshot of an input batch.

    Verify that the source file remains unchanged while
    the snapshot is being created.
    """

    os.makedirs(SNAPSHOT_PATH, exist_ok=True)

    source_checksum_before = file_checksum(file_path)

    snapshot_name = f"{batch_id}_{uuid.uuid4().hex}.csv"

    snapshot_path = os.path.join(SNAPSHOT_PATH, snapshot_name)

    try:
        with open(file_path, "rb") as source:
            with open(snapshot_path, "xb") as snapshot:
                while True:
                    chunk = source.read(1024 * 1024)

                    if not chunk:
                        break

                    snapshot.write(chunk)

                snapshot.flush()
                os.fsync(snapshot.fileno())

        snapshot_checksum = file_checksum(snapshot_path)
        source_checksum_after = file_checksum(file_path)

        if (
            source_checksum_before != snapshot_checksum
            or source_checksum_before != source_checksum_after
        ):
            raise RuntimeError(
                f"Input changed while creating snapshot: {batch_id}"
            )

        print(f"Input snapshot created: {snapshot_name}")
        print(f"Verified SHA-256: {snapshot_checksum}")

        return snapshot_path, snapshot_checksum

    except Exception:
        if os.path.exists(snapshot_path):
            os.remove(snapshot_path)
        raise


# ---------------------------------------------------------
# 3. MANIFEST MANAGEMENT
# ---------------------------------------------------------

def load_manifest():
    """Load ingestion history."""

    if not os.path.exists(MANIFEST_PATH):
        return {"batches": {}}

    with open(MANIFEST_PATH, "r", encoding="utf-8") as file:
        manifest = json.load(file)

    if not isinstance(manifest, dict) or not isinstance(manifest.get("batches"), dict):
        raise RuntimeError(
            f"Invalid ingestion manifest structure: {MANIFEST_PATH}"
        )

    for batch_id, batch_metadata in manifest["batches"].items():
        validate_batch_metadata(
            batch_metadata,
            expected_batch_id=batch_id,
            expected_status="COMPLETED",
        )

    return manifest


def save_manifest(manifest):
    """
    Safely replace the manifest file.

    Flush the temporary file before replacement, then sync the
    parent directory where supported to improve rename durability.
    """

    temporary_path = f"{MANIFEST_PATH}.tmp"
    manifest_directory = os.path.dirname(MANIFEST_PATH)

    with open(temporary_path, "w") as file:
        json.dump(manifest, file, indent=4)
        file.flush()
        os.fsync(file.fileno())

    os.replace(temporary_path, MANIFEST_PATH)

    directory_fd = os.open(
        manifest_directory,
        os.O_RDONLY
    )

    try:
        os.fsync(directory_fd)
    finally:
        os.close(directory_fd)


# ---------------------------------------------------------
# 4. INPUT CSV SCHEMA VALIDATION
# ---------------------------------------------------------

def validate_input_schema(file_path):
    """
    Validate the CSV header before Spark processing.

    Checks:
    - Required columns are present.
    - Unexpected columns are rejected.
    - Duplicate column names are rejected.
    - Column order may differ because Spark uses column names.
    """

    with open(
        file_path,
        "r",
        encoding="utf-8-sig",
        newline=""
    ) as file:
        reader = csv.reader(file)
        header = next(reader, None)

    if not header:
        raise ValueError(
            f"Input file is empty or has no header: {file_path}"
        )

    header = [column.strip() for column in header]

    duplicates = sorted({
        column for column in header if header.count(column) > 1
    })

    missing = sorted(set(EXPECTED_COLUMNS) - set(header))
    unexpected = sorted(set(header) - set(EXPECTED_COLUMNS))

    errors = []

    if duplicates:
        errors.append(f"Duplicate columns: {duplicates}")

    if missing:
        errors.append(f"Missing columns: {missing}")

    if unexpected:
        errors.append(f"Unexpected columns: {unexpected}")

    if errors:
        raise ValueError(
            f"CSV schema validation failed for "
            f"{os.path.basename(file_path)}: "
            + " | ".join(errors)
        )

    print(
        f"CSV schema validation passed: "
        f"{os.path.basename(file_path)}"
    )


# ---------------------------------------------------------
# 5. SPARK TRANSFORMATION AND REJECTION CLASSIFICATION
# ---------------------------------------------------------

def transform_batch(spark, file_path):
    """
    Read a CSV batch, standardize fields, and separate valid
    and rejected records. Rejected records retain original
    amount and timestamp values for investigation.
    """

    print(f"\nReading input file: {os.path.basename(file_path)}")

    validate_input_schema(file_path)

    df = (
        spark.read
        .option("header", True)
        .option("inferSchema", False)
        .option("mode", "PERMISSIVE")
        .csv(file_path)
    )

    # Preserve raw values before casting or timestamp parsing.
    df = (
        df
        .withColumn("_raw_amount", F.col("amount"))
        .withColumn(
            "_raw_transaction_timestamp",
            F.col("transaction_timestamp")
        )
    )

    string_columns = [
        "transaction_id",
        "payer_id",
        "payee_id",
        "transaction_type",
        "currency",
        "status",
        "payer_bank",
        "payee_bank",
        "payment_app",
        "failure_reason",
        "merchant_name",
    ]

    for column in string_columns:
        df = df.withColumn(column, F.trim(F.col(column)))

    uppercase_columns = [
        "transaction_type",
        "currency",
        "status",
        "payer_bank",
        "payee_bank",
    ]

    for column in uppercase_columns:
        df = df.withColumn(column, F.upper(F.col(column)))

    df = (
        df
        .withColumn(
            "amount",
            F.expr("try_cast(amount AS DECIMAL(18,2))")
        )

        .withColumn(
            "transaction_timestamp",
            F.expr(
                "try_to_timestamp("
                "transaction_timestamp, "
                "'yyyy-MM-dd HH:mm:ss.SSSSSS'"
                ")"
    )
)


    )

    total_input = df.count()

    missing_id = (
        F.col("transaction_id").isNull()
        | (F.col("transaction_id") == "")
    )

    invalid_amount = F.col("amount").isNull()

    non_positive_amount = (
        F.col("amount").isNotNull()
        & (F.col("amount") <= 0)
    )

    invalid_timestamp = F.col("transaction_timestamp").isNull()

    valid_condition = (
        ~missing_id
        & ~invalid_amount
        & ~non_positive_amount
        & ~invalid_timestamp
    )

    rejection_reason = F.concat_ws(
        ";",
        F.when(missing_id, F.lit("MISSING_TRANSACTION_ID")),
        F.when(invalid_amount, F.lit("INVALID_AMOUNT")),
        F.when(non_positive_amount, F.lit("NON_POSITIVE_AMOUNT")),
        F.when(
            invalid_timestamp,
            F.lit("INVALID_TRANSACTION_TIMESTAMP")
        ),
    )

    rejected_df = (
        df
        .filter(~valid_condition)
        .withColumn("rejection_reason", rejection_reason)
        .withColumnRenamed("_raw_amount", "original_amount")
        .withColumnRenamed(
            "_raw_transaction_timestamp",
            "original_transaction_timestamp"
        )
    )

    rejected_records = rejected_df.count()

    valid_df = (
        df
        .filter(valid_condition)
        .withColumnRenamed("_raw_amount", "original_amount")
        .withColumnRenamed(
            "_raw_transaction_timestamp",
            "original_transaction_timestamp"
        )
    )

    valid_records = total_input - rejected_records

    print(f"Input records: {total_input}")
    print(f"Valid records: {valid_records}")
    print(f"Rejected records: {rejected_records}")

    valid_df = (
        valid_df
        .withColumn(
            "transaction_date",
            F.to_date("transaction_timestamp")
        )
        .withColumn(
            "transaction_hour",
            F.hour("transaction_timestamp")
        )
        .withColumn(
            "transaction_day",
            F.dayofmonth("transaction_timestamp")
        )
        .withColumn(
            "transaction_month",
            F.month("transaction_timestamp")
        )
        .withColumn(
            "transaction_year",
            F.year("transaction_timestamp")
        )
    )

    return valid_df, rejected_df, total_input, rejected_records


# ---------------------------------------------------------
# 6. EXISTING TRANSACTION BUSINESS RECORDS
# ---------------------------------------------------------

def get_existing_transactions(spark):
    """Read committed transaction business fields from Parquet."""

    if not glob.glob(os.path.join(OUTPUT_PATH, "batch_id=*")):
        return None

    existing_df = (
        spark.read
        .parquet(OUTPUT_PATH)
        .select(*BUSINESS_COLUMNS)
    )

    # Committed history must contain usable, unique transaction IDs.
    invalid_ids = existing_df.filter(
        F.col("transaction_id").isNull()
        | (F.trim(F.col("transaction_id")) == "")
    )
    if invalid_ids.limit(1).count() > 0:
        raise RuntimeError(
            "Existing incremental output contains NULL or blank transaction IDs. "
            "Resolve these before continuing."
        )

    # The committed dataset must already satisfy the one-row-per-ID invariant.
    duplicate_ids = (
        existing_df
        .groupBy("transaction_id")
        .count()
        .filter(F.col("count") > 1)
    )

    if duplicate_ids.limit(1).count() > 0:
        sample_ids = [
            row["transaction_id"]
            for row in duplicate_ids.select("transaction_id").limit(10).collect()
        ]
        raise RuntimeError(
            "Existing incremental output contains duplicate transaction IDs. "
            f"Resolve these before continuing: {sample_ids}"
        )

    return existing_df


def _same_business_details(left_alias, right_alias):
    """Build a null-safe equality condition across business fields."""

    condition = None

    for column in BUSINESS_COLUMNS[1:]:
        comparison = F.col(f"{left_alias}.{column}").eqNullSafe(
            F.col(f"{right_alias}.{column}")
        )
        condition = comparison if condition is None else (condition & comparison)

    return condition


def classify_transaction_records(spark, batch_df, quality_rejected_df):
    """
    Separate new transactions, exact duplicates, and conflicting IDs.

    Conflicting IDs within the incoming batch are quarantined in full.
    Incoming records that conflict with committed history are quarantined.
    """

    input_valid_records = batch_df.count()

    payload = F.struct(*[F.col(column) for column in BUSINESS_COLUMNS[1:]])

    id_summary = (
        batch_df
        .groupBy("transaction_id")
        .agg(
            F.countDistinct(payload).alias("payload_versions"),
            F.count(F.lit(1)).alias("row_count")
        )
    )

    within_conflict_ids = (
        id_summary
        .filter(F.col("payload_versions") > 1)
        .select("transaction_id")
    )

    within_conflict_rows = batch_df.join(
        within_conflict_ids,
        on="transaction_id",
        how="inner"
    )

    within_batch_conflict_records = within_conflict_rows.count()

    non_conflicting_rows = batch_df.join(
        within_conflict_ids,
        on="transaction_id",
        how="left_anti"
    )

    # All rows for each remaining ID have identical business fields.
    distinct_candidates = non_conflicting_rows.dropDuplicates(BUSINESS_COLUMNS)
    unique_valid_ids = distinct_candidates.select("transaction_id").distinct().count()
    exact_duplicates_within_batch = (
        non_conflicting_rows.count() - distinct_candidates.count()
    )

    existing_df = get_existing_transactions(spark)

    if existing_df is None:
        existing_data_conflict_rows = distinct_candidates.limit(0)
        exact_duplicates_against_existing = 0
        new_df = distinct_candidates
    else:
        joined = distinct_candidates.alias("incoming").join(
            existing_df.alias("existing"),
            F.col("incoming.transaction_id") == F.col("existing.transaction_id"),
            "inner"
        )

        same_details = _same_business_details("incoming", "existing")

        existing_conflict_ids = (
            joined
            .filter(~same_details)
            .select(F.col("incoming.transaction_id").alias("transaction_id"))
            .distinct()
        )

        exact_existing_ids = (
            joined
            .filter(same_details)
            .select(F.col("incoming.transaction_id").alias("transaction_id"))
            .distinct()
        )

        existing_data_conflict_rows = distinct_candidates.join(
            existing_conflict_ids,
            on="transaction_id",
            how="inner"
        )

        exact_duplicates_against_existing = exact_existing_ids.count()

        new_df = distinct_candidates.join(
            existing_df.select("transaction_id"),
            on="transaction_id",
            how="left_anti"
        )

    existing_data_conflict_records = existing_data_conflict_rows.count()

    # Build a common quarantine schema while retaining the raw source values.
    conflict_columns = [
        column for column in batch_df.columns
        if column not in DERIVED_COLUMNS and column != "batch_id"
    ]

    within_quarantine = (
        within_conflict_rows
        .select(*conflict_columns)
        .withColumn("rejection_reason", F.lit("CONFLICTING_TRANSACTION_ID"))
        .withColumn("conflict_scope", F.lit("WITHIN_BATCH"))
    )

    existing_quarantine = (
        existing_data_conflict_rows
        .select(*conflict_columns)
        .withColumn("rejection_reason", F.lit("CONFLICTING_TRANSACTION_ID"))
        .withColumn("conflict_scope", F.lit("EXISTING_DATASET"))
    )

    conflict_quarantine_df = within_quarantine.unionByName(existing_quarantine)

    quality_quarantine_df = (
        quality_rejected_df
        .withColumn("conflict_scope", F.lit(None).cast("string"))
    )

    quarantine_df = quality_quarantine_df.unionByName(
        conflict_quarantine_df,
        allowMissingColumns=True
    )

    new_records = new_df.count()
    conflict_records = (
        within_batch_conflict_records + existing_data_conflict_records
    )
    quarantine_records = quality_rejected_df.count() + conflict_records
    exact_duplicates_skipped = (
        exact_duplicates_within_batch + exact_duplicates_against_existing
    )

    return {
        "new_df": new_df,
        "quarantine_df": quarantine_df,
        "unique_records": unique_valid_ids,
        "new_records": new_records,
        "within_batch_conflict_records": within_batch_conflict_records,
        "existing_data_conflict_records": existing_data_conflict_records,
        "conflict_records": conflict_records,
        "exact_duplicates_within_batch": exact_duplicates_within_batch,
        "exact_duplicates_against_existing": exact_duplicates_against_existing,
        "exact_duplicates_skipped": exact_duplicates_skipped,
        "quarantine_records": quarantine_records,
        "valid_input_records": input_valid_records,
    }


# ---------------------------------------------------------
# 7. HADOOP FILESYSTEM HELPERS
# ---------------------------------------------------------

def write_metadata_file(spark, directory, metadata):
    """Validate and write batch metadata using the Hadoop filesystem API."""

    validate_batch_metadata(metadata)

    hadoop_conf = spark._jsc.hadoopConfiguration()

    metadata_path = spark._jvm.org.apache.hadoop.fs.Path(
        f"{directory}/_BATCH_METADATA.json"
    )

    filesystem = metadata_path.getFileSystem(hadoop_conf)
    stream = filesystem.create(metadata_path, False)

    try:
        content = json.dumps(metadata, indent=4).encode("utf-8")
        stream.write(bytearray(content))
        stream.hflush()
        stream.hsync()
    finally:
        stream.close()


def atomic_rename(spark, source_path, target_path):
    """Move a completed staging directory into final output."""

    hadoop_conf = spark._jsc.hadoopConfiguration()

    source = spark._jvm.org.apache.hadoop.fs.Path(source_path)
    target = spark._jvm.org.apache.hadoop.fs.Path(target_path)

    filesystem = source.getFileSystem(hadoop_conf)

    if filesystem.exists(target):
        raise RuntimeError(
            f"Final output already exists: {target_path}"
        )

    if not filesystem.rename(source, target):
        raise RuntimeError(
            f"Failed to move staging output to: {target_path}"
        )


def read_batch_metadata(spark, directory, output_name):
    """Read committed metadata through the Hadoop filesystem API."""

    hadoop_conf = spark._jsc.hadoopConfiguration()
    directory_path = spark._jvm.org.apache.hadoop.fs.Path(directory)
    metadata_path = spark._jvm.org.apache.hadoop.fs.Path(
        f"{directory}/_BATCH_METADATA.json"
    )
    filesystem = directory_path.getFileSystem(hadoop_conf)

    if not filesystem.exists(directory_path):
        return None

    if not filesystem.exists(metadata_path):
        raise RuntimeError(
            f"{output_name} exists without metadata: {directory}"
        )

    stream = filesystem.open(metadata_path)
    reader = spark._jvm.java.io.BufferedReader(
        spark._jvm.java.io.InputStreamReader(
            stream, spark._jvm.java.nio.charset.StandardCharsets.UTF_8
        )
    )
    lines = []
    try:
        while True:
            line = reader.readLine()
            if line is None:
                break
            lines.append(str(line))
    finally:
        reader.close()

    # Join with a real newline before parsing the JSON document.
    metadata = json.loads("\n".join(lines))
    if not isinstance(metadata, dict):
        raise RuntimeError(
            f"Invalid {output_name} metadata: expected a JSON object"
        )
    validate_batch_metadata(metadata)
    return metadata


# ---------------------------------------------------------
# 8. BATCH RECOVERY CHECK
# ---------------------------------------------------------

def recover_completed_batch(spark, batch_id, checksum):
    """
    Recover a batch committed to output but not yet recorded
    as COMPLETED in the manifest.

    Verify both valid output and quarantine output.
    """

    valid_path = os.path.join(
        OUTPUT_PATH,
        f"batch_id={batch_id}"
    )

    quarantine_path = os.path.join(
        QUARANTINE_PATH,
        f"batch_id={batch_id}"
    )

    valid_exists = os.path.isdir(valid_path)
    quarantine_exists = os.path.isdir(quarantine_path)

    if not valid_exists and not quarantine_exists:
        return None

    valid_metadata = None
    quarantine_metadata = None

    if valid_exists:
        valid_metadata = read_batch_metadata(
            spark,
            valid_path,
            "Valid output"
        )

        validate_batch_metadata(
            valid_metadata,
            expected_batch_id=batch_id,
            expected_checksum=checksum,
            expected_status="COMPLETED",
        )

        if valid_metadata.get("checksum") != checksum:
            raise RuntimeError(
                f"Checksum mismatch during valid-output recovery: {batch_id}"
            )

        if valid_metadata.get("batch_id") != batch_id:
            raise RuntimeError(
                f"Batch ID mismatch in valid-output metadata: {batch_id}"
            )

    if quarantine_exists:
        quarantine_metadata = read_batch_metadata(
            spark,
            quarantine_path,
            "Quarantine output"
        )

        expected_quarantine_status = (
            "COMPLETED"
            if quarantine_metadata["new_records"] == 0
            else "QUARANTINE_COMMITTED"
        )

        validate_batch_metadata(
            quarantine_metadata,
            expected_batch_id=batch_id,
            expected_checksum=checksum,
            expected_status=expected_quarantine_status,
        )

        if quarantine_metadata.get("checksum") != checksum:
            raise RuntimeError(
                f"Checksum mismatch during quarantine recovery: {batch_id}"
            )

        if quarantine_metadata.get("batch_id") != batch_id:
            raise RuntimeError(
                f"Batch ID mismatch in quarantine metadata: {batch_id}"
            )

        if "quarantine_records" not in quarantine_metadata:
            raise RuntimeError(
                f"Quarantine metadata is missing quarantine_records: {batch_id}"
            )

        actual_quarantine_records = (
            spark.read.parquet(quarantine_path).count()
        )

        expected_quarantine_records = quarantine_metadata.get(
            "quarantine_records",
            quarantine_metadata.get("rejected_records", 0)
        )

        if actual_quarantine_records != expected_quarantine_records:
            raise RuntimeError(
                f"Quarantine record-count mismatch for {batch_id}: "
                f"expected {expected_quarantine_records}, "
                f"found {actual_quarantine_records}"
            )

    if valid_exists:
        expected_valid_records = valid_metadata.get("output_records", 0)
        actual_valid_records = spark.read.parquet(valid_path).count()

        if actual_valid_records != expected_valid_records:
            raise RuntimeError(
                f"Valid output record-count mismatch for {batch_id}: "
                f"expected {expected_valid_records}, "
                f"found {actual_valid_records}"
            )

        expected_quarantine_records = valid_metadata.get(
            "quarantine_records",
            valid_metadata.get("rejected_records", 0)
        )

        if expected_quarantine_records > 0 and not quarantine_exists:
            raise RuntimeError(
                f"Committed valid output is missing quarantine data: {batch_id}"
            )

        if quarantine_exists:
            if quarantine_metadata.get("quarantine_records") != expected_quarantine_records:
                raise RuntimeError(
                    f"Quarantine metadata count mismatch for {batch_id}"
                )

            shared_fields = (
                "batch_id",
                "checksum",
                "input_records",
                "new_records",
                "output_records",
                "quarantine_records",
            )
            for field in shared_fields:
                if valid_metadata.get(field) != quarantine_metadata.get(field):
                    raise RuntimeError(
                        f"Cross-output metadata mismatch for {batch_id}: {field}"
                    )

        print(f"Recovering previously committed batch: {batch_id}")
        return valid_metadata

    # Quarantine exists but valid output does not.
    # This is complete only if no valid new records remain.
    if quarantine_metadata is not None:
        expected_new_records = quarantine_metadata.get("new_records", 0)

        if expected_new_records == 0:
            print(f"Recovering quarantine-only batch: {batch_id}")
            quarantine_metadata["status"] = "COMPLETED"
            return quarantine_metadata

        print(
            f"Quarantine already committed for {batch_id}; "
            "valid output still needs processing."
        )
        return None

    return None


# ---------------------------------------------------------
# 9. QUARANTINE COMMIT
# ---------------------------------------------------------

def commit_quarantine(
    spark,
    rejected_df,
    batch_id,
    checksum,
    quarantine_records,
    batch_metadata
):
    """Write, verify, and commit rejected records for one batch."""

    if quarantine_records == 0:
        return None

    final_quarantine_path = os.path.join(
        QUARANTINE_PATH,
        f"batch_id={batch_id}"
    )

    # Reuse and verify quarantine committed by a previous attempt.
    if os.path.isdir(final_quarantine_path):
        existing_metadata = read_batch_metadata(
            spark,
            final_quarantine_path,
            "Quarantine output"
        )

        if existing_metadata.get("checksum") != checksum:
            raise RuntimeError(
                f"Existing quarantine checksum mismatch: {batch_id}"
            )

        if existing_metadata.get("batch_id") != batch_id:
            raise RuntimeError(
                f"Existing quarantine batch ID mismatch: {batch_id}"
            )

        existing_quarantine_records = existing_metadata.get(
            "quarantine_records",
            existing_metadata.get("rejected_records")
        )

        if existing_quarantine_records != quarantine_records:
            raise RuntimeError(
                f"Existing quarantine metadata count mismatch: {batch_id}"
            )

        existing_count = spark.read.parquet(final_quarantine_path).count()

        if existing_count != quarantine_records:
            raise RuntimeError(
                f"Existing quarantine data count mismatch for {batch_id}: "
                f"expected {quarantine_records}, found {existing_count}"
            )

        print("Previously committed quarantine output verified.")
        return final_quarantine_path

    staging_directory = os.path.join(
        STAGING_PATH,
        f"quarantine_{batch_id}_{uuid.uuid4().hex}"
    )

    os.makedirs(STAGING_PATH, exist_ok=True)

    print(f"Staging quarantine output: {staging_directory}")

    (
        rejected_df.write
        .mode("errorifexists")
        .option("compression", "snappy")
        .parquet(staging_directory)
    )

    staged_df = spark.read.parquet(staging_directory)
    staged_count = staged_df.count()

    if staged_count != quarantine_records:
        raise RuntimeError(
            f"Quarantine staging count mismatch for {batch_id}: "
            f"expected {quarantine_records}, found {staged_count}"
        )

    quarantine_metadata = dict(batch_metadata)

    quarantine_metadata["status"] = (
        "COMPLETED"
        if batch_metadata["new_records"] == 0
        else "QUARANTINE_COMMITTED"
    )

    write_metadata_file(
        spark,
        staging_directory,
        quarantine_metadata
    )

    atomic_rename(
        spark,
        staging_directory,
        final_quarantine_path
    )

    print("Quarantine output committed successfully.")

    return final_quarantine_path


# ---------------------------------------------------------
# 10. INCREMENTAL BATCH PROCESSING
# ---------------------------------------------------------

def process_batches(spark):

    manifest = load_manifest()

    batch_files = sorted(
        glob.glob(os.path.join(INPUT_PATH, "upi_batch_*.csv"))
    )

    if not batch_files:
        print("No input batches found.")
        return

    print("\n========================================")
    print("INCREMENTAL UPI INGESTION")
    print("========================================")
    print(f"Discovered batches: {len(batch_files)}")

    for file_path in batch_files:

        batch_id = os.path.splitext(
            os.path.basename(file_path)
        )[0]

        print("\n----------------------------------------")
        print(f"Processing batch: {batch_id}")
        print("----------------------------------------")

        # 1. Calculate checksum of the original input.
        checksum = file_checksum(file_path)

        previous = manifest["batches"].get(batch_id)

        # 2. Reject changed files with an already-used batch ID.
        if previous and previous.get("checksum") != checksum:
            raise RuntimeError(
                f"Input file changed for existing batch ID: {batch_id}"
            )

        # 3. Skip previously completed batches.
        if (
            previous
            and previous.get("status") == "COMPLETED"
            and previous.get("checksum") == checksum
        ):
            print("Batch already completed. Skipping.")
            continue

        # 4. Recover a previously committed batch if necessary.
        recovered = recover_completed_batch(
            spark,
            batch_id,
            checksum
        )

        if recovered is not None:

            recovered["status"] = "COMPLETED"

            manifest["batches"][batch_id] = recovered

            save_manifest(manifest)

            print("Batch recovered successfully.")
            continue

        final_path = os.path.join(
            OUTPUT_PATH,
            f"batch_id={batch_id}"
        )

        if os.path.exists(final_path):
            raise RuntimeError(
                f"Unexpected existing output directory: {final_path}"
            )

        # 5. Remove abandoned staging directories for this batch only.
        # Recovery has already checked for previously committed outputs.
        cleanup_batch_staging(batch_id)

        # 6. Create and verify an immutable input snapshot.
        snapshot_path, snapshot_checksum = create_input_snapshot(
            file_path,
            batch_id
        )

        try:

            if snapshot_checksum != checksum:
                raise RuntimeError(
                    f"Snapshot checksum mismatch for {batch_id}"
                )

            # 6. Transform the verified snapshot.
            batch_df, rejected_df, input_records, rejected_records = (
                transform_batch(spark, snapshot_path)
            )

            valid_records = input_records - rejected_records

            # 7. Classify exact duplicates and transaction ID conflicts.
            classification = classify_transaction_records(
                spark,
                batch_df,
                rejected_df
            )

            new_df = classification["new_df"]
            quarantine_df = classification["quarantine_df"]
            unique_records = classification["unique_records"]
            new_records = classification["new_records"]
            quarantine_records = classification["quarantine_records"]
            conflict_records = classification["conflict_records"]
            duplicates_skipped = classification["exact_duplicates_skipped"]

            print(f"Input records: {input_records}")
            print(f"Quality-valid records: {valid_records}")
            print(f"Unique valid transaction IDs: {unique_records}")
            print(f"Quality-rejected records: {rejected_records}")
            print(f"Within-batch conflicting records: "
                  f"{classification['within_batch_conflict_records']}")
            print(f"Existing-data conflicting records: "
                  f"{classification['existing_data_conflict_records']}")
            print(f"Exact duplicates skipped: {duplicates_skipped}")
            print(f"New records: {new_records}")
            print(f"Total quarantine records: {quarantine_records}")

            # 8. Prepare auditable batch metadata.
            batch_metadata = {
                "batch_id": batch_id,
                "input_file": os.path.basename(file_path),
                "checksum": checksum,
                "input_records": input_records,
                "valid_records": valid_records,
                "unique_records": unique_records,
                "rejected_records": rejected_records,
                "quality_rejected_records": rejected_records,
                "within_batch_conflicts": classification[
                    "within_batch_conflict_records"
                ],
                "existing_data_conflicts": classification[
                    "existing_data_conflict_records"
                ],
                "conflicting_records": conflict_records,
                "exact_duplicates_within_batch": classification[
                    "exact_duplicates_within_batch"
                ],
                "exact_duplicates_against_existing": classification[
                    "exact_duplicates_against_existing"
                ],
                "exact_duplicates_skipped": duplicates_skipped,
                "quarantine_records": quarantine_records,
                "quarantine_output_path": (
                    os.path.join(
                        QUARANTINE_PATH,
                        f"batch_id={batch_id}"
                    )
                    if quarantine_records > 0
                    else None
                ),
                "new_records": new_records,
                "duplicates_skipped": duplicates_skipped,
                "output_records": new_records,
                "status": "COMPLETED",
                "completed_at": datetime.now(
                    timezone.utc
                ).isoformat(),
            }

            # 9. Commit quality rejections and conflicts to quarantine first.
            commit_quarantine(
                spark,
                quarantine_df,
                batch_id,
                checksum,
                quarantine_records,
                batch_metadata
            )

            # 11. Commit valid records.
            if new_records > 0:

                staging_directory = (
                    f"{STAGING_PATH}/"
                    f"valid_{batch_id}_{uuid.uuid4().hex}"
                )

                print(f"Staging valid output: {staging_directory}")

                new_df = (
                    new_df
                    .drop("original_amount", "original_transaction_timestamp")
                )

                (
                    new_df.write
                    .mode("errorifexists")
                    .option("compression", "snappy")
                    .partitionBy("transaction_date")
                    .parquet(staging_directory)
                )

                staged_df = spark.read.parquet(staging_directory)

                staged_records = staged_df.count()

                if staged_records != new_records:
                    raise RuntimeError(
                        f"Valid staging count mismatch for {batch_id}: "
                        f"expected {new_records}, found {staged_records}"
                    )

                write_metadata_file(
                    spark,
                    staging_directory,
                    batch_metadata
                )

                atomic_rename(
                    spark,
                    staging_directory,
                    final_path
                )

                print("Valid output committed successfully.")

            else:
                print("No new valid records. No Parquet output created.")

            # 12. Validate and update manifest after required outputs are committed.
            validate_batch_metadata(
                batch_metadata,
                expected_batch_id=batch_id,
                expected_checksum=checksum,
                expected_status="COMPLETED",
            )

            manifest["batches"][batch_id] = batch_metadata

            save_manifest(manifest)

            print(f"Batch completed: {batch_id}")

        finally:
            # Do not let a cleanup error hide the original processing error.
            try:
                if os.path.exists(snapshot_path):
                    os.remove(snapshot_path)
                print(f"Input snapshot cleaned up: {batch_id}")
            except OSError as cleanup_error:
                print(
                    f"WARNING: could not remove input snapshot "
                    f"{snapshot_path}: {cleanup_error}"
                )

    print("\n========================================")
    print("INCREMENTAL INGESTION SUMMARY")
    print("========================================")

    completed_batches = sum(
        1
        for batch in manifest["batches"].values()
        if batch.get("status") == "COMPLETED"
    )

    total_new = sum(
        batch.get("new_records", 0)
        for batch in manifest["batches"].values()
        if batch.get("status") == "COMPLETED"
    )

    total_quarantined = sum(
        batch.get(
            "quarantine_records",
            batch.get("rejected_records", 0)
        )
        for batch in manifest["batches"].values()
        if batch.get("status") == "COMPLETED"
    )

    print(f"Completed batches: {completed_batches}")
    print(f"Cumulative new records: {total_new}")
    print(f"Cumulative quarantined records: {total_quarantined}")
    print("Incremental ingestion finished.")


# ---------------------------------------------------------
# 11. MAIN EXECUTION WITH SINGLE-WRITER LOCK
# ---------------------------------------------------------

def main():

    os.makedirs(OUTPUT_PATH, exist_ok=True)
    os.makedirs(QUARANTINE_PATH, exist_ok=True)
    os.makedirs(STAGING_PATH, exist_ok=True)
    os.makedirs(STATE_PATH, exist_ok=True)

    lock_file = open(LOCK_PATH, "a")

    spark = None
    lock_acquired = False

    try:

        # Prevent two ingestion processes from running together.
        try:
            fcntl.flock(
                lock_file.fileno(),
                fcntl.LOCK_EX | fcntl.LOCK_NB
            )
            lock_acquired = True

        except BlockingIOError:
            raise RuntimeError(
                "Another incremental ingestion process is running."
            )

        print("Single-writer lock acquired.")

        spark = (
            SparkSession.builder
            .appName("FINTECH360-Incremental-UPI-Ingestion")
            .getOrCreate()
        )

        process_batches(spark)

    finally:
        try:
            if spark is not None:
                spark.stop()

        finally:
            try:
                if lock_acquired:
                    fcntl.flock(
                        lock_file.fileno(),
                        fcntl.LOCK_UN
                    )
                    print("Ingestion lock released.")

            finally:
                lock_file.close()

if __name__ == "__main__":
    main()
