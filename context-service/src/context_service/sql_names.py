import re

_IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def sql_ident(value: str, label: str) -> str:
    if not _IDENT.match(value):
        raise ValueError(f"{label} must be a SQL identifier, got {value!r}")
    return value


def qualified_table(catalog: str, schema: str, table: str) -> str:
    return ".".join(
        (
            sql_ident(catalog, "TRINO_CATALOG"),
            sql_ident(schema, "TRINO_SCHEMA"),
            sql_ident(table, "table"),
        )
    )
