"""One end-to-end check for the HTTP boundary between two independent processes."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import tempfile
from .contracts import canonical
from .demo import running_server as verification_server, exchange as verify_request
from knowledge_service.demo import running_server as knowledge_server, exchange, wait_operation
from knowledge_service.packages import prepare_package


def run_demo():
    with tempfile.TemporaryDirectory() as temporary:
        directory = Path(temporary)
        command = prepare_package(directory / 'packages')
        with knowledge_server(directory, 'knowledge') as knowledge_address:
            _, operation = exchange(knowledge_address, 'POST', 'releases', command, 'integration-import')
            imported = wait_operation(knowledge_address, operation['operation_id'])
            if imported['status'] != 'succeeded': raise AssertionError(imported)
            release_id = imported['result_id']
            knowledge_url = 'http://%s:%s' % knowledge_address
            with verification_server(directory, 'verification', knowledge_url) as verification_address:
                request = {'release_id': release_id, 'document_kind': 'component',
                           'document': {'type': 'text', 'text': 'Комментарий'},
                           'levels': ['structure'], 'context': {'platform': 'web'}}
                status, draft_error = verify_request(verification_address, 'POST', '/verification/v1/validations', request)
                if status != 409: raise AssertionError(('draft accepted', status, draft_error))
                _, operation = exchange(knowledge_address, 'POST', 'releases/' + release_id + '/publication', key='integration-publish')
                published = wait_operation(knowledge_address, operation['operation_id'])
                if published['status'] != 'succeeded': raise AssertionError(published)
                cases = []
                for name, body, expected in [
                    ('structure-pass', request, 'pass'),
                    ('structure-fail', {**request, 'document': {'type': 'text'}}, 'fail'),
                    ('semantics-incomplete', {**request, 'levels': ['structure', 'semantics']}, 'incomplete')]:
                    status, report = verify_request(verification_address, 'POST', '/verification/v1/validations', body)
                    if status != 200 or report['status'] != expected or report['release_id'] != release_id:
                        raise AssertionError((status, report))
                    cases.append({'case': name, 'http_status': status, 'report': report})
        # Knowledge is now stopped. A new Verification process still reads its own saved report.
        with verification_server(directory, 'verification-after-restart', knowledge_url) as address:
            report = cases[0]['report']
            status, restored = verify_request(address, 'GET', '/verification/v1/reports/' + report['report_id'])
            if status != 200 or restored != report: raise AssertionError('Report lost after restart')
            unavailable_status, error = verify_request(address, 'POST', '/verification/v1/validations', request)
            if unavailable_status != 503: raise AssertionError(('dependency failure masked', unavailable_status, error))
        return {'version': '0.11.0', 'verified_at': datetime.now(timezone.utc).isoformat(),
                'transport': 'two independent service processes, HTTP only, separate SQLite databases',
                'source_revision': command['source_revision'], 'release_id': release_id,
                'draft_http_status': 409, 'cases': cases,
                'historical_report_equal_after_restart_without_knowledge': True,
                'knowledge_unavailable_http_status': unavailable_status, 'external_services_used': False}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=Path, default=Path('verification_service/output/integration-verification.json'))
    args = parser.parse_args(); result = run_demo()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n')
    print(canonical({'output': str(args.output), 'cases_passed': len(result['cases']), 'draft_rejected': True,
                     'historical_report_available_without_knowledge': True}))

if __name__ == '__main__': main()
