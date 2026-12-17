from context_service.config import Settings
from context_service.trino_backend import TrinoBackend, parse_trino_endpoint


class FakeCursor:
    def __init__(self, conn: "FakeConn") -> None:
        self.conn = conn
        self.description = []

    def execute(self, sql, params=None):
        self.conn.statements.append((sql, params))
        if sql.strip().upper().startswith("SELECT") and "context_agent_audit" in sql:
            self.description = [
                ("session_id",),
                ("turn",),
                ("tool",),
                ("params_hash",),
                ("response_hash",),
                ("event_time",),
            ]
            self._rows = [("demo-session", 1, "get_case", "aaaa", "bbbb", "2026-12-16T00:00:00Z")]
        else:
            self.description = [("ok",)]
            self._rows = [(1,)]

    def fetchall(self):
        return self._rows


class FakeConn:
    def __init__(self) -> None:
        self.statements: list[tuple] = []
        self.cursor_obj = FakeCursor(self)

    def cursor(self):
        return self.cursor_obj

    def close(self) -> None:
        return None


def test_jwt_auth_requires_a_token():
    from context_service.trino_backend import TrinoQueryError, build_auth

    settings = Settings(trino_auth="jwt", trino_user="demo", trino_password="", trino_jwt="")
    try:
        build_auth(settings)
    except TrinoQueryError as exc:
        assert "TRINO_JWT" in str(exc)
    else:
        raise AssertionError("expected TrinoQueryError")


def test_jdbc_url_becomes_https_hostname():
    host, port, scheme = parse_trino_endpoint(
        "jdbc:trino://context-vw.dw-hack-cdp-env.yovj-8g7d.cloudera.site:443",
        443,
        "jdbc",
    )
    assert host == "context-vw.dw-hack-cdp-env.yovj-8g7d.cloudera.site"
    assert port == 443
    assert scheme == "https"


def test_audit_sql_uses_iceberg_fraud():
    conn = FakeConn()
    settings = Settings(
        trino_host="trino.internal",
        trino_user="demo",
        trino_catalog="iceberg",
        trino_schema="fraud",
        trino_auto_create_audit=True,
    )
    backend = TrinoBackend(settings, connect=lambda _settings: conn)
    backend.append_audit(
        {
            "session_id": "demo-session",
            "turn": 1,
            "tool": "get_case",
            "params_hash": "aaaa",
            "response_hash": "bbbb",
        }
    )
    sql = " ".join(statement for statement, _params in conn.statements)
    assert "iceberg.fraud.context_agent_audit" in sql
    assert "CREATE TABLE IF NOT EXISTS iceberg.fraud.context_agent_audit" in sql
    rows = backend.list_audit(limit=5, session_id="demo-session")
    assert rows[0]["tool"] == "get_case"
    assert rows[0]["session_id"] == "demo-session"
