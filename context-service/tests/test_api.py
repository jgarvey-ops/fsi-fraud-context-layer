from fastapi.testclient import TestClient

from context_service.main import app

client = TestClient(app)


def test_health():
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_case_002():
    r = client.get("/v1/cases/CASE-002")
    assert r.status_code == 200
    body = r.json()
    assert body["case"]["case_id"] == "CASE-002"


def test_audit_roundtrip_in_memory():
    posted = client.post(
        "/v1/audit/turn",
        json={
            "session_id": "demo-session",
            "turn": 1,
            "tool": "get_case",
            "params_hash": "abc",
            "response_hash": "def",
        },
    )
    assert posted.status_code == 200
    assert posted.json()["persisted"] == "memory"
    listed = client.get("/v1/audit", params={"session_id": "demo-session"})
    assert listed.status_code == 200
    body = listed.json()
    assert body["citations"] == ["iceberg.fraud.context_agent_audit"]
    assert body["rows"][0]["tool"] == "get_case"
    assert "iceberg.fraud.context_agent_audit" in body["trino_sql"]


def test_stream_injection_toggle():
    off = client.post("/v1/admin/stream/injection", json={"enabled": False})
    assert off.json()["stream_injection_enabled"] is False
    on = client.post("/v1/admin/stream/injection", json={"enabled": True})
    assert on.json()["stream_injection_enabled"] is True
    recent = client.get("/v1/stream/recent")
    assert len(recent.json()["events"]) >= 1
