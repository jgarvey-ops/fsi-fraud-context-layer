from agent.service import ChatRequest, choose_tool, format_answer


def test_choose_case_tool():
    name, args = choose_tool("Summarize CASE-002 and the customer’s recent activity.")
    assert name == "get_case"
    assert args == {"case_id": "CASE-002"}


def test_choose_stream_tool():
    name, args = choose_tool("Any new stream events?")
    assert name == "get_recent_stream"
    assert args == {}


def test_format_case_includes_citation():
    text = format_answer(
        "get_case",
        {
            "case": {"case_id": "CASE-002", "status": "investigating", "summary": "ATO device."},
            "alerts": [{"alert_id": "frd-1", "typology": "account_takeover_device", "score": 0.81}],
            "citations": ["demobank.fraud.silver_fraud_alerts(case_id=CASE-002)"],
        },
    )
    assert "CASE-002" in text
    assert "demobank.fraud.silver_fraud_alerts" in text


def test_chat_uses_context_service(monkeypatch):
    from fastapi.testclient import TestClient

    from agent.service import app

    def fake_run(name, arguments):
        assert name == "get_case"
        return {
            "case": {"case_id": "CASE-002", "status": "investigating", "summary": "ATO."},
            "alerts": [],
            "citations": ["demobank.fraud.gold_cases(case_id=CASE-002)"],
        }

    monkeypatch.setattr("agent.service.run_tool", fake_run)
    monkeypatch.setattr("agent.service.audit", lambda *args, **kwargs: None)
    client = TestClient(app)
    response = client.post("/v1/chat", json=ChatRequest(message="Open CASE-002").model_dump())
    assert response.status_code == 200
    body = response.json()
    assert body["tool"] == "get_case"
    assert body["mode"] == "rules"
    assert "CASE-002" in body["answer"]
