import json
import os

import httpx
import streamlit as st

DEFAULT_BASE = "http://localhost:8080"


def base_url() -> str:
    raw = (os.environ.get("CONTEXT_SERVICE_URL") or DEFAULT_BASE).strip().rstrip("/")
    return raw


def in_cai_application() -> bool:
    return bool(os.environ.get("CDSW_APP_PORT") or os.environ.get("CDSW_READONLY_PORT"))


def fetch_json(method: str, url: str, **kwargs) -> tuple[dict | list | None, str | None]:
    """Return (parsed_json, error_message)."""
    try:
        with httpx.Client(timeout=kwargs.pop("timeout", 10.0), follow_redirects=True) as client:
            resp = client.request(method, url, **kwargs)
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
        return None, (
            f"Expected JSON from {url} but got content-type {content_type!r}.\n"
            f"Often this is an HTML login or error page — check CONTEXT_SERVICE_URL.\n"
            f"Body preview:\n{preview}"
        )

    try:
        return json.loads(text), None
    except json.JSONDecodeError as exc:
        return None, f"Invalid JSON from {url}: {exc}\nBody preview:\n{text[:300]}"


def main() -> None:
    base = base_url()
    st.title("FSI Fraud Context — Demo")
    st.caption(f"Context Service: `{base}`")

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

    health, err = fetch_json("GET", f"{base}/health", timeout=5.0)
    if err:
        st.error(err)
        st.markdown(
            f"**Checklist:**\n"
            f"1. API Application status is **Running** — open `{base}/health` in your browser.\n"
            f"2. `CONTEXT_SERVICE_URL` matches that base URL (no `/health` suffix, no trailing slash).\n"
            f"3. If browser shows JSON but this UI does not, the workbench may require auth on "
            f"server-side calls — ask your admin or open the API URL in a tab while logged in."
        )
        return

    st.success(
        f"Mode: {health.get('mode')} | injection={health.get('stream_injection_enabled')}"
    )

    injection = st.toggle("Stream injection (scripted alerts)", value=False)
    if st.button("Apply injection setting"):
        data, err = fetch_json(
            "POST",
            f"{base}/v1/admin/stream/injection",
            json={"enabled": injection},
            timeout=10.0,
        )
        if err:
            st.error(err)
        else:
            st.json(data)

    case_id = st.selectbox("Case", ["CASE-001", "CASE-002", "CASE-003"])
    if st.button("Load case dossier"):
        data, err = fetch_json("GET", f"{base}/v1/cases/{case_id}", timeout=15.0)
        if err:
            st.error(err)
        else:
            st.json(data)

    if st.button("Recent stream"):
        data, err = fetch_json("GET", f"{base}/v1/stream/recent", timeout=15.0)
        if err:
            st.error(err)
        else:
            st.json(data)


if __name__ == "__main__":
    main()