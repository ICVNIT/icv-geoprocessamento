import io
import re
from datetime import datetime

import geopandas as gpd
import pytest
from shapely.geometry import box

from icv_geo.dashboard.app import create_app
from icv_geo.dashboard.catalog import Catalog
from icv_geo.dashboard.legacy_dates import convert, r_date
from icv_geo.dashboard.recipes import RECIPES
from icv_geo.dashboard.service import register
from icv_geo.dashboard.workflows import execute, extract_pi, combined_before


def test_final_geometry_repair_requires_consent_and_preserves_lineage():
    from shapely.geometry import Polygon
    from icv_geo.dashboard.workflows import finalize_geometry
    from icv_geo.dashboard.service import AREA_CRS
    frame = gpd.GeoDataFrame({'_icv_row': [7], '_icv_role': ['base'], 'asv_area': [0.]},
        geometry=[Polygon([(-44,-20),(-43,-19),(-44,-19),(-43,-20),(-44,-20)])], crs=4674)
    audit = dict(repaired=0, changed_geometry_types=0, polygon_extractions=0, quarantined=0, stages=[])
    with pytest.raises(ValueError, match='Saída SIRGAS 2000'):
        finalize_geometry(frame, {}, audit, [])
    exclusions = []
    result = finalize_geometry(frame, {'repair': True}, audit, exclusions)
    assert len(result) == 1 and result.is_valid.all()
    assert result._icv_row.tolist() == [7] and result._icv_role.tolist() == ['base']
    assert exclusions == [] and not frame.is_valid.all()
    assert audit['repair_features'][0]['stage'] == 'reprojeção final EPSG:4674'
    assert result.asv_area.tolist() == pytest.approx(result.to_crs(AREA_CRS).area.div(10000).tolist())


def add(catalog, uf, name, attrs, geometries):
    path = catalog.root / (name + '.gpkg')
    frame = gpd.GeoDataFrame(attrs, geometry=geometries, crs=31981)
    frame.to_file(path, index=False)
    return register(catalog, path, name, uf)


def setup_flow(tmp_path, key):
    catalog = Catalog(tmp_path / key)
    spec = RECIPES[key]
    inputs, dates = {}, {}
    for branch in spec['branches']:
        attrs = {f: ['2020/2024', '2021/2024'] for f in branch['fields']}
        for col in branch['description']:
            attrs[col] = ['Desmatamento', 'Supressão isolada']
        for dest, (col, mode) in branch['dates'].items():
            if mode.startswith(('object', 'mt_author', 'mt_expira')):
                attrs[col] = [datetime(2024, 1, 2)] * 2
            elif mode != 'mg_year':
                attrs[col] = ['02/01/2024'] * 2
        if 'uf' in attrs:
            attrs['uf'] = ['MG', 'GO']
        if 'source_cod' in attrs:
            attrs['source_cod'] = ['original-1', 'original-2']
        if branch['key'] == 'antes':
            attrs[branch['process']] = ['2022/2024', '2023/2024']
        record = add(catalog, spec['uf'], branch['key'], attrs,
                     [box(500000, 8300000, 500100, 8300100), box(500100, 8300000, 500200, 8300100)])
        inputs[branch['key']] = record['id']
        dates[branch['key']] = '2026-09-01'
        if branch['erase']:
            r = add(catalog, spec['uf'], branch['erase'], {'id': [1]}, [box(500000, 8300000, 500050, 8300100)])
            inputs[branch['erase']] = r['id']
    limit = add(catalog, spec['uf'], 'limite', {'id': [1]}, [box(499900, 8299900, 500150, 8300200)])
    limit['stage'] = 'reference'
    catalog.save(limit)
    inputs['limite'] = limit['id']
    body = dict(workflow=key, inputs=inputs, dates=dates, analysis_crs='EPSG:31981', acknowledge=True)
    if spec.get('biomes'):
        bio = add(catalog, 'BRA', 'biomas', {'Bioma': ['Caatinga']}, [box(499900, 8299900, 500150, 8300200)])
        bio['stage'] = 'reference'
        catalog.save(bio)
        inputs.pop('limite')
        inputs['biomas'] = bio['id']
        body['confirm_biomes_2019'] = True
        if key.endswith('unused'):
            path = catalog.resolve(catalog.get(inputs['base'])['input'])
            f = gpd.read_file(path)
            f['descriptio'] = 'POA'
            f.to_file(path, index=False)
            from icv_geo.dashboard.service import fingerprint
            r = catalog.get(inputs['base'])
            r['sha256'] = fingerprint(path)
            catalog.save(r)
    return catalog, catalog.get(inputs['base']), body


