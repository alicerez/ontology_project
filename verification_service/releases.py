"""A checked local package until the knowledge service supplies releases."""
import hashlib
import json
import platform
from importlib.metadata import version
from pathlib import Path
from .contracts import ROOT, canonical

REVISION = '3d33b8cf27e5b725a6bb16e016ff2d83e9ec25b7'
CANONICALIZATION = 'python-json-sorted-utf8-v1'

class ReleaseUnavailable(Exception):
    pass


def digest(data):
    return hashlib.sha256(data).hexdigest()


def runtime_fingerprint():
    return {'python':platform.python_version(), 'rdflib':version('rdflib'), 'canonicalization':CANONICALIZATION}


def current_files():
    patterns = ['ontology_project/*.py','verification_service/*.py',
                'design/sources/divkit/schema/*.json','design/sources/divkit/client/web/divkit/src/**/*',
                'design/openapi.json']
    paths = sorted({p for pattern in patterns for p in ROOT.glob(pattern) if p.is_file() and '__pycache__' not in p.parts})
    return {p.relative_to(ROOT).as_posix():digest(p.read_bytes()) for p in paths}


def prepare_manifest():
    source = json.loads((ROOT / 'design/source-manifest.json').read_text())
    if source['revision'] != REVISION: raise ReleaseUnavailable('Иная ревизия исходников')
    for entry in source['files']:
        path = ROOT / 'design/sources/divkit' / entry['path']
        if digest(path.read_bytes()) != entry['local_sha256']:
            raise ReleaseUnavailable('Контрольная сумма схемы не совпадает: ' + entry['path'])
    # This explicit local preparation is not publication in a remote knowledge service.
    files = current_files()
    rules_digest = digest(canonical({'revision':REVISION, 'files':files, 'runtime':runtime_fingerprint()}).encode())
    return {'release_id':'local-divkit-' + REVISION[:12] + '-' + rules_digest[:12],
            'source_revision':REVISION, 'status':'published', 'origin':'local-verified-package',
            'rules_digest':rules_digest, 'runtime':runtime_fingerprint(), 'files':files}


class LocalRelease:
    def __init__(self, path=None, *, manifest=None):
        self.manifest = manifest if manifest is not None else json.loads(Path(path).read_text())
        self.verify()

    def verify(self):
        try:
            manifest = self.manifest
            if manifest['source_revision'] != REVISION or manifest['runtime'] != runtime_fingerprint():
                raise ReleaseUnavailable('Версия пакета или окружения не совпадает')
            files = current_files()
            expected = digest(canonical({'revision':REVISION,'files':files,'runtime':manifest['runtime']}).encode())
            if files != manifest['files'] or expected != manifest['rules_digest']:
                raise ReleaseUnavailable('Пакет изменён после подготовки')
            if manifest['release_id'] != 'local-divkit-' + REVISION[:12] + '-' + expected[:12]:
                raise ReleaseUnavailable('Некорректный идентификатор пакета')
        except (OSError, KeyError, ValueError) as exc:
            raise ReleaseUnavailable('Не удалось проверить локальный пакет') from exc
