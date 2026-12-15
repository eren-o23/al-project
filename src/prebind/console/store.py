"""Threads in SQLite. Messages can be added and never changed, which the database enforces."""

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from pydantic import TypeAdapter

from prebind.protocol.thread import Thread
from prebind.schemas.documents import Document
from prebind.schemas.messages import MESSAGE_ADAPTER

_DOCUMENTS = TypeAdapter(list[Document])
_SCHEMA = """
CREATE TABLE IF NOT EXISTS threads (
    id TEXT PRIMARY KEY, max_rounds INTEGER NOT NULL, documents TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS messages (
    thread_id TEXT NOT NULL REFERENCES threads, position INTEGER NOT NULL, body TEXT NOT NULL,
    PRIMARY KEY (thread_id, position)
);
CREATE TRIGGER IF NOT EXISTS no_update BEFORE UPDATE ON messages
    BEGIN SELECT RAISE(ABORT, 'messages are append-only'); END;
CREATE TRIGGER IF NOT EXISTS no_delete BEFORE DELETE ON messages
    BEGIN SELECT RAISE(ABORT, 'messages are append-only'); END;
"""


class Store:
    def __init__(self, path: Path) -> None:
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with self._db() as db:
            db.executescript(_SCHEMA)

    @contextmanager
    def _db(self) -> Iterator[sqlite3.Connection]:
        db = sqlite3.connect(self.path)
        try:
            with db:  # commits, or rolls back on an error
                yield db
        finally:
            db.close()

    def ids(self) -> list[str]:
        with self._db() as db:
            return [row[0] for row in db.execute("SELECT id FROM threads ORDER BY id")]

    def save(self, thread: Thread) -> None:
        """Add what is new. If someone else has added to the thread meanwhile, this raises."""
        replies = [m.payload.document for m in thread.messages if m.type == "ClientResponse"]
        documents = [d for d in thread.documents or [] if d not in replies]
        with self._db() as db:
            db.execute(
                "INSERT OR IGNORE INTO threads VALUES (?, ?, ?)",
                (thread.thread_id, thread.max_rounds, _DOCUMENTS.dump_json(documents).decode()),
            )
            saved = self._bodies(db, thread.thread_id)
            for position, message in enumerate(thread.messages):
                body = message.model_dump_json()
                if position >= len(saved) or saved[position] != body:
                    db.execute(
                        "INSERT INTO messages VALUES (?, ?, ?)", (thread.thread_id, position, body)
                    )

    def load(self, thread_id: str) -> Thread:
        """Replays the messages through a new thread, so every check runs on them again."""
        with self._db() as db:
            row = db.execute(
                "SELECT max_rounds, documents FROM threads WHERE id = ?", (thread_id,)
            ).fetchone()
            if row is None:
                raise KeyError(thread_id)
            bodies = self._bodies(db, thread_id)
        thread = Thread(thread_id, row[0], documents=_DOCUMENTS.validate_json(row[1]))
        for body in bodies:
            thread.post(MESSAGE_ADAPTER.validate_json(body))
        return thread

    @staticmethod
    def _bodies(db: sqlite3.Connection, thread_id: str) -> list[str]:
        query = "SELECT body FROM messages WHERE thread_id = ? ORDER BY position"
        return [row[0] for row in db.execute(query, (thread_id,))]
