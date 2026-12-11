"""Create a local PostgreSQL stage database from a completed stage."""

import argparse

import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict

from app.db import BRANCHES, settings


def snapshot(parent_name, branch_name):
    if parent_name == branch_name or parent_name not in BRANCHES or branch_name not in BRANCHES:
        raise ValueError("Choose two different stage databases.")
    env = settings()
    parent = "tf_" + parent_name.replace("-", "_")
    child = "tf_" + branch_name.replace("-", "_")
    owner = conninfo_to_dict(env["LOCAL_DIRECT_URL"])["user"]
    with psycopg.connect(env["LOCAL_PG_BOOTSTRAP"], autocommit=True) as conn:
        exists = conn.execute("SELECT EXISTS(SELECT 1 FROM pg_database WHERE datname = %s)", (child,)).fetchone()[0]
        if not exists:
            conn.execute(sql.SQL("CREATE DATABASE {} TEMPLATE {} OWNER {}").format(
                sql.Identifier(child), sql.Identifier(parent), sql.Identifier(owner)))
    print(f"{child} {'already exists' if exists else 'created from ' + parent}.")
    return not exists


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("parent", choices=BRANCHES)
    parser.add_argument("name", choices=BRANCHES)
    args = parser.parse_args()
    snapshot(args.parent, args.name)


if __name__ == "__main__":
    main()
