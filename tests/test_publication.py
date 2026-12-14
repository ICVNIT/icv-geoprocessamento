from types import SimpleNamespace
from unittest.mock import MagicMock
import geopandas as gpd
import pytest
from shapely.geometry import box
from icv_geo.database import publish_version
from icv_geo.dashboard import publication
from icv_geo.dashboard.catalog import Catalog
from icv_geo.dashboard.service import register, prepare, AREA_CRS, fingerprint


def prepared(tmp_path):
    c=Catalog(tmp_path)
    frame=gpd.GeoDataFrame({'area_ha':[1.25]},geometry=[box(-40.4,-20.3,-40.39,-20.29)],crs=4674).to_crs(AREA_CRS)
    p=tmp_path/'source.gpkg'
    frame.to_file(p)
    r=register(c,p,'Teste','ES')
    r['month']='2026-09'
    return c,prepare(c,r)


def test_copy_reprojected_and_receipt_transactional(monkeypatch):
    frame=gpd.GeoDataFrame({'area_ha':[1.25]},geometry=[box(-40.4,-20.3,-40.39,-20.29)],crs=4674).to_crs(AREA_CRS)
    original=frame.copy()
    engine=MagicMock()
    conn=engine.begin.return_value.__enter__.return_value
    conn.execute.return_value.mappings.return_value.first.return_value=None
    captured=[]
    monkeypatch.setattr(gpd.GeoDataFrame,'to_postgis',lambda self,*args,**kwargs:captured.append((self.copy(),args,kwargs)))
    result=publish_version(frame,engine,'result','public','v1','hash')
    sent,args,kwargs=captured[0]
    assert sent.crs.to_epsg()==4674 and sent.area_ha.iloc[0]==1.25
    assert args[1] is conn and kwargs['if_exists']=='fail'
    assert frame.equals(original) and frame.crs==original.crs
    assert result['already_published'] is False
    conn.execute.return_value.mappings.return_value.first.return_value=dict(file_hash='hash',table_name='result',records=1)
    conn.execute.return_value.scalar_one.return_value='public.result'
    assert publish_version(frame,engine,'result','public','v1','hash')['already_published']
    assert len(captured)==1
    with pytest.raises(ValueError):
        publish_version(frame,engine,'result','public','v1','changed-hash')
    conn.execute.return_value.scalar_one.return_value=None
    with pytest.raises(ValueError,match='não encontrada'):
        publish_version(frame,engine,'result','public','v1','hash')


def test_pending_retry_does_not_reprocess_or_expose_credentials(tmp_path,monkeypatch):
    c,r=prepared(tmp_path)
    version=r['versions'][-1]
    original_hash=fingerprint(c.resolve(version['path']))
    settings=SimpleNamespace(profile={'host':'localhost','database':'test','username':'app'},active_url='secret-url')
    monkeypatch.setattr(publication,'engine_from_url',lambda url: (_ for _ in ()).throw(RuntimeError('password-secret')))
    pending=publication.send(c,r,settings)
    assert pending['status']=='pending'
    assert 'secret' not in str(c.get(r['id']))
    assert len(r['versions'])==1 and fingerprint(c.resolve(version['path']))==original_hash
    monkeypatch.setattr(publication,'engine_from_url',lambda url:MagicMock())
    seen=[]
    def send(frame,engine,**kw):
        table,schema,version_id,file_hash=(kw[k] for k in ('theme','schema','version_id','file_hash'))
        seen.append((version_id,file_hash,table))
        return dict(table=table,schema=schema,srid=4674,records=len(frame))
    monkeypatch.setattr(publication,'publish_history',send)
    result=publication.send(c,r,settings,version_id=version['id'])
    assert result['status']=='published'
    assert seen[0][0]==version['id'] and seen[0][1]==original_hash
    assert result['table']==pending['table'] and len(r['versions'])==1


def test_modified_result_never_sent(tmp_path,monkeypatch):
    c,r=prepared(tmp_path)
    r['versions'][-1]['sha256']='changed'
    connect=MagicMock()
    monkeypatch.setattr(publication,'engine_from_url',connect)
    settings=SimpleNamespace(profile={},active_url=None)
    assert publication.send(c,r,settings)['status']=='pending'
    connect.assert_not_called()


def test_no_original_can_be_published(tmp_path):
    c=Catalog(tmp_path)
    with pytest.raises(ValueError,match='Processe'):
        publication.send(c,{'versions':[]},SimpleNamespace())
