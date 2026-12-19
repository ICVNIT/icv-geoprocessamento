"""Catálogo desktop dos fluxos estaduais/federais recebidos na biblioteca 0.3.6."""
from copy import deepcopy
from ..fluxos_v026.fluxos import FLUXOS
from ..fluxos_v026.consolidacao import CONSOLIDACOES
from ..fluxos_v026.integracao import INTEGRACOES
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
    theme = {'asvs':'ASVs','embargos':'Embargos','autos':'Autos de infração'}[flow['tema']]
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
        branches[-1].update(optional=b.get('opcional', False), multiple=True)
    spec = recipe(label, uf, flow['script'], branches,
        'Biblioteca Python 0.3.6. Regras de campos, datas, filtros e buffers recebidas do ICV. '
        'Validação, consentimentos e rastreabilidade da aplicação preservados. Homologação pendente.')
    spec.update(engine='fluxos_v026', engine_flow=name, role_map=roles,
                revision='2026-12-15.pr' if name == 'pr_autos_poligonos' else '2026-12-14.autos' if flow['tema']=='autos' else '2026-12-17.v036', theme=theme, blocked=flow.get('blocked'), prepared=bool(flow.get('autos_prepared')), points=any(b['pontos'] for b in flow['ramos']))
    if flow.get('fora_da_rotina'):
        spec['notes'] += ' Fora da rotina mensal: '+flow['fora_da_rotina']
        spec['monthly']=False
    if flow['tema']=='autos':
        spec['notes'] = 'Autos de infração: scripts recebidos em 28/11/2026. Homologação pendente. ' + ' '.join(flow.get('notes', [])) + (' '+flow['blocked'] if flow.get('blocked') else '')
    if flow.get('autos_prepared'):
        spec['label'] = {'filtro':'BRA · Autos de infração preparados — filtro de polígonos',
                         'merge':'BRA · Autos de infração — consolidar polígonos estaduais',
                         'erase':'BRA · Autos de infração — consolidar buffers estaduais e federais'}[flow['autos_prepared']]
        spec['notes'] += ' Entradas já preparadas, com infrac_dat/aif_area; não recebe pontos brutos. Importe a entrada principal com abrangência BRA.'
        labels = {'base':'Autos já preparados (GO no merge; estaduais na consolidação de buffers)',
                  'mg':'MG preparado','mt':'MT preparado','pb':'PB preparado','rr':'RR preparado',
                  'icmbio':'ICMBio preparado (buffers)','ibama':'IBAMA preparado (buffers)'}
        for b in spec['branches']:
            b['label'] = labels[b['key']]
    CURRENT_RECIPES[key] = spec


for stage_kind, registry in [('consolidacao',CONSOLIDACOES),('integracao',INTEGRACOES)]:
    for name, cfg in registry.items():
        c=cfg if stage_kind=='consolidacao' else CONSOLIDACOES[cfg['consolidacao']]
        theme={'asvs':'ASVs','embargos':'Embargos'}[c['tema']]
        labels={'base':'Resultados estaduais preparados', **{f:f.replace('_',' ').title() for f in c['federais']}}
        if stage_kind=='integracao':
            labels={'base':'Consolidação nacional do mês atual','historico':'Base histórica anterior'}
        branches=[]
        for role,label in labels.items():
            b=branch(role,label,'source uf source_cod src_cd_pro dat_d_base','', '', [])
            b.update(multiple=stage_kind=='consolidacao' and role=='base')
            branches.append(b)
        spec=recipe(f"BRA · {theme} · {'consolidar' if stage_kind=='consolidacao' else 'integrar histórico'} · {c['geo']}",
            'BRA',cfg['script'],branches,'Selecione somente resultados já preparados do mesmo tema e tipo. '
            'Consolidação de embargos preserva estaduais e federais inteiros. ASVs poligonais excluem BA/PI e descontam a federal. '
            'Integração desconta a base atual do histórico. Resultados sujeitos à homologação.')
        spec.update(engine='fluxos_v026',engine_flow=name,stage_kind=stage_kind,theme=theme,
            prepared=True,points=c['geo']=='ponto',revision='2026-12-17.v036',role_map={k:k for k in labels})
        spec['preserve_area']=not cfg.get('recalcular_area',False)
        CURRENT_RECIPES['v031_'+name]=spec


def public_recipes():
    return serialize(CURRENT_RECIPES)
