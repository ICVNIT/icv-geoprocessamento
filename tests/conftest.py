import geopandas as gpd
import pytest
from shapely.geometry import box


@pytest.fixture
def polygons():
    return gpd.GeoDataFrame(
        {"id": [1, 2], "group": ["a", "a"]},
        geometry=[box(500000, 8300000, 500100, 8300100), box(500100, 8300000, 500200, 8300100)],
        crs=31981,
    )
