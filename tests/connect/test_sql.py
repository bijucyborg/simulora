"""Against real database servers: TEST_DB_PORT for PostgreSQL, TEST_MSSQL_PORT for SQL Server."""
import os
import uuid

import pytest
from pydantic import SecretStr

from connect import ConnectProblem
from connect.sql import PostgresConnection, SqlServerConnection

ODD = 'odd "name] x'


def _setup(run, quote):
    run("CREATE TABLE kinds (id int PRIMARY KEY, label varchar(50))")
    run(f"CREATE TABLE jobs (nr int PRIMARY KEY, kind int REFERENCES kinds(id), due date, hours decimal(8,2), {quote(ODD)} varchar(20))")
    run("INSERT INTO kinds VALUES (1, 'Big')")
    run("INSERT INTO jobs VALUES (7, 1, '2027-01-08', 1.5, 'a'), (8, 1, NULL, 2, NULL), (9, NULL, NULL, NULL, NULL)")


async def _postgres():
    import asyncpg
    port, name = int(os.environ["TEST_DB_PORT"]), f"sql_{uuid.uuid4().hex[:8]}"
    args = {"host": "127.0.0.1", "port": port, "user": "simulora", "password": os.environ["TEST_DB_PASSWORD"]}
    c = await asyncpg.connect(**args, database="postgres")
    await c.execute(f"CREATE DATABASE {name}")
    await c.close()
    c = await asyncpg.connect(**args, database=name)
    todo = []
    _setup(todo.append, lambda n: '"' + n.replace('"', '""') + '"')
    for sql in [*todo, f"DROP ROLE IF EXISTS reader_{name}", f"CREATE ROLE reader_{name} LOGIN PASSWORD 'r'", f"GRANT SELECT ON jobs, kinds TO reader_{name}"]:
        await c.execute(sql)
    await c.close()
    return lambda secret="r", **kw: PostgresConnection("Db", "127.0.0.1", port, name, f"reader_{name}", SecretStr(secret), tls=False, **kw), "public"


async def _mssql():
    import pytds
    port, name = int(os.environ["TEST_MSSQL_PORT"]), f"sql_{uuid.uuid4().hex[:8]}"
    with pytds.connect("127.0.0.1", "master", "sa", "Test-pass-1", port=port, autocommit=True) as c, c.cursor() as k:
        k.execute(f"CREATE DATABASE {name}")
        k.execute(f"CREATE LOGIN reader_{name} WITH PASSWORD = 'Test-pass-2'")
        k.execute(f"USE {name}")
        _setup(k.execute, lambda n: "[" + n.replace("]", "]]") + "]")
        k.execute(f"CREATE USER reader_{name} FOR LOGIN reader_{name}; ALTER ROLE db_datareader ADD MEMBER reader_{name}")
    return lambda secret="Test-pass-2", **kw: SqlServerConnection("Db", "127.0.0.1", port, name, f"reader_{name}", SecretStr(secret), tls=False, **kw), "dbo"


@pytest.mark.parametrize("start,env", [(_postgres, "TEST_DB_PORT"), (_mssql, "TEST_MSSQL_PORT")])
async def test_reading_a_database(start, env):
    if not os.environ.get(env):
        pytest.skip(f"no {env}")
    make, schema = await start()
    c = make()
    assert [x.id for x in await c.collections()] == [f"{schema}.jobs", f"{schema}.kinds"]
    assert await c.count(f"{schema}.jobs") == 3
    assert [(f.name, f.links_to) for f in await c.fields(f"{schema}.jobs")] == [
        ("nr", ""), ("kind", f"{schema}.kinds"), ("due", ""), ("hours", ""), (ODD, "")]
    rows = await c.rows(f"{schema}.jobs", ["nr", "due", "hours", ODD])
    assert sorted(rows, key=lambda r: r["nr"])[:2] == [{"nr": 7, "due": "2027-01-08", "hours": 1.5, ODD: "a"}, {"nr": 8, "due": None, "hours": 2, ODD: None}]
    assert len(await c.rows(f"{schema}.jobs", limit=2)) == 2
    for wrong in ("jobs; DROP TABLE jobs", f"{schema}.nothing"):
        with pytest.raises(ConnectProblem, match="no table"):
            await c.rows(wrong)
    with pytest.raises(ConnectProblem, match="could not be read"):
        await c._ask("INSERT INTO kinds VALUES (2, 'x')")  # even if a query of ours went wrong
    with pytest.raises(ConnectProblem, match="refused the sign-in") as e:
        await make("wrong-secret").collections()
    assert "wrong-secret" not in str(e.value)


async def test_an_unencrypted_server_is_refused_when_encryption_is_asked_for():
    if not os.environ.get("TEST_DB_PORT"):
        pytest.skip("no TEST_DB_PORT")
    c = PostgresConnection("Db", "127.0.0.1", int(os.environ["TEST_DB_PORT"]), "simulora", "simulora", SecretStr("test"), tls=True)
    with pytest.raises(ConnectProblem, match="encrypted"):
        await c.collections()
