"""Run the existing validator in a bounded, isolated process."""
import multiprocessing
import sys
from .contracts import ROOT

class ValidationTimeout(Exception): pass
class ValidationUnavailable(Exception): pass


def validate_locally(request):
    # Existing standalone ontology modules use sibling imports.
    core_path=str(ROOT / 'ontology_project')
    if core_path not in sys.path: sys.path.insert(0,core_path)
    from validate_document import Validator, issue
    levels=request['levels']
    context=request['context']
    unsupported=any(v['scope']!='global' for v in context.get('variables',[]))
    semantic_skip=unsupported and 'semantics' in levels
    result=Validator(ROOT/'design/sources/divkit/schema').validate(
        request['document'], request['document_kind'], ('structure',) if semantic_skip else levels,
        {**context,'variables':[v for v in context.get('variables',[]) if v['scope']=='global']})
    if semantic_skip:
        result['requested_levels']=levels
        result['skipped'].append(issue('CONTEXT_SCOPE_NOT_SUPPORTED','','','','Семантическая проверка требует поддержанного внешнего контекста; передана неглобальная область'))
        result['complete']=False
        if result['status']!='fail':result['status']='incomplete'
    return result


def _worker(request, pipe):
    try: pipe.send(('ok',validate_locally(request)))
    except Exception: pipe.send(('error',None))
    finally: pipe.close()


class ProcessRunner:
    def __init__(self, timeout=30, target=_worker):
        self.timeout=timeout; self.target=target

    def run(self, request):
        ctx=multiprocessing.get_context('spawn')
        parent, child=ctx.Pipe(duplex=False)
        process=ctx.Process(target=self.target,args=(request,child))
        try:
            process.start(); child.close()
            if not parent.poll(self.timeout): raise ValidationTimeout()
            try: kind, result=parent.recv()
            except EOFError as exc: raise ValidationUnavailable() from exc
            if kind!='ok': raise ValidationUnavailable()
            return result
        finally:
            child.close(); parent.close()
            if process.pid is not None:
                process.join(timeout=0.1)
                if process.is_alive(): process.terminate(); process.join(timeout=2)
                if process.is_alive(): process.kill(); process.join()
                process.close()
