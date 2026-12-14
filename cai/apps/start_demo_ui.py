"""Cloudera AI Application entry — Streamlit fraud demo UI.

Use CDSW_READONLY_PORT when the UI only calls Context Service (read-only to project files).
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def main() -> None:
    port = os.environ.get("CDSW_READONLY_PORT") or os.environ.get("CDSW_APP_PORT")
    if not port:
        print("CDSW_READONLY_PORT or CDSW_APP_PORT must be set (CAI Application)", file=sys.stderr)
        sys.exit(1)

    subprocess.check_call([sys.executable, "-m", "pip", "install", "-q", "-r", str(ROOT / "demo-ui" / "requirements.txt")])
    os.chdir(ROOT)
    subprocess.run(
        [
            sys.executable,
            "-m",
            "streamlit",
            "run",
            "demo-ui/app.py",
            "--server.address",
            "127.0.0.1",
            "--server.port",
            str(port),
            "--server.headless",
            "true",
        ],
        check=True,
    )


if __name__ == "__main__":
    main()