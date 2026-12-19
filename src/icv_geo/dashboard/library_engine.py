"""Adapta o motor recebido ao acervo, à prévia e à publicação da aplicação.

As regras são executadas por fluxos_v026.executar_fluxo. O contexto intercepta
somente entrada/saída e validação geométrica, sem executar scripts ArcPy.
"""
from contextlib import contextmanager
from datetime import date
import logging
from pathlib import Path
from threading import RLock

import geopandas as gpd
import numpy as np
import pandas as pd
from pyproj import CRS

from ..fluxos_v026 import comum, fluxos, consolidacao, integracao
from . import workflows as old
from .current_recipes import CURRENT_RECIPES
from .progress import report
from .service import AREA_CRS, inspect_frame, fingerprint

_LOCK = RLock()  # O motor recebido ainda contém resumo/descartes globais.


class Runtime:
    def __init__(self, catalog, spec, frames, dates, options, audit, exclusions, boundary):
        self.catalog, self.spec, self.frames, self.dates = catalog, spec, frames, dates
        self.options, self.audit, self.exclusions = options, audit, exclusions
        self.limit = boundary
        self.outputs = []
        self.names = []

    def read(self, role):
        key = self.spec['role_map'][role]
        report(f"Biblioteca 0.3.6 — preparando {key}")
        frame = self.frames[key].copy()
        if inspect_frame(frame)['suspect_text_cells'] and not self.options['accept_text_warning']:
            raise ValueError(f'{key}: possível acentuação incorreta. Revise a codificação ou confirme a preservação dos textos com alerta.')
        branch = (dict(pontos=False) if self.spec.get('stage_kind') else
            next(b for b in fluxos.FLUXOS[self.spec['engine_flow']]['ramos'] if role in (b['entrada'], b['apagar'])))
        expected = {'Point','MultiPoint'} if branch['pontos'] else {'Polygon','MultiPolygon','GeometryCollection'}
        types = set(frame.geometry.dropna().geom_type)
        if types - expected:
            raise ValueError(f'{key}: tipos geométricos incompatíveis com este fluxo: {sorted(types - expected)}.')
        frame['_icv_role'] = key
        if self.spec.get('stage_kind'):
            required=['source','uf','source_cod','src_cd_pro','dat_d_base']
            required += ['author_dat','expira_dat','asv_area'] if self.spec['theme']=='ASVs' else ['embargo_dt','embarg_are']
            if self.spec['points'] and self.spec['stage_kind']=='consolidacao':
                required.append('buff_raio')
            missing=[c for c in required if c not in frame]
            if missing:
                raise ValueError(f'{key}: entrada precisa estar preparada; faltam {missing}.')
            if not self.spec['points'] and 'buff_raio' in frame and frame.buff_raio.fillna('').astype(str).str.strip().ne('').any():
                raise ValueError(f'{key}: buffers de pontos não pertencem à etapa nacional de polígonos.')
            if self.spec['stage_kind']=='consolidacao':
                sources=frame.source.fillna('').astype(str).str.upper().str.strip()
                if key=='base' and sources.str.endswith('/BR').any():
                    raise ValueError('Entrada estadual contém fonte federal. Use o papel específico IBAMA/ICMBio.')
                expected={'br_asvs':'IBAMA/BR','br_ibama_embargos':'IBAMA/BR','br_icmbio_embargos':'ICMBIO/BR'}.get(key)
                if expected and sources.ne(expected).any():
                    raise ValueError(f'{key}: a fonte preparada precisa ser {expected}.')
            if self.spec['stage_kind']=='consolidacao' and self.spec['engine_flow']=='br_asvs_poligono' and key=='base':
                excluded=frame.uf.astype(str).str.upper().isin(['BA','PI'])
                self.excluded(frame,excluded,'UF fora das entradas da consolidação ASV (BA/PI)','consolidação')
                frame=frame.loc[~excluded].copy()
        return frame

    def run_national(self):
        name=self.spec['engine_flow']
        if self.spec['stage_kind']=='integracao':
            return integracao.executar_integracao(name,dict(atual='base',historico='historico'),'.',False)
        c=consolidacao.CONSOLIDACOES[name]
        found={}
        for role, frame in self.frames.items():
            if role=='limite':
                continue
            if 'dat_d_base' not in frame:
                raise ValueError(f'{role}: falta dat_d_base na entrada preparada.')
            dates=pd.to_datetime(frame.dat_d_base,errors='coerce').dropna()
            if dates.empty:
                raise ValueError(f'{role}: sem data-base válida para consolidar.')
            found[('xx_'+c['tema'] if role=='base' else role,'')]=(dates.max().strftime('%Y%m%d'),Path(role))
        return consolidacao.executar_consolidacao(name,{},'.',False,entradas=found)

    def repair(self, frame, steps, label):
        if '_icv_role' in frame and frame['_icv_role'].nunique()>1:
            parts=[self.repair(part,steps,label) for _,part in frame.groupby('_icv_role',sort=False)]
            return gpd.GeoDataFrame(pd.concat(parts).sort_index(),crs=frame.crs)
        role = str(frame['_icv_role'].iloc[0]) if len(frame) else next(
            (key for source,key in self.spec['role_map'].items() if label.startswith(source)), 'base')
        is_points = len(frame) > 0 and set(frame.geometry.dropna().geom_type) <= {'Point', 'MultiPoint'}
        before = self.audit['repaired']
        result = old.clean(frame, role, self.options, self.audit, self.exclusions,
                           stage=label, allow_points=is_points)
        steps.append(dict(etapa=label+': validação e reparo', corrigidas=self.audit['repaired']-before,
                          restantes=len(result), removidos=len(frame)-len(result)))
        return result

    def boundary(self, key):
        if key != 'BIOMAS':
            return self.limit.copy()
        from .boundary_library import archive
        path, _ = archive('BIOMAS')
        frame = gpd.read_file(path)
        frame = frame.loc[frame[comum.campo(frame, 'Bioma')].eq('Caatinga')].copy()
        if frame.empty:
            raise ValueError('Referência IBGE 2019 sem Caatinga.')
        frame['_icv_row'] = np.arange(len(frame))
        frame = old.clean(frame, 'biomas', self.options, self.audit, self.exclusions, boundary=True)
        return old.project_reference(frame, CRS.from_user_input(AREA_CRS), 'biomas', self.options, self.audit)

    def excluded(self, frame, mask, reason, stage):
        self.exclusions.extend(dict(role=str(row['_icv_role']), input_row=int(row['_icv_row']),
                                    reason=reason) for _,row in frame.loc[mask].iterrows())

    def annotate(self, out, frame, branch, data_base):
        out = out.copy()
        out['_icv_row'] = frame['_icv_row']
        out['_icv_role'] = frame['_icv_role']
        for field, (source, mode) in branch['datas'].items():
            values = fluxos._origem_datas(frame, source).map(lambda v: fluxos.converter(v, mode))
            self.audit['date_blanks'][field] = self.audit['date_blanks'].get(field, 0) + int(out[field].isna().sum())
            if field == 'expira_dat':
                continue
            for idx, value in values.items():
                if value and date.fromisoformat(value) > date.fromisoformat(data_base):
                    self.audit['future_dates'].append(dict(role=str(frame.loc[idx,'_icv_role']),
                        input_row=int(frame.loc[idx,'_icv_row']), field=field, action_date=value,
                        collection_date=data_base, treatment='NULL; registro preservado'))
        return out

    def output(self, frame, name):
        report('Biblioteca 0.3.6 — validando resultado')
        self.outputs.append((name, frame.copy()))
        self.names.append(name)


