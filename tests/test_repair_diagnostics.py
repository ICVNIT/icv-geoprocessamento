import json
from shapely import make_valid
from shapely.geometry import Polygon, shape
from icv_geo.dashboard.repair_diagnostics import describe_repair


def test_self_intersection_has_location_before_after_and_no_false_area_delta():
    original = Polygon([(-44,-20),(-43.999,-19.999),(-43.999,-20),(-44,-19.999),(-44,-20)])
    repaired = make_valid(original)
    data = describe_repair(original, repaired, 4674, 'base', 7, 'entrada')
    assert data['reason'] == 'Autointerseção'
    assert data['location'] == [-43.9995,-19.9995]
    assert data['before']['valid'] is False and data['after']['valid'] is True
    assert data['before']['parts'] == 1 and data['after']['parts'] == 2
    assert data['before']['area_ha'] is None and data['area_delta_ha'] is None
    assert data['after']['area_ha'] > 0
    assert shape(data['map_shapes']['before']).equals_exact(original, 0)
    assert shape(data['map_shapes']['after']).equals_exact(repaired, 0)
    json.dumps(data, allow_nan=False)


def test_detail_budget_omits_shapes_but_keeps_reason_and_location():
    original = Polygon([(0,0),(1,1),(1,0),(0,1),(0,0)])
    data = describe_repair(original, make_valid(original), 4674, 'base', 0, 'entrada', False)
    assert data['map_shapes'] is None and data['location'] == [0.5,0.5]
    assert data['reason'] == 'Autointerseção'
