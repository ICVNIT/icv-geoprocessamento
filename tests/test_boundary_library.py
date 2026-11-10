import hashlib
import re
import geopandas as gpd
import pytest
from shapely.geometry import box
from icv_geo.dashboard import boundary_library as library
from icv_geo.dashboard.catalog import Catalog
from icv_geo.dashboard.defaults import apply, resolve
from icv_geo.dashboard.app import create_app
from icv_geo.dashboard.service import register, fingerprint
from icv_geo.dashboard.workflows import execute


def test_all_official_references_are_complete_and_valid():
    assert {r['uf'] for r in library.entries()} == set(library.UFS)
    assert len(library.entries()) == 27
    for uf in library.UFS:
        path, entry = library.archive(uf)
        frame = gpd.read_file(path)
        assert set(frame.SIGLA_UF) == {uf}
        assert frame.crs.to_epsg() == 4674
        assert frame.geometry.is_valid.all()
        assert not frame.geometry.is_empty.any()
        assert len(frame) == entry['features']


def test_offline_materialization_is_idempotent_and_not_a_monthly_load(tmp_path):
    c = Catalog(tmp_path)
    r = library.materialize(c, 'ES')
    assert library.materialize(c, 'ES')['id'] == r['id']
    assert len(c.all()) == 1
    assert fingerprint(c.resolve(r['input'])) == r['sha256']
    client = create_app(tmp_path).test_client()
    data = client.get('/api/loads').json
    assert data['loads'] == [] and len(data['library']) == 27
    assert b'ibge2024-ES' not in client.get('/api/report.csv').data
    response = client.get('/api/library/ES/download')
    assert hashlib.sha256(response.data).hexdigest() == r['provenance']['sha256']
    assert client.get('/api/library/XX/download').status_code == 400
    token = re.search(r'name="icv-token" content="([^\"]+)"', client.get('/').text)[1]
    result = client.post('/api/loads/ibge2024-ES/validate', json={}, headers={'X-ICV-Token':token})
    assert result.status_code == 400


def test_corrupt_bundled_reference_is_rejected(tmp_path, monkeypatch):
    monkeypatch.setattr(library, 'DIRECTORY', tmp_path)
    (tmp_path/'manifest.json').write_text('[{"uf":"ES","file":"ES.zip","sha256":"wrong"}]')
    (tmp_path/'ES.zip').write_bytes(b'changed')
    with pytest.raises(ValueError, match='alterado'):
        library.materialize(Catalog(tmp_path/'catalog'), 'ES')


def test_es_execution_automatically_uses_real_boundary(tmp_path):
    c = Catalog(tmp_path)
    frame = gpd.GeoDataFrame(dict(PROCESSO=['123'], ITEM=['A'], SUBITEM=['B'],
                                IUF_DATA=['01/09/2026'], DATA_DA_VI=['02/09/2026']),
                            geometry=[box(-40.4,-20.3,-40.39,-20.29)], crs=4674)
    path = tmp_path/'base.gpkg'
    frame.to_file(path)
    record = register(c, path, 'Embargos IDAF', 'ES')
    body = apply(c, record, dict(dates={'base':'2026-09-01'}, acknowledge=True))
    assert body['inputs']['limite'] == 'ibge2024-ES'
    result = execute(c, record, body)
    version = result['versions'][-1]
    assert version['summary']['records'] == 1
    assert version['audit']['inputs']['limite']['provenance']['year'] == 2024


def test_new_states_can_be_imported_without_claiming_workflow(tmp_path):
    c = Catalog(tmp_path)
    p = tmp_path/'base.gpkg'
    gpd.GeoDataFrame({'id':[1]}, geometry=[box(-49,-10,-48.9,-9.9)], crs=4674).to_file(p)
    r = register(c,p,'Fonte nova','TO')
    assert resolve(c,r) == dict(workflow=None,limite='ibge2024-TO')
