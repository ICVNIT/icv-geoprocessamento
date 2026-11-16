"""Gera contexto visual simplificado; nunca usado nas operações espaciais."""
import hashlib
import json
from pathlib import Path

import geopandas as gpd
from shapely.geometry import mapping

root = Path(__file__).resolve().parents[1] / 'src/icv_geo/dashboard'
manifest = json.loads((root / 'boundaries/manifest.json').read_text(encoding='utf-8'))
features = []
for entry in manifest:
    if entry["uf"] == "BRA":
        continue
    path = root / 'boundaries' / entry['file']
    assert hashlib.sha256(path.read_bytes()).hexdigest() == entry['sha256']
    frame = gpd.read_file('zip://' + str(path.resolve())).to_crs(4326)
    geom = frame.geometry.union_all().simplify(0.015, preserve_topology=True)
    point = geom.representative_point()
    features.append(dict(type='Feature', geometry=mapping(geom), properties=dict(
        uf=entry['uf'], nome=entry['name'], label=[point.x, point.y])))
document = dict(type='FeatureCollection', source='IBGE — malha das UFs 2024',
    purpose='Contexto visual simplificado; não é limite para processamento.', features=features)
(root / 'static/brasil-contexto.geojson').write_text(
    json.dumps(document, ensure_ascii=False, separators=(',', ':'), allow_nan=False), encoding='utf-8')
