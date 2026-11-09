"""Primitivas vetoriais, sem regras de negócio presumidas do ICV."""

import geopandas as gpd
import pandas as pd

from .validation import metric_crs, same_crs, validate


def repair(frame):
    if frame.crs is None or frame.geometry.isna().any() or frame.geometry.is_empty.any():
        raise ValueError("Reparo exige CRS e geometrias presentes")
    result = frame.copy()
    result.geometry = result.geometry.make_valid()
    validate(result)
    return result  # GeometryCollection e mudanças de tipo são preservadas para inspeção.


def reproject(frame, crs):
    validate(frame)
    return validate(frame.to_crs(crs))


def intersection(left, right):
    same_crs(left, right)
    if (
        not left.geom_type.isin(["Polygon", "MultiPolygon"]).all()
        or not right.geom_type.isin(["Polygon", "MultiPolygon"]).all()
    ):
        raise ValueError("Interseção desta versão exige entradas poligonais")
    # Preserva contatos em linha/ponto; não descarta tipos silenciosamente.
    result = gpd.overlay(left, right, how="intersection", keep_geom_type=False, make_valid=False)
    return validate(result, allow_empty=True)


def spatial_join(left, right, predicate="intersects"):
    same_crs(left, right)
    if predicate not in {"intersects", "within", "contains", "touches"}:
        raise ValueError("Predicado não permitido")
    return gpd.sjoin(left, right, how="left", predicate=predicate)


def dissolve(frame, by):
    validate(frame)
    if by not in frame.columns or frame[by].isna().any():
        raise ValueError("Chave de dissolução ausente ou nula")
    # Somente chave e geometria: não aplica 'first' silenciosamente a outros atributos.
    return validate(frame[[by, frame.geometry.name]].dissolve(by=by, as_index=False))


def append(left, right):
    same_crs(left, right)
    if list(left.columns) != list(right.columns) or not left.dtypes.equals(right.dtypes):
        raise ValueError("Append exige esquema e tipos idênticos")
    return gpd.GeoDataFrame(pd.concat([left, right], ignore_index=True), crs=left.crs)


def normalize(frame, mapping, types):
    validate(frame)
    if set(mapping) - set(frame.columns) or frame.geometry.name in mapping:
        raise ValueError("Mapeamento de atributos inválido")
    result = frame.rename(columns=mapping).copy()
    if not result.columns.is_unique or result.geometry.name in types:
        raise ValueError("Colisão de nomes ou conversão de geometria")
    for column, dtype in types.items():
        if dtype not in {"string", "Int64", "Float64", "boolean"}:
            raise ValueError("Tipo não permitido")
        result[column] = result[column].astype(dtype)
    return validate(result)


def area_hectares(frame, crs):
    validate(frame)
    if not frame.geom_type.isin(["Polygon", "MultiPolygon"]).all():
        raise ValueError("Área exige polígonos")
    if "area_ha" in frame.columns:
        raise ValueError("Coluna area_ha já existe")
    target = metric_crs(crs)
    result = frame.copy()
    result["area_ha"] = frame.to_crs(target).area / 10000
    return result
