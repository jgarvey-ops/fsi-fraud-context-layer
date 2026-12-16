"""Minimal FastAPI smoke test for CAI Application wiring (no repo deps)."""

from __future__ import annotations

import sys
from pathlib import Path

for _apps in (Path.cwd() / "cai" / "apps", Path("/home/cdsw") / "cai" / "apps"):
    if (_apps / "cml_bootstrap.py").is_file():
        sys.path.insert(0, str(_apps.resolve()))
        break

from cml_bootstrap import (
    application_ports,
    ensure_pip_install,
    find_project_root,
    serve_uvicorn_subprocess,
    should_run_application_entry,
)


def main() -> None:
    app_port, ro_port = application_ports()
    port = app_port or ro_port
    if not port:
        print("CDSW_APP_PORT or CDSW_READONLY_PORT must be set", file=sys.stderr)
        sys.exit(1)

    root = find_project_root()
    ensure_pip_install(["fastapi", "uvicorn"])
    serve_uvicorn_subprocess(
        app_target="smoke_app:app",
        root=root,
        port=int(port),
    )


if should_run_application_entry():
    main()