import json
import os
from pathlib import Path

import httpx
import streamlit as st

DEFAULT_BASE = "http://localhost:8080"


def base_url() -> str:
    raw = (os.environ.get("CONTEXT_SERVICE_URL") or DEFAULT_BASE).strip().rstrip("/")
    return raw


def in_cai_application() -> bool:
    return bool(os.environ.get("CDSW_APP_PORT") or os.environ.get("CDSW_READONLY_PORT"))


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


def fetch_json(method: str, url: str, **kwargs) -> tuple[dict | list | None, str | None]:
    """Return (parsed_json, error_message)."""
    headers = {**auth_headers(), **kwargs.pop("headers", {})}
    try:
        with httpx.Client(timeout=kwargs.pop("timeout", 10.0), follow_redirects=True) as client:
            resp = client.request(method, url, headers=headers or None, **kwargs)
    except httpx.HTTPError as exc:
        return None, f"HTTP error: {exc}"

    content_type = (resp.headers.get("content-type") or "").lower()
    text = (resp.text or "").strip()
    if resp.status_code >= 400:
        preview = text[:300] if text else "(empty body)"
        return None, f"HTTP {resp.status_code} from {url}\n{preview}"

    if not text:
        return None, f"Empty response from {url} (status {resp.status_code})"

    if "json" not in content_type and text[0] not in "{[":
        preview = text[:300]
        auth_hint = ""
        if "text/html" in content_type and not api_key():
            auth_hint = (
                "\n\nThis looks like the **Cloudera AI login page**. Server-side calls between "
                "Applications need an API key: User Settings → API Keys → Create → Audience **Application**, "
                "then set **CONTEXT_SERVICE_API_KEY** on this Streamlit Application."
            )
        return None, (
            f"Expected JSON from {url} but got content-type {content_type!r}.\n"
            f"Body preview:\n{preview}{auth_hint}"
        )

    try:
        return json.loads(text), None
    except json.JSONDecodeError as exc:
        return None, f"Invalid JSON from {url}: {exc}\nBody preview:\n{text[:300]}"


def apply_theme() -> None:
    css = Path(__file__).with_name("theme.css").read_text(encoding="utf-8")
    st.markdown(f"<style>{css}</style>", unsafe_allow_html=True)
    st.markdown(
        """
        <p class="cai-kicker">Application</p>
        <h1 class="cai-title">Fraud investigation</h1>
        <p class="cai-subtitle">Review a case, recent events, and the audit table. Queries go through the Context Service.</p>
        """,
        unsafe_allow_html=True,
    )


def main() -> None:
    st.set_page_config(page_title="Fraud investigation", layout="centered")
    apply_theme()
    base = base_url()
    st.caption(f"Context Service · {base}")

    if in_cai_application() and base == DEFAULT_BASE.rstrip("/"):
        st.error(
            "Set **CONTEXT_SERVICE_URL** on this Application to the **API Application URL** "
            "(e.g. `https://fraud-context-api.<workbench-domain>`). "
            "`localhost` only works if the API runs in the **same** engine — separate Applications "
            "cannot reach each other via localhost."
        )
        return

    if in_cai_application() and base.startswith("http://localhost"):
        st.warning(
            "CONTEXT_SERVICE_URL points at localhost. If the Context Service is a **separate** "
            "Application, use its public HTTPS URL instead."
        )

    if in_cai_application() and not api_key():
        st.warning(
            "Set **CONTEXT_SERVICE_API_KEY** (Cloudera AI API key with **Application** audience) "
            "so this UI can call the API Application without a browser session."
        )

    health, err = fetch_json("GET", f"{base}/health", timeout=30.0)
    if err:
        st.error(err)
        st.markdown(
            f"**Checklist:**\n"
            f"1. API Application status is **Running** — open `{base}/health` in your browser.\n"
            f"2. `CONTEXT_SERVICE_URL` matches that base URL (no `/health` suffix, no trailing slash).\n"
            f"3. If you see HTML / login in the preview, create an API key (Audience: **Application**) "
            f"and set `CONTEXT_SERVICE_API_KEY` on this Application.\n"
            f"4. Test: `curl -H \"authorization: Bearer <key>\" {base}/health`"
        )
        return

    injection_on = "on" if health.get("stream_injection_enabled") else "off"
    st.success(f"Running · {health.get('mode')} · Stream injection {injection_on}")

    injection = st.toggle("Stream injection", value=False)
    if st.button("Apply", type="primary"):
        data, err = fetch_json(
            "POST",
            f"{base}/v1/admin/stream/injection",
            json={"enabled": injection},
            timeout=30.0,
        )
        if err:
            st.error(err)
        else:
            st.json(data)

    case_id = st.selectbox("Case", ["CASE-001", "CASE-002", "CASE-003"])
    if st.button("Load case", type="primary"):
        data, err = fetch_json("GET", f"{base}/v1/cases/{case_id}", timeout=60.0)
        if err:
            st.error(err)
        else:
            st.json(data)

    if st.button("Recent events", type="primary"):
        data, err = fetch_json("GET", f"{base}/v1/stream/recent", timeout=60.0)
        if err:
            st.error(err)
        else:
            st.json(data)

    catalog = health.get("trino_catalog", "iceberg")
    schema = health.get("trino_schema", "fraud")
    st.subheader("Audit")
    st.code(
        "SELECT session_id, turn, tool, params_hash, response_hash, event_time\n"
        f"FROM {catalog}.{schema}.context_agent_audit\n"
        "ORDER BY event_time DESC\n"
        "LIMIT 20;",
        language="sql",
    )
    if st.button("Show audit", type="primary"):
        data, err = fetch_json("GET", f"{base}/v1/audit", timeout=60.0)
        if err:
            st.error(err)
        else:
            st.json(data)


if __name__ == "__main__":
    main()