"""Catálogo desktop dos fluxos estaduais/federais recebidos na biblioteca 0.2.6."""
from copy import deepcopy
from ..fluxos_v026.fluxos import FLUXOS
from .recipes import RECIPES, public_recipes as serialize, branch, recipe

LEGACY_KEYS = {
    'br_ibama_embargos':'bra_ibama_embargo', 'br_icmbio_embargos':'bra_icmbio_embargo',
    'br_asvs':'bra_asv', 'go_asvs_ipe':'go_ipe', 'go_asvs_sga':'go_sga',
    'mg_asvs_ief':'mg_ief', 'mg_asvs_feam':'mg_feam', 'mt_asvs':'mt_asv',
    'pi_asvs':'pi_asv', 'pi_embargos':'pi_embargo', 'go_embargos':'go_embargo',
    'mt_embargos':'mt_embargo', 'es_embargos':'es_embargo',
}
CURRENT_RECIPES = deepcopy(RECIPES)
for name, flow in FLUXOS.items():
    key = LEGACY_KEYS.get(name, 'v026_' + name)
    previous = RECIPES.get(key)
    uf = 'BRA' if flow['uf'] == 'BR' else flow['uf']
    theme = 'ASVs' if flow['tema'] == 'asvs' else 'Embargos'
    geometry = 'pontos (buffer 60 m)' if any(b['pontos'] for b in flow['ramos']) else 'polígonos'
    label = previous['label'] if previous else f"{uf} · {theme} · {name.split('_',1)[1].replace('_',' ')} · {geometry}"
    roles = {b['entrada']: ('base' if i == 0 else b['entrada']) for i,b in enumerate(flow['ramos'])}
    for b in flow['ramos']:
        if b['apagar']:
            roles[b['apagar']] = b['apagar']
    branches = []
    for b in flow['ramos']:
        old = next((v for v in (previous or {}).get('branches', []) if v['key'] == roles[b['entrada']]), {})
        process = b['processo'] if isinstance(b['processo'], str) else old.get('process', '')
        fields = [process] if process else []
        branches.append(branch(roles[b['entrada']], old.get('label') or b['entrada'].replace('_', ' ').title(),
            ' '.join(fields), b['source'], process, [], erase=roles.get(b['apagar'])))
    spec = recipe(label, uf, flow['script'], branches,
        'Biblioteca Python 0.2.6. Regras de campos, datas, filtros e buffers recebidas do ICV. '
        'Validação, consentimentos e rastreabilidade da aplicação preservados. Homologação pendente.')
    spec.update(engine='fluxos_v026', engine_flow=name, role_map=roles,
                revision='2026-11-24.v026', points=any(b['pontos'] for b in flow['ramos']))
    CURRENT_RECIPES[key] = spec


def public_recipes():
    return serialize(CURRENT_RECIPES)
