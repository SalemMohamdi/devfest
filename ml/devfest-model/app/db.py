"""Connections and per-transaction tenant context for Neon and local PostgreSQL."""

import csv
import io
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

import pandas as pd
import psycopg
from dotenv import dotenv_values
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo
from psycopg_pool import ConnectionPool

ROOT = Path(__file__).resolve().parents[1]
ZONE = "Africa/Algiers"
BRANCHES = ("dev-etl", "exp-catboost", "prod-nov2026", "main")
CHANNELS = ("TPE", "GAB", "ECOMMERCE", "MOBILE", "GUICHET")
CENTRAL = "administrateur_central"
BANK_ADMIN = "administrateur_banque"
BANK_USER = "utilisateur_banque"


@dataclass(frozen=True)
class Account:
    user_id: str
    role: str
    bank_id: str | None

    @property
    def can_review(self):
        return self.role in (CENTRAL, BANK_ADMIN)


def accounts():
    """Trusted, synthetic role switcher used by the demo server."""
    with (ROOT / "data/users.csv").open(encoding="utf-8", newline="") as file:
        return {
            row["user_id"]: Account(row["user_id"], row["role"], row["bank_id"] or None)
            for row in csv.DictReader(file)
        }


def settings():
    return dotenv_values(ROOT / ".env", interpolate=False, encoding="utf-8-sig")


def database_config(branch="main"):
    if branch not in BRANCHES:
        raise ValueError(f"Unknown database branch {branch}")
    env = settings()
    prefix = "NEON" if branch == "main" else f"NEON_{branch.upper().replace('-', '_')}"
    direct, pooled = env.get(f"{prefix}_DIRECT_URL"), env.get(f"{prefix}_POOLED_URL")
    if direct or pooled:
        if not direct or not pooled or not env.get("APP_DB_PASSWORD"):
            raise RuntimeError(f"Fill both {prefix} URLs and APP_DB_PASSWORD in .env.")
        for url in (direct, pooled):
            if conninfo_to_dict(url).get("sslmode") not in ("require", "verify-ca", "verify-full"):
                raise RuntimeError("Neon connections require sslmode=require or stronger.")
        password, target = env["APP_DB_PASSWORD"], f"Neon {branch}"
    elif env.get("LOCAL_DIRECT_URL") and env.get("LOCAL_POOLED_URL"):
        dbname = f"tf_{branch.replace('-', '_')}"
        direct = make_conninfo(env["LOCAL_DIRECT_URL"], dbname=dbname)
        pooled = make_conninfo(env["LOCAL_POOLED_URL"], dbname=dbname)
        password, target = env["LOCAL_APP_DB_PASSWORD"], f"local PostgreSQL {dbname}"
    else:
        raise RuntimeError(f"Configure the {prefix} URLs in .env or follow the local PostgreSQL setup in README.md.")
    if conninfo_to_dict(pooled).get("user") != "app_user":
        raise RuntimeError("The pooled connection must authenticate as the restricted app_user.")
    if conninfo_to_dict(direct).get("user") == "app_user":
        raise RuntimeError("The migration connection requires the separate owner role.")
    return direct, pooled, password, target


def set_context(conn, account):
    conn.execute("SET LOCAL TIME ZONE 'Africa/Algiers'")
    conn.execute(
        "SELECT set_config('app.current_role', %s, true), "
        "set_config('app.current_bank_id', %s, true), set_config('app.current_user_id', %s, true)",
        (account.role, account.bank_id or "", account.user_id),
    )


@contextmanager
def owner_transaction(branch):
    direct, _, _, _ = database_config(branch)
    with psycopg.connect(direct, connect_timeout=8) as conn, conn.transaction():
        set_context(conn, accounts()["USR_ADM_00"])
        yield conn


@contextmanager
def app_transaction(account, *, branch="main", read_only=True, pool=None):
    if account != accounts().get(account.user_id):
        raise PermissionError("Unknown demo account.")
    if pool is None:
        _, pooled, _, _ = database_config(branch)
        connection = psycopg.connect(pooled, prepare_threshold=None, connect_timeout=8)
    else:
        connection = pool.connection()
    with connection as conn, conn.transaction():
        if read_only:
            conn.execute("SET TRANSACTION READ ONLY")
        set_context(conn, account)
        yield conn


def application_pool():
    _, pooled, _, _ = database_config()
    return ConnectionPool(
        pooled, kwargs={"prepare_threshold": None, "connect_timeout": 8},
        min_size=1, max_size=5, timeout=8, open=True,
    )


def read_frame(conn, query, values=None):
    cursor = conn.execute(query, values)
    return pd.DataFrame.from_records(cursor.fetchall(), columns=[c.name for c in cursor.description])


def copy_frame(conn, table, frame, *, conflict=""):
    """COPY dtype-normalized data into a transaction-local staging table."""
    if frame.empty:
        return 0
    columns = sql.SQL(", ").join(map(sql.Identifier, frame.columns))
    destination = sql.Identifier("public", table)
    with conn.cursor() as cur:
        cur.execute(sql.SQL("CREATE TEMP TABLE load_frame ON COMMIT DROP AS SELECT {} FROM {} WITH NO DATA")
                    .format(columns, destination))
        data = io.StringIO()
        frame.to_csv(data, index=False, header=False, lineterminator="\n")
        with cur.copy(sql.SQL("COPY load_frame ({}) FROM STDIN (FORMAT CSV)").format(columns)) as copy:
            copy.write(data.getvalue().encode("utf-8"))
        cur.execute(
            sql.SQL("INSERT INTO {} ({}) SELECT {} FROM load_frame {}")
            .format(destination, columns, columns, sql.SQL(conflict))
        )
        inserted = cur.rowcount
        cur.execute("DROP TABLE load_frame")
    return inserted
