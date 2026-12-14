"""Índice de camadas de um pacote local; importação individual e sem executar scripts."""
import hashlib
import json
import shutil
import tempfile
from contextlib import contextmanager
from pathlib import PurePosixPath
from uuid import uuid4
from zipfile import BadZipFile, ZipFile

from .service import ALLOWED, check_month, register
from .boundary_library import SCOPES

MAX_EXPANSION = 8 * 1024**3
MAX_MEMBERS = 5000
LAYER_EXTENSIONS = {'.shp', '.gpkg', '.geojson', '.kml', '.xlsx', '.xls', '.csv'}


def checked_members(archive, budget):
    members = archive.infolist()
    names = set()
    for member in members:
        name = member.filename.replace('\\', '/')
        path = PurePosixPath(name)
        budget[0] += member.file_size
        budget[1] += 1
        if budget[0] > MAX_EXPANSION or budget[1] > MAX_MEMBERS:
            raise ValueError('Pacote excede o limite de expansão (8 GB ou 5.000 arquivos).')
        if path.is_absolute() or '..' in path.parts or ':' in name or '\x00' in name:
            raise ValueError('Pacote contém caminho não permitido.')
        if (member.external_attr >> 16) & 0o170000 == 0o120000:
            raise ValueError('Links não são permitidos no pacote.')
        if name.casefold() in names:
            raise ValueError('Pacote contém nomes duplicados.')
        names.add(name.casefold())
    return members


def inventory(path):
    rows, budget = [], [0, 0]

    def visit(handle, chain):
        if len(chain) > 4:
            raise ValueError('Pacote com mais de quatro níveis de ZIP interno.')
        with ZipFile(handle) as archive:
            members = checked_members(archive, budget)
            for member in members:
                p = PurePosixPath(member.filename.replace('\\', '/'))
                if member.is_dir():
                    continue
                if p.suffix.lower() == '.zip':
                    with tempfile.TemporaryFile() as nested, archive.open(member) as source:
                        shutil.copyfileobj(source, nested)
                        nested.seek(0)
                        visit(nested, chain + [member.filename])
                elif p.suffix.lower() in LAYER_EXTENSIONS:
                    location = chain + [member.filename]
                    identifier = hashlib.sha256(json.dumps(location).encode()).hexdigest()[:24]
                    companions = [m.filename for m in members
                        if PurePosixPath(m.filename.replace('\\', '/')).parent == p.parent
                        and PurePosixPath(m.filename).stem == p.stem
                        and PurePosixPath(m.filename).suffix.lower() in ALLOWED] if p.suffix.lower() == '.shp' else [member.filename]
                    rows.append(dict(id=identifier, name=p.name, location=location,
                                     members=companions, size=sum(archive.getinfo(n).file_size for n in companions)))
    try:
        visit(path, [])
    except BadZipFile as exc:
        raise ValueError('Pacote ZIP inválido ou corrompido.') from exc
    if not rows:
        raise ValueError('Nenhuma camada SHP, GeoPackage, GeoJSON ou KML no pacote.')
    return rows


def current(catalog):
    return catalog.default('received_package') or {'name': None, 'layers': []}


def install(catalog, uploaded):
    directory = catalog.root / 'packages' / uuid4().hex
    directory.mkdir(parents=True)
    target = directory / 'original.zip'
    try:
        uploaded.save(target)
        layers = inventory(target)
        payload = dict(name=PurePosixPath(uploaded.filename.replace('\\', '/')).name,
                       path=str(target.relative_to(catalog.root)), layers=layers)
        catalog.set_default('received_package', payload)
        return payload
    except Exception:
        shutil.rmtree(directory)
        raise


@contextmanager
def nested_archive(path, chain):
    with ZipFile(path) as archive:
        if not chain:
            yield archive
        else:
            with tempfile.TemporaryFile() as nested, archive.open(chain[0]) as source:
                shutil.copyfileobj(source, nested)
                nested.seek(0)
                with nested_archive(nested, chain[1:]) as inner:
                    yield inner


def import_layer(catalog, identifier, body):
    package = current(catalog)
    row = next((r for r in package['layers'] if r['id'] == identifier), None)
    if not row:
        raise ValueError('Camada não encontrada no pacote ativo.')
    if body.get('uf') not in SCOPES or not str(body.get('source', '')).strip():
        raise ValueError('Informe a abrangência e o nome da base.')
    month = check_month(body.get('month'))
    directory = catalog.root / 'inputs' / uuid4().hex
    directory.mkdir(parents=True)
    try:
        with nested_archive(catalog.resolve(package['path']), row['location'][:-1]) as archive:
            for name in row['members']:
                dest = directory / PurePosixPath(name.replace('\\', '/')).name
                with archive.open(name) as source, dest.open('wb') as output:
                    shutil.copyfileobj(source, output)
        path = directory / row['name']
        record = register(catalog, path, body['source'], body['uf'], month,
                          encoding=body.get('encoding', 'auto'))
        record['package_origin'] = dict(package=package['name'], location=row['location'])
        catalog.save(record)
        return record
    except Exception:
        shutil.rmtree(directory)
        raise
