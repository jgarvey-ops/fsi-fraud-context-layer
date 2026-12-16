"""Cloudera AI Application entry — Streamlit fraud demo UI.

Use CDSW_READONLY_PORT when the UI only calls Context Service (read-only to project files).
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

for _apps in (Path.cwd() / "cai" / "apps", Path("/home/cdsw") / "cai" / "apps"):
    if (_apps / "cml_bootstrap.py").is_file():
        sys.path.insert(0, str(_apps.resolve()))
        break

from cml_bootstrap import application_ports, ensure_pip_install, find_project_root, should_run_application_entry

ROOT = find_project_root()


def main() -> None:
    app_port, ro_port = application_ports()
    port = ro_port or app_port
    if not port:
        print("CDSW_READONLY_PORT or CDSW_APP_PORT must be set (CAI Application)", file=sys.stderr)
        sys.exit(1)

    ensure_pip_install(["-r", str(ROOT / "demo-ui" / "requirements.txt")])
    os.chdir(ROOT)
    if not (os.environ.get("CONTEXT_SERVICE_URL") or "").strip():
        print(
            "WARNING: CONTEXT_SERVICE_URL is not set; demo UI will default to localhost and "
            "will not reach a separate API Application.",
            file=sys.stderr,
        )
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


if should_run_application_entry():
    main()