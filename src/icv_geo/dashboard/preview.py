"""Bounded cartographic preview. Does not change processing geometries or statistics."""
import math
import numpy as np
import geopandas as gpd
from shapely import get_coordinates
from shapely.geometry import mapping, shape
from shapely.errors import GEOSException
from pyproj.exceptions import ProjError
from .progress import report

MAX_FEATURES = 1500
MAX_VERTICES = 160000


def build_preview(frames, output, boundary, spec, exclusions, repairs, crs):
    layers = []
    budget = [MAX_VERTICES]
    reasons = {(e["role"], e["input_row"]): e["reason"] for e in exclusions}
    repaired = {(e["role"], e["input_row"]) for e in repairs}

    def add(key, label, frame, properties, total=None, prioritize_repairs=False):
        layer = dict(id=key, label=label, total=len(frame) if total is None else total, features=[], omitted=0, simplified=0)
        layer_budget = MAX_VERTICES // 5
        positions = np.linspace(0, len(frame)-1, min(len(frame), MAX_FEATURES), dtype=int) if len(frame) else []
        priority = []
        if prioritize_repairs:
            priority = [i for i, (role, row) in enumerate(zip(frame['_icv_role'], frame['_icv_row']))
                        if (str(role), int(row)) in repaired]
            priority_set = set(priority)
            others = [int(i) for i in positions if int(i) not in priority_set]
            positions = (priority + others)[:MAX_FEATURES]
        remaining_priority = len(priority[:MAX_FEATURES])
        report(f'Montando mapa: {label}', 0, len(positions))
        for count, pos in enumerate(positions):
            if count % 50 == 0:
                report(f'Montando mapa: {label}', count, len(positions))
            row = frame.iloc[pos]
            geom = row.geometry
            if geom is None or geom.is_empty or budget[0] < 8 or layer_budget < 8:
                continue
            try:
                projected = gpd.GeoSeries([geom], crs=frame.crs).to_crs(crs).iloc[0]
                # Budget applies only to this visual copy; real processing stays untouched.
                tolerance = 0
                allowed = min(20000, budget[0], layer_budget)
                if remaining_priority:
                    # Reserve room for every repaired pair before normal sampling.
                    allowed = min(allowed, layer_budget // remaining_priority)
                    remaining_priority -= 1
                for trial in (5, 25, 100, 500, 2000, 10000):
                    if len(get_coordinates(projected)) <= allowed:
                        break
                    projected = geom_projected = gpd.GeoSeries([geom], crs=frame.crs).to_crs(crs).iloc[0]
                    projected = geom_projected.simplify(trial, preserve_topology=True)
                    tolerance = trial
                shown = gpd.GeoSeries([projected], crs=crs).to_crs(4326).iloc[0]
                coords = get_coordinates(shown)
                if not len(coords) or len(coords) > allowed or not np.isfinite(coords).all():
                    continue
                if abs(coords[:,0]).max()>180 or abs(coords[:,1]).max()>90:
                    continue
                props = properties(row)
                props["simplificacao_m"] = tolerance
                layer["features"].append(dict(type="Feature", geometry=mapping(shown), properties=props))
                budget[0] -= len(coords)
                layer_budget -= len(coords)
                layer["simplified"] += int(tolerance > 0)
            except (ValueError, TypeError, OverflowError, GEOSException, ProjError):
                continue
        layer["displayed"] = len(layer["features"])
        layer["omitted"] = layer["total"] - layer["displayed"]
        layers.append(layer)
        report(f'Mapa preparado: {label}', len(positions), len(positions))
        return layer

    def safe(value):
        if value is None:
            return ""
        if isinstance(value, (float, np.floating)):
            return float(value) if math.isfinite(value) else ""
        return str(value)[:400]

    def props(row, role=None):
        role = role or row.get("_icv_role", "base")
        index = int(row["_icv_row"])
        info = dict(entrada=role, linha_original=index, motivo=reasons.get((role,index), ""),
                    reparada=(role,index) in repaired)
        for name in ("source_cod", "src_cd_pro", "descriptio", "author_dat", "expira_dat", "embargo_dt", "charged_at", "infrac_dat", "asv_area", "embarg_are", "aif_area"):
            if name in row:
                info[name] = safe(row[name])
        return info

    if spec.get("saved_result"):
        add("result", "Resultado salvo", output, props)
        add("boundary", "Limite IBGE", boundary, lambda row: dict(referencia=spec["uf"]))
        return dict(layers=layers, crs="EPSG:4326", sampling="saved", exclusions=[], exclusions_total=0,
                    exclusions_shown=0, repaired_omitted=0, note="Amostra do resultado gravado.")

    originals = []
    removed = []
    for branch in spec["branches"]:
        role = branch["key"]
        if role not in frames:
            continue
        f = frames[role].copy()
        f["_icv_role"] = role
        # Only technical source fields; no holder names or tax identifiers are sent.
        for source, destination in [(branch["process"], "src_cd_pro")]:
            column = next((c for c in f.columns if c.casefold() == source.casefold()), None)
            if column:
                f[destination] = f[column]
        f = f[[c for c in ("geometry", "_icv_row", "_icv_role", "src_cd_pro") if c in f]].to_crs(crs)
        originals.append(f)
        removed.append(f.loc[[ (role,int(i)) in reasons for i in f['_icv_row'] ]])
    import pandas as pd
    original = gpd.GeoDataFrame(pd.concat(originals,ignore_index=True),crs=crs)
    excluded = gpd.GeoDataFrame(pd.concat(removed,ignore_index=True),crs=crs)
    # Sample by lineage, never independently by position in the two tables.
    # Filtering changes table lengths/order; each visible result must have its
    # original visible too, even when a geometry exceeds the rendering budget.
    def identity(feature):
        p = feature['properties']
        return p['entrada'], p['linha_original']

    result_layer = add('result', 'Resultado previsto', output, props, prioritize_repairs=True)
    selected = {identity(f) for f in result_layer['features']}
    paired_original = original.loc[[
        (str(role), int(row)) in selected
        for role, row in zip(original['_icv_role'], original['_icv_row'])]]
    original_layer = add('original', 'Base original — mesmos registros da prévia',
                         paired_original, props, total=len(original), prioritize_repairs=True)
    visible = {identity(f) for f in original_layer['features']}
    result_layer['features'] = [f for f in result_layer['features'] if identity(f) in visible]
    result_layer['displayed'] = len(result_layer['features'])
    result_layer['omitted'] = result_layer['total'] - result_layer['displayed']
    result_layer['simplified'] = sum(f['properties']['simplificacao_m'] > 0 for f in result_layer['features'])
    highlighted = [f for f in result_layer['features'] if f['properties']['reparada']]
    repair_total = sum((str(role), int(row)) in repaired
                       for role, row in zip(output['_icv_role'], output['_icv_row']))
    # Backward-compatible highlight layer reuses the exact displayed result.
    budget[0] -= sum(len(get_coordinates(shape(f['geometry']))) for f in highlighted)
    layers.append(dict(id='repaired', label='Resultado com reparo de entrada',
                       total=repair_total, features=highlighted, displayed=len(highlighted),
                       omitted=repair_total-len(highlighted),
                       simplified=sum(f['properties']['simplificacao_m'] > 0 for f in highlighted)))
    add("excluded", "Excluídas / não utilizadas (original)", excluded, props)
    add("boundary", "Limite IBGE", boundary, lambda row: dict(referencia="Caatinga — lm_bioma_250 / IBGE 2019" if spec.get("biomes") else "Limite nacional IBGE 2024" if spec["uf"] == "BRA" else "Limite estadual IBGE 2024"))
    return dict(layers=layers, crs="EPSG:4326", max_features_per_layer=MAX_FEATURES,
                max_vertices=MAX_VERTICES, exclusions=exclusions[:300],
                exclusions_total=len(exclusions), exclusions_shown=min(300,len(exclusions)),
                sampling='paired_by_input_lineage',
                repaired_priority=True, repaired_omitted=repair_total-len(highlighted),
                note="Original e resultado exibem os mesmos registros de origem, para comparação. A geometria pode mudar por reparo ou desembargo. Registros excluídos aparecem separadamente em vermelho. A prévia continua parcial: simplificação e amostragem afetam somente o mapa; contagens e áreas usam os dados completos. Pares sem geometria exibível são omitidos das duas camadas.")
