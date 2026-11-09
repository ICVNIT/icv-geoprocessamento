"""Validação estrita; nenhuma geometria é removida ou reparada implicitamente."""

import numpy as np
from pyproj import CRS


def validate(frame, *, allow_empty=False):
    if frame.crs is None:
        raise ValueError("CRS ausente; obtenha o CRS na fonte, sem inferência automática")
    CRS.from_user_input(frame.crs)
    if not frame.columns.is_unique:
        raise ValueError("Colunas duplicadas")
    if frame.empty:
        if allow_empty:
            return frame
        raise ValueError("Camada vazia")
    if frame.geometry.isna().any() or frame.geometry.is_empty.any():
        raise ValueError("Geometrias nulas ou vazias")
    if not frame.geometry.is_valid.all():
        raise ValueError("Geometrias inválidas")
    if not np.isfinite(frame.geometry.bounds.to_numpy()).all():
        raise ValueError("Coordenadas não finitas")
    return frame


def same_crs(left, right):
    validate(left)
    validate(right)
    if not CRS(left.crs).equals(CRS(right.crs)):
        raise ValueError("CRS diferentes; reprojete explicitamente")


def metric_crs(crs):
    target = CRS.from_user_input(crs)
    if not target.is_projected or len(target.axis_info) < 2:
        raise ValueError("Área exige CRS projetado métrico explícito")
    if any(abs(axis.unit_conversion_factor - 1) > 1e-12 for axis in target.axis_info[:2]):
        raise ValueError("Unidade do CRS deve ser metro")
    return target
