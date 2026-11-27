"""The databases and warehouses you can connect to, and the form fields each one needs.

Fields marked secret (passwords, keys) are asked for in password boxes, kept in session memory only,
and are never saved to disk, never shown, and never sent to the AI model.
"""

CONNECTORS = {
    "postgresql": {
        "label": "PostgreSQL", "group": "Database", "package": "psycopg2-binary", "module": "psycopg2", "writable": True,
        "fields": [
            {"key": "host", "label": "Host", "default": "localhost"},
            {"key": "port", "label": "Port", "default": "5432"},
            {"key": "database", "label": "Database"},
            {"key": "user", "label": "User"},
            {"key": "password", "label": "Password", "secret": True},
        ]},
    "mysql": {
        "label": "MySQL / MariaDB", "group": "Database", "package": "pymysql", "module": "pymysql", "writable": True,
        "fields": [
            {"key": "host", "label": "Host", "default": "localhost"},
            {"key": "port", "label": "Port", "default": "3306"},
            {"key": "database", "label": "Database"},
            {"key": "user", "label": "User"},
            {"key": "password", "label": "Password", "secret": True},
        ]},
    "sqlite": {
        "label": "SQLite file", "group": "Database", "package": None, "module": None, "writable": True,
        "fields": [{"key": "path", "label": "Path to the .db / .sqlite file"}]},
    "snowflake": {
        "label": "Snowflake", "group": "Warehouse", "package": "snowflake-sqlalchemy",
        "module": "snowflake.sqlalchemy", "writable": True,
        "fields": [
            {"key": "account", "label": "Account (e.g. xy12345.eu-west-1)"},
            {"key": "user", "label": "User"},
            {"key": "password", "label": "Password", "secret": True},
            {"key": "warehouse", "label": "Warehouse"},
            {"key": "database", "label": "Database"},
            {"key": "schema", "label": "Schema", "optional": True},
            {"key": "role", "label": "Role", "optional": True},
        ]},
    "bigquery": {
        "label": "Google BigQuery", "group": "Warehouse", "package": "sqlalchemy-bigquery",
        "module": "sqlalchemy_bigquery", "writable": False,
        "fields": [
            {"key": "project", "label": "Project id"},
            {"key": "dataset", "label": "Dataset (optional, leave empty to browse all)", "optional": True},
            {"key": "credentials_json", "label": "Service-account key (JSON file)", "secret": True, "file": True},
        ]},
}


def secret_keys(kind):
    """Names of the fields of this connector that are secret."""
    return [f["key"] for f in CONNECTORS[kind]["fields"] if f.get("secret")]


def public_params(kind, params):
    """The parameters with every secret removed (safe to save to disk)."""
    secrets = set(secret_keys(kind))
    return {k: v for k, v in params.items() if k not in secrets}
