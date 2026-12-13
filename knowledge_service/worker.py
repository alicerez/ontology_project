"""One durable worker per database. Interrupted operations can be retried safely."""
import fcntl
import json
import threading
from .packages import load_package, inspect_package


class Worker:
    def __init__(self, repository, packages):
        self.repository, self.packages = repository, packages
        self.stop_event = threading.Event()
        self.thread = None
        self.lock = None

    def start(self):
        self.lock = self.repository.database.with_suffix('.worker.lock').open('a')
        try: fcntl.flock(self.lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            self.lock.close(); self.lock = None
            raise RuntimeError('Для базы уже запущен обработчик операций')
        self.repository.recover()
        self.thread = threading.Thread(target=self.loop, daemon=True)
        self.thread.start()

    def loop(self):
        while not self.stop_event.is_set():
            try: worked = self.run_once()
            except Exception: worked = False  # pending state survives transient storage errors
            if not worked: self.stop_event.wait(0.2)

    def close(self):
        self.stop_event.set()
        if self.thread is not None: self.thread.join()
        if self.lock is not None: self.lock.close(); self.lock = None

    def run_once(self):
        operation = self.repository.claim()
        if operation is None: return False
        request = json.loads(operation['request'])
        try:
            if operation['kind'] == 'import':
                manifest, blobs = load_package(self.packages, request['package_id'], request['package_sha256'], request['source_revision'])
                definitions, coverage = inspect_package(blobs)
                self.repository.store_objects(manifest, blobs)
                self.repository.finish_import(operation, manifest, definitions, coverage)
            else:
                manifest, blobs = self.repository.package(operation['target'])
                definitions, coverage = inspect_package(blobs)
                if definitions != self.repository.all_definitions(operation['target']):
                    raise ValueError('Stored projection mismatch')
                row = self.repository.get_release_row(operation['target'])
                if coverage != json.loads(row['coverage']): raise ValueError('Stored coverage mismatch')
                self.repository.finish_publish(operation)
        except Exception:
            self.repository.fail(operation, 'PACKAGE_CHECK_FAILED', 'Пакет или его сохранённая проекция не прошли проверку; выпуск не опубликован')
        return True
