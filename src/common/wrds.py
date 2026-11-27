"""Open one WRDS database connection per run and send queries through it.

Why one connection: every WRDS sign-in sends a Duo push that a person must
approve on their phone, and WRDS warns accounts that sign in too often. So a
script opens the connection once, runs all of its queries on it one after
another, and closes it at the end.

Why there is no retry: a retry is another sign-in and another Duo push. If
the connection fails, the error is raised and the run stops, so a person can
see what went wrong before anything signs in again.

Licence rule: WRDS rows must never be printed, because the AI coding assistant
that runs our scripts sees their terminal output, and WRDS data must never
reach it. Nothing in this module prints data.
"""

from collections.abc import Iterator, Mapping
from contextlib import closing, contextmanager
from typing import Any

import pandas as pd
import psycopg2
from psycopg2.extensions import connection as Connection

from src.common.config import Config, wrds_username

# WRDS refuses unencrypted connections; "require" makes the driver use TLS.
SSL_MODE = "require"


@contextmanager
def wrds_connection(cfg: Config) -> Iterator[Connection]:
    """Yield one open WRDS connection and close it when the `with` block ends.

    No password is passed: PostgreSQL's client library finds it in ~/.pgpass
    by matching the host, port, database and username.
    """
    print("Connecting to WRDS. Approve the Duo push on your phone now.", flush=True)
    # closing() calls conn.close() on the way out, even if a query raised.
    with closing(
        psycopg2.connect(
            host=cfg.wrds.host,
            port=cfg.wrds.port,
            dbname=cfg.wrds.dbname,
            user=wrds_username(cfg.wrds),
            sslmode=SSL_MODE,
        )
    ) as conn:
        yield conn


def query(conn: Connection, sql: str, params: Mapping[str, Any]) -> pd.DataFrame:
    """Run one query on the open connection and return the result as a DataFrame.

    Values go in `params` and are written in the SQL as `%(name)s`. The driver
    quotes each value itself, so a value can never be read as SQL (this is
    what prevents SQL injection). Never build the SQL with f-strings.

    A cursor is used instead of `pd.read_sql` because pandas only supports
    SQLAlchemy connections and warns on a plain psycopg2 one.
    """
    with conn.cursor() as cursor:
        cursor.execute(sql, params)
        column_names = [column.name for column in cursor.description]
        return pd.DataFrame(cursor.fetchall(), columns=column_names)