@contextmanager
def runtime_context(runtime):
    with _LOCK:
        summary, discards = dict(comum.RESUMO), list(comum.DESCARTES)
        token = comum.DESKTOP.set(runtime)
        class Warnings(logging.Handler):
            def emit(self, record):
                if comum.DESKTOP.get() is runtime and record.levelno >= logging.WARNING:
                    message = record.getMessage()
                    if message not in runtime.audit['adaptations']:
                        runtime.audit['adaptations'].append(message)
        handler = Warnings()
        logger = logging.getLogger('icv')
        logger.addHandler(handler)
        try:
            yield
        finally:
            logger.removeHandler(handler)
            comum.DESKTOP.reset(token)
            comum.RESUMO.clear()
            comum.RESUMO.update(summary)
            comum.DESCARTES[:] = discards


def execute(catalog, primary, body, *, dry_run=False):
    spec = CURRENT_RECIPES.get(body.get('workflow'), {})
    if spec.get('blocked'):
        raise ValueError(spec['blocked'])
    if spec.get('engine') != 'fluxos_v026':
        return old.execute(catalog, primary, body, dry_run=dry_run)
    # As regras recebidas usam Albers; não aceitar silenciosamente outro CRS interno.
    if body.get('analysis_crs') and not CRS.from_user_input(body['analysis_crs']).equals(CRS.from_user_input(AREA_CRS)):
        raise ValueError('A biblioteca 0.3.6 usa Albers/SIRGAS 2000 nas operações. Deixe o CRS interno em branco para usar esse padrão.')
    key, spec, records, frames, dates, crs = old.requested(catalog, primary, body, recipes=CURRENT_RECIPES)
    options = {k: body.get(k) is True for k in ('repair','quarantine','polygon_parts','accept_text_warning')}
    audit = dict(repaired=0, changed_geometry_types=0, polygon_extractions=0, quarantined=0,
                 date_blanks={}, future_dates=[], adaptations=[], stages=[], inputs={})
    exclusions = []
    for role, frame in frames.items():
        r = records[role]
        audit['inputs'][role] = dict(load_id=r['id'], sha256=r['sha256'], filename=r['filename'],
            encoding=r['encoding'], mapping=r['mapping'], members=r.get('members',[]), summary=inspect_frame(frame.drop(columns='_icv_row')))
    boundary = old.clean(frames['limite'], 'limite', options, audit, exclusions, boundary=True)
    boundary = old.project_reference(boundary, crs, 'limite', options, audit)
    runtime = Runtime(catalog, spec, frames, dates, options, audit, exclusions, boundary)
    cfg = {source: source for source,role in spec['role_map'].items() if role in frames}
    cfg.update({'data_base_'+source: dates[role] for source,role in spec['role_map'].items() if role in dates})
    with runtime_context(runtime):
        try:
            stages = runtime.run_national() if spec.get('stage_kind') else fluxos.executar_fluxo(spec['engine_flow'], cfg, '.', versao_mapbiomas=False)
        except KeyError as exc:
            raise ValueError(f'Biblioteca 0.3.6: {exc}. Revise o mapeamento dos campos da entrada.') from exc
    audit['library_stages'] = stages
    audit['library_version']='0.3.6'
    audit['library_modules_sha256'] = {name: fingerprint(Path(fluxos.__file__).with_name(name))
                                      for name in ('fluxos.py','comum.py','datas.py','padronizacao.py','tabelas.py','consolidacao.py','integracao.py','upstream_manifest.json','kml_pi.py','regras_federais.json','autos.py','autos_filtros.json','autos_manifest.json')}
    audit['adaptations'] += ['Regras estaduais/federais executadas pela biblioteca Python 0.3.6 recebida.',
        'Entradas explícitas do acervo, mapeamentos e datas por fonte. Sem busca automática por nome de arquivo.',
        'Validação e reparo autorizados nas cópias; validação adicional após reprojeção final para EPSG:4674.',
        'Comprimentos dos campos seguem a biblioteca 0.3.6; truncamentos são registrados nas etapas. Originais preservados.',
        'Buffers de pontos usam 60 metros em Albers/SIRGAS 2000. Homologação por fonte pendente.']
    for item in stages:
        audit['stages'].append(dict(role='biblioteca 0.3.6', operation=item['etapa'],
            records=item.get('restantes',item.get('registros',0)), removed=item.get('removidos',item.get('fora_do_limite',0))))
    outputs = [f for name,f in runtime.outputs if not name.endswith(('_nao_utilizadas','_nao_aproveitadas'))]
    rejected = [f for name,f in runtime.outputs if name.endswith(('_nao_utilizadas','_nao_aproveitadas'))]
    columns = list({'ASVs':fluxos.CAMPOS_ASVS,'Embargos':fluxos.CAMPOS_EMBARGOS,'Autos de infração':fluxos.CAMPOS_AUTOS}[spec['theme']])
    def combine(parts):
        return gpd.GeoDataFrame(pd.concat(parts,ignore_index=True),crs=AREA_CRS) if parts else gpd.GeoDataFrame(
            {c:[] for c in columns+['_icv_row','_icv_role']},geometry=[],crs=AREA_CRS)
    output, discarded = combine(outputs), combine(rejected)
    known = {(str(r['_icv_role']),int(r['_icv_row'])) for f in (output,discarded) for _,r in f.iterrows()}
    removed = {(e['role'],e['input_row']) for e in exclusions}
    for b in spec['branches']:
        role = b['key']
        if role not in frames:
            continue
        exclusions.extend(dict(role=role,input_row=int(row),reason='não mantido pelo filtro de entrada da biblioteca 0.3.6')
            for row in frames[role]['_icv_row'] if (role,int(row)) not in known|removed)
    exclusions.extend(dict(role=str(row['_icv_role']),input_row=int(row['_icv_row']),reason='não utilizada pelo filtro da biblioteca 0.3.6')
                      for _,row in discarded.iterrows())
    if output.source_cod.duplicated().any() and not spec.get('stage_kind'):
        raise ValueError('source_cod duplicado na saída da biblioteca. Revise as entradas; nenhum identificador foi alterado automaticamente.')
    return old.finish(catalog, primary, body, dry_run, key, spec, records, frames, dates,
                      crs, options, audit, exclusions, output, discarded, boundary)
