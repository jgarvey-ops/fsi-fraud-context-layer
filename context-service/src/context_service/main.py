from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from context_service.config import settings
from context_service.fixture_store import FixtureStore
from context_service.sql_names import qualified_table
from context_service.state import runtime
from context_service.trino_backend import TrinoBackend, TrinoQueryError, parse_trino_endpoint

app = FastAPI(title="Fraud Context Service", version="0.1.0")

store = FixtureStore(settings.fixtures_dir)
runtime.stream_injection_enabled = settings.stream_injection_default
_trino: TrinoBackend | None = TrinoBackend(settings) if settings.trino_enabled() else None

SCRIPTED_ALERTS_PATH = Path("synthetic/scripted_alerts.yaml")


class InjectionBody(BaseModel):
    enabled: bool


class AuditTurnBody(BaseModel):
    session_id: str
    turn: int
    tool: str
    params_hash: str
    response_hash: str


def _table(name: str) -> str:
    return qualified_table(settings.trino_catalog, settings.trino_schema, name)


def _backend():
    if settings.trino_enabled():
        return _trino
    return None


def _trino_endpoint() -> str | None:
    if not settings.trino_enabled():
        return None
    try:
        host, port, scheme = parse_trino_endpoint(
            settings.trino_host or "",
            settings.trino_port,
            settings.trino_http_scheme,
        )
    except TrinoQueryError:
        return None
    return f"{scheme}://{host}:{port}"


def _trino_or_502() -> TrinoBackend:
    backend = _backend()
    if backend is None:
        raise HTTPException(status_code=503, detail="Trino is not configured")
    return backend


@app.get("/health")
def health() -> dict[str, Any]:
    body: dict[str, Any] = {
        "status": "ok",
        "mode": "trino" if settings.trino_enabled() else "fixtures",
        "trino_catalog": settings.trino_catalog,
        "trino_schema": settings.trino_schema,
        "trino_endpoint": _trino_endpoint(),
        "stream_injection_enabled": runtime.stream_injection_enabled,
    }
    if settings.trino_enabled() and _trino is not None:
        try:
            _trino.ping()
            body["trino_ok"] = True
        except TrinoQueryError as exc:
            body["trino_ok"] = False
            body["trino_error"] = str(exc)
    return body


@app.get("/v1/cases/{case_id}")
def get_case(case_id: str) -> dict[str, Any]:
    if settings.trino_enabled():
        backend = _trino_or_502()
        try:
            case = next((c for c in backend.cases() if c.get("case_id") == case_id), None)
            alerts = backend.alerts_for_case(case_id)
            timeline = backend.case_timeline(case_id)
        except TrinoQueryError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
    else:
        case = next((c for c in store.cases() if c["case_id"] == case_id), None)
        alerts = store.alerts_for_case(case_id)
        timeline = store.case_timeline(case_id)
    if not case:
        raise HTTPException(status_code=404, detail="case not found")
    return {
        "case": case,
        "alerts": alerts,
        "timeline": timeline,
        "citations": [
            f"{_table('gold_cases')}(case_id={case_id})",
            f"{_table('silver_fraud_alerts')}(case_id={case_id})",
        ],
    }


@app.get("/v1/customers/{party_id}/history")
def customer_history(party_id: str, days: int = 90) -> dict[str, Any]:
    if settings.trino_enabled():
        backend = _trino_or_502()
        try:
            customer = backend.customer(party_id)
            txns = backend.transactions_for_party(party_id, limit=100)
        except TrinoQueryError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
    else:
        customer = store.customer(party_id)
        txns = store.transactions_for_party(party_id, limit=100)
    if not customer:
        raise HTTPException(status_code=404, detail="party not found")
    redacted = {**customer, "tax_id_token": "***"}
    return {
        "party_id": party_id,
        "window_days": days,
        "customer": redacted,
        "recent_transactions": txns,
        "citations": [f"{_table('silver_transactions')}(party_id={party_id})"],
    }


@app.get("/v1/stream/recent")
def stream_recent(limit: int = 20) -> dict[str, Any]:
    if settings.trino_enabled():
        backend = _trino_or_502()
        try:
            events = list(backend.stream_events(limit=limit))
        except TrinoQueryError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
    else:
        events = list(store.stream_events(limit=limit))
    if runtime.stream_injection_enabled:
        events = runtime.injected_events + events
    return {
        "stream_injection_enabled": runtime.stream_injection_enabled,
        "events": events[:limit],
        "citations": [_table("silver_stream_events")],
    }


@app.post("/v1/admin/stream/injection")
def set_injection(body: InjectionBody) -> dict[str, Any]:
    runtime.stream_injection_enabled = body.enabled
    if body.enabled:
        runtime.injected_events = _load_scripted_injection_events()
    else:
        runtime.injected_events = []
    return {
        "stream_injection_enabled": runtime.stream_injection_enabled,
        "injected_count": len(runtime.injected_events),
    }


@app.post("/v1/audit/turn")
def audit_turn(body: AuditTurnBody) -> dict[str, Any]:
    row = body.model_dump()
    if settings.trino_enabled():
        backend = _trino_or_502()
        try:
            backend.append_audit(row)
        except TrinoQueryError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        persisted = "trino"
    else:
        runtime.audit_rows.append(
            {**row, "event_time": datetime.now(timezone.utc).isoformat()}
        )
        persisted = "memory"
    return {"status": "accepted", "session_id": body.session_id, "persisted": persisted}


@app.get("/v1/audit")
def list_audit(limit: int = 20, session_id: str | None = None) -> dict[str, Any]:
    if settings.trino_enabled():
        backend = _trino_or_502()
        try:
            rows = backend.list_audit(limit=limit, session_id=session_id)
        except TrinoQueryError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
    else:
        rows = list(reversed(runtime.audit_rows))
        if session_id:
            rows = [row for row in rows if row.get("session_id") == session_id]
        rows = rows[:limit]
    return {
        "rows": rows,
        "citations": [_table("context_agent_audit")],
        "trino_sql": (
            f"SELECT session_id, turn, tool, params_hash, response_hash, event_time "
            f"FROM {_table('context_agent_audit')} "
            f"ORDER BY event_time DESC LIMIT {int(limit)}"
        ),
    }


def _load_scripted_injection_events() -> list[dict[str, Any]]:
    if not SCRIPTED_ALERTS_PATH.is_file():
        return []
    data = yaml.safe_load(SCRIPTED_ALERTS_PATH.read_text(encoding="utf-8")) or {}
    events: list[dict[str, Any]] = []
    for item in data.get("injection", []):
        events.append(
            {
                "event_id": item.get("alert_id", "inject-unknown"),
                "stream_type": "scripted_alert",
                "case_id": item.get("case_id"),
                "typology": item.get("typology"),
                "severity": item.get("severity"),
                "narrative": item.get("narrative"),
                "event_time": "2025-10-14T23:00:00Z",
            }
        )
    return events