@pytest.mark.parametrize('key', list(RECIPES))
def test_all_recipes_execute_and_preserve_inputs(tmp_path, key):
    catalog, primary, body = setup_flow(tmp_path, key)
    original_hash = primary['sha256']
    preview = execute(catalog, primary, body, dry_run=True)
    assert not catalog.get(primary['id'])['versions']
    result = execute(catalog, primary, body)
    version = result['versions'][-1]
    assert result['sha256'] == original_hash
    assert version['summary'] == preview['summary']
    assert version['homologated'] is False
    assert (catalog.resolve(version['path']).parent / 'linhagem.csv').exists()
    output = gpd.read_file(catalog.resolve(version['path']))
    assert not any(c.startswith('_icv_') for c in output.columns)
    assert output.source_cod.is_unique
    assert output.geometry.is_valid.all()
    assert output.crs.to_epsg() == 4674
    assert version["output_crs"] == "EPSG:4674"
    if version["unused_count"]:
        unused = gpd.read_file(catalog.resolve(version["path"]).parent / "nao_utilizadas.gpkg")
        assert unused.crs.to_epsg() == 4674
    if key in ('go_sga', 'mt_asv'):
        assert len(output) == 1
        assert version['unused_count'] == 1
    if any(b['erase'] for b in RECIPES[key]['branches']):
        assert output.to_crs(31981).area.iloc[0] == pytest.approx(5000)
    else:
        # O segundo polígono intersecta o limite e NÃO deve ser cortado.
        assert output.to_crs(31981).area.iloc[-1] == pytest.approx(10000)


def test_missing_inputs_crs_and_consent_are_blocked(tmp_path):
    c, r, body = setup_flow(tmp_path, 'mt_asv')
    with pytest.raises(ValueError, match='Selecione a entrada'):
        execute(c, r, dict(body, inputs={'base': r['id']}))
    with pytest.raises(ValueError, match='metros'):
        execute(c, r, dict(body, analysis_crs='EPSG:4674'))
    with pytest.raises(ValueError, match='Confirme'):
        execute(c, r, dict(body, acknowledge=False))
    assert not c.get(r['id'])['versions']


def test_quarantine_requires_choice_and_reports_row(tmp_path):
    c, r, body = setup_flow(tmp_path, 'mt_asv')
    frame = gpd.read_file(c.resolve(r['input']))
    frame.loc[0, 'geometry'] = None
    path = c.root / 'with_null.gpkg'
    frame.to_file(path, index=False)
    r = register(c, path, 'null', 'MT')
    body['inputs']['base'] = r['id']
    with pytest.raises(ValueError, match='ausente'):
        execute(c, r, body)
    result = execute(c, r, dict(body, quarantine=True))
    v = result['versions'][-1]
    assert v['audit']['quarantined'] == 1
    assert v['summary']['records'] == 0
    assert 'ausente/vazia' in (c.resolve(v['path']).parent / 'exclusoes.csv').read_text(encoding='utf-8-sig')


