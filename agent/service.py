"""Tool-calling fraud agent.

Calls the Context Service over HTTP. If AGENT_MODEL_PATH points at a GGUF and
llama-cpp-python is installed, a local 3B model chooses tools. Otherwise a
small rules router handles the demo questions.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path
from typing import Any

import httpx
from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

ROOT = Path(__file__).resolve().parents[1]
TOOLS_PATH = ROOT / "agent" / "tools.json"

CASE_RE = re.compile(r"CASE-\d+", re.IGNORECASE)
PARTY_RE = re.compile(r"pty-[a-z]+-\d+", re.IGNORECASE)

TOOL_SPECS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "get_case",
            "description": "Fetch case dossier, alerts, and timeline with citations",
            "parameters": {
                "type": "object",
                "properties": {"case_id": {"type": "string"}},
                "required": ["case_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_customer_history",
            "description": "90-day customer transaction summary",
            "parameters": {
                "type": "object",
                "properties": {"party_id": {"type": "string"}},
                "required": ["party_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_recent_stream",
            "description": "Recent simulated stream events from the lake",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "log_agent_turn",
            "description": "Append an audit record. The agent calls this itself; the model should not.",
            "parameters": {
                "type": "object",
                "properties": {
                    "session_id": {"type": "string"},
                    "turn": {"type": "integer"},
                    "tool": {"type": "string"},
                    "params_hash": {"type": "string"},
                    "response_hash": {"type": "string"},
                },
                "required": ["session_id", "turn", "tool", "params_hash", "response_hash"],
            },
        },
    },
]


class ChatRequest(BaseModel):
    message: str
    session_id: str = "demo-session"


class ChatResponse(BaseModel):
    answer: str
    tool: str
    tool_result: dict[str, Any] = Field(default_factory=dict)
    mode: str
    citations: list[str] = Field(default_factory=list)


app = FastAPI(title="Fraud Investigation Agent", version="0.1.0")


def context_base_url() -> str:
    env = (os.environ.get("CONTEXT_SERVICE_URL") or "").strip().rstrip("/")
    if env:
        return env
    if TOOLS_PATH.is_file():
        data = json.loads(TOOLS_PATH.read_text(encoding="utf-8"))
        raw = (data.get("context_service_base_url") or "").strip().rstrip("/")
        if raw:
            return raw
    return "http://localhost:8080"


def api_key() -> str | None:
    for name in ("CONTEXT_SERVICE_API_KEY", "CDSW_API_KEY", "CAI_API_KEY"):
        value = (os.environ.get(name) or "").strip()
        if value:
            return value
    return None


def auth_headers() -> dict[str, str]:
    key = api_key()
    if not key:
        return {}
    return {"Authorization": f"Bearer {key}"}


def model_path() -> str | None:
    raw = (os.environ.get("AGENT_MODEL_PATH") or "").strip()
    return raw or None


def model_available() -> bool:
    path = model_path()
    if not path or not Path(path).is_file():
        return False
    try:
        import llama_cpp  # noqa: F401
    except ImportError:
        return False
    return True


def call_context(method: str, path: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
    url = context_base_url() + path
    with httpx.Client(timeout=30.0, follow_redirects=True) as client:
        response = client.request(method, url, headers=auth_headers() or None, json=body)
    text = response.text or ""
    content_type = (response.headers.get("content-type") or "").lower()
    if response.status_code >= 400:
        raise RuntimeError(f"HTTP {response.status_code} from {url}: {text[:300]}")
    if "json" not in content_type and text[:1] not in "{[":
        raise RuntimeError(
            f"Expected JSON from {url} but got {content_type!r}. "
            "Set CONTEXT_SERVICE_API_KEY (Audience: Application) on this Application."
        )
    parsed = response.json()
    if not isinstance(parsed, dict):
        return {"result": parsed}
    return parsed


def run_tool(name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    if name == "get_case":
        case_id = str(arguments["case_id"])
        return call_context("GET", f"/v1/cases/{case_id}")
    if name == "get_customer_history":
        party_id = str(arguments["party_id"])
        return call_context("GET", f"/v1/customers/{party_id}/history?days=90")
    if name == "get_recent_stream":
        return call_context("GET", "/v1/stream/recent?limit=20")
    if name == "log_agent_turn":
        return call_context("POST", "/v1/audit/turn", arguments)
    raise RuntimeError(f"Unknown tool {name}")


def choose_tool(message: str) -> tuple[str, dict[str, Any]]:
    """Rules router used when no local GGUF model is loaded."""
    case = CASE_RE.search(message)
    party = PARTY_RE.search(message)
    lowered = message.lower()
    if any(word in lowered for word in ("stream", "recent alert", "new alert", "what came in")):
        return "get_recent_stream", {}
    if party and any(word in lowered for word in ("history", "customer", "90", "transaction")):
        return "get_customer_history", {"party_id": party.group(0)}
    if case:
        return "get_case", {"case_id": case.group(0).upper()}
    if party:
        return "get_customer_history", {"party_id": party.group(0)}
    return "get_recent_stream", {}


def _citations(payload: dict[str, Any]) -> list[str]:
    raw = payload.get("citations") or []
    return [str(item) for item in raw]


def format_answer(tool: str, payload: dict[str, Any]) -> str:
    citations = _citations(payload)
    cite = f" Sources: {', '.join(citations)}." if citations else ""
    if tool == "get_case":
        case = payload.get("case") or {}
        alerts = payload.get("alerts") or []
        alert_bits = ", ".join(
            f"{a.get('alert_id')} ({a.get('typology')}, score {a.get('score')})" for a in alerts
        ) or "no alerts in the dossier"
        return (
            f"{case.get('case_id', 'Case')} is {case.get('status', 'unknown')}: "
            f"{case.get('summary', '')} Alerts: {alert_bits}.{cite}"
        )
    if tool == "get_customer_history":
        customer = payload.get("customer") or {}
        txns = payload.get("recent_transactions") or []
        return (
            f"{customer.get('display_name', payload.get('party_id'))} "
            f"({customer.get('segment')}, risk {customer.get('risk_tier')}) "
            f"has {len(txns)} recent transactions in the 90-day window.{cite}"
        )
    events = payload.get("events") or []
    return f"{len(events)} recent stream events.{cite}"


def audit(session_id: str, tool: str, arguments: dict[str, Any], payload: dict[str, Any]) -> None:
    body = {
        "session_id": session_id,
        "turn": 1,
        "tool": tool,
        "params_hash": hashlib.sha256(json.dumps(arguments, sort_keys=True).encode()).hexdigest()[:16],
        "response_hash": hashlib.sha256(json.dumps(payload, sort_keys=True, default=str).encode()).hexdigest()[:16],
    }
    try:
        run_tool("log_agent_turn", body)
    except RuntimeError:
        return


def llm_tool_call(message: str) -> tuple[str, dict[str, Any]] | None:
    path = model_path()
    if not path or not model_available():
        return None
    from llama_cpp import Llama

    llm = Llama(model_path=path, n_ctx=4096, n_threads=int(os.environ.get("AGENT_N_THREADS", "4")), verbose=False)
    result = llm.create_chat_completion(
        messages=[
            {
                "role": "system",
                "content": (
                    "You are a financial-crime analyst assistant. "
                    "Use a tool to fetch governed context. Do not invent case facts."
                ),
            },
            {"role": "user", "content": message},
        ],
        tools=[spec for spec in TOOL_SPECS if spec["function"]["name"] != "log_agent_turn"],
        tool_choice="auto",
    )
    message_out = result["choices"][0]["message"]
    calls = message_out.get("tool_calls") or []
    if not calls:
        return None
    function = calls[0]["function"]
    raw_args = function.get("arguments") or "{}"
    arguments = json.loads(raw_args) if isinstance(raw_args, str) else raw_args
    return function["name"], arguments


def answer_question(message: str, session_id: str) -> ChatResponse:
    mode = "rules"
    chosen = llm_tool_call(message)
    if chosen:
        mode = "llama"
        tool, arguments = chosen
    else:
        tool, arguments = choose_tool(message)
    payload = run_tool(tool, arguments)
    audit(session_id, tool, arguments, payload)
    return ChatResponse(
        answer=format_answer(tool, payload),
        tool=tool,
        tool_result=payload,
        mode=mode,
        citations=_citations(payload),
    )


@app.get("/health")
def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "context_service_url": context_base_url(),
        "mode": "llama" if model_available() else "rules",
        "model_path": model_path(),
    }


@app.post("/v1/chat", response_model=ChatResponse)
def chat(body: ChatRequest) -> ChatResponse:
    return answer_question(body.message, body.session_id)


@app.get("/", response_class=HTMLResponse)
def home() -> str:
    return """<!doctype html>
<html><head><meta charset="utf-8"><title>Fraud agent</title></head>
<body>
<h1>Fraud investigation agent</h1>
<p>Asks the Context Service. Uses a local GGUF model when <code>AGENT_MODEL_PATH</code> is set; otherwise a rules router.</p>
<textarea id="q" rows="4" cols="80">Summarize CASE-002 and the customer’s recent activity.</textarea><br>
<button id="go">Ask</button>
<pre id="out"></pre>
<script>
document.getElementById("go").onclick = async () => {
  const res = await fetch("/v1/chat", {
    method: "POST",
    headers: {"content-type": "application/json"},
    body: JSON.stringify({message: document.getElementById("q").value})
  });
  document.getElementById("out").textContent = await res.text();
};
</script>
</body></html>
"""
