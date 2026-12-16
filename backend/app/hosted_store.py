"""Per-user encrypted résumé and answer memory on PostgreSQL."""

import json
import os
from contextlib import contextmanager

from cryptography.fernet import Fernet
from fastapi import HTTPException


def cipher():
    try:
        return Fernet(os.environ["CANDIDATE_FERNET_KEY"].encode())
    except (KeyError, ValueError) as exc:
        raise HTTPException(503, "Hosted candidate encryption key is not configured.") from exc


@contextmanager
def database():
    url = os.getenv("DATABASE_URL", "")
    if not url.startswith(("postgresql://", "postgres://")):
        raise HTTPException(503, "Hosted PostgreSQL is not configured.")
    import psycopg

    with psycopg.connect(url, connect_timeout=10) as connection:
        connection.execute(
            """CREATE TABLE IF NOT EXISTS candidate_data (
               owner TEXT NOT NULL, kind TEXT NOT NULL, item_key TEXT NOT NULL,
               payload BYTEA NOT NULL, PRIMARY KEY(owner,kind,item_key))"""
        )
        yield connection


def write(owner, kind, key, value):
    encrypted = cipher().encrypt(json.dumps(value).encode())
    with database() as connection:
        connection.execute(
            """INSERT INTO candidate_data(owner,kind,item_key,payload) VALUES (%s,%s,%s,%s)
               ON CONFLICT(owner,kind,item_key) DO UPDATE SET payload=EXCLUDED.payload""",
            (owner, kind, key, encrypted),
        )


def read(owner, kind):
    decrypt = cipher()
    with database() as connection:
        rows = connection.execute(
            "SELECT item_key,payload FROM candidate_data WHERE owner=%s AND kind=%s",
            (owner, kind),
        ).fetchall()
    return {key: json.loads(decrypt.decrypt(bytes(payload))) for key, payload in rows}


def replace_resume(owner, resume_hash, facts, chunks):
    encrypted = cipher()
    with database() as connection:
        saved = connection.execute(
            "SELECT payload FROM candidate_data WHERE owner=%s AND kind='meta' AND item_key='resume_hash'",
            (owner,),
        ).fetchone()
        if saved and json.loads(encrypted.decrypt(bytes(saved[0]))) == resume_hash:
            return
        connection.execute("DELETE FROM candidate_data WHERE owner=%s", (owner,))
        entries = [("meta", "resume_hash", resume_hash)]
        entries += [("fact", key, {"value": value, "evidence_id": evidence}) for key, (value, evidence) in facts.items()]
        entries += [("chunk", item["id"], item["body"]) for item in chunks]
        connection.executemany(
            "INSERT INTO candidate_data(owner,kind,item_key,payload) VALUES (%s,%s,%s,%s)",
            [(owner, kind, key, encrypted.encrypt(json.dumps(value).encode())) for kind, key, value in entries],
        )
