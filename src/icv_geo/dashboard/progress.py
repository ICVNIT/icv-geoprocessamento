"""Progresso real por etapa e tarefas locais consultáveis sem bloquear o navegador."""
from contextvars import ContextVar
from threading import Lock, Thread
from time import time
from uuid import uuid4

_reporter = ContextVar('icv_progress', default=None)


def report(stage, current=None, total=None):
    callback = _reporter.get()
    if callback:
        callback(stage, current, total)


class Jobs:
    def __init__(self):
        self.lock = Lock()
        self.records = {}

    def start(self, operation):
        with self.lock:
            if any(r['status'] == 'running' for r in self.records.values()):
                raise ValueError('Já existe um processamento em andamento. Aguarde sua conclusão.')
            # Limite de resultados mantidos apenas na memória desta sessão.
            while len(self.records) >= 4:
                self.records.pop(next(iter(self.records)))
            identifier = uuid4().hex
            self.records[identifier] = dict(id=identifier, status='running', stage='Aguardando início',
                current=None, total=None, started=time(), updated=time())

        def update(stage, current=None, total=None):
            with self.lock:
                self.records[identifier].update(stage=stage, current=current, total=total, updated=time())

        def run():
            token = _reporter.set(update)
            try:
                result = operation()
                with self.lock:
                    self.records[identifier].update(status='complete', result=result, updated=time())
            except Exception as exc:
                message = str(exc) if isinstance(exc, ValueError) else 'Processamento não concluído. Confira a base e os parâmetros; nenhuma credencial é exibida.'
                with self.lock:
                    self.records[identifier].update(status='failed', error=message, updated=time())
            finally:
                _reporter.reset(token)
        Thread(target=run, daemon=True, name='icv-processing').start()
        return identifier

    def get(self, identifier, include_result=False):
        with self.lock:
            if identifier not in self.records:
                raise ValueError('Acompanhamento não encontrado nesta sessão. Confira as versões salvas antes de executar novamente.')
            result = {k:v for k,v in self.records[identifier].items() if k != 'result' or include_result}
        result['elapsed_seconds'] = round((time() if result['status'] == 'running' else result['updated'])-result['started'])
        result['seconds_since_update'] = round(time()-result['updated'])
        return result
