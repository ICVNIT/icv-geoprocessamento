import csv
import geopandas as gpd
import pandas as pd
import pytest
from shapely.geometry import box
from icv_geo.dashboard.catalog import Catalog
from icv_geo.dashboard.current_recipes import CURRENT_RECIPES
from icv_geo.dashboard.library_engine import execute
from icv_geo.dashboard.service import register, read_layer
from icv_geo.dashboard.publication_target import target
from icv_geo.fluxos_v026 import comum
from test_library_engine import setup


def prepared(catalog, name, geom, uf='MT', theme='embargos', points=False):
    data=dict(source=[('ICMBio/BR' if 'icmbio' in name else 'IBAMA/BR') if uf=='BR' else 'TESTE/'+uf],uf=[uf],source_cod=[name],src_cd_pro=['1'],
        dat_d_base=['2026-09-15'],descriptio=['ação'],detentor=['teste'],cpf_cnpj_d=[''],
        transparen=['Ativa'],jurisdicti=['Federal' if uf=='BR' else 'Estadual'])
    if theme=='embargos':
        data.update(embargo_dt=['2026-01-01'],charged_at=[''],embarg_are=[99.0])
    else:
        data.update(author_dat=['2026-01-01'],expira_dat=['2027-01-01'],asv_area=[99.0])
    if points:
        data['buff_raio']=[60]
    path=catalog.root/(name+'.gpkg')
    gpd.GeoDataFrame(data,geometry=[geom],crs=4674).to_file(path,index=False)
    return register(catalog,path,name,'BRA',month='2026-09')


NATIONAL=[k for k,s in CURRENT_RECIPES.items() if s.get('stage_kind')]


@pytest.mark.parametrize('key',NATIONAL)
def test_national_stages_end_to_end(tmp_path,key):
    cat=Catalog(tmp_path)
    spec=CURRENT_RECIPES[key]
    theme='asvs' if spec['theme']=='ASVs' else 'embargos'
    inputs={}
    for b in spec['branches']:
        role=b['key']
        record=prepared(cat,role,box(-49,-16,-48.99,-15.99),
            uf='BR' if role.startswith('br_') else 'MT',theme=theme,points=spec['points'])
        inputs[role]=record['id']
    primary=cat.get(inputs['base'])
    path=cat.root/'limite.gpkg'
    gpd.GeoDataFrame(geometry=[box(-50,-17,-48,-15)],crs=4674).to_file(path,index=False)
    inputs['limite']=register(cat,path,'limite','BRA',stage='reference')['id']
    body=dict(workflow=key,inputs=inputs,dates={},repair=True,polygon_parts=True,quarantine=True,
              acknowledge=True,visual_preview=True)
    preview=execute(cat,primary,body,dry_run=True)
    expected=1 if spec['stage_kind']=='integracao' or (theme=='asvs' and not spec['points']) else len(spec['branches'])
    assert preview['summary']['records']==expected
    result=execute(cat,primary,body)
    version=result['versions'][-1]
    frame=gpd.read_file(cat.resolve(version['path']))
    assert frame.crs.to_epsg()==4674 and frame.is_valid.all()
    assert 'source_action' not in frame
    if 'detentor' in frame:
        public=gpd.read_file(cat.resolve(version['path']).parent/'mapbiomas.gpkg')
        assert not {'detentor','cpf_cnpj_d'}.intersection(public.columns)
        assert len(public)==len(frame) and public.crs==frame.crs
    if spec['preserve_area']:
        assert frame['asv_area' if theme=='asvs' else 'embarg_are'].eq(99).all()
    assert not any(c.startswith('_icv') for c in frame)
    assert comum.DESKTOP.get() is None
    assert target(primary,version)['level'].endswith('pontos' if spec['points'] else 'poligonos')
    # Saved outputs may feed the next stage without reimporting or changing their source.
    if spec['stage_kind']=='integracao':
        body['inputs']['base']=primary['id']+'@'+version['id']
        second=execute(cat,cat.get(primary['id']),body,dry_run=True)
        assert second['summary']['records']==expected


def test_optional_am_layers_and_multiple_input_lineage(tmp_path):
    cat=Catalog(tmp_path)
    primary,body=setup(cat,'v026_am_embargos')
    body['inputs'].pop('ibama')
    body['inputs'].pop('icmbio')
    preview=execute(cat,primary,body,dry_run=True)
    assert preview['summary']['records']==1
    extra_path=cat.root/'extra.gpkg'
    original=gpd.read_file(cat.resolve(primary['input']))
    original['n_termo']='outro'
    original.to_file(extra_path,index=False)
    extra=register(cat,extra_path,'IPAAM extra','AM')
    body['inputs']['base']=[primary['id'],extra['id']]
    result=execute(cat,primary,body)
    version=result['versions'][-1]
    with (cat.resolve(version['path']).parent/'linhagem.csv').open(encoding='utf-8-sig') as f:
        lineage=list(csv.DictReader(f,delimiter=';'))
    assert {x['load_id'] for x in lineage}=={primary['id'],extra['id']}
    assert {x['input_row'] for x in lineage}=={'0'}


@pytest.mark.parametrize('extension',['csv','xlsx'])
def test_table_upload_preserves_original_and_builds_points(tmp_path,extension):
    cat=Catalog(tmp_path)
    table=pd.DataFrame({'latitude':['-16,1'],'longitude':['-49,2'],'nome':['ação']})
    path=cat.root/('entrada.'+extension)
    if extension=='csv':
        table.to_csv(path,sep=';',index=False,encoding='latin1')
    else:
        table.to_excel(path,index=False)
    before=path.read_bytes()
    record=register(cat,path,'tabela','GO')
    assert record['original']['geometry_types']=={'Point':1}
    frame=read_layer(path,uf='GO')
    assert frame.geometry.x.iloc[0]==pytest.approx(-49.2)
    assert frame['nome'].iloc[0]=='ação'
    assert path.read_bytes()==before


def test_historico_remove_ruido_de_reprojecao_sem_eliminar_faixa_real():
    original = box(0, 0, 100, 100)
    mask = gpd.GeoDataFrame(geometry=[original], crs=comum.ALBERS)
    history = gpd.GeoDataFrame(geometry=[
        box(0, 0, 100 + 1e-8, 100), box(0, 0, 100.001, 100)
    ], crs=comum.ALBERS)
    result = comum.subtrair(history, mask, [], "histórico", tolerancia_m=1e-6)
    assert len(result) == 1
    assert result.geometry.area.iloc[0] == pytest.approx(0.1)
    assert len(comum.subtrair(history, mask, [], "outras etapas")) == 2
