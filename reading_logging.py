"""Persist reading-agent execution events in SQLite."""

import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path


class LoggingAgent:
    def __init__(self, path: Path):
        self.path = path

    @contextmanager
    def connection(self):
        db = sqlite3.connect(self.path, timeout=5)
        try:
            with db:
                db.execute("""
                    CREATE TABLE IF NOT EXISTS reading_events (
                        id INTEGER PRIMARY KEY, session_id TEXT NOT NULL,
                        run_id TEXT NOT NULL, event TEXT NOT NULL,
                        timestamp TEXT NOT NULL, payload TEXT NOT NULL
                    )
                """)
                db.execute("CREATE INDEX IF NOT EXISTS ix_reading_session ON reading_events(session_id, id)")
                yield db
        finally:
            db.close()

    def on_event(self, message: dict):
        with self.connection() as db:
            db.execute(
                "INSERT INTO reading_events(session_id, run_id, event, timestamp, payload) VALUES (?, ?, ?, ?, ?)",
                (
                    message["session_id"], message["run_id"], message["event"],
                    message["timestamp"], json.dumps(message["payload"], ensure_ascii=False),
                ),
            )

    def sessions(self):
        with self.connection() as db:
            rows = db.execute("""
                SELECT session_id, COUNT(*), COUNT(DISTINCT run_id), MIN(timestamp), MAX(timestamp)
                FROM reading_events GROUP BY session_id ORDER BY MAX(id) DESC
            """)
            return [
                {"session_id": sid, "event_count": events, "run_count": runs, "started": start, "updated": end}
                for sid, events, runs, start, end in rows
            ]

    def session(self, session_id: str, run_id: str | None = None):
        with self.connection() as db:
            rows = db.execute("""
                SELECT run_id, event, timestamp, payload FROM reading_events
                WHERE session_id = ? AND (? IS NULL OR run_id = ?) ORDER BY id
                """, (session_id, run_id, run_id))
            return [
                {"run_id": run, "event": event, "timestamp": ts, "payload": json.loads(payload)}
                for run, event, ts, payload in rows
            ]

    def delete(self, session_id: str):
        with self.connection() as db:
            return db.execute("DELETE FROM reading_events WHERE session_id = ?", (session_id,)).rowcount > 0


logging_agent = LoggingAgent(Path(__file__).resolve().with_name("reading-logs.db"))
