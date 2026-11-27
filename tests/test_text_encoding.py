import geopandas as gpd
import pytest
from shapely.geometry import box
from icv_geo.dashboard.service import read_layer, inspect_frame


def source(tmp_path, text, encoding):
    path = tmp_path / "base.shp"
    gpd.GeoDataFrame(
        {"descricao": [text]}, geometry=[box(-49, -16, -48.99, -15.99)], crs=4674
    ).to_file(path, encoding=encoding, index=False)
    return path


@pytest.mark.parametrize("encoding", ["UTF-8", "ISO-8859-1", "CP1252"])
def test_detects_source_and_roundtrips_utf8_without_touching_original(tmp_path, encoding):
    text = "Autorização — São João" if encoding == "CP1252" else "Autorização São João"
    path = source(tmp_path, text, encoding)
    raw = path.with_suffix(".dbf").read_bytes()
    frame = read_layer(path)
    assert frame.descricao.tolist() == [text]
    assert frame.attrs["text_encoding"]["output_encoding"] == "UTF-8"
    assert frame.attrs["text_encoding"]["damaged_cells"] == 0
    output = tmp_path / "resultado.gpkg"
    frame.to_file(output, driver="GPKG", index=False)
    assert gpd.read_file(output).descricao.tolist() == [text]
    assert path.with_suffix(".dbf").read_bytes() == raw


def test_missing_cpg_infers_latin_bytes(tmp_path):
    path = source(tmp_path, "São José", "ISO-8859-1")
    path.with_suffix(".cpg").unlink()
    frame = read_layer(path)
    assert frame.descricao.iloc[0] == "São José"
    assert frame.attrs["text_encoding"]["source_encoding"] == "latin1"


def test_truncated_utf8_is_marked_not_silently_removed(tmp_path):
    text = "São " + "x" * 247 + "é"
    assert len(text.encode("utf-8")) == 254
    path = source(tmp_path, text, "UTF-8")
    dbf = path.with_suffix(".dbf")
    raw = bytearray(dbf.read_bytes())
    header = int.from_bytes(raw[8:10], "little")
    assert raw[header + 1 + 253] == 0xA9
    raw[header + 1 + 253] = 32
    dbf.write_bytes(raw)
    frame = read_layer(path)
    assert frame.descricao.iloc[0] == "São " + "x" * 247 + "�"
    audit = frame.attrs["text_encoding"]
    assert audit["damaged_cells"] == 1 and audit["replacement_characters"] == 1
    assert audit["examples"][0]["field"] == "descricao"
    assert inspect_frame(frame)["suspect_text_cells"] == 1
    assert any("ilegíveis" in warning for warning in inspect_frame(frame)["warnings"])
    assert dbf.read_bytes() == bytes(raw)


def test_explicit_iso_is_source_setting_not_output_encoding(tmp_path):
    path = source(tmp_path, "Ação", "ISO-8859-1")
    frame = read_layer(path, "ISO-8859-1")
    assert frame.descricao.iloc[0] == "Ação"
    assert frame.attrs["text_encoding"]["source_encoding"] == "latin1"
    assert frame.attrs["text_encoding"]["output_encoding"] == "UTF-8"


def test_wrong_utf8_declaration_does_not_erase_non_utf8_bytes(tmp_path):
    path = source(tmp_path, "Ação", "ISO-8859-1")
    path.with_suffix(".cpg").write_text("UTF-8")
    frame = read_layer(path)
    assert "�" in frame.descricao.iloc[0]
    assert frame.attrs["text_encoding"]["damaged_cells"] == 1
    assert read_layer(path, "ISO-8859-1").descricao.iloc[0] == "Ação"
