"""PostgreSQL target provider: short-lived connections, parameterized SQL only.

The connection lives exactly as long as one operation. No pooling — pooled
connections would outlive the ephemeral user that opened them and turn revoked
credentials into working sessions.
"""

import socket
from typing import Any

import psycopg
from psycopg.rows import dict_row

from keyward.credentials import EphemeralCredential
from keyward.providers.base import ExecutionRequest, ExecutionResult, TargetProvider

CONNECT_TIMEOUT_SECONDS = 5


class PostgresProvider(TargetProvider):
    def __init__(self, host: str, dbname: str, port: int = 5432) -> None:
        self._host = host
        self._port = port
        self._dbname = dbname

    def execute(
        self, credential: EphemeralCredential, request: ExecutionRequest
    ) -> ExecutionResult:
        if request.operation != "query":
            return ExecutionResult(
                success=False, error=f"unsupported operation {request.operation!r}"
            )
        sql = request.arguments.get("sql")
        if not isinstance(sql, str) or not sql.strip():
            return ExecutionResult(success=False, error="missing 'sql' argument")
        params = request.arguments.get("params")
        try:
            with (
                psycopg.connect(
                    host=self._host,
                    port=self._port,
                    dbname=self._dbname,
                    user=credential.username,
                    password=credential.password.get_secret_value(),
                    connect_timeout=CONNECT_TIMEOUT_SECONDS,
                ) as conn,
                conn.cursor(row_factory=dict_row) as cur,
            ):
                cur.execute(sql, params)
                rows: list[dict[str, Any]] = cur.fetchall() if cur.description else []
            return ExecutionResult(success=True, data=rows)
        except psycopg.Error as exc:
            return ExecutionResult(success=False, error=f"{type(exc).__name__}: {exc}")

    def healthcheck(self) -> bool:
        try:
            with socket.create_connection((self._host, self._port), timeout=3):
                return True
        except OSError:
            return False

    def capabilities(self) -> tuple[str, ...]:
        return ("query",)
