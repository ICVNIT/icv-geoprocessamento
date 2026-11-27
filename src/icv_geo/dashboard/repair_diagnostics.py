"""Diagnóstico por operação, sem atribuir área confiável a geometria inválida."""
import math
import re

import geopandas as gpd
from pyproj import Transformer
from shapely import get_coordinates, is_valid_reason
from shapely.geometry import mapping, box, GeometryCollection

from .service import AREA_CRS


def describe_repair(before, after, crs, role, row, stage, include_shapes=True):
    raw = is_valid_reason(before)
    translations = {'Self-intersection': 'Autointerseção', 'Ring Self-intersection': 'Autointerseção de anel',
                    'Hole lies outside shell': 'Buraco fora do anel exterior',
                    'Nested shells': 'Anéis exteriores sobrepostos', 'Nested holes': 'Buracos aninhados',
                    'Too few points in geometry component': 'Componente com pontos insuficientes',
                    'Invalid Coordinate': 'Coordenada inválida', 'Disconnected interior': 'Interior desconectado'}
    reason = raw.split('[')[0].strip()

    def summary(geom):
        polygons = []
        def collect(g):
            if g.geom_type == 'Polygon':
                polygons.append(g)
            elif hasattr(g, 'geoms'):
                for part in g.geoms:
                    collect(part)
        collect(geom)
        area = None
        if geom.is_valid and not geom.is_empty and polygons:
            try:
                value = float(gpd.GeoSeries([geom], crs=crs).to_crs(AREA_CRS).area.iloc[0] / 10000)
                area = value if math.isfinite(value) else None
            except (ValueError, OverflowError):
                pass
        return dict(valid=bool(geom.is_valid), type=geom.geom_type, parts=len(polygons),
                    rings=sum(1+len(p.interiors) for p in polygons),
                    vertices=len(get_coordinates(geom)), area_ha=area)

    result = dict(role=role, input_row=int(row), stage=stage, reason=translations.get(reason, reason),
                  reason_raw=raw, before=summary(before), after=summary(after), location=None,
                  area_delta_ha=None, map_shapes=None)
    if result['before']['area_ha'] is not None and result['after']['area_ha'] is not None:
        result['area_delta_ha'] = result['after']['area_ha'] - result['before']['area_ha']
    match = re.search(r'\[([-+\deE.]+)\s+([-+\deE.]+)', raw)
    if match:
        try:
            lon, lat = Transformer.from_crs(crs, 4326, always_xy=True).transform(float(match[1]), float(match[2]))
            if math.isfinite(lon) and math.isfinite(lat) and abs(lon) <= 180 and abs(lat) <= 90:
                result['location'] = [lon, lat]
        except (ValueError, OverflowError):
            pass
    if include_shapes and result['before']['vertices'] + result['after']['vertices'] <= 2000:
        shapes = gpd.GeoSeries([before, after], crs=crs).to_crs(4326)
        coords = get_coordinates(shapes)
        if all(math.isfinite(float(v)) for v in coords.flat):
            result['map_shapes'] = dict(before=mapping(shapes.iloc[0]), after=mapping(shapes.iloc[1]))
    # Recortar linhas evita executar operações sobre o polígono ainda inválido.
    # Preserva os segmentos do defeito, em vez de simplificar e ocultar a alteração.
    if include_shapes and result['map_shapes'] is None and result['location']:
        lon, lat = result['location']
        dy = 100 / 111320
        dx = dy / max(math.cos(math.radians(lat)), 0.01)
        window = box(lon-dx, lat-dy, lon+dx, lat+dy)
        shapes = gpd.GeoSeries([before, after], crs=crs).to_crs(4326)

        def outlines(g):
            if g.geom_type == 'Polygon':
                return g.boundary
            if hasattr(g, 'geoms'):
                return GeometryCollection([outlines(part) for part in g.geoms])
            return g

        local = [outlines(g).intersection(window) for g in shapes]
        coords = get_coordinates(local)
        if len(coords) <= 12000 and all(math.isfinite(float(v)) for v in coords.flat):
            result['map_shapes'] = dict(before=mapping(local[0]), after=mapping(local[1]))
            result['map_detail'] = 'local_outlines'
    result['map_note'] = ('Contornos antes/depois em até 100 m ao redor do defeito, sem simplificação. O restante do polígono não aparece neste detalhe.'
                          if result.get('map_detail') == 'local_outlines' else
                          'Cópias imediatamente antes/depois desta operação, sem simplificação; apenas reprojetadas para o mapa.'
                          if result['map_shapes'] else 'Detalhe geométrico excede o limite visual; localização do defeito quando disponível. A prévia geral é simplificada.')
    return result
