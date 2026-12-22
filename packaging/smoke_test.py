"""Starts a built app with an empty data folder and checks that it downloads the member list.

python packaging/smoke_test.py path/to/app
"""

import os
import signal
import sqlite3
import subprocess
import sys
import tempfile
import time
from pathlib import Path


def members(database: Path) -> int:
    if not database.exists():
        return 0
    connection = sqlite3.connect(database)
    try:
        return connection.execute("SELECT COUNT(*) FROM members").fetchone()[0]
    except sqlite3.Error:  # still being created
        return 0
    finally:
        connection.close()


def stop(process: subprocess.Popen) -> None:
    # Both the .exe and an extracted AppImage run the app as a child process.
    if sys.platform == "win32":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(process.pid)], capture_output=True)
    else:
        os.killpg(process.pid, signal.SIGTERM)
    process.wait(timeout=20)


def main() -> int:
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        process = subprocess.Popen(
            [str(Path(sys.argv[1]).resolve())], env={**os.environ, "PST_DATA_DIR": folder},
            start_new_session=True)
        try:
            deadline = time.monotonic() + 60
            while time.monotonic() < deadline:
                if process.poll() is not None:
                    print(f"The app stopped by itself with code {process.returncode}")
                    return 1
                if (count := members(Path(folder) / "tracker.db")) >= 400:
                    time.sleep(3)  # long enough to notice a crash while showing the list
                    if process.poll() is not None:
                        print("The app stopped after downloading the member list")
                        return 1
                    print(f"OK: the app started and downloaded {count} members")
                    return 0
                time.sleep(0.5)
            print("The member list was not downloaded within 60 seconds")
            return 1
        finally:
            if process.poll() is None:
                stop(process)


if __name__ == "__main__":
    sys.exit(main())
