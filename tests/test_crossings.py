import geopandas as gpd
import pytest
from shapely.geometry import box
from icv_geo.dashboard import crossings
from icv_geo.dashboard.app import create_app
from icv_geo.dashboard.service import register


def test_crossing_review_and_export(tmp_path,monkeypatch):
    app=create_app(tmp_path)
    cat=app.config['CATALOG']
    def save(name, geoms):
        p=tmp_path/(name+'.gpkg')
        gpd.GeoDataFrame({'codigo':[str(i) for i in range(len(geoms))]},geometry=geoms,crs=4674).to_file(p,index=False)
        return register(cat,p,name,'BRA')['id']
    alerts=save('alertas',[box(-49,-16,-48.98,-15.99), box(-48.98,-16,-48.96,-15.99)])
    auth=save('asvs',[box(-49.01,-16.01,-48.99,-15.98)]*2)
    check=save('embargos',[box(-48.995,-16.01,-48.98,-15.98)])
    body=dict(alerts=alerts,field='codigo',actions=[dict(key=auth,bit=1),dict(key=check,bit=2)])
    monkeypatch.setattr(crossings,'territories',lambda:[
        ('uf','GO',box(-50,-17,-48.99,-15)),('uf','MG',box(-48.99,-17,-47,-15)),
        ('bioma','Cerrado',box(-50,-17,-47,-15))])
    uid=crossings.run(cat,body)['id']
    url='/api/crossings/'+uid
    client=app.test_client()
    data=client.get(url).json
    assert data['total']['count']==[2,1,1,1]
    t,c,a,f=data['total']['area']
    assert c/t==pytest.approx(.5,abs=.001)
    assert a/t==pytest.approx(.25,abs=.001)
    assert f/t==pytest.approx(.375,abs=.001)
    assert sum(g['count'][0] for g in data['groups'])==3
    assert client.get(url+'?kind=bioma&bit=1').json['groups'][0]['area'][1]==pytest.approx(a)
    assert len(client.get(url+'?region=GO').json['rows'])==1
    assert len(client.get(url+'/csv?region=GO').data.decode('utf-8-sig').splitlines())==2
    assert client.post(url+'/review',json={'status':'Conferido'}).status_code==403
    token=client.get('/').text.split('name="icv-token" content="')[1].split('"')[0]
    assert client.post(url+'/review',headers={'X-ICV-Token':token},json={'status':'Revisar','note':'Conferir MG'}).status_code==200
    assert create_app(tmp_path).test_client().get('/api/crossings').json[0]['review']['note']=='Conferir MG'
    with pytest.raises(ValueError):
        crossings.run(cat,dict(body,actions=[dict(key=alerts,bit=1)]))
    assert len(client.get('/api/crossings').json)==1
