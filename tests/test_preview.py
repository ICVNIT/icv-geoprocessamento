import json
import geopandas as gpd
from shapely.geometry import box, shape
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


def test_filtered_reordered_output_uses_matching_originals(monkeypatch):
    monkeypatch.setattr(preview, 'MAX_FEATURES', 3)
    frame = gpd.GeoDataFrame({'_icv_row': list(range(20)), 'n_proc_lic': list(range(20))},
        geometry=[box(500000+i*20,8300000,500010+i*20,8300010) for i in range(20)], crs=31981)
    output = frame.iloc[[17, 4, 12, 8, 2]].assign(_icv_role='base')
    # Preserve real processing changes, rather than copying the original geometry.
    output = output.copy()
    output.geometry = output.geometry.buffer(-1)
    excluded = [{'role':'base','input_row':i,'reason':'filtro'} for i in range(20) if i not in [17,4,12,8,2]]
    data = preview.build_preview({'base':frame}, output, frame.iloc[:1], RECIPES['mg_feam'], excluded, [], frame.crs)
    layers = {layer['id']:layer for layer in data['layers']}
    def keys(layer):
        return {(f['properties']['entrada'], f['properties']['linha_original']) for f in layer['features']}
    assert keys(layers['result']) == keys(layers['original']) == {('base',17),('base',12),('base',2)}
    assert keys(layers['excluded']).isdisjoint(keys(layers['result']))
    assert layers['original']['total'] == 20 and layers['result']['total'] == 5
    original = {f['properties']['linha_original']:f['geometry'] for f in layers['original']['features']}
    assert all(f['geometry'] != original[f['properties']['linha_original']] for f in layers['result']['features'])


def test_unrenderable_original_removes_both_sides_of_pair():
    frame = gpd.GeoDataFrame({'_icv_row':[0,1], 'n_proc_lic':['a','b']},
        geometry=[None,box(500000,8300000,500010,8300010)], crs=31981)
    output = frame.assign(_icv_role='base').copy()
    output.loc[0,'geometry'] = box(500020,8300000,500030,8300010)
    data = preview.build_preview({'base':frame},output,frame.iloc[1:],RECIPES['mg_feam'],[],
        [{'role':'base','input_row':0},{'role':'base','input_row':1}],frame.crs)
    layers = {layer['id']:layer for layer in data['layers']}
    for key in ['original','result','repaired']:
        assert [f['properties']['linha_original'] for f in layers[key]['features']] == [1]
        assert layers[key]['omitted'] == 1


def test_all_eight_repairs_take_priority_in_both_paired_layers(monkeypatch):
    monkeypatch.setattr(preview, 'MAX_FEATURES', 12)
    monkeypatch.setattr(preview, 'MAX_VERTICES', 1600)
    frame = gpd.GeoDataFrame({'_icv_row':list(range(1000)), 'n_proc_lic':list(range(1000))},
        geometry=[box(500000+i*20,8300000,500010+i*20,8300010) for i in range(1000)], crs=31981)
    output = frame.assign(_icv_role='base')
    repaired_rows = {991,992,993,994,995,996,997,998}
    result = preview.build_preview({'base':frame}, output, frame.iloc[:1], RECIPES['mg_feam'], [],
        [{'role':'base','input_row':i} for i in repaired_rows], frame.crs)
    layers = {layer['id']:layer for layer in result['layers']}
    for key in ['original','result','repaired']:
        shown = {f['properties']['linha_original'] for f in layers[key]['features']}
        assert repaired_rows <= shown
        assert {f['properties']['linha_original'] for f in layers[key]['features'][:8]} == repaired_rows
    assert layers['repaired']['displayed'] == 8 and result['repaired_omitted'] == 0
    assert sum(len(get_coordinates(shape(f['geometry'])))
               for layer in result['layers'] for f in layer['features']) <= 1600
