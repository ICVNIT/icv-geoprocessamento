"""Gera apenas retângulos fictícios em SIRGAS 2000 / UTM 21S."""

from pathlib import Path

import geopandas as gpd
from shapely.geometry import box

destination = Path(__file__).parent / "synthetic"
destination.mkdir(exist_ok=True)
for name, column, geometry in [
    ("alerts", "alert_id", box(500000, 8300000, 500100, 8300100)),
    ("zones", "zone_id", box(500050, 8300000, 500150, 8300100)),
]:
    frame = gpd.GeoDataFrame({column: [1]}, geometry=[geometry], crs="EPSG:31981")
    frame.to_crs(4326).to_file(destination / f"{name}.geojson", driver="GeoJSON", index=False)
print("Dados sintéticos gerados; interseção esperada: aproximadamente 0,5 hectare.")
