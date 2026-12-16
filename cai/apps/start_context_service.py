"""Cloudera AI Application entry — long-running Context Service (FastAPI).

Bind to CDSW_APP_PORT on 127.0.0.1 per:
https://docs.cloudera.com/machine-learning/cloud/applications/topics/ml-applications-c.html
"""

from __future__ import annotations

import os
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
    port = app_port or ro_port
    if not port:
        print("CDSW_APP_PORT or CDSW_READONLY_PORT must be set (CAI Application)", file=sys.stderr)
        sys.exit(1)

    ensure_pip_install(["-e", str(ROOT / "context-service")])
    os.chdir(ROOT)
    sys.path.insert(0, str(ROOT / "context-service" / "src"))

    import uvicorn
    from context_service.main import app

    uvicorn.run(app, host="127.0.0.1", port=int(port))


if should_run_application_entry():
    main()