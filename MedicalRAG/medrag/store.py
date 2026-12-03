"""SQLite 事务保存原文、来源和向量；不使用 pickle。"""
import json
import sqlite3
import threading
from dataclasses import asdict
from datetime import datetime, timezone
import numpy as np
from .contracts import Segment

class Store:
    def __init__(self, path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path, self.lock = path, threading.RLock()
        with self.connect() as db:
            db.executescript("""
            PRAGMA journal_mode=WAL;
            CREATE TABLE IF NOT EXISTS documents (
              id TEXT PRIMARY KEY, title TEXT NOT NULL, digest TEXT UNIQUE NOT NULL,
              metadata TEXT NOT NULL, created_at TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS chunks (
              id TEXT PRIMARY KEY, document_id TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
              payload TEXT NOT NULL, vector BLOB NOT NULL, fingerprint TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS sessions (
              id TEXT PRIMARY KEY, turns TEXT NOT NULL, updated_at TEXT NOT NULL);
            """)

    def connect(self):
        db = sqlite3.connect(self.path, timeout=30)
        db.execute("PRAGMA foreign_keys=ON")
        return db

    def upsert(self, doc, segments, vectors, fingerprint):
        with self.lock, self.connect() as db:
            duplicate = db.execute("SELECT id FROM documents WHERE digest=?", (doc["digest"],)).fetchone()
            if duplicate and duplicate[0] != doc["id"]:
                return duplicate[0]
            db.execute("DELETE FROM documents WHERE id=?", (doc["id"],))
            db.execute("INSERT INTO documents VALUES (?,?,?,?,?)",
                       (doc["id"], doc["title"], doc["digest"], json.dumps(doc, ensure_ascii=False),
                        datetime.now(timezone.utc).isoformat()))
            db.executemany("INSERT INTO chunks VALUES (?,?,?,?,?)", [
                (s.id, s.document_id, json.dumps(asdict(s), ensure_ascii=False),
                 np.asarray(v, dtype=np.float32).tobytes(), fingerprint)
                for s, v in zip(segments, vectors)])
        return doc["id"]

    def has_digest(self, digest):
        with self.connect() as db:
            row = db.execute("SELECT id FROM documents WHERE digest=?", (digest,)).fetchone()
        return row[0] if row else None

    def load(self, fingerprint):
        with self.connect() as db:
            rows = db.execute("SELECT payload,vector,fingerprint FROM chunks ORDER BY id").fetchall()
        if any(row[2] != fingerprint for row in rows):
            raise RuntimeError("向量模型已改变，请运行 python scripts/prepare.py --reindex 重建索引。")
        return [(Segment(**json.loads(p)), np.frombuffer(v, dtype=np.float32).copy()) for p, v, _ in rows]

    def documents(self):
        with self.connect() as db:
            rows = db.execute("""SELECT d.metadata,d.created_at,COUNT(c.id)
                                 FROM documents d LEFT JOIN chunks c ON d.id=c.document_id
                                 GROUP BY d.id ORDER BY d.title""").fetchall()
        return [dict(json.loads(m), created_at=date, chunk_count=n) for m, date, n in rows]

    def document(self, document_id):
        docs = [d for d in self.documents() if d["id"] == document_id]
        if not docs:
            return None
        with self.connect() as db:
            rows = db.execute("SELECT payload FROM chunks WHERE document_id=? ORDER BY rowid",
                              (document_id,)).fetchall()
        return dict(docs[0], chunks=[json.loads(r[0]) for r in rows])

    def turns(self, session_id):
        with self.connect() as db:
            row = db.execute("SELECT turns FROM sessions WHERE id=?", (session_id,)).fetchone()
        return json.loads(row[0]) if row else []

    def save_turn(self, session_id, turn):
        with self.lock, self.connect() as db:
            row = db.execute("SELECT turns FROM sessions WHERE id=?", (session_id,)).fetchone()
            turns = json.loads(row[0]) if row else []
            turns = (turns + [turn])[-12:]
            db.execute("INSERT OR REPLACE INTO sessions VALUES (?,?,?)",
                       (session_id, json.dumps(turns, ensure_ascii=False), datetime.now(timezone.utc).isoformat()))
