"""Reproducible local HTTP demonstration, including a complete server restart."""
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
from .contracts import ROOT, canonical
from .releases import prepare_manifest


@contextmanager
def running_server(directory, label, knowledge_url=None):
    log_path = directory / (label + '.log')
    with log_path.open('w') as log:
        process = subprocess.Popen(
            [sys.executable, '-m', 'verification_service.server', '--port', '0',
             *(['--knowledge-url', knowledge_url] if knowledge_url else ['--release', str(directory / 'release.json')]),
             '--database', str(directory / 'reports.sqlite3')],
            cwd=ROOT, stdout=log, stderr=subprocess.STDOUT)
        try:
            deadline = time.monotonic() + 15
            while time.monotonic() < deadline:
                lines = log_path.read_text().splitlines()
                if lines and lines[0].startswith('{'):
                    state = json.loads(lines[0])
                    yield tuple(state['listening'])
                    return
                if process.poll() is not None:
                    raise RuntimeError('Server failed: ' + log_path.read_text())
                time.sleep(0.05)
            raise TimeoutError('Server startup exceeded 15 seconds')
        finally:
            if process.poll() is None:
                process.terminate()
                try: process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill(); process.wait()


def exchange(address, method, path, request=None):
    connection = http.client.HTTPConnection(*address, timeout=40)
    try:
        body = canonical(request).encode() if request is not None else None
        connection.request(method, path, body=body, headers={'Content-Type': 'application/json'})
        response = connection.getresponse()
        return response.status, json.loads(response.read())
    finally:
        connection.close()


def run_demo():
    with tempfile.TemporaryDirectory() as temporary:
        directory = Path(temporary)
        manifest = prepare_manifest()
        (directory / 'release.json').write_text(canonical(manifest))
        base = {'release_id': manifest['release_id'], 'document_kind': 'component',
                'document': {'type': 'text', 'text': 'Комментарий'},
                'levels': ['structure'], 'context': {'platform': 'web'}}
        cases = [('structure-pass', base, 'pass'),
                 ('structure-fail', {**base, 'document': {'type': 'text'}}, 'fail'),
                 ('semantics-incomplete', {**base, 'levels': ['structure', 'semantics']}, 'incomplete')]
        results = []
        with running_server(directory, 'first-start') as address:
            for name, request, expected in cases:
                status, report = exchange(address, 'POST', '/verification/v1/validations', request)
                if status != 200 or report['status'] != expected:
                    raise AssertionError((name, status, report))
                results.append({'case': name, 'request': request, 'http_status': status, 'report': report})
        # The first server process has exited; the next process opens the same database.
        with running_server(directory, 'second-start') as address:
            for result in results:
                status, restored = exchange(address, 'GET', '/verification/v1/reports/' + result['report']['report_id'])
                if status != 200 or restored != result['report']:
                    raise AssertionError(('restart mismatch', status, restored))
                result['equal_after_process_restart'] = True
        return {'version': '0.9.0', 'verified_at': datetime.now(timezone.utc).isoformat(),
                'release_id': manifest['release_id'], 'rules_digest': manifest['rules_digest'],
                'source_revision': manifest['source_revision'], 'runtime': manifest['runtime'],
                'transport': 'HTTP on loopback, two sequential server processes, spawned validator workers',
                'external_services_used': False, 'cases': results}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=Path, default=Path('verification_service/output/http-verification.json'))
    args = parser.parse_args()
    result = run_demo()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n')
    print(canonical({'output': str(args.output), 'cases_passed': len(result['cases']),
                     'persisted_after_process_restart': True, 'release_id': result['release_id']}))


if __name__ == '__main__':
    main()
