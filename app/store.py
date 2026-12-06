"""SQLite persistence for saved reading plans."""
import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path


PLAN_DB = Path(__file__).resolve().parents[1] / "reading-plans.db"


@contextmanager
def plan_database(write=False):
    connection = sqlite3.connect(PLAN_DB, timeout=5)
    try:
        with connection:
            if write:
                connection.execute("BEGIN IMMEDIATE")
            connection.execute("""
                CREATE TABLE IF NOT EXISTS plans (
                    plan_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    created_at TEXT NOT NULL,
                    payload TEXT NOT NULL
                )
            """)
            yield connection
    finally:
        connection.close()


def read_plans(connection, plan_id=None):
    query = "SELECT plan_id, created_at, payload FROM plans"
    rows = connection.execute(
        query + (" WHERE plan_id = ?" if plan_id is not None else " ORDER BY plan_id DESC"),
        (plan_id,) if plan_id is not None else (),
    )
    return [
        {"plan_id": key, "created_at": created, **json.loads(payload)}
        for key, created, payload in rows
    ]


def store_plan(connection, plan, plan_id=None):
    payload = plan.model_dump_json()
    if plan_id is None:
        stamp = datetime.now(timezone.utc).isoformat()
        plan_id = connection.execute(
            "INSERT INTO plans(created_at,payload) VALUES (?,?)", (stamp, payload)
        ).lastrowid
    elif not connection.execute(
        "UPDATE plans SET payload=? WHERE plan_id=?", (payload, plan_id)
    ).rowcount:
        return None
    result = read_plans(connection, plan_id)[0]
    overlap = []
    for existing in read_plans(connection):
        if existing["plan_id"] == plan_id:
            continue
        if existing["end_date"] < result["start_date"] or existing["start_date"] > result["end_date"]:
            continue
        if all(item["start_time"] is not None for item in (existing, result)):
            if existing["end_time"] <= result["start_time"] or existing["start_time"] >= result["end_time"]:
                continue
        overlap.append(existing["plan_id"])
    return {**result, "overlapping_plan_ids": overlap}
