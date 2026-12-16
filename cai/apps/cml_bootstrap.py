"""Helpers for Cloudera AI Application entrypoints (IPython may omit __file__)."""

from __future__ import annotations

import os
import sys
from pathlib import Path


def find_project_root() -> Path:
    """Resolve repo root when the app is run via IPython (no __file__)."""
    for key in ("FRAUD_CONTEXT_ROOT", "PROJECT_ROOT"):
        raw = (os.environ.get(key) or "").strip()
        if raw:
            return Path(raw).expanduser().resolve()

    cwd = Path.cwd().resolve()
    for candidate in (cwd, *cwd.parents):
        if (candidate / "context-service").is_dir() and (candidate / "cai").is_dir():
            return candidate

    cdsw = Path("/home/cdsw")
    if (cdsw / "context-service").is_dir():
        return cdsw.resolve()

    return cwd


def application_ports() -> tuple[str | None, str | None]:
    app_port = os.environ.get("CDSW_APP_PORT")
    ro_port = os.environ.get("CDSW_READONLY_PORT")
    return app_port, ro_port


def should_run_application_entry() -> bool:
    """CAI Applications may execute scripts under IPython without __name__ == '__main__'."""
    app_port, ro_port = application_ports()
    return bool(app_port or ro_port) or __name__ == "__main__"


def ensure_pip_install(args: list[str]) -> None:
    import subprocess

    subprocess.check_call([sys.executable, "-m", "pip", "install", "-q", *args])