import io
import re
from zipfile import ZipFile

import pytest
from icv_geo.dashboard.app import create_app
from icv_geo.dashboard import service


def test_import_accepts_512mb_request_and_rejects_over_1gb(tmp_path):
    client = create_app(tmp_path).test_client()
    token = re.search(r'name="icv-token" content="([^"]+)"', client.get('/').text)[1]
    headers = {'X-ICV-Token': token, 'Content-Type': 'application/octet-stream'}
    # Simular o tamanho declarado sem alocar centenas de MB: abaixo do limite,
    # a rota chega à validação do arquivo ausente; acima, recusa antes de ler.
    response = client.post('/api/upload', headers=headers, environ_overrides={'CONTENT_LENGTH': str(512*1024**2)})
    assert response.status_code == 400 and 'Selecione' in response.json['error']
    response = client.post('/api/upload', headers=headers, environ_overrides={'CONTENT_LENGTH': str(2*1024**3)})
    assert response.status_code == 413 and '1 GB' in response.json['error']


def test_zip_expansion_remains_bounded(tmp_path, monkeypatch):
    stream = io.BytesIO()
    with ZipFile(stream, 'w') as archive:
        archive.writestr('base.geojson', 'x'*50)
    monkeypatch.setattr(service, 'MAX_EXTRACTED_BYTES', 40)
    stream.seek(0)
    with pytest.raises(ValueError, match='descompactados'):
        service.extract_archive(stream, tmp_path/'extracted')
