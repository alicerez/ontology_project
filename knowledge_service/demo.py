"""Full HTTP import/publication demonstration with an interrupted server process."""
import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import http.client
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from verification_service.contracts import ROOT, canonical
from verification_service.releases import digest
from .packages import prepare_package


@contextmanager
def running_server(directory, label):
    log_path = directory / (label + '.log')
    with log_path.open('w') as log:
        process = subprocess.Popen([sys.executable, '-m', 'knowledge_service.server', '--port', '0',
            '--packages', str(directory / 'packages'), '--database', str(directory / 'knowledge.sqlite3'),
            '--objects', str(directory / 'objects')], cwd=ROOT, stdout=log, stderr=subprocess.STDOUT)
        try:
            deadline = time.monotonic() + 15
            while time.monotonic() < deadline:
                lines = log_path.read_text().splitlines()
                if lines and lines[0].startswith('{'):
                    yield tuple(json.loads(lines[0])['listening']); return
                if process.poll() is not None: raise RuntimeError('Server failed: ' + log_path.read_text())
                time.sleep(0.05)
            raise TimeoutError('Server startup timeout')
        finally:
            if process.poll() is None:
                process.terminate()
                try: process.wait(timeout=5)
                except subprocess.TimeoutExpired: process.kill(); process.wait()


def exchange(address, method, path, request=None, key=None):
    connection = http.client.HTTPConnection(*address, timeout=30)
    try:
        headers = {'Content-Type': 'application/json'}
        if key: headers['Idempotency-Key'] = key
        body = canonical(request).encode() if request is not None else None
        connection.request(method, '/knowledge/v1/' + path, body=body, headers=headers)
        response = connection.getresponse(); data = response.read()
        if response.getheader('Content-Type', '').startswith('application/json'): data = json.loads(data)
        if response.status not in (200, 202): raise AssertionError((response.status, data))
        return response.status, data
    finally: connection.close()


def wait_operation(address, operation_id, target_statuses=('succeeded','failed')):
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        _, operation = exchange(address, 'GET', 'operations/' + operation_id)
        if operation['status'] in target_statuses: return operation
        time.sleep(0.05)
    raise TimeoutError('Operation timeout')


def run_demo():
    with tempfile.TemporaryDirectory() as temporary:
        directory = Path(temporary)
        request = prepare_package(directory / 'packages')
        with running_server(directory, 'before-restart') as address:
            import_status, imported = exchange(address, 'POST', 'releases', request, 'demo-import')
            completed = wait_operation(address, imported['operation_id'])
            if completed['status'] != 'succeeded': raise AssertionError(completed)
            release_id = completed['result_id']
            base = 'releases/' + release_id
            _, draft = exchange(address, 'GET', base)
            if draft['status'] != 'draft': raise AssertionError(draft)
            publication_status, publication = exchange(address, 'POST', base + '/publication', key='demo-publication')
            interrupted = wait_operation(address, publication['operation_id'], ('running','succeeded','failed'))
            if interrupted['status'] == 'failed': raise AssertionError(interrupted)
        with running_server(directory, 'after-restart') as address:
            published = wait_operation(address, publication['operation_id'])
            if published['status'] != 'succeeded': raise AssertionError(published)
            _, release = exchange(address, 'GET', base)
            if release['status'] != 'published': raise AssertionError(release)
            _, coverage = exchange(address, 'GET', base + '/coverage')
            _, requirements = exchange(address, 'GET', base + '/requirements')
            definitions, cursor, pages = [], None, 0
            while True:
                path = base + '/definitions?limit=200' + ('&cursor=' + cursor if cursor else '')
                _, page = exchange(address, 'GET', path)
                definitions.extend(page['items']); pages += 1; cursor = page['next_cursor']
                if cursor is None: break
            components = [d for d in definitions if d['kind'] == 'component']
            if len(components) != 17 or len(definitions) != 1376: raise AssertionError('Incomplete catalog')
            sample = next(d for d in components if d['label'] == 'text')
            _, detail = exchange(address, 'GET', base + '/definitions/' + sample['definition_id'])
            if detail != sample: raise AssertionError('Definition detail mismatch')
            _, ontology = exchange(address, 'GET', base + '/artifacts/ontology.ttl')
            expected_hash = next(item['sha256'] for item in release['artifacts'] if item['name'] == 'ontology.ttl')
            if digest(ontology) != expected_hash: raise AssertionError('Downloaded artifact differs')
            _, replay = exchange(address, 'POST', 'releases', request, 'demo-import')
            if replay != completed: raise AssertionError('Idempotency not preserved')
            _, releases = exchange(address, 'GET', 'releases')
            if len(releases['items']) != 1: raise AssertionError('Unexpected release count')
            before_last_restart = release
        with running_server(directory, 'published-restart') as address:
            _, after_last_restart = exchange(address, 'GET', base)
            if after_last_restart != before_last_restart: raise AssertionError('Published release changed')
        return {'version': '0.10.0', 'verified_at': datetime.now(timezone.utc).isoformat(),
                'source_revision': request['source_revision'], 'package': request,
                'release': release, 'import_http_status': import_status, 'publication_http_status': publication_status,
                'publication_status_before_interruption': interrupted['status'],
                'publication_operation_after_restart': published, 'idempotency_preserved_after_restart': True,
                'published_release_equal_after_restart': True, 'coverage': coverage,
                'definitions': len(definitions), 'definition_pages': pages,
                'component_labels': sorted(d['label'] for d in components), 'requirements': requirements,
                'sample_provenance': {k: sample[k] for k in ('definition_id','iri','source_file','source_pointer','label')},
                'downloaded_ontology_sha256': digest(ontology), 'artifact_checksum_verified': True,
                'transport': 'loopback HTTP, three sequential server processes, durable background worker',
                'external_services_used': False}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=Path, default=Path('knowledge_service/output/http-verification.json'))
    args = parser.parse_args(); result = run_demo()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n')
    print(canonical({'output': str(args.output), 'definitions': result['definitions'],
                     'components': len(result['component_labels']),
                     'publication_status_before_interruption': result['publication_status_before_interruption'],
                     'published_release_equal_after_restart': True}))

if __name__ == '__main__': main()
