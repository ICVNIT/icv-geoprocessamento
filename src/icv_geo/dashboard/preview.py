"""Bounded cartographic preview. Does not change processing geometries or statistics."""
import math
import numpy as np
import geopandas as gpd
from shapely import get_coordinates
from shapely.geometry import mapping
from shapely.errors import GEOSException
from pyproj.exceptions import ProjError

MAX_FEATURES = 1500
MAX_VERTICES = 160000


def build_preview(frames, output, boundary, spec, exclusions, repairs, crs):
    layers = []
    budget = [MAX_VERTICES]
    reasons = {(e["role"], e["input_row"]): e["reason"] for e in exclusions}
    repaired = {(e["role"], e["input_row"]) for e in repairs}

    def add(key, label, frame, properties):
        layer = dict(id=key, label=label, total=len(frame), features=[], omitted=0, simplified=0)
        layer_budget = MAX_VERTICES // 5
        positions = np.linspace(0, len(frame)-1, min(len(frame), MAX_FEATURES), dtype=int) if len(frame) else []
        for pos in positions:
            row = frame.iloc[pos]
            geom = row.geometry
            if geom is None or geom.is_empty or budget[0] < 8 or layer_budget < 8:
                continue
            try:
                projected = gpd.GeoSeries([geom], crs=frame.crs).to_crs(crs).iloc[0]
                # Budget applies only to this visual copy; real processing stays untouched.
                tolerance = 0
                allowed = min(20000, budget[0], layer_budget)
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
        for name in ("source_cod", "src_cd_pro", "descriptio", "author_dat", "expira_dat", "embargo_dt", "charged_at", "asv_area", "embarg_are"):
            if name in row:
                info[name] = safe(row[name])
        return info

    # Allocate scarce vertices to the result first; every omission is reported.
    add("result", "Resultado previsto", output, props)
    repaired_output = output.loc[[ (str(r['_icv_role']),int(r['_icv_row'])) in repaired for _,r in output.iterrows() ]]
    add("repaired", "Resultado com reparo de entrada", repaired_output, props)
    originals = []
    removed = []
    for branch in spec["branches"]:
        role = branch["key"]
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
    add("excluded", "Excluídas / não utilizadas (original)", excluded, props)
    add("original", "Base original", original, props)
    add("boundary", "Limite IBGE", boundary, lambda row: dict(referencia="Caatinga — lm_bioma_250 / IBGE 2019" if spec.get("biomes") else "Limite nacional IBGE 2024" if spec["uf"] == "BRA" else "Limite estadual IBGE 2024"))
    return dict(layers=layers, crs="EPSG:4326", max_features_per_layer=MAX_FEATURES,
                max_vertices=MAX_VERTICES, exclusions=exclusions[:300],
                exclusions_total=len(exclusions), exclusions_shown=min(300,len(exclusions)),
                note="Mapa de diagnóstico offline, sem imagem de satélite. Linhas de longitude/latitude são orientativas. Simplificação e amostragem afetam somente a visualização; contagens e áreas usam os dados completos. Feições sem geometria utilizável não aparecem no mapa.")