def test_pi_html_dates_and_explicit_mapping():
    attrs = ['123', 'January 2, 2024', 'Teresina', '15 de janeiro de 2025', 'TESTE', '5 ha']
    frame = gpd.GeoDataFrame({'description': [''.join(f'<td>{v}</td>' for v in attrs)]}, geometry=[box(0, 0, 1, 1)], crs=4674)
    audit = {'adaptations': [], 'date_blanks': {}}
    output = extract_pi(frame, 'siga', audit)
    assert output.deten.iloc[0] == 'TESTE'
    assert output.Data_da_Em.iloc[0] == datetime(2024, 1, 2)
    assert output.Valida_ate.iloc[0] == datetime(2025, 1, 15)
    frame.description = '<td>incompleto</td>'
    with pytest.raises(ValueError, match='HTML'):
        extract_pi(frame, 'siga', audit)


@pytest.mark.parametrize('value,mode,expected', [
    ('00/00/24', 'mt_text', '2024-01-01'), ('40/13/24', 'mt_text', '2024-01-01'),
    ('31/02/2024', 'mt_text', ''), ('1979', 'mt_text', ''), ('2027', 'mt_text', ''),
    ('2024-03', 'mt_date', '2024-03-01'), ('01/01/27', 'mg_ief', ''),
    ('ABC/2024', 'mg_year', '2024-01-01'), ('2024-01-01', 'object', ''),
    (datetime(1899, 12, 30), 'mt_expira', ''), (datetime(2027, 1, 1), 'mt_author', ''),
])
def test_date_rules(value, mode, expected):
    assert convert(value, mode) == expected
    assert r_date('31/02/2024') is None


def test_workflow_api_and_artifact_access(tmp_path):
    c, r, body = setup_flow(tmp_path, 'mt_asv')
    body.update(analysis_crs='', repair=True, polygon_parts=True)
    app = create_app(c.root)
    client = app.test_client()
    token = re.search(r'name="icv-token" content="([^"]+)"', client.get('/').text)[1]
    headers = {'X-ICV-Token': token}
    from icv_geo.dashboard.defaults import configure
    configure(c, r, dict(workflow='mt_asv', limite=body['inputs']['limite'], confirm_ibge2024=True))
    assert client.get('/api/workflows').status_code == 200
    assert client.post(f'/api/loads/{r["id"]}/workflow-run', json=body).status_code == 403
    response = client.post(f'/api/loads/{r["id"]}/workflow-run', json=body, headers=headers)
    assert response.status_code == 200, response.json
    v = response.json['versions'][-1]
    assert 'path' not in v
    base = f'/api/loads/{r["id"]}/artifacts/{v["id"]}/'
    report = client.get(base+'relatorio.json')
    assert report.status_code == 200 and 'path' not in report.json
    assert client.get(base+'connection.json').status_code == 404
    payload = io.BytesIO(c.resolve(r['input']).read_bytes())
    uploaded = client.post('/api/upload', headers=headers, data={'source':'limite', 'uf':'MT', 'stage':'reference', 'file':(payload,'limite.gpkg')})
    assert uploaded.json['stage'] == 'reference'


def test_before_uses_original_diagnostics_and_schema_guard(tmp_path):
    c, r, body = setup_flow(tmp_path, 'go_ipe')
    summary = r['original']
    assert combined_before([summary, summary])['polygons'] == 4
    assert combined_before([summary, summary])['area_ha'] == pytest.approx(2 * summary['area_ha'])
    preview = execute(c, r, body, dry_run=True)
    assert preview['before']['area_ha'] == summary['area_ha']
    c.set_baseline('GO:base', {'schema':dict(summary['schema'], missing='str'), 'load_id':r['id']})
    with pytest.raises(ValueError, match='esquema incompatível'):
        execute(c, r, body)


def test_reference_role_cannot_be_filled_by_normal_base(tmp_path):
    c, r, body = setup_flow(tmp_path, 'mt_asv')
    bound = c.get(body['inputs']['limite'])
    bound['stage'] = 'original'
    c.save(bound)
    with pytest.raises(ValueError, match='Referência'):
        execute(c, r, body)


