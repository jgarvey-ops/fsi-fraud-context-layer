"""Minimal FastAPI smoke test for CAI Application wiring (no repo deps)."""

from __future__ import annotations

import os
import sys
from pathlib import Path

for _apps in (Path.cwd() / "cai" / "apps", Path("/home/cdsw") / "cai" / "apps"):
    if (_apps / "cml_bootstrap.py").is_file():
        sys.path.insert(0, str(_apps.resolve()))
        break

from cml_bootstrap import application_ports, should_run_application_entry


def main() -> None:
    app_port, ro_port = application_ports()
    port = app_port or ro_port
    if not port:
        print("CDSW_APP_PORT or CDSW_READONLY_PORT must be set", file=sys.stderr)
        sys.exit(1)

    import subprocess

    subprocess.check_call([sys.executable, "-m", "pip", "install", "-q", "fastapi", "uvicorn"])

    from fastapi import FastAPI
    import uvicorn

    app = FastAPI()

    @app.get("/health")
    def health() -> dict[str, object]:
        return {"ok": True, "port": int(port)}

    uvicorn.run(app, host="127.0.0.1", port=int(port))


if should_run_application_entry():
    main()