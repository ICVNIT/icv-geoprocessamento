"""Associações explícitas do inventário recebido, sem aproximação de nomes."""
import json
from pathlib import Path
from ..fluxos_v026.fluxos import FLUXOS, Alt
from .current_recipes import CURRENT_RECIPES


def filename_key(name):
    return Path(str(name).replace('\\', '/')).stem.casefold()


def compatible(record, workflow):
    spec = CURRENT_RECIPES[workflow]
    branch = FLUXOS[spec['engine_flow']]['ramos'][0]
    schema = record.get('mapped_schema') or (record.get('original') or {}).get('schema', {})
    fields = {field.casefold() for field in schema}
    groups = []
    def require(value):
        if isinstance(value, str):
            groups.append([value])
        elif isinstance(value, Alt):
            groups.append(list(value))
        elif isinstance(value, list):
            for item in value:
                require(item)
    require(branch['processo'])
    if workflow == 'v026_am_embargos_ponto_b' and 'codigo_embargo' in fields:
        groups = [['codigo_emb', 'codigo_embargo']]
    if FLUXOS[spec['engine_flow']]['tema']=='autos':
        require(branch['cod'])
        require(branch['descricao'])
    for source, _ in branch['datas'].values():
        require(source)
    if branch['kml'] and fields & {'popupinfo','description'}:
        groups = []  # Campos finais são extraídos pelo módulo KML recebido.
    if workflow == 'go_ipe':
        groups.append(['codigosoli'])
    if spec['uf'] == 'BRA':
        groups.append(['uf'])
    missing = [' ou '.join(group) for group in groups if not fields.intersection(v.casefold() for v in group)]
    types = set((record.get('original') or {}).get('geometry_types', {}))
    expected = {'Point','MultiPoint'} if branch['pontos'] else {'Polygon','MultiPolygon','GeometryCollection'}
    if not types or types - expected:
        missing.append('geometria de pontos' if branch['pontos'] else 'geometria poligonal')
    return missing


def identify(record):
    if record.get('stage') == 'reference':
        return None
    rows = json.loads(Path(__file__).with_name('source_bindings.json').read_text(encoding='utf-8'))
    candidates = sorted({r['workflow'] for r in rows if r['uf'] == record['uf']
                         and filename_key(r['filename']) == filename_key(record['filename'])})
    if not candidates:
        return None
    matching = [key for key in candidates if not compatible(record, key)]
    if len(matching) == 1:
        key = matching[0]
        return dict(workflow=key, automatic=True, message=f"Arquivo reconhecido: {CURRENT_RECIPES[key]['label']}. Associação conferida pelos campos e pela geometria.")
    if len(matching) > 1:
        return dict(workflow=None, automatic=False, choices=matching, message='O arquivo corresponde a mais de um fluxo. Revise a identificação da base antes de processar.')
    descriptions = '; '.join(CURRENT_RECIPES[key]['label']+': '+', '.join(compatible(record,key)) for key in candidates)
    return dict(workflow=None, automatic=False, message='Nome de arquivo conhecido, mas a estrutura mudou. Confira campos, mapeamento e geometria. Esperado: '+descriptions)
