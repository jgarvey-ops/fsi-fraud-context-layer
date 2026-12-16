"""Cloudera AI Application entry for the fraud agent.

Application → Script: agent/start_agent.py
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

for _apps in (Path.cwd() / "cai" / "apps", Path("/home/cdsw") / "cai" / "apps"):
    if (_apps / "cml_bootstrap.py").is_file():
        sys.path.insert(0, str(_apps.resolve()))
        break

from cml_bootstrap import (  # noqa: E402
    application_ports,
    ensure_pip_install,
    find_project_root,
    serve_uvicorn_subprocess,
    should_run_application_entry,
)

ROOT = find_project_root()


def main() -> None:
    app_port, ro_port = application_ports()
    port = app_port or ro_port
    if not port:
        print("CDSW_APP_PORT or CDSW_READONLY_PORT must be set (CAI Application)", file=sys.stderr)
        sys.exit(1)

    ensure_pip_install(["-r", str(ROOT / "agent" / "requirements.txt")])
    os.chdir(ROOT)
    if not (os.environ.get("CONTEXT_SERVICE_URL") or "").strip():
        print(
            "WARNING: CONTEXT_SERVICE_URL is not set. The agent will not reach a separate API Application.",
            file=sys.stderr,
        )
    serve_uvicorn_subprocess(
        app_target="agent.service:app",
        root=ROOT,
        port=int(port),
    )


if should_run_application_entry():
    main()
