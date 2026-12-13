"""Application service: contract → version gate → validator → stored report."""
import sqlite3
import uuid
from .contracts import Contracts, ContractError, canonical, parse_json
from .releases import digest, ReleaseUnavailable
from .knowledge_client import KnowledgeError
from .core_runner import ProcessRunner, ValidationTimeout, ValidationUnavailable

class ApiError(Exception):
    def __init__(self,status,code,message):
        self.status=status; self.code=code; self.message=message


def rule_id(code): return 'divkit-check:' + code


class VerificationApplication:
    def __init__(self, release, repository, runner=None):
        self.release=release; self.repository=repository; self.runner=runner or ProcessRunner()
        self.contracts=Contracts(('ValidationRequest','ValidationReport','ApplicabilityRequest','ApplicabilityResponse','Error'))

    def handle(self, method, path, body=b'', request_id=None):
        request_id=request_id or 'req-' + uuid.uuid4().hex
        try:
            if path=='/verification/v1/validations':
                if method!='POST': raise ApiError(405,'METHOD_NOT_ALLOWED','Используйте POST')
                return 200, self.validate(body)
            prefix='/verification/v1/reports/'
            if path.startswith(prefix) and path[len(prefix):] and '/' not in path[len(prefix):]:
                if method!='GET': raise ApiError(405,'METHOD_NOT_ALLOWED','Используйте GET')
                report=self.repository.get(path[len(prefix):])
                if report is None: raise ApiError(404,'REPORT_NOT_FOUND','Отчёт не найден')
                self.contracts.validate('ValidationReport',report)
                return 200, report
            if path=='/verification/v1/applicability-checks':
                if method!='POST': raise ApiError(405,'METHOD_NOT_ALLOWED','Используйте POST')
                if not hasattr(self.release, 'resolve'): raise ApiError(503,'APPLICABILITY_NOT_AVAILABLE','Требуется HTTP-подключение к Knowledge')
                return 200, self.applicability(body)
            raise ApiError(404,'RESOURCE_NOT_FOUND','Ресурс не найден')
        except (ApiError, KnowledgeError) as exc:
            return exc.status, {'code':exc.code,'message':exc.message,'request_id':request_id}
        except (sqlite3.Error,OSError,ReleaseUnavailable):
            return 503, {'code':'DEPENDENCY_UNAVAILABLE','message':'Хранилище или пакет знаний недоступны','request_id':request_id}
        except Exception:
            return 503, {'code':'VALIDATION_UNAVAILABLE','message':'Проверка не завершена; успешный отчёт не создан','request_id':request_id}

    def validate(self, body):
        try: request=parse_json(body)
        except (ValueError,UnicodeError,RecursionError) as exc:
            raise ApiError(400,'INVALID_JSON','Тело должно содержать однозначный конечный JSON в UTF-8') from exc
        try: self.contracts.validate('ValidationRequest',request)
        except ContractError as exc: raise ApiError(422,'INVALID_REQUEST',str(exc)) from exc
        release=self.release.resolve(request['release_id']) if hasattr(self.release, 'resolve') else self.release
        manifest=release.manifest
        if request['release_id']!=manifest['release_id']:
            raise ApiError(404,'RELEASE_NOT_FOUND','Выпуск модели знаний не найден')
        if manifest['status']!='published':
            raise ApiError(409,'RELEASE_NOT_READY','Выпуск модели знаний не опубликован')
        release.verify()
        try: core=self.runner.run(request)
        except ValidationTimeout as exc: raise ApiError(504,'VALIDATION_TIMEOUT','Истекло время проверки; отчёт не сохранён') from exc
        except ValidationUnavailable as exc: raise ApiError(503,'VALIDATOR_UNAVAILABLE','Валидатор не завершил проверку') from exc
        release.verify()  # refuse to persist a result across an on-disk package change
        findings=[]
        for severity,key in [('error','errors'),('unknown','skipped')]:
            for item in core[key]:
                findings.append({'code':item['code'],'message':item['message'],
                                 'rule_id':rule_id(item['code']),
                                 'source_pointer':item.get('source_pointer',item['instance_pointer']),
                                 'severity':severity})
        report={'report_id':'vr-' + uuid.uuid4().hex,'release_id':request['release_id'],
                'input_sha256':digest(canonical(request).encode('utf-8')),
                'rules_digest':manifest['rules_digest'],'status':core['status'],'complete':core['complete'],
                'checked_rules':['divkit-phase:'+name for name in core['executed_levels']],
                'skipped_rules':sorted({rule_id(item['code']) for item in core['skipped']}),
                'findings':findings}
        self.contracts.validate('ValidationReport',report)
        self.repository.insert(report,request,core,manifest)
        return report

    def applicability(self, body):
        import json, sys
        from .contracts import ROOT
        try: request=parse_json(body)
        except (ValueError,UnicodeError,RecursionError): raise ApiError(400,'INVALID_JSON','Требуется JSON UTF-8')
        try: self.contracts.validate('ApplicabilityRequest',request)
        except ContractError as exc: raise ApiError(422,'INVALID_REQUEST',str(exc))
        release=self.release.resolve(request['release_id'])
        path=str(ROOT/'ontology_project')
        if path not in sys.path: sys.path.insert(0,path)
        from applicability import requirements, rule_evidence, validate_requirements, decide
        dictionary=self.release.artifact(release.remote,'requirements.json')
        evidence=self.release.artifact(release.remote,'applicability-rules.json')
        files={name:json.loads(value) for name,value in release.sources.items()}
        if dictionary!=requirements() or evidence!=rule_evidence(files):
            raise ApiError(503,'APPLICABILITY_PROFILE_MISMATCH','Словарь или правила выпуска не поддержаны')
        try: validate_requirements(request['requirements'],request['context'])
        except ValueError as exc: raise ApiError(422,'INVALID_REQUIREMENT',str(exc))
        definitions={d['definition_id']:d for d in self.release.artifact(release.remote,'definitions.json')}
        selected=[]
        for definition_id in request['definition_ids']:
            if definition_id not in definitions: raise ApiError(404,'DEFINITION_NOT_FOUND','Определение не найдено')
            definition=definitions[definition_id]
            if definition['kind']!='component': raise ApiError(422,'NOT_A_COMPONENT','Проверка применимости принимает компоненты')
            selected.append(definition)
        result={'release_id':request['release_id'],'rules_digest':release.manifest['rules_digest'],
                'decisions':[decide(d,request['requirements'],request['context']) for d in selected]}
        release.verify()
        self.contracts.validate('ApplicabilityResponse',result)
        return result