def test_es_rules_and_automatic_binding(tmp_path):
    from icv_geo.dashboard.defaults import resolve
    c, r, body = setup_flow(tmp_path, 'es_embargo')
    r['source'] = 'Embargos IDAF'
    c.save(r)
    assert resolve(c, r)['workflow'] == 'es_embargo'
    result = execute(c, r, body)
    frame = gpd.read_file(c.resolve(result['versions'][-1]['path']))
    assert set(frame.source) == {'IDAF/ES'}
    assert set(frame.uf) == {'ES'}
    assert frame.iloc[0].source_cod == 'es-emb-0-2020/2024'
    assert frame.iloc[0].descriptio == 'Desmatamento-Desmatamento'
    assert frame.iloc[0].embargo_dt == '2024-01-02'
    assert frame.iloc[0].charged_at == '2024-01-02'
    assert set(frame.detentor) == {' '}
    assert set(frame.cpf_cnpj_d) == {' '}


@pytest.mark.parametrize('value,expected', [
    ('02/03/2024', '2024-03-02'), ('31/12/1979', ''),
    ('01/01/1980', '1980-01-01'), ('31/12/2026', '2026-12-31'),
    ('01/01/2027', ''), ('31/02/2024', ''), ('', ''), ('2024', ''),
])
def test_es_dates(value, expected):
    assert convert(value, 'es_date') == expected


def test_automatic_publication_failure_keeps_processed_result(tmp_path,monkeypatch):
    from icv_geo.dashboard.defaults import configure
    from icv_geo.dashboard import publication
    c,r,body=setup_flow(tmp_path,'mt_asv')
    body.update(analysis_crs='', repair=True, polygon_parts=True)
    configure(c,r,dict(workflow='mt_asv',limite=body['inputs']['limite'],confirm_ibge2024=True))
    app=create_app(c.root)
    client=app.test_client()
    token=re.search(r'name="icv-token" content="([^\"]+)"',client.get('/').text)[1]
    headers={'X-ICV-Token':token}
    monkeypatch.setattr(publication,'engine_from_url',lambda url: (_ for _ in ()).throw(RuntimeError('secret-password')))
    response=client.post(f'/api/loads/{r["id"]}/workflow-run',json=dict(body,publish_result=True),headers=headers)
    assert response.status_code==200
    v=response.json['versions'][-1]
    assert v['publication']['status']=='pending'
    assert 'secret-password' not in response.text
    retry=client.post(f'/api/loads/{r["id"]}/publish',json=dict(version_id=v['id'],acknowledge=True),headers=headers)
    assert retry.json['publication']['status']=='pending'
    assert len(c.get(r['id'])['versions'])==1


def test_visual_preview_is_readonly_and_has_real_exclusions(tmp_path):
    import json
    c,r,body=setup_flow(tmp_path,'mt_asv')
    body.update(analysis_crs='', repair=True, polygon_parts=True)
    result=execute(c,r,dict(body,visual_preview=True,publish_result=True),dry_run=True)
    layers={layer['id']:layer for layer in result['map']['layers']}
    assert layers['original']['total']==2 and layers['result']['total']==1
    assert layers['excluded']['total']==1
    assert 'filtro' in layers['excluded']['features'][0]['properties']['motivo']
    assert result['map']['exclusions_total']==1
    assert len(c.get(r['id'])['versions'])==0
    assert not (c.root/'prepared').exists()
    serialized=json.dumps(result['map'],allow_nan=False)
    assert 'CPF_CNPJ' not in serialized and 'EMPREENDIM' not in serialized
    assert result['summary']['records']==1


def test_visual_preview_handles_missing_geometry(tmp_path):
    c,r,body=setup_flow(tmp_path,'mg_feam')
    frame=gpd.read_file(c.resolve(r['input']))
    frame.loc[0,'geometry']=None
    frame.to_file(c.resolve(r['input']))
    from icv_geo.dashboard.service import fingerprint
    r['sha256']=fingerprint(c.resolve(r['input']))
    c.save(r)
    result=execute(c,r,dict(body,visual_preview=True,quarantine=True),dry_run=True)
    layers={layer['id']:layer for layer in result['map']['layers']}
    assert layers['excluded']['total']==1 and layers['excluded']['displayed']==0
    assert layers['excluded']['omitted']==1
    assert 'ausente' in result['map']['exclusions'][0]['reason']


