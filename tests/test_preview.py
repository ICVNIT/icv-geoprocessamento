import json
import geopandas as gpd
from shapely.geometry import box
from shapely import get_coordinates
from icv_geo.dashboard import preview
from icv_geo.dashboard.recipes import RECIPES


def test_preview_sampling_budget_and_technical_fields(monkeypatch):
    monkeypatch.setattr(preview, 'MAX_FEATURES', 3)
    monkeypatch.setattr(preview, 'MAX_VERTICES', 100)
    frame=gpd.GeoDataFrame({'_icv_row':list(range(10)), 'n_proc_lic':[str(x) for x in range(10)],
                           'cpf_cnpj_d':['DO_NOT_EXPOSE']*10},
                          geometry=[box(500000+x*10,8300000,500005+x*10,8300005) for x in range(10)],crs=31981)
    output=frame.assign(_icv_role='base',src_cd_pro=frame.n_proc_lic,asv_area=0.0025)
    result=preview.build_preview({'base':frame},output,frame.iloc[:1],RECIPES['mg_feam'],[],
                                 [{'role':'base','input_row':0}],frame.crs)
    assert 'DO_NOT_EXPOSE' not in json.dumps(result,allow_nan=False)
    layers={layer['id']:layer for layer in result['layers']}
    assert layers['result']['total']==10 and layers['result']['displayed']==3
    assert layers['result']['omitted']==7
    assert layers['repaired']['features'][0]['properties']['reparada'] is True
    from shapely.geometry import shape
    assert sum(len(get_coordinates(shape(f['geometry']))) for layer in result['layers'] for f in layer['features'])<=100


def test_empty_map_is_valid():
    frame=gpd.GeoDataFrame({'_icv_row':[], 'n_proc_lic':[]},geometry=[],crs=31981)
    output=frame.assign(_icv_role=[])
    result=preview.build_preview({'base':frame},output,frame,RECIPES['mg_feam'],[],[],frame.crs)
    assert all(layer['displayed']==0 for layer in result['layers'])
    json.dumps(result,allow_nan=False)
