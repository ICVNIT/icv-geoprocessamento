import io
import re
from zipfile import ZipFile, ZIP_DEFLATED

import pytest
from werkzeug.datastructures import FileStorage

from icv_geo.dashboard.app import create_app
from icv_geo.dashboard.catalog import Catalog
from icv_geo.dashboard import received_package as packages
from icv_geo.dashboard import script_library


def zipped(items):
    output = io.BytesIO()
    with ZipFile(output, 'w', ZIP_DEFLATED) as archive:
        for name, data in items:
            archive.writestr(name, data)
    output.seek(0)
    return output


def sample():
    return b'{"type":"FeatureCollection","features":[{"type":"Feature","properties":{"id":1},"geometry":{"type":"Polygon","coordinates":[[[-44,-20],[-44,-19],[-43,-19],[-43,-20],[-44,-20]]]}}]}'


def test_catalog_download_integrity_and_blocked_statuses():
    rows = script_library.entries()
    assert len(rows) >= 53
    assert len({r['id'] for r in rows}) == len(rows)
    assert {r['theme'] for r in rows} == {'ASVs', 'Embargos', 'Autos de infração', 'Ações de fiscalização'}
    # A versão completa da consolidação de pontos foi recebida em 08/12.
    assert sum(r['status'] == 'empty' for r in rows) == 3
    assert any(r['uf'] == 'GO' and r['geometry'] == 'Pontos' and r['status'] == 'pending' for r in rows)
    assert any(r['uf'] == 'RO' and r['status'] == 'unfinished' for r in rows)
    for row in rows:
        assert row['original_sha256'][:24] == row['id']
        assert script_library.script(row['id'])[0].exists()
        if row['status'] == 'implemented':
            assert row['workflow']
    with pytest.raises(ValueError):
        script_library.script('../app.py')


def test_nested_package_import_is_explicit_and_persists(tmp_path):
    c = Catalog(tmp_path)
    inner = zipped([('base.geojson', sample()), ('malicious.py', b'raise Exception("never run")')])
    package = zipped([('ASVs/MG/base.zip', inner.getvalue()), ('ASVs/GO/other.geojson', sample())])
    result = packages.install(c, FileStorage(stream=package, filename='recebido.zip'))
    assert len(result['layers']) == 2 and c.all() == []
    assert packages.current(Catalog(tmp_path))['name'] == 'recebido.zip'
    row = result['layers'][0]
    record = packages.import_layer(c, row['id'], dict(uf='MG', source='ASVs FEAM', month='2026-09'))
    assert record['original']['records'] == 1 and record['versions'] == []
    assert record['package_origin']['location'] == ['ASVs/MG/base.zip', 'base.geojson']
    assert len(c.all()) == 1
    assert not list((tmp_path/'inputs').rglob('*.py'))
    assert packages.current(c)['layers'] == result['layers']


@pytest.mark.parametrize('name', ['../outside.geojson', '/outside.geojson', 'C:/outside.geojson'])
def test_unsafe_archive_preserves_previous_package(tmp_path, name):
    c = Catalog(tmp_path)
    good = packages.install(c, FileStorage(stream=zipped([('base.geojson', sample())]), filename='ok.zip'))
    with pytest.raises(ValueError, match='caminho'):
        packages.install(c, FileStorage(stream=zipped([(name, sample())]), filename='bad.zip'))
    assert packages.current(c) == good
    assert len(list((tmp_path/'packages').iterdir())) == 1


def test_expansion_and_duplicate_names_are_rejected(tmp_path, monkeypatch):
    path = tmp_path/'bad.zip'
    path.write_bytes(zipped([('base.geojson', sample()), ('BASE.geojson', sample())]).getvalue())
    with pytest.raises(ValueError, match='duplicados'):
        packages.inventory(path)
    monkeypatch.setattr(packages, 'MAX_EXPANSION', 10)
    with pytest.raises(ValueError, match='expansão'):
        packages.inventory(path)


def test_library_api_csrf_download_and_import(tmp_path):
    client = create_app(tmp_path).test_client()
    html = client.get('/').text
    token = re.search(r'name="icv-token" content="([^\"]+)"', html)[1]
    assert 'script-cards' in html and 'package-import-form' in html
    data = client.get('/api/script-library').json
    assert data['package']['layers'] == []
    row = data['scripts'][0]
    response = client.get(f"/api/script-library/{row['id']}/download")
    assert response.status_code == 200 and 'attachment;' in response.headers['Content-Disposition']
    assert client.post('/api/received-package', data={}).status_code == 403
    response = client.post('/api/received-package', headers={'X-ICV-Token': token},
        data={'file': (zipped([('base.geojson', sample())]), 'dados.zip')})
    assert response.status_code == 201
    row = response.json['layers'][0]
    response = client.post(f"/api/received-package/{row['id']}/import", headers={'X-ICV-Token': token},
        json=dict(uf='MG', source='ASVs FEAM', month='2026-09'))
    assert response.status_code == 201
    assert client.get('/api/loads').json['loads'][0]['source'] == 'ASVs FEAM'


def test_public_library_omits_local_paths():
    local = re.compile(rb"(?i)(?:[a-z]:[\\/]|/home/|/users/|\\\\\\\\[^\\\s]+\\\\)")
    root = script_library.DIRECTORY
    for file in [*root.iterdir(), *root.with_name('legacy').iterdir()]:
        if file.suffix in {'.txt', '.json'}:
            assert not local.search(file.read_bytes()), file.name