def test_future_action_null_preserves_geometry_and_expiry(tmp_path):
    import sqlite3
    from icv_geo.dashboard.service import AREA_CRS
    from pyproj import CRS
    c, r, body = setup_flow(tmp_path, 'mt_asv')
    frame = gpd.read_file(c.resolve(r['input']))
    frame['OBJETIVO'] = 'Desmatamento'
    frame['MODELO'] = 'ASV'
    frame['ATIVACAO'] = [datetime(2026, 9, 2), datetime(2026, 9, 1)]
    frame['VENCIMENTO'] = [datetime(2030, 1, 1)] * 2
    path = c.root / 'dates.gpkg'
    frame.to_file(path, index=False)
    r = register(c, path, 'dates', 'MT')
    body['inputs']['base'] = r['id']
    v = execute(c, r, body)['versions'][-1]
    saved = c.resolve(v['path'])
    output = gpd.read_file(saved)
    assert len(output) == 2
    assert output.to_crs(frame.crs).geometry.geom_equals_exact(frame.geometry, tolerance=0.001).all()
    assert output.author_dat.isna().tolist() == [True, False]
    assert output.expira_dat.tolist() == ['2030-01-01'] * 2
    with sqlite3.connect(saved) as conn:
        assert conn.execute('SELECT count(*) FROM resultado WHERE author_dat IS NULL').fetchone()[0] == 1
    assert v['future_dates_count'] == 1
    assert v['audit']['future_dates'][0]['input_row'] == 0
    assert (saved.parent / 'datas_inconsistentes.csv').exists()
    assert output.asv_area.tolist() == pytest.approx(output.to_crs(AREA_CRS).area.div(10000).tolist())
    assert CRS.from_wkt(v['area_crs']).geodetic_crs.to_epsg() == 4674
    assert 'Albers' in CRS.from_wkt(v['area_crs']).coordinate_operation.method_name
    assert v['biome_reference'] == dict(name='lm_bioma_250', provider='IBGE', year=2019, applied=False)


@pytest.mark.parametrize('value,mode', [
    (datetime(2028, 1, 1), 'object_1980'), (datetime(2028, 1, 1), 'mt_author'),
    ('01/01/2028', 'mt_text'), ('2028-01', 'mt_date'),
    ('01/01/2028', 'mg_ief'), ('01/01/2028', 'es_date')])
def test_new_year_is_not_rejected_by_old_2027_cutoff(value, mode):
    assert convert(value, mode, collection_date='2028-01-01') == '2028-01-01'


def test_each_branch_uses_own_collection_date(tmp_path):
    c, r, body = setup_flow(tmp_path, 'pi_asv')
    body['dates'] = {'base': '2024-01-01', 'antes': '2024-01-02'}
    v = execute(c, r, body)['versions'][-1]
    output = gpd.read_file(c.resolve(v['path']))
    assert len(output) == 4
    assert output.author_dat.isna().tolist() == [True, True, False, False]
    assert {item['role'] for item in v['audit']['future_dates']} == {'base'}


def test_pre1980_rule_preserved_and_invalid_calendar_null(tmp_path):
    assert convert('1979', 'mt_text', collection_date='2028-01-01') == ''
    c, r, body = setup_flow(tmp_path, 'go_sga')
    frame = gpd.read_file(c.resolve(r['input']))
    frame['dt_abertur'] = '31/02/2026'
    path = c.root / 'invalid_calendar.gpkg'
    frame.to_file(path, index=False)
    r = register(c, path, 'invalid_calendar', 'GO')
    body['inputs']['base'] = r['id']
    v = execute(c, r, body)['versions'][-1]
    output = gpd.read_file(c.resolve(v['path']))
    assert len(output) == 1 and output.author_dat.isna().all()

