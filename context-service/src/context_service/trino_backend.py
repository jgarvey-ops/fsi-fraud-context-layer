from __future__ import annotations

from typing import Any

from context_service.config import Settings
from context_service.sql_names import qualified_table

AUDIT_COLUMNS = (
    "session_id",
    "turn",
    "tool",
    "params_hash",
    "response_hash",
    "event_time",
)


class TrinoQueryError(RuntimeError):
    pass


class TrinoBackend:
    """Read governed tables and append agent audit rows through Trino."""

    kind = "trino"

    def __init__(self, settings: Settings, connect=None) -> None:
        self.settings = settings
        self._connect = connect or connect_trino
        self._audit_ready = False

    def table(self, name: str) -> str:
        return qualified_table(self.settings.trino_catalog, self.settings.trino_schema, name)

    def ping(self) -> None:
        self._query("SELECT 1 AS ok")

    def cases(self) -> list[dict[str, Any]]:
        return self._query(f"SELECT * FROM {self.table('gold_cases')}")

    def case_timeline(self, case_id: str) -> list[dict[str, Any]]:
        return self._query(
            f"SELECT * FROM {self.table('gold_case_timeline')} WHERE case_id = ?",
            [case_id],
        )

    def alerts_for_case(self, case_id: str) -> list[dict[str, Any]]:
        return self._query(
            f"SELECT * FROM {self.table('silver_fraud_alerts')} WHERE case_id = ?",
            [case_id],
        )

    def customer(self, party_id: str) -> dict[str, Any] | None:
        rows = self._query(
            f"SELECT * FROM {self.table('silver_customers')} WHERE party_id = ?",
            [party_id],
        )
        return rows[0] if rows else None

    def transactions_for_party(self, party_id: str, limit: int = 50) -> list[dict[str, Any]]:
        return self._query(
            f"SELECT * FROM {self.table('silver_transactions')} WHERE party_id = ? LIMIT {int(limit)}",
            [party_id],
        )

    def stream_events(self, limit: int = 20) -> list[dict[str, Any]]:
        try:
            return self._query(
                f"SELECT * FROM {self.table('silver_stream_events')} "
                f"ORDER BY event_time DESC LIMIT {int(limit)}"
            )
        except TrinoQueryError as exc:
            if "TABLE_NOT_FOUND" in str(exc) or "does not exist" in str(exc).lower():
                return []
            raise

    def append_audit(self, row: dict[str, Any]) -> None:
        self._ensure_audit_table()
        table = self.table("context_agent_audit")
        self._execute(
            f"INSERT INTO {table} "
            "(session_id, turn, tool, params_hash, response_hash, event_time) "
            "SELECT ?, ?, ?, ?, ?, current_timestamp",
            [
                row["session_id"],
                int(row["turn"]),
                row["tool"],
                row["params_hash"],
                row["response_hash"],
            ],
        )

    def list_audit(self, limit: int = 20, session_id: str | None = None) -> list[dict[str, Any]]:
        self._ensure_audit_table()
        table = self.table("context_agent_audit")
        columns = ", ".join(AUDIT_COLUMNS)
        if session_id:
            return self._query(
                f"SELECT {columns} FROM {table} WHERE session_id = ? "
                f"ORDER BY event_time DESC LIMIT {int(limit)}",
                [session_id],
            )
        return self._query(
            f"SELECT {columns} FROM {table} ORDER BY event_time DESC LIMIT {int(limit)}"
        )

    def _ensure_audit_table(self) -> None:
        if self._audit_ready or not self.settings.trino_auto_create_audit:
            self._audit_ready = True
            return
        table = self.table("context_agent_audit")
        self._execute(
            f"CREATE TABLE IF NOT EXISTS {table} ("
            " session_id varchar,"
            " turn integer,"
            " tool varchar,"
            " params_hash varchar,"
            " response_hash varchar,"
            " event_time timestamp(6) with time zone"
            ") WITH (format = 'PARQUET')"
        )
        self._audit_ready = True

    def _query(self, sql: str, params: list[Any] | None = None) -> list[dict[str, Any]]:
        return self._execute(sql, params, fetch=True)

    def _execute(
        self, sql: str, params: list[Any] | None = None, fetch: bool = False
    ) -> list[dict[str, Any]]:
        try:
            conn = self._connect(self.settings)
        except TrinoQueryError:
            raise
        except Exception as exc:
            raise TrinoQueryError(f"Trino connection failed: {exc}") from exc
        try:
            cursor = conn.cursor()
            cursor.execute(sql, params or None)
            if not fetch:
                return []
            description = cursor.description or []
            columns = [col[0] for col in description]
            return [dict(zip(columns, [_cell(value) for value in row], strict=True)) for row in cursor.fetchall()]
        except TrinoQueryError:
            raise
        except Exception as exc:
            raise TrinoQueryError(str(exc)) from exc
        finally:
            close = getattr(conn, "close", None)
            if close:
                close()


