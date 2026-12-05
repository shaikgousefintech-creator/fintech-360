import os
import shutil

from pyspark.sql import SparkSession

from tests.test_config import make_test_root

TEST_ROOT = str(make_test_root("rename_test"))

spark = (
    SparkSession.builder
    .appName("FINTECH360-Rename-Safety-Test")
    .getOrCreate()
)

try:
    # Test Hadoop directory rename.
    source_dir = f"{TEST_ROOT}/hadoop_source"
    target_dir = f"{TEST_ROOT}/hadoop_target"
    os.makedirs(source_dir)

    with open(f"{source_dir}/test.txt", "w") as file:
        file.write("Hadoop rename test")

    conf = spark._jsc.hadoopConfiguration()
    source = spark._jvm.org.apache.hadoop.fs.Path(source_dir)
    target = spark._jvm.org.apache.hadoop.fs.Path(target_dir)
    filesystem = source.getFileSystem(conf)

    print("\n--- HADOOP RENAME TEST ---")
    result = filesystem.rename(source, target)
    print("Rename returned:", result)
    print("Source exists:", filesystem.exists(source))
    print("Target exists:", filesystem.exists(target))
    print("Target file exists:",
          filesystem.exists(
              spark._jvm.org.apache.hadoop.fs.Path(
                  f"{target_dir}/test.txt"
              )
          ))

    assert result
    assert not filesystem.exists(source)
    assert filesystem.exists(target)

    # Test Python os.replace for manifest-style file replacement.
    old_file = f"{TEST_ROOT}/manifest.json"
    temp_file = f"{TEST_ROOT}/manifest.json.tmp"

    with open(old_file, "w") as file:
        file.write('{"version": 1}')

    with open(temp_file, "w") as file:
        file.write('{"version": 2}')
        file.flush()
        os.fsync(file.fileno())

    print("\n--- PYTHON OS.REPLACE TEST ---")
    os.replace(temp_file, old_file)

    with open(old_file, "r") as file:
        content = file.read()

    print("Final manifest content:", content)
    print("Temporary file exists:", os.path.exists(temp_file))
    assert content == '{"version": 2}'
    assert not os.path.exists(temp_file)

    print("\nPASS: Both rename operations completed successfully.")

finally:
    spark.stop()
    shutil.rmtree(TEST_ROOT, ignore_errors=True)
