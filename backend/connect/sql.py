"""Databases. People and the assistant never write queries: they name a table and fields that exist, and we ask for those."""
from __future__ import annotations

import asyncio
import socket
import ssl
from contextlib import suppress
from datetime import date, datetime, time
from decimal import Decimal

import asyncpg
from pydantic import SecretStr

from . import MAX_ROWS, Collection, ConnectProblem, Field
from .net import look_up

SECONDS = 60
TABLES = """SELECT table_schema, table_name FROM information_schema.tables
    WHERE table_schema NOT IN ('information_schema', 'pg_catalog', 'sys') ORDER BY 1, 2"""


def _value(v: object) -> object:
    if isinstance(v, Decimal):
        return int(v) if v == v.to_integral_value() and abs(v) < 2**53 else float(v)
    if isinstance(v, datetime | date | time):
        return v.isoformat()
    if isinstance(v, bytes | bytearray | memoryview):
        return None
    return v if v is None or isinstance(v, str | int | float | bool | list | dict) else str(v)


class Database:
    """What both kinds share. `_ask` runs one of our own queries, with values as parameters."""
    port, mark, links = 0, "$1", ""

    def __init__(self, name: str, host: str, port: int | None, database: str, user: str, secret: SecretStr, tls: bool = True):
        self.name, self.host, self.at = name, host, port or self.port
        self.database, self.user, self.secret, self.tls = database, user, secret, tls
        self._known: list[tuple[str, str]] | None = None

    async def _ask(self, sql: str, *values) -> list[tuple]:
        raise NotImplementedError

    def _quoted(self, *names: str) -> str:
        return ".".join('"' + n.replace('"', '""') + '"' for n in names)

    async def _table(self, collection: str) -> tuple[str, str]:
        if self._known is None:
            self._known = [(a, b) for a, b in await self._ask(TABLES)]
        found = next((t for t in self._known if ".".join(t) == collection), None)
        if found is None:
            raise ConnectProblem(f"{self.name} has no table called {collection}, or this user may not read it.")
        return found

    async def collections(self) -> list[Collection]:
        self._known = [(a, b) for a, b in await self._ask(TABLES)]
        return [Collection(id=".".join(t)) for t in self._known]

    async def count(self, collection: str) -> int:
        return (await self._ask(f"SELECT count(*) FROM {self._quoted(*await self._table(collection))}"))[0][0]

    async def fields(self, collection: str) -> list[Field]:
        schema, table = await self._table(collection)
        a, b = (self.mark, self.mark.replace("1", "2"))
        columns = await self._ask(f"""SELECT column_name, data_type FROM information_schema.columns
            WHERE table_schema = {a} AND table_name = {b} ORDER BY ordinal_position""", schema, table)
        links = dict(await self._ask(self.links, schema, table))
        return [Field(name=n, type=t, links_to=links.get(n) or "") for n, t in columns]

    async def rows(self, collection: str, fields: list[str] | None = None, limit: int = MAX_ROWS) -> list[dict]:
        table, known = await self._table(collection), [f.name for f in await self.fields(collection)]
        names = [n for n in known if not fields or n in fields] or known
        got = await self._ask(self._select(", ".join(map(self._quoted, names)), self._quoted(*table), min(limit, MAX_ROWS) + 1))
        if limit >= MAX_ROWS and len(got) > MAX_ROWS:
            raise ConnectProblem(f"{self.name} holds more records in {collection} than can be read at once.")
        return [dict(zip(names, map(_value, r), strict=True)) for r in got[:limit]]

    def _select(self, columns: str, table: str, limit: int) -> str:
        return f"SELECT {columns} FROM {table} LIMIT {limit}"

    def _failed(self, signing_in: bool) -> ConnectProblem:
        return ConnectProblem(f"{self.name} refused the sign-in. Check the user, the password and the database name." if signing_in
                              else f"{self.name} could not be read. The user may lack rights, or it took too long.")


class _Named(ssl.SSLContext):
    """We connect to the address that was checked; the certificate must still be for the name."""
    host = ""

    def wrap_bio(self, *args, **kwargs):
        return super().wrap_bio(*args, **{**kwargs, "server_hostname": self.host})


