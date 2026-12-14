import os
from datetime import date
from uuid import uuid4

import geopandas as gpd
import pandas as pd
import pytest
from shapely.geometry import box
from sqlalchemy import text

from icv_geo.database import engine_from_url
from icv_geo.database_history import publish_history
from icv_geo.dashboard.publication_target import target, history_metadata


def test_destination_matches_executed_workflow():
    r = dict(uf='MT', source='Nome livre')
    assert target(r, dict(workflow='mt_asv'))['view'] == 'mt_asvs_atual'
    assert target(dict(r, uf='GO'), dict(workflow='go_embargo'))['view'] == 'go_embargos_atual'
    bra = dict(r, uf='BRA')
    assert target(bra, dict(workflow='bra_asv_unused'))['view'] == 'bra_asvs_nao_utilizadas_atual'
    assert target(bra, dict(workflow='v026_br_autos_consolidar_pontos'))['level'] == 'consolidacao'
    assert target(r, dict(publication={'table':'old','schema':'public'}))['mode'] == 'legacy'
    with pytest.raises(ValueError, match='competência'):
        history_metadata(r, {})


@pytest.mark.integration
def test_national_stages_have_separate_current_views():
    url=os.getenv('ICV_HISTORY_TEST_DATABASE_URL')
    if not url:
        pytest.skip('Requires disposable PostGIS database')
    engine=engine_from_url(url)
    schema='test_stages_'+uuid4().hex[:10]
    frame=gpd.GeoDataFrame({'source_cod':['mesmo-id'],'embarg_are':[1.]},
                          geometry=[box(-49,-16,-48.99,-15.99)],crs=4674)
    stages=['br_embargos_poligono','br_embargos_ponto','br_embargos_poligono_historico','br_embargos_ponto_historico']
    try:
        for flow in stages:
            dest=target(dict(uf='BRA',source='teste'),dict(workflow='v031_'+flow))
            publish_history(frame,engine,schema=schema,view=dest['view'],theme=dest['theme'],scope='BRA',
                source_key=dest['source_key'],workflow=flow,source_name='teste',level=dest['level'],
                competence=date(2026,9,1),collection_date=date(2026,9,15),version_created='2026-12-11T12:00:00Z',
                version_id=flow,file_hash=flow)
        with engine.connect() as conn:
            for flow in stages:
                dest=target(dict(uf='BRA',source='teste'),dict(workflow='v031_'+flow))
                assert conn.execute(text(f'SELECT count(*) FROM "{schema}"."{dest["view"]}"')).scalar()==1
    finally:
        with engine.begin() as conn:
            conn.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
        engine.dispose()


@pytest.mark.integration
def test_real_history_latest_retry_collision_and_rollback():
    url = os.getenv('ICV_HISTORY_TEST_DATABASE_URL')
    if not url:
        pytest.skip('Requires disposable PostGIS database')
    engine = engine_from_url(url)
    schema = 'test_history_' + uuid4().hex[:10]
    frame = gpd.GeoDataFrame({'src_cd_pro':['ação'], 'asv_area':[12.5], 'extra':['ç'], 'author_dat':[pd.NaT]},
                            geometry=[box(-48,-20,-47.99,-19.99)], crs=4674)
    base = dict(schema=schema, view='mt_asvs_atual', theme='asvs', scope='MT',
                source_key='MT:one', workflow='mt_asv', source_name='MT',
                collection_date=date(2026,9,15), version_created='2026-11-29T12:00:00Z')
    def publish(vid, month, **kwargs):
        return publish_history(frame, engine, **dict(base, **kwargs),
                               competence=date(2026,month,1), version_id=vid, file_hash=vid)
    try:
        with engine.begin() as c:
            c.execute(text('CREATE EXTENSION IF NOT EXISTS postgis'))
        publish('sept',9)
        publish('aug',8)
        assert publish('sept',9)['already_published']
        publish('other',9,source_key='MT:two')
        with engine.connect() as c:
            assert c.execute(text(f'SELECT count(*) FROM {schema}.asvs')).scalar_one()==3
            rows=c.execute(text(f'SELECT carga_id,src_cd_pro,asv_area,ST_SRID(geometry),atributos_extras FROM {schema}.mt_asvs_atual')).all()
            assert {r[0] for r in rows}=={'sept','other'}
            assert all(r[1:4]==('ação',12.5,4674) and r[4]['extra']=='ç' for r in rows)
            assert c.execute(text(f'SELECT count(*) FROM {schema}.asvs WHERE author_dat IS NULL')).scalar_one()==3
        with pytest.raises(ValueError, match='outra UF'):
            publish('collision',10,scope='GO')
        with engine.connect() as c:
            assert c.execute(text(f'SELECT count(*) FROM {schema}.icv_cargas')).scalar_one()==3
        publish('oct',10)
        with pytest.raises(ValueError, match='outro conteúdo'):
            publish('sept',8)
        with engine.connect() as c:
            assert set(c.execute(text(f'SELECT carga_id FROM {schema}.mt_asvs_atual')).scalars())=={'oct','other'}
        publish('custom',10,view='minha_consulta',scope='GO',source_key='GO:one')
        with engine.begin() as c:
            c.execute(text(f'CREATE TABLE {schema}.reservada (id integer)'))
        with pytest.raises(ValueError,match='já existe'):
            publish('conflict',10,view='reservada')
    finally:
        with engine.begin() as c:
            c.execute(text(f'DROP SCHEMA IF EXISTS {schema} CASCADE'))
        engine.dispose()
