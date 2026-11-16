import re
from threading import Event

import pytest

from icv_geo.dashboard.progress import Jobs, report
from icv_geo.dashboard.app import create_app


def test_job_progress_is_live_exclusive_and_result_is_not_in_poll():
    jobs = Jobs()
    ready, release, finished = Event(), Event(), Event()
    def operation():
        report('Geometrias', 3, 10)
        ready.set()
        release.wait(5)
        return {'saved':True}
    identifier = jobs.start(operation)
    try:
        assert ready.wait(2)
        status = jobs.get(identifier)
        assert status['current'] == 3 and status['total'] == 10
        assert status['status'] == 'running' and 'result' not in status
        with pytest.raises(ValueError, match='andamento'):
            jobs.start(lambda: None)
    finally:
        release.set()
    import time
    deadline = time.monotonic()+3
    while jobs.get(identifier)['status'] == 'running' and time.monotonic() < deadline:
        finished.wait(.01)
    assert jobs.get(identifier, True)['result'] == {'saved':True}
    assert 'result' not in jobs.get(identifier)


def test_async_api_keeps_status_responsive_and_checks_access(tmp_path, monkeypatch):
    import icv_geo.dashboard.app as module
    app = create_app(tmp_path)
    client = app.test_client()
    token = re.search(r'name="icv-token" content="([^\"]+)"', client.get('/').text)[1]
    headers = {'X-ICV-Token':token}
    app.config['CATALOG'].save({'id':'test'})
    ready, release = Event(), Event()
    def operation(*args, **kwargs):
        report('Lendo arquivo')
        ready.set()
        release.wait(5)
        return {'summary':{'records':4}}
    monkeypatch.setattr(module, 'apply', lambda catalog, record, body: body)
    monkeypatch.setattr(module, 'execute', operation)
    response = client.post('/api/loads/test/workflow-preview', json={'background':True}, headers=headers)
    try:
        assert response.status_code == 202 and ready.wait(2)
        url = '/api/jobs/'+response.json['job_id']
        assert client.get(url).status_code == 403
        status = client.get(url, headers=headers).json
        assert status['status'] == 'running' and status['stage'] == 'Lendo arquivo'
        assert status['current'] is None  # Não inventar percentual para leitura.
    finally:
        release.set()
    import time
    deadline = time.monotonic()+3
    while client.get(url, headers=headers).json['status'] == 'running' and time.monotonic() < deadline:
        Event().wait(.01)
    assert 'result' not in client.get(url, headers=headers).json
    completed = client.get(url+'?result=1', headers=headers)
    assert completed.json['result'] == {'summary':{'records':4}}


def test_unexpected_exception_never_exposes_credentials():
    import time
    jobs = Jobs()
    def fail():
        raise RuntimeError('postgresql://user:secret@host/db')
    identifier = jobs.start(fail)
    deadline = time.monotonic()+3
    while jobs.get(identifier)['status'] == 'running' and time.monotonic() < deadline:
        Event().wait(.01)
    result = jobs.get(identifier)
    assert result['status'] == 'failed' and 'secret' not in result['error']
