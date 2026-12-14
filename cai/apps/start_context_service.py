"""Cloudera AI Application entry — long-running Context Service (FastAPI).

Bind to CDSW_APP_PORT on 127.0.0.1 per:
https://docs.cloudera.com/machine-learning/cloud/applications/topics/ml-applications-c.html
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def main() -> None:
    port = os.environ.get("CDSW_APP_PORT") or os.environ.get("CDSW_READONLY_PORT")
    if not port:
        print("CDSW_APP_PORT or CDSW_READONLY_PORT must be set (CAI Application)", file=sys.stderr)
        sys.exit(1)

    subprocess.check_call(
        [sys.executable, "-m", "pip", "install", "-q", "-e", str(ROOT / "context-service")]
    )
    os.chdir(ROOT)
    subprocess.run(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "context_service.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
        ],
        check=True,
    )


if __name__ == "__main__":
    main()