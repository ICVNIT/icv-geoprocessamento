"""Base guardada num .zip dentro de outro .zip (pacote de bases enviado pelo ICV). Dados inventados."""
import io
import zipfile

import geopandas as gpd
from shapely.geometry import box

from icv_geo.fluxos_v026 import comum


def _zip_da_camada(pasta, nome):
    gdf = gpd.GeoDataFrame({"n_auto": ["1"]}, geometry=[box(-61, 2, -60.9, 2.1)], crs=4674)
    shp = pasta / "tmp_shp"
    shp.mkdir()
    gdf.to_file(shp / "polygons.shp")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for arq in shp.iterdir():
            z.write(arq, f"shapefiles/{arq.name}")
    return buf.getvalue()


def test_zip_dentro_de_zip_achado_pelo_nome(tmp_path, monkeypatch):
    bases = tmp_path / "bases"
    bases.mkdir()
    with zipfile.ZipFile(bases / "embargos-faltantes.zip", "w") as z:
        z.writestr("RR/embargos_autuacoes_CIPA_pol_2025.zip", _zip_da_camada(tmp_path, "x"))
    monkeypatch.setattr(comum, "PASTA_BASES", str(bases))
    monkeypatch.setattr(comum, "_INDICE", None)
    gdf = comum.ler_camada(tmp_path / "nao_existe" / "embargos_autuacoes_CIPA_pol_2025.zip")
    assert len(gdf) == 1 and "n_auto" in gdf.columns
