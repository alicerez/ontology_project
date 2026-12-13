"""SQLite owns metadata; immutable content-addressed files own large artifacts."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import sqlite3
import tempfile
import uuid
from verification_service.contracts import canonical
from verification_service.releases import digest

class RepositoryError(Exception):
    def __init__(self, status, code, message):
        self.status, self.code, self.message = status, code, message


def identifier(prefix): return prefix + '-' + uuid.uuid4().hex


class Repository:
    def __init__(self, database, objects):
        self.database, self.objects = Path(database), Path(objects)
        self.database.parent.mkdir(parents=True, exist_ok=True)
        self.objects.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.executescript('''
                CREATE TABLE IF NOT EXISTS releases (
                    id TEXT PRIMARY KEY, status TEXT NOT NULL, package_hash TEXT NOT NULL,
                    manifest TEXT NOT NULL, coverage TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS definitions (
                    release_id TEXT NOT NULL, id TEXT NOT NULL, body TEXT NOT NULL,
                    PRIMARY KEY(release_id,id));
                CREATE TABLE IF NOT EXISTS operations (
                    sequence INTEGER PRIMARY KEY AUTOINCREMENT, id TEXT UNIQUE NOT NULL,
                    idem_key TEXT UNIQUE NOT NULL, fingerprint TEXT NOT NULL,
                    kind TEXT NOT NULL, target TEXT NOT NULL, request TEXT NOT NULL,
                    status TEXT NOT NULL, result_id TEXT, error TEXT);
                CREATE TABLE IF NOT EXISTS snapshots (
                    id TEXT PRIMARY KEY, scope TEXT NOT NULL, page_limit INTEGER NOT NULL, items TEXT NOT NULL);
            ''')

    @contextmanager
    def connect(self, write=False):
        db = sqlite3.connect(self.database, timeout=10)
        db.row_factory = sqlite3.Row
        try:
            if write: db.execute('BEGIN IMMEDIATE')
            yield db
            db.commit()
        except Exception:
            db.rollback(); raise
        finally: db.close()

    def operation(self, operation_id, db=None):
        if db is None:
            with self.connect() as connection: return self.operation(operation_id, connection)
        row = db.execute('SELECT * FROM operations WHERE id=?', (operation_id,)).fetchone()
        if row is None: raise RepositoryError(404, 'OPERATION_NOT_FOUND', 'Операция не найдена')
        return {'operation_id': row['id'], 'status': row['status'], 'result_id': row['result_id'],
                'error': json.loads(row['error']) if row['error'] else None}

    def enqueue(self, kind, request, key):
        fingerprint = digest(canonical({'kind': kind, 'request': request}).encode())
        with self.connect(write=True) as db:
            previous = db.execute('SELECT id,fingerprint FROM operations WHERE idem_key=?', (key,)).fetchone()
            if previous:
                if previous['fingerprint'] != fingerprint:
                    raise RepositoryError(409, 'IDEMPOTENCY_CONFLICT', 'Ключ уже связан с другой командой')
                return self.operation(previous['id'], db)
            target = request['package_id'] if kind == 'import' else request['release_id']
            if kind == 'publish':
                row = self.get_release_row(target, db)
                pending = db.execute("SELECT 1 FROM operations WHERE kind='publish' AND target=? AND status IN ('queued','running')", (target,)).fetchone()
                if row['status'] != 'draft' or pending:
                    raise RepositoryError(409, 'RELEASE_NOT_DRAFT', 'Публикация доступна для свободного черновика')
            operation_id = identifier('op')
            db.execute('INSERT INTO operations(id,idem_key,fingerprint,kind,target,request,status) VALUES (?,?,?,?,?,?,?)',
                       (operation_id, key, fingerprint, kind, target, canonical(request), 'queued'))
            return self.operation(operation_id, db)

    def recover(self):
        # Called only while the worker holds the exclusive process lock.
        with self.connect(write=True) as db:
            db.execute("UPDATE operations SET status='queued' WHERE status='running'")

    def claim(self):
        with self.connect(write=True) as db:
            row = db.execute("SELECT * FROM operations WHERE status='queued' ORDER BY sequence LIMIT 1").fetchone()
            if row is None: return None
            db.execute("UPDATE operations SET status='running' WHERE id=?", (row['id'],))
            if row['kind'] == 'publish':
                db.execute("UPDATE releases SET status='checking' WHERE id=? AND status='draft'", (row['target'],))
            return dict(row)

    def fail(self, operation, code, message):
        error = {'code': code, 'message': message, 'request_id': operation['id']}
        with self.connect(write=True) as db:
            if operation['kind'] == 'publish':
                db.execute("UPDATE releases SET status='rejected' WHERE id=? AND status='checking'", (operation['target'],))
            db.execute("UPDATE operations SET status='failed',result_id=NULL,error=? WHERE id=?", (canonical(error), operation['id']))

    def store_objects(self, manifest, blobs):
        for item in manifest['files']:
            data = blobs[item['name']]; checksum = item['sha256']
            if digest(data) != checksum: raise ValueError('Artifact checksum mismatch')
            target = self.objects / checksum
            if target.exists():
                if target.is_symlink() or digest(target.read_bytes()) != checksum: raise OSError('Stored object corrupted')
                continue
            temporary = None
            try:
                with tempfile.NamedTemporaryFile(dir=self.objects, delete=False) as stream:
                    temporary = Path(stream.name); stream.write(data); stream.flush(); os.fsync(stream.fileno())
                temporary.replace(target)
            finally:
                if temporary is not None: temporary.unlink(missing_ok=True)

    def finish_import(self, operation, manifest, definitions, coverage):
        request = json.loads(operation['request'])
        release_id = 'kr-' + request['package_sha256']
        with self.connect(write=True) as db:
            previous = db.execute('SELECT manifest FROM releases WHERE id=?', (release_id,)).fetchone()
            if previous is None:
                db.execute('INSERT INTO releases VALUES (?,?,?,?,?)',
                           (release_id, 'draft', request['package_sha256'], canonical(manifest), canonical(coverage)))
                db.executemany('INSERT INTO definitions VALUES (?,?,?)',
                               [(release_id, d['definition_id'], canonical(d)) for d in definitions])
            elif previous['manifest'] != canonical(manifest): raise ValueError('Release collision')
            db.execute("UPDATE operations SET status='succeeded',result_id=?,error=NULL WHERE id=?", (release_id, operation['id']))

    def finish_publish(self, operation):
        with self.connect(write=True) as db:
            changed = db.execute("UPDATE releases SET status='published' WHERE id=? AND status='checking'", (operation['target'],))
            if changed.rowcount != 1: raise ValueError('Publication state changed')
            db.execute("UPDATE operations SET status='succeeded',result_id=?,error=NULL WHERE id=?", (operation['target'], operation['id']))

    def get_release_row(self, release_id, db=None):
        if db is None:
            with self.connect() as connection: return self.get_release_row(release_id, connection)
        row = db.execute('SELECT * FROM releases WHERE id=?', (release_id,)).fetchone()
        if row is None: raise RepositoryError(404, 'RELEASE_NOT_FOUND', 'Выпуск не найден')
        return dict(row)

    @staticmethod
    def public_release(row):
        manifest, coverage = json.loads(row['manifest']), json.loads(row['coverage'])
        return {'release_id': row['id'], 'source_revision': manifest['source_revision'], 'status': row['status'],
                'structural_complete': coverage['structural_complete'],
                'artifacts': [{**item, 'download_path': '/knowledge/v1/releases/' + row['id'] + '/artifacts/' + item['name']}
                              for item in manifest['files']]}

    def release(self, release_id): return self.public_release(self.get_release_row(release_id))

    def all_releases(self):
        with self.connect() as db:
            return [self.public_release(row) for row in db.execute('SELECT * FROM releases ORDER BY id')]

    def all_definitions(self, release_id):
        self.get_release_row(release_id)
        with self.connect() as db:
            return [json.loads(row[0]) for row in db.execute('SELECT body FROM definitions WHERE release_id=? ORDER BY id', (release_id,))]

    def definition(self, release_id, definition_id):
        self.get_release_row(release_id)
        with self.connect() as db:
            row = db.execute('SELECT body FROM definitions WHERE release_id=? AND id=?', (release_id, definition_id)).fetchone()
        if row is None: raise RepositoryError(404, 'DEFINITION_NOT_FOUND', 'Определение не найдено')
        return json.loads(row[0])

    def artifact(self, release_id, name):
        manifest = json.loads(self.get_release_row(release_id)['manifest'])
        item = next((item for item in manifest['files'] if item['name'] == name), None)
        if item is None: raise RepositoryError(404, 'ARTIFACT_NOT_FOUND', 'Артефакт не найден')
        path = self.objects / item['sha256']
        data = path.read_bytes()
        if path.is_symlink() or digest(data) != item['sha256']: raise OSError('Stored artifact corrupted')
        return data, item['media_type']

    def package(self, release_id):
        manifest = json.loads(self.get_release_row(release_id)['manifest'])
        return manifest, {item['name']: self.artifact(release_id, item['name'])[0] for item in manifest['files']}

    def page(self, scope, limit, cursor, loader):
        if cursor:
            match = re.fullmatch(r'(page-[a-f0-9]{32})\.([0-9]+)', cursor)
            if not match: raise RepositoryError(422, 'INVALID_CURSOR', 'Неверный курсор')
            sid, offset = match[1], int(match[2])
            with self.connect() as db: row = db.execute('SELECT * FROM snapshots WHERE id=?', (sid,)).fetchone()
            if row is None or row['scope'] != scope or row['page_limit'] != limit:
                raise RepositoryError(422, 'INVALID_CURSOR', 'Курсор не соответствует запросу')
            items = json.loads(row['items'])
            if offset <= 0 or offset >= len(items) or offset % limit:
                raise RepositoryError(422, 'INVALID_CURSOR', 'Неверная позиция курсора')
        else:
            items, offset, sid = loader(), 0, identifier('page')
            if len(items) > limit:
                with self.connect(write=True) as db:
                    db.execute('INSERT INTO snapshots VALUES (?,?,?,?)', (sid, scope, limit, canonical(items)))
        end = offset + limit
        return {'items': items[offset:end], 'next_cursor': sid + '.' + str(end) if end < len(items) else None}