def parse_trino_endpoint(host: str, port: int, http_scheme: str) -> tuple[str, int, str]:
    """Turn a hostname or a pasted Cloudera JDBC URL into host, port, and http(s).

    Cloudera Data Warehouse shows URLs like
    jdbc:trino://context-vw.example.cloudera.site:443
    The Python client needs the hostname only and scheme https. Passing the JDBC
    string through produces jdbc://jdbc:trino://host:443:443, which requests cannot open.
    """
    raw = (host or "").strip()
    scheme = (http_scheme or "https").strip().lower()
    if raw.lower().startswith("jdbc:"):
        raw = raw.split(":", 1)[1]
        scheme = "https"
    for prefix, implied in (("https://", "https"), ("http://", "http"), ("trino://", "https")):
        if raw.lower().startswith(prefix):
            raw = raw[len(prefix) :]
            scheme = implied
            break
    raw = raw.split("/", 1)[0].split("?", 1)[0]
    if "@" in raw:
        raw = raw.rsplit("@", 1)[1]
    if raw.count(":") == 1:
        hostname, port_text = raw.rsplit(":", 1)
        if port_text.isdigit():
            raw = hostname
            port = int(port_text)
    if scheme not in ("http", "https"):
        scheme = "https"
    if not raw:
        raise TrinoQueryError("TRINO_HOST is empty after parsing the Trino URL")
    return raw, port, scheme


def build_auth(settings: Settings):
    """Knox in front of a CDW Trino warehouse returns 401 for the CDP login password.

    Use the workload username plus workload password (TRINO_AUTH=basic), or a Knox
    JWT as a bearer token (TRINO_AUTH=jwt).
    """
    mode = (settings.trino_auth or "basic").strip().lower()
    password = (settings.trino_password or "").strip()
    token = (settings.trino_jwt or "").strip() or password
    if mode == "jwt":
        if not token:
            raise TrinoQueryError("Set TRINO_JWT to the Knox token when TRINO_AUTH=jwt")
        from trino.auth import JWTAuthentication

        return JWTAuthentication(token)
    if mode != "basic":
        raise TrinoQueryError("TRINO_AUTH must be basic or jwt")
    if not password:
        return None
    from trino.auth import BasicAuthentication

    return BasicAuthentication((settings.trino_user or "").strip(), password)


def connect_trino(settings: Settings):
    user = (settings.trino_user or "").strip()
    if not user:
        raise TrinoQueryError("TRINO_USER is required when TRINO_HOST is set")
    import trino

    host, port, scheme = parse_trino_endpoint(
        settings.trino_host or "",
        settings.trino_port,
        settings.trino_http_scheme,
    )
    auth = build_auth(settings)
    return trino.dbapi.connect(
        host=host,
        port=port,
        user=user,
        catalog=settings.trino_catalog,
        schema=settings.trino_schema,
        http_scheme=scheme,
        auth=auth,
        verify=settings.trino_verify_ssl,
        request_timeout=45,
    )


def _cell(value: Any) -> Any:
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return value
