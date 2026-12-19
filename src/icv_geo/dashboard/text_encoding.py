"""Leitura reversível dos bytes DBF e conversão explícita para Unicode/UTF-8."""

from pathlib import Path
import geopandas as gpd
from shapely.errors import GEOSException


def _declared(path):
    cpg = next(
        (
            p
            for p in path.parent.iterdir()
            if p.stem.casefold() == path.stem.casefold() and p.suffix.lower() == ".cpg"
        ),
        None,
    )
    if cpg is None:
        return None
    value = (
        cpg.read_text(encoding="ascii", errors="replace")
        .strip()
        .upper()
        .replace("-", "")
        .replace("_", "")
        .replace(" ", "")
    )
    return {
        "UTF8": "utf-8",
        "65001": "utf-8",
        "1252": "cp1252",
        "CP1252": "cp1252",
        "WINDOWS1252": "cp1252",
        "ISO88591": "latin1",
        "88591": "latin1",
        "LATIN1": "latin1",
    }.get(value)


def read_shapefile_utf8(path, requested="auto"):
    path = Path(path)
    # Latin-1 é usado aqui apenas como transporte reversível dos bytes do DBF.
    # Não é uma tentativa de corrigir texto UTF-8 interpretando-o como ISO.
    try:
        frame = gpd.read_file(path, encoding="ISO-8859-1")
    except GEOSException as exc:
        # Anéis degenerados podem impedir o GEOS de construir a camada inteira.
        if "point array must contain" not in str(exc):
            raise
        frame = gpd.read_file(path, encoding="ISO-8859-1", on_invalid="warn")
        if not frame.geometry.isna().any():
            raise
        frame.attrs["malformed_geometry"] = True
    except ValueError as exc:
        if "must be in" not in str(exc) and "out of range" not in str(exc):
            raise
        from ..fluxos_v026.comum import _ler_tolerante
        frame = _ler_tolerante(path, {"encoding": "ISO-8859-1"}, path.name)
        frame.attrs["invalid_dbf_dates"] = True
    declared = _declared(path)
    valid_multi = 0
    invalid = 0
    truncated = 0
    c1 = False
    columns = [c for c in frame.columns if c != frame.geometry.name]

    def values():
        yield from columns
        for col in columns:
            for value in frame[col]:
                if isinstance(value, str):
                    yield value

    for value in values():
        raw = value.encode("latin1")
        c1 = c1 or any(0x80 <= b <= 0x9F for b in raw)
        try:
            raw.decode("utf-8")
            valid_multi += int(not raw.isascii())
        except UnicodeDecodeError as exc:
            invalid += 1
            truncated += int(exc.reason == "unexpected end of data" and exc.end == len(raw))
    if requested != "auto":
        chosen = {"UTF-8": "utf-8", "ISO-8859-1": "latin1", "Windows-1252": "cp1252"}[requested]
        reason = "Escolha explícita da codificação de origem pelo operador."
    elif invalid == 0:
        chosen = "utf-8"
        reason = "Todos os textos e nomes de campos são sequências UTF-8 válidas."
    elif invalid == truncated and (declared == "utf-8" or valid_multi):
        chosen = "utf-8"
        reason = "UTF-8 com sequências incompletas no final de campos; conteúdo perdido marcado para revisão."
    elif declared in ("latin1", "cp1252"):
        chosen = declared
        reason = "Codificação de origem informada no arquivo CPG."
    elif declared == "utf-8":
        chosen = "utf-8"
        reason = "CPG informa UTF-8, mas existem bytes inválidos; conteúdo marcado para revisão, sem adivinhar outra codificação."
    else:
        chosen = "cp1252" if c1 else "latin1"
        reason = "Sem declaração reconhecida e bytes incompatíveis com UTF-8; origem inferida pelos bytes. Confira os textos."
    audit = dict(
        requested=requested,
        declared_source=declared,
        source_encoding=chosen,
        output_encoding="UTF-8",
        decision=reason,
        converted_cells=0,
        damaged_cells=0,
        replacement_characters=0,
        examples=[],
        original_preserved=True,
        row_index_base=0,
    )

    def decode(value, field, row):
        if not isinstance(value, str):
            return value
        raw = value.encode("latin1")
        try:
            decoded = raw.decode(chosen)
        except UnicodeDecodeError:
            decoded = raw.decode(chosen, errors="replace")
            audit["damaged_cells"] += 1
            audit["replacement_characters"] += decoded.count("\ufffd")
            if len(audit["examples"]) < 50:
                audit["examples"].append(
                    dict(
                        field=field,
                        row=row,
                        action="Trecho ilegível substituído por U+FFFD; original preservado.",
                    )
                )
        audit["converted_cells"] += int(not raw.isascii())
        return decoded

    names = {col: decode(col, col, None) for col in columns}
    if len(set(names.values()) | {frame.geometry.name}) != len(frame.columns):
        raise ValueError(
            "A conversão da codificação produziu nomes de campos duplicados. Revise o arquivo de origem."
        )
    for col in columns:
        if any(isinstance(v, str) for v in frame[col]):
            frame[col] = [decode(value, names[col], int(i)) for i, value in enumerate(frame[col])]
    frame = frame.rename(columns=names)
    frame.attrs["text_encoding"] = audit
    return frame
