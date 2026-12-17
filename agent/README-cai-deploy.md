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
   | `TRINO_HOST` | Trino coordinator hostname |
   | `TRINO_PORT` | `443` |
   | `TRINO_HTTP_SCHEME` | `https` |
   | `TRINO_USER` | CDP **workload user name** (profile page), not the SSO login |
   | `TRINO_PASSWORD` | CDP **workload password**. A login password returns Knox 401 |
   | `TRINO_AUTH` | `basic` (default) or `jwt` |
   | `TRINO_JWT` | Knox token when `TRINO_AUTH=jwt` |
   | `TRINO_CATALOG` | `iceberg` |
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

**Script:** `agent/start_agent.py` (this is the file the Application **Script** field must point at).

1. Same project → **Applications** → **New Application**.
2. **Name:** `fraud-agent`. **Subdomain:** `fraud-agent`. **Script:** `agent/start_agent.py`.
3. Runtime: Python 3.11, CPU profile (~8 GB RAM if you load a 3B GGUF).
4. Environment:

   | Variable | Value |
   |----------|--------|
   | `CONTEXT_SERVICE_URL` | API Application URL, no trailing slash |
   | `CONTEXT_SERVICE_API_KEY` | API key, Audience **Application** |
   | `AGENT_MODEL_PATH` | optional absolute path to a GGUF (for example Llama 3.2 3B Instruct Q4). Leave unset to use the rules router. |

5. `agent/tools.json` lists the HTTP paths. The service reads those names and calls `CONTEXT_SERVICE_URL`. Do not set the base URL to `localhost` when the API is another Application.
6. Open `https://fraud-agent.<workbench-domain>/` and ask about `CASE-002`. `/health` reports `"mode": "rules"` or `"mode": "llama"`.

Install `llama-cpp-python` in the project only when `AGENT_MODEL_PATH` is set. The starter does not download the model (that exceeds the application startup timeout).

---

## Optional: extend session timeout (development only)

Project or site env `IDLE_MAXIMUM_MINUTES` (max 35000) — see [engine environment variables](https://docs.cloudera.com/machine-learning/cloud/engines/topics/ml-engine-environment-variables.html). This still does not replace **Applications** for shared demos.

---

## Stream injection

- API: `POST /v1/admin/stream/injection` with `{"enabled": true}`
- UI: Streamlit toggle
- CDE: `control/stream_injection.json` on S3 when micro-batch honors injection