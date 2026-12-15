"""Gera catálogo estático; lê Python como AST, nunca importa scripts recebidos."""
import argparse
import ast
import hashlib
import json
import re
import unicodedata
from pathlib import Path

from icv_geo.dashboard.recipes import RECIPES
from icv_geo.dashboard.recipe_sources import SCRIPT_HASHES


def public_reference(value):
    """Substitui pastas locais em parâmetros e mapeamentos de campos do ArcGIS."""
    def relative(match):
        parts = re.split(r'[\\/]+', match.group().rstrip('\\/'))
        if parts[-1].lower().endswith('.gdb'):
            return 'referencias/base.gdb'
        if len(parts) > 2 and parts[-2].lower().endswith('.gdb'):
            return 'referencias/base.gdb/' + parts[-1]
        return 'referencias/' + parts[-1]

    return re.sub(r"""[A-Za-z]:[\\/]+[^"',;\r\n]*""", relative, value)


def normalized(value):
    return ''.join(c for c in unicodedata.normalize('NFKD', value.lower())
                   if not unicodedata.combining(c))


STATES = dict(zip(['acre', 'alagoas', 'amapa', 'amazonas', 'bahia', 'ceara',
    'distrito federal', 'espirito santo', 'goias', 'maranhao', 'mato grosso do sul',
    'mato grosso', 'minas gerais', 'para', 'paraiba', 'parana', 'pernambuco', 'piaui',
    'rio de janeiro', 'rio grande do norte', 'rio grande do sul', 'rondonia', 'roraima',
    'santa catarina', 'sao paulo', 'sergipe', 'tocantins'],
    'AC AL AP AM BA CE DF ES GO MA MS MT MG PA PB PR PE PI RJ RN RS RO RR SC SP SE TO'.split()))


def scope(name):
    name = normalized(name)
    for state in sorted(STATES, key=len, reverse=True):
        if state in name:
            return STATES[state]
    if ' - es ' in name:
        return 'ES'
    if any(s in name for s in ['brasil', 'ibama', 'icmbio', 'br_']):
        return 'BRA'
    return 'REVISAR'


def generate(folders, destination):
    destination.mkdir(parents=True, exist_ok=True)
    gathered = []
    known_trees = {}
    for folder in folders:
        if not folder.is_dir():
            raise ValueError(f'Pasta de scripts inexistente: {folder}')
        for p in sorted(folder.rglob('*.py')):
            data = p.read_bytes()
            tree = ast.parse(data.decode('utf-8-sig'))
            digest = hashlib.sha256(data).hexdigest()
            structural = ast.dump(tree, include_attributes=False)
            if SCRIPT_HASHES.get(p.name) == digest:
                known_trees[p.name] = structural
            gathered.append((p, folder, data, tree, digest, structural))
    rows = {}
    for p, folder, data, tree, digest, structural in gathered:
        if digest in rows:
            rows[digest]['origins'].append(p.relative_to(folder).as_posix())
            continue
        rel = p.relative_to(folder).as_posix()
        text = normalized(rel)
        theme = ('Autos de infração' if 'autos_infracao' in text else
                 'Ações de fiscalização' if 'acoes_de_fiscalizacao' in text or 'outras acoes' in text else
                 'Embargos' if 'embargo' in text or p.name == '08 - Espirito Santo.py' else 'ASVs')
        geometry = 'Pontos' if 'ponto' in text else 'Polígonos'
        calls = sorted({n.func.attr for n in ast.walk(tree)
                        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
                        and ast.unparse(n.func).startswith('arcpy.')})
        parameters = []
        for node in tree.body:
            if isinstance(node, ast.FunctionDef):
                for arg, value in zip(node.args.args[-len(node.args.defaults):], node.args.defaults):
                    if isinstance(value, ast.Constant):
                        parameters.append({'name': arg.arg, 'reference': public_reference(str(value.value))})
        workflow = None
        for key, spec in RECIPES.items():
            names = [spec['script']]
            if key == 'mg_feam':
                names = ['06 - Minas Gerais (transp. ativa pol_b).py',
                         '06 - Minas Gerais (transp. ativa pol_c).py']
            if p.name in names and (SCRIPT_HASHES.get(p.name) == digest or
                                    known_trees.get(p.name) == structural):
                workflow = key
        state = scope(p.name)
        status = 'implemented' if workflow else 'pending'
        note = 'Fluxo disponível para testes; homologação pendente.' if workflow else 'Migração e testes ainda pendentes. O script recebido não é executado diretamente.'
        if not calls:
            status, note = 'empty', 'Arquivo sem operações de processamento; solicitar a versão completa.'
        elif 'nao finalizado' in text:
            status, note = 'unfinished', 'O arquivo recebido está identificado como não finalizado.'
        elif state == 'GO' and theme == 'Embargos' and geometry == 'Pontos' and not workflow:
            status, note = 'pending', 'Incluído na migração por autorização do responsável. Requer buffers de 60 m, desembargos em pontos e conferência da junção espacial.'
        identifier = digest[:24]
        published = public_reference(data.decode('utf-8')).encode('utf-8')
        (destination / (identifier + '.txt')).write_bytes(published)
        rows[digest] = dict(id=identifier, name=p.name, sha256=hashlib.sha256(published).hexdigest(),
            original_sha256=digest, uf=state,
            theme=theme, geometry=geometry, operations=calls, parameters=parameters,
            workflow=workflow, status=status, note=note, origins=[rel])
    result = sorted(rows.values(), key=lambda r: (r['uf'] != 'BRA', r['uf'], r['theme'], r['name']))
    (destination / 'inventory.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    print(f'{len(result)} scripts distintos catalogados.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('folders', type=Path, nargs='+')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    generate(args.folders, args.output)