@pytest.mark.parametrize('key', ['bra_asv', 'bra_ibama_embargo', 'bra_icmbio_embargo'])
def test_federal_scope_preserves_record_uf_and_requires_national_reference(tmp_path, key):
    from icv_geo.dashboard.defaults import resolve, configure
    c, r, body = setup_flow(tmp_path, key)
    r['source'] = RECIPES[key]['label']
    assert resolve(c, r) == {'workflow': key, 'limite': 'ibge2024-BRA'}
    configure(c, r, {'workflow': key, 'confirm_ibge2024': True})
    assert c.get('ibge2024-BRA')['provenance']['year'] == 2024
    result = execute(c, r, body)
    f = gpd.read_file(c.resolve(result['versions'][-1]['path']))
    assert f.uf.tolist() == ['MG', 'GO']
    assert set(f.jurisdicti) == {'Federal'}
    assert f.source_cod.iloc[0].startswith('mg-')
    assert f.source_cod.iloc[1].startswith('go-')


def test_biome_year_and_caatinga_filter_are_explicit(tmp_path):
    from icv_geo.dashboard.service import fingerprint
    c, r, body = setup_flow(tmp_path, 'bra_asv_filtered')
    with pytest.raises(ValueError, match='IBGE 2019'):
        execute(c, r, dict(body, confirm_biomes_2019=False))
    p = c.resolve(r['input'])
    f = gpd.read_file(p)
    f['descriptio'] = ['PMFS/POA', 'POA']
    f.to_file(p, index=False)
    r['sha256'] = fingerprint(p)
    c.save(r)
    preview = execute(c, r, dict(body, visual_preview=True), dry_run=True)
    assert preview['biome_reference']['year'] == 2019
    assert preview['biome_reference']['applied'] is True
    assert preview['summary']['records'] == 1
    assert preview['unused_count'] == 1
    result = execute(c, r, body)
    saved = gpd.read_file(c.resolve(result['versions'][-1]['path']))
    assert saved.source_cod.tolist() == ['original-1']
    assert saved.to_crs(31981).area.iloc[0] == pytest.approx(10000)


def test_federal_dates():
    assert convert('2026-09-01 10:20:30.000+00', 'federal_asv') == '2026-09-01'
    assert convert('2020', 'federal_embargo') == '2020-01-01'
    assert convert('2020-02', 'federal_embargo') == '2020-02-01'
    assert convert('2020-02-30', 'federal_embargo') == ''


def test_bra_import_and_library_ui(tmp_path):
    app = create_app(tmp_path / 'app')
    client = app.test_client()
    page = client.get('/').get_data(as_text=True)
    assert 'value="BRA">BRA — Federal' in page
    assert 'lm_bioma_250 — IBGE 2019' in page
    specs = client.get('/api/workflows').json['workflows']
    assert len([w for w in specs if w['uf'] == 'BRA']) == 18
    assert not next(w for w in specs if w['id']=='v026_br_autos_merge_poligonos')['blocked']
    assert not next(w for w in specs if w['id']=='v026_br_ibama_autos_pontos')['blocked']


def test_polygon_extraction_records_original_row_and_component_types():
    from shapely.geometry import GeometryCollection, LineString
    from icv_geo.dashboard.workflows import clean
    geom = GeometryCollection([box(0,0,1,1), LineString([(2,0),(2,1)])])
    f = gpd.GeoDataFrame({'_icv_row':[7]}, geometry=[geom], crs=31981)
    audit = dict(repaired=0, changed_geometry_types=0, polygon_extractions=0, quarantined=0)
    result = clean(f,'base',{'repair':True,'polygon_parts':True},audit,[])
    assert result.geometry.iloc[0].geom_type == 'Polygon'
    assert f.geometry.iloc[0].geom_type == 'GeometryCollection'
    assert audit['polygon_extraction_features'][0]['input_row'] == 7
    assert audit['polygon_extraction_features'][0]['component_types'] == ['Polygon','LineString']
