"""Owned storage for immutable report aggregates; insert and read only."""
import json
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from .contracts import canonical

class ReportRepository:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self.connect()) as db, db:
            db.execute('''CREATE TABLE IF NOT EXISTS reports (
                report_id TEXT PRIMARY KEY, created_at TEXT NOT NULL,
                request_json TEXT NOT NULL, report_json TEXT NOT NULL,
                core_json TEXT NOT NULL, release_json TEXT NOT NULL)''')

    def connect(self): return sqlite3.connect(self.path, timeout=5)

    def insert(self, report, request, core, release):
        with closing(self.connect()) as db, db:
            db.execute('INSERT INTO reports VALUES (?, ?, ?, ?, ?, ?)',
                       (report['report_id'], datetime.now(timezone.utc).isoformat(),
                        canonical(request), canonical(report), canonical(core), canonical(release)))

    def get(self, report_id):
        with closing(self.connect()) as db, db:
            row=db.execute('SELECT report_json FROM reports WHERE report_id=?',(report_id,)).fetchone()
        return json.loads(row[0]) if row else None