class PostgresConnection(Database):
    port = 5432
    # The standard views show links to owners only, and we ask for users who may only read.
    links = """SELECT a.attname, max(n2.nspname || '.' || c2.relname) FROM pg_catalog.pg_constraint k
        JOIN pg_catalog.pg_class c ON c.oid = k.conrelid JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
        JOIN pg_catalog.pg_class c2 ON c2.oid = k.confrelid JOIN pg_catalog.pg_namespace n2 ON n2.oid = c2.relnamespace
        JOIN pg_catalog.pg_attribute a ON a.attrelid = c.oid AND a.attnum = ANY(k.conkey)
        WHERE k.contype = 'f' AND n.nspname = $1 AND c.relname = $2 GROUP BY a.attname"""

    async def _ask(self, sql: str, *values) -> list[tuple]:
        address = await look_up(self.host, self.at)
        context = _Named(ssl.PROTOCOL_TLS_CLIENT)
        context.load_default_certs()
        context.host = self.host
        try:
            c = await asyncpg.connect(
                host=address, port=self.at, database=self.database, user=self.user, password=self.secret.get_secret_value(),
                ssl=context if self.tls else "prefer", timeout=15, command_timeout=SECONDS,
                statement_cache_size=0)
        except (asyncpg.InvalidAuthorizationSpecificationError, asyncpg.InvalidCatalogNameError):
            raise self._failed(True) from None
        except ssl.SSLError:
            raise ConnectProblem(f"The certificate of {self.name} could not be checked.") from None
        except (OSError, TimeoutError, ValueError, asyncpg.PostgresError, asyncpg.InterfaceError):
            raise ConnectProblem(f"{self.name} did not answer, or does not offer an encrypted connection.") from None
        try:
            async with c.transaction(readonly=True):
                return [tuple(r) for r in await c.fetch(sql, *values)]
        except (asyncpg.PostgresError, asyncpg.InterfaceError, TimeoutError, OSError):
            raise self._failed(False) from None
        finally:
            with suppress(Exception):
                await c.close(timeout=5)


class SqlServerConnection(Database):
    port, mark = 1433, "@P1"
    links = """SELECT c.name, max(s2.name + '.' + t2.name) FROM sys.foreign_key_columns k
        JOIN sys.tables t ON t.object_id = k.parent_object_id JOIN sys.schemas s ON s.schema_id = t.schema_id
        JOIN sys.tables t2 ON t2.object_id = k.referenced_object_id JOIN sys.schemas s2 ON s2.schema_id = t2.schema_id
        JOIN sys.columns c ON c.object_id = k.parent_object_id AND c.column_id = k.parent_column_id
        WHERE s.name = @P1 AND t.name = @P2 GROUP BY c.name"""

    async def _ask(self, sql: str, *values) -> list[tuple]:
        address = await look_up(self.host, self.at)
        return await asyncio.to_thread(self._wait, address, sql.replace("@P1", "%s").replace("@P2", "%s"), values)

    def _wait(self, address: str, sql: str, values: tuple) -> list[tuple]:
        import certifi
        import pytds

        try:
            sock = socket.create_connection((address, self.at), timeout=15)
            c = pytds.connect(dsn=self.host, sock=sock, port=self.at, database=self.database, user=self.user,
                              password=self.secret.get_secret_value(), login_timeout=15, timeout=SECONDS, readonly=True,
                              cafile=certifi.where() if self.tls else None, validate_host=self.tls)
        except Exception as error:  # noqa: BLE001 - many kinds, and their text can hold the user's data
            if getattr(error, "number", 0) in (18456, 4060):  # wrong sign-in, unknown database
                raise self._failed(True) from None
            raise ConnectProblem(f"{self.name} did not answer, or its certificate could not be checked.") from None
        try:
            with c.cursor() as cursor:
                cursor.execute(sql, values)
                return [tuple(r) for r in cursor.fetchall()]
        except Exception:  # noqa: BLE001
            raise self._failed(False) from None
        finally:
            with suppress(Exception):
                c.rollback()
                c.close()

    def _quoted(self, *names: str) -> str:
        return ".".join("[" + n.replace("]", "]]") + "]" for n in names)

    def _select(self, columns: str, table: str, limit: int) -> str:
        return f"SELECT TOP {limit} {columns} FROM {table}"
