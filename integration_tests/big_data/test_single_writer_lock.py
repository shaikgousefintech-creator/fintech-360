
import fcntl
import os
import subprocess
import sys
import shutil

from tests.test_config import make_test_root

TEST_DIR = str(make_test_root("single_writer_lock_test"))

LOCK_FILE = os.path.join(TEST_DIR, "test.lock")

CHILD_CODE = r"""
import fcntl
import sys

with open(sys.argv[1], "a") as lock_file:
    try:
        fcntl.flock(
            lock_file.fileno(),
            fcntl.LOCK_EX | fcntl.LOCK_NB
        )
        print("ACQUIRED")
    except BlockingIOError:
        print("BLOCKED")
"""

try:
    # Process 1 acquires the exclusive lock.
    with open(LOCK_FILE, "a") as parent_lock:
        fcntl.flock(parent_lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        print("Process 1: LOCK ACQUIRED")

        # Process 2 must be blocked while Process 1 holds the lock.
        result = subprocess.run(
            [sys.executable, "-c", CHILD_CODE, LOCK_FILE],
            capture_output=True,
            text=True
        )
        print("Process 2 while locked:", result.stdout.strip())

        assert result.returncode == 0
        assert "BLOCKED" in result.stdout

        # Release Process 1's lock.
        fcntl.flock(parent_lock.fileno(), fcntl.LOCK_UN)
        print("Process 1: LOCK RELEASED")

    # Process 2 should now be able to acquire the lock.
    result = subprocess.run(
        [sys.executable, "-c", CHILD_CODE, LOCK_FILE],
        capture_output=True,
        text=True
    )
    print("Process 2 after release:", result.stdout.strip())

    assert result.returncode == 0
    assert "ACQUIRED" in result.stdout

    print("PASS: Single-writer locking test completed.")

finally:
    shutil.rmtree(TEST_DIR, ignore_errors=True)
