import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path


class Catalog:
    def __init__(self, root):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        with self.connect() as conn:
            conn.execute("CREATE TABLE IF NOT EXISTS loads (id TEXT PRIMARY KEY, payload TEXT NOT NULL)")
            conn.execute("CREATE TABLE IF NOT EXISTS defaults (key TEXT PRIMARY KEY, payload TEXT NOT NULL)")
            conn.execute("CREATE TABLE IF NOT EXISTS baselines (source TEXT PRIMARY KEY, payload TEXT NOT NULL)")

    @contextmanager
    def connect(self):
        connection = sqlite3.connect(self.root / "catalog.sqlite", timeout=30)
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    def all(self):
        with self.connect() as conn:
            rows = conn.execute("SELECT payload FROM loads ORDER BY rowid DESC").fetchall()
        return [json.loads(row[0]) for row in rows]

    def get(self, identifier):
        with self.connect() as conn:
            row = conn.execute("SELECT payload FROM loads WHERE id = ?", (identifier,)).fetchone()
        if not row:
            raise ValueError("Carga não encontrada.")
        return json.loads(row[0])

    def save(self, record):
        with self.connect() as conn:
            conn.execute("INSERT INTO loads VALUES (?, ?) ON CONFLICT(id) DO UPDATE SET payload=excluded.payload",
                         (record["id"], json.dumps(record, ensure_ascii=False, allow_nan=False)))

    def baseline(self, source):
        with self.connect() as conn:
            row = conn.execute("SELECT payload FROM baselines WHERE source = ?", (source,)).fetchone()
        return json.loads(row[0]) if row else None

    def set_baseline(self, source, payload):
        with self.connect() as conn:
            conn.execute("INSERT INTO baselines VALUES (?, ?) ON CONFLICT(source) DO UPDATE SET payload=excluded.payload",
                         (source, json.dumps(payload, ensure_ascii=False)))

    def resolve(self, relative):
        path = (self.root / relative).resolve()
        if not path.is_relative_to(self.root):
            raise ValueError("Caminho fora do catálogo.")
        return path

    def default(self, key):
        with self.connect() as conn:
            row = conn.execute("SELECT payload FROM defaults WHERE key = ?", (key,)).fetchone()
        return json.loads(row[0]) if row else None

    def set_default(self, key, value):
        with self.connect() as conn:
            conn.execute("INSERT INTO defaults VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET payload=excluded.payload",
                         (key, json.dumps(value, ensure_ascii=False)))
