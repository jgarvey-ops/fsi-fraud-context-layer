# Deploy on Cloudera AI (`jgarv-cdp-env`)

## Do not rely on Workbench sessions for production demos

Interactive **sessions** use **idle timeout** (default **60 minutes** via `IDLE_MAXIMUM_MINUTES`). Web UIs started inside a session (uvicorn on port 8080, etc.) **stop when the session ends**.

For a **persistent** demo URL, deploy **Applications** (project → **Applications** → **New Application**).

- Applications run in a **dedicated engine** and **do not auto-timeout**; you stop them manually.
- Docs: [Analytical Applications](https://docs.cloudera.com/machine-learning/cloud/applications/topics/ml-applications-c.html)

| Use | Where in CAI | Workload type |
|-----|----------------|---------------|
| Develop / debug | **Sessions** | Times out when idle |
| **Context Service + Streamlit demo** | **Applications** | Persists until stopped |
| Spark maintenance | **Jobs** | Batch; not for HTTP APIs |
| Open-weight LLM inference | **Models** / serving | Model endpoint, not FastAPI app |

---

## Context Service (Application)

1. Open your **project** (git clone `fsi-fraud-context-layer` into the project).
2. **Applications** → **New Application**
3. Settings:
   - **Name:** `fraud-context-api`
   - **Subdomain:** e.g. `fraud-context-api` → stable URL `https://fraud-context-api.<workbench-domain>`
   - **Script:** `cai/apps/start_context_service.py`
   - **Runtime / resources:** Python 3.11+, CPU profile (small is enough for API)
4. **Environment variables** (application-level; override project):

   | Variable | Example |
   |----------|---------|
   | `TRINO_HOST` | Trino coordinator |
   | `TRINO_PORT` | `443` |
   | `TRINO_USER` / `TRINO_PASSWORD` | workspace or service user |
   | `TRINO_CATALOG` | `demobank` |
   | `TRINO_SCHEMA` | `fraud` |
   | `STREAM_INJECTION_DEFAULT` | `false` |

5. **Create Application** → wait for status **Running** → open the application URL.
6. Smoke: `GET /health`, `GET /v1/cases/CASE-002`

The entry script binds **uvicorn** to **`127.0.0.1:$CDSW_APP_PORT`** (assigned by CAI). Do **not** hard-code port 8080 in the Application script field.

**IPython / JupyterLab runtimes:** Application scripts run without `__file__` and with a **live event loop** — entrypoints use `cml_bootstrap.find_project_root()` and start **uvicorn in a subprocess** (not `uvicorn.run()` in-process). Optional env: `FRAUD_CONTEXT_ROOT=/home/cdsw`. To verify wiring only, use script `cai/apps/entry_smoke.py` (serves `smoke_app:app`).

---

## Demo UI (second Application)

1. **New Application** → `fraud-context-ui`, subdomain `fraud-context-ui`
2. **Script:** `cai/apps/start_demo_ui.py`
3. **Environment:**

   | Variable | Value |
   |----------|--------|
   | `CONTEXT_SERVICE_URL` | `https://fraud-context-api.<workbench-domain>` — copy from **API** Application page (no `/health`, no trailing `/`) |
   | `CONTEXT_SERVICE_API_KEY` | Cloudera AI **API key** with Audience **Application** ([API v2 auth](https://docs.cloudera.com/machine-learning/cloud/api/topics/ml-api-v2.html)) |

**UI cannot call `localhost:8080`** when the API is a **different** Application (separate container).

**HTML login page from `/health`:** Browser access uses your SSO session; **server-side `httpx` does not**. Create an API key (Workbench → **User Settings** → **API Keys** → Create → Audience **Application**), store it as `CONTEXT_SERVICE_API_KEY` on the Streamlit Application (use a secret / project env, not git). Verify:

```bash
curl -s -H "authorization: Bearer $CONTEXT_SERVICE_API_KEY" \
  "https://fraud-context-api.<workbench-domain>/health"
```

4. Prefer **read-only** port semantics for stakeholders: script uses `CDSW_READONLY_PORT` when set.

---

## Agent

1. Configure tools from `agent/tools.json` with **`context_service_base_url`** = the **Application** URL of the API (not `localhost`).
2. Open-weight model on CPU/small GPU in the same or another project.

---

## Optional: extend session timeout (development only)

Project or site env `IDLE_MAXIMUM_MINUTES` (max 35000) — see [engine environment variables](https://docs.cloudera.com/machine-learning/cloud/engines/topics/ml-engine-environment-variables.html). This still does not replace **Applications** for shared demos.

---

## Stream injection

- API: `POST /v1/admin/stream/injection` with `{"enabled": true}`
- UI: Streamlit toggle
- CDE: `control/stream_injection.json` on S3 when micro-batch honors injection