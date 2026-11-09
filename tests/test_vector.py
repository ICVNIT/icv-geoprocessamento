import geopandas as gpd
import pytest
from shapely.geometry import Polygon, box

from icv_geo import vector
from icv_geo.validation import metric_crs, validate


def test_known_area_and_dissolve(polygons):
    result = vector.area_hectares(polygons, 31981)
    assert result.area_ha.tolist() == pytest.approx([1, 1])
    dissolved = vector.dissolve(polygons, "group")
    assert len(dissolved) == 1
    assert dissolved.area.iloc[0] == pytest.approx(20000)
    assert "id" not in dissolved.columns


def test_intersection_and_join(polygons):
    mask = gpd.GeoDataFrame(
        {"zone": ["z"]}, geometry=[box(500050, 8300000, 500150, 8300100)], crs=31981
    )
    result = vector.intersection(polygons, mask)
    assert sorted(result.id) == [1, 2]
    assert result.area.sum() == pytest.approx(10000)
    assert len(vector.spatial_join(polygons, mask)) == 2


def test_no_silent_boundary_drop(polygons):
    result = vector.intersection(polygons.iloc[[0]], polygons.iloc[[1]])
    assert result.geom_type.tolist() == ["LineString"]
    with pytest.raises(ValueError, match="polígonos"):
        vector.area_hectares(result, 31981)


@pytest.mark.parametrize("kind", ["missing_crs", "null", "empty", "invalid"])
def test_reject_bad_inputs(polygons, kind):
    if kind == "missing_crs":
        polygons = polygons.set_crs(None, allow_override=True)
    elif kind == "null":
        polygons.loc[0, "geometry"] = None
    elif kind == "empty":
        polygons.loc[0, "geometry"] = Polygon()
    else:
        polygons.loc[0, "geometry"] = Polygon([(0, 0), (2, 2), (2, 0), (0, 2), (0, 0)])
    with pytest.raises(ValueError):
        validate(polygons)


def test_explicit_repair(polygons):
    polygons.loc[0, "geometry"] = Polygon([(0, 0), (2, 2), (2, 0), (0, 2), (0, 0)])
    repaired = vector.repair(polygons)
    assert repaired.is_valid.all()
    assert len(repaired) == 2
    assert not polygons.is_valid.all()


@pytest.mark.parametrize("crs", [4326, 4674, 2263])
def test_reject_non_metric_area(crs):
    with pytest.raises(ValueError):
        metric_crs(crs)


def test_mismatched_crs(polygons):
    with pytest.raises(ValueError, match="CRS diferentes"):
        vector.intersection(polygons, polygons.to_crs(4326))


def test_reprojection_roundtrip(polygons):
    result = vector.reproject(vector.reproject(polygons, 4674), 31981)
    assert result.geometry.hausdorff_distance(polygons.geometry).max() < 0.001


def test_append_and_schema(polygons):
    assert len(vector.append(polygons, polygons)) == 4
    with pytest.raises(ValueError):
        vector.append(polygons, polygons.rename(columns={"id": "other"}))


def test_normalize(polygons):
    result = vector.normalize(polygons, {"id": "codigo"}, {"codigo": "string"})
    assert result.codigo.tolist() == ["1", "2"]
    with pytest.raises(ValueError):
        vector.normalize(polygons, {"id": "group"}, {})


def test_disjoint(polygons):
    mask = polygons.copy()
    mask.geometry = mask.translate(xoff=10000)
    assert vector.intersection(polygons, mask).empty
