import hashlib
import re
import geopandas as gpd
import pytest
from shapely.geometry import box
from icv_geo.dashboard import boundary_library as library
from icv_geo.dashboard.catalog import Catalog
from icv_geo.dashboard.defaults import apply, resolve
from icv_geo.dashboard.app import create_app
from icv_geo.dashboard.service import register, fingerprint, read_layer, AREA_CRS
from icv_geo.dashboard.workflows import execute


def test_brazil_embargo_reprojects_real_boundary_and_audits_copy_repair(tmp_path):
    """Regressão: a validade em Albers pode variar conforme a versão do PROJ/GEOS."""
    c = Catalog(tmp_path)
    path = tmp_path/'ibama.gpkg'
    gpd.GeoDataFrame(dict(uf=['GO'], nome_embar=['Sintético'], cpf_cnpj_e=[''],
                         num_proces=['TESTE'], des_tad=['Embargo'], dat_embarg=['2026-01-01']),
        geometry=[box(-49,-17,-48.999,-16.999)], crs=4674).to_file(path)
    record = register(c, path, 'Embargos IBAMA/PAMGIA', 'BRA')
    body = apply(c, record, dict(dates={'base':'2026-09-01'}, acknowledge=True, repair=True))
    boundary = c.get(body['inputs']['limite'])
    original_hash = fingerprint(c.resolve(boundary['input']))
    result = execute(c, record, body)
    version = result['versions'][-1]
    assert version['summary']['records'] == 1
    projected = read_layer(c.resolve(boundary['input'])).to_crs(body.get('analysis_crs') or AREA_CRS)
    repairs = version['audit'].get('reference_repairs', [])
    assert len(repairs) == int((~projected.is_valid).sum())
    assert all(item['original_preserved'] and item['role'] == 'limite' for item in repairs)
    assert version['repaired'] == 0  # Não confundir o reparo do limite com o da base.
    assert fingerprint(c.resolve(boundary['input'])) == original_hash
    saved = gpd.read_file(c.resolve(version['path']))
    assert saved.crs.to_epsg() == 4674 and saved.is_valid.all()


def test_reference_projection_does_not_repair_without_consent_or_drop_components():
    from shapely.geometry import Polygon
    from icv_geo.dashboard.workflows import project_reference
    frame = gpd.GeoDataFrame({'_icv_row':[0]},
        geometry=[Polygon([(0,0),(2,2),(2,0),(0,2),(0,0)])], crs=3857)
    with pytest.raises(ValueError, match='Ative o reparo'):
        project_reference(frame, frame.crs, 'limite', {}, {'adaptations':[]})
    audit = {'adaptations': []}
    fixed = project_reference(frame, frame.crs, 'limite', {'repair': True}, audit)
    assert fixed.is_valid.all() and not frame.is_valid.any()
    assert len(audit['reference_repairs']) == 1
    entry = audit['reference_repairs'][0]
    assert entry['original_preserved'] is True and entry['role'] == 'limite'
    collapsed = gpd.GeoDataFrame({'_icv_row':[0]},
        geometry=[Polygon([(0,0),(1,0),(2,0),(0,0)])], crs=3857)
    with pytest.raises(ValueError, match='poligonal válida'):
        project_reference(collapsed, collapsed.crs, 'limite', {'repair':True}, {'adaptations':[]})


def test_all_official_references_are_complete_and_valid():
    assert {r['uf'] for r in library.entries()} == set(library.SCOPES)
    assert len(library.entries()) == 29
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
    assert data['loads'] == [] and len(data['library']) == 29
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


def test_federal_library_references_and_automatic_caatinga_filter(tmp_path):
    c = Catalog(tmp_path)
    refs = library.references()
    assert len({r['id'] for r in refs}) == 29
    for key, count, year in [('BRA', 1, 2024), ('BIOMAS', 6, 2019)]:
        p, entry = library.archive(key)
        frame = gpd.read_file(p)
        assert len(frame) == count and frame.crs.to_epsg() == 4674
        assert frame.is_valid.all() and not frame.is_empty.any()
        assert entry['year'] == year
        record = library.materialize(c, key)
        assert record['uf'] == 'BRA' and record['provenance'] == entry
        assert record['original']['suspect_text_cells'] == 0
    client = create_app(tmp_path).test_client()
    response = client.get('/api/library/BIOMAS/download')
    assert hashlib.sha256(response.data).hexdigest() == library.archive('BIOMAS')[1]['sha256']
    assert client.get('/api/loads').json['loads'] == []
    token = re.search(r'name="icv-token" content="([^\"]+)"', client.get('/').text)[1]
    assert client.post('/api/loads/ibge2019-biomas/validate', json={}, headers={'X-ICV-Token': token}).status_code == 400
    path = tmp_path/'preparadas.gpkg'
    gpd.GeoDataFrame(dict(uf=['PE', 'AM'], source_cod=['pe-1','am-2'], src_cd_pro=['1','2'],
                         descriptio=['PMFS/POA']*2, asv_area=[0.,0.]),
        geometry=[box(-40.01,-8.01,-40,-8), box(-60.01,-3.01,-60,-3)],crs=4674).to_file(path)
    record = register(c,path,'ASVs IBAMA preparadas — filtradas','BRA')
    body = apply(c,record,dict(acknowledge=True))
    assert body['inputs']['biomas'] == 'ibge2019-biomas'
    assert body['confirm_biomes_2019'] is True
    result = execute(c,record,body)
    version = result['versions'][-1]
    assert version['summary']['records'] == 1 and version['unused_count'] == 1
    assert version['audit']['inputs']['biomas']['provenance']['year'] == 2019
    saved = gpd.read_file(c.resolve(version['path']))
    assert saved.source_cod.tolist() == ['pe-1']
