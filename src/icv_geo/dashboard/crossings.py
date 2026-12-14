"""Cruzamentos locais de alertas. Cada fragmento recebe uma máscara dos temas que o cobrem."""
from contextlib import closing
import csv
import io
import json
import re
import sqlite3
from uuid import uuid4

import geopandas as gpd
import shapely as sh
from pyproj import Transformer
from flask import Response, jsonify, request, stream_with_context

from .boundary_library import UFS, archive
from .progress import report
from .service import AREA_CRS, fingerprint, now, read_layer

THEMES = {1: 'asvs', 2: 'embargos', 4: 'autos_infracao', 8: 'outras'}
PROJECT = Transformer.from_crs(4674, AREA_CRS, always_xy=True)


def hectares(geometry):
    return sh.transform(geometry, PROJECT.transform, interleaved=False).area / 10000


def layer(catalog, key):
    load, _, version = key.partition('@')
    rec = catalog.get(load)
    if rec['stage'] == 'reference':
        raise ValueError('Use uma camada de dados, não um limite de referência.')
    item = next((v for v in rec['versions'] if v['id'] == version), None) if version else rec
    if not item:
        raise ValueError('Versão não encontrada no acervo.')
    path = catalog.resolve(item['path'] if version else rec['input'])
    if fingerprint(path) != item.get('sha256'):
        raise ValueError('Arquivo alterado desde a importação. Confira a versão selecionada.')
    frame = read_layer(path, 'auto' if version else rec['encoding'])
    if frame.empty or not frame.crs or not frame.geom_type.isin(['Polygon', 'MultiPolygon']).all():
        raise ValueError('Selecione polígonos com CRS definido. Para pontos, use o resultado com buffer.')
    if frame.is_empty.any() or not frame.is_valid.all():
        raise ValueError('Há geometrias vazias ou inválidas. Revise e prepare a camada antes de cruzar.')
    # Cortar antes de projetar mantém bordas coincidentes mesmo com densidades de vértices distintas.
    frame = frame.to_crs(4674)
    if not frame.is_valid.all() or not (frame.to_crs(AREA_CRS).area > 0).all():
        raise ValueError('Geometria inválida após reprojeção. Revise a camada selecionada.')
    info = dict(key=key, source=rec['source'], filename=rec['filename'], uf=rec['uf'],
                month=rec.get('month'), sha256=item['sha256'], workflow=item.get('workflow'),
                created=item['created'], records=len(frame))
    return frame, info


def territories():
    for uf in UFS:
        yield 'uf', uf, gpd.read_file(archive(uf)[0]).geometry.union_all()
    for row in gpd.read_file(archive('BIOMAS')[0]).itertuples():
        yield 'bioma', row.Bioma, row.geometry


def overlap_parts(alert, trees):
    parts = {0: alert}
    for bit, tree in trees:
        ids = tree.query(alert, predicate='intersects')
        if not len(ids):
            continue
        cover = sh.union_all(sh.intersection(tree.geometries.take(ids), alert))
        if not cover.area:
            continue
        result = {}
        for mask, piece in parts.items():
            inside = piece.intersection(cover)
            if inside.area:
                result[mask | bit] = inside
            outside = piece.difference(cover)
            if outside.area:
                result[mask] = outside
        parts = result
    return parts


def calculate(catalog, body, db):
    alert_id = body.get('alerts')
    choices = body.get('actions')
    if not isinstance(alert_id, str) or not alert_id or not isinstance(choices, list) or not choices:
        raise ValueError('Selecione os alertas e pelo menos uma camada de autorização ou fiscalização.')
    report('Conferindo polígonos de alertas')
    alerts, info = layer(catalog, alert_id)
    field = body.get('field') or ''
    if field and (field == alerts.geometry.name or field not in alerts or alerts[field].isna().any()
                  or alerts[field].astype(str).str.strip().eq('').any() or alerts[field].astype(str).str.strip().duplicated().any()):
        raise ValueError('O código do alerta deve estar preenchido e ser único. Confira o campo ou use o número da linha.')
    seen = {alert_id}
    groups, inputs = {}, []
    for entry in choices:
        key, bit = entry.get('key'), entry.get('bit')
        if not isinstance(key, str) or key in seen or bit not in THEMES:
            raise ValueError('Confira as camadas e os tipos. Cada entrada deve ser usada uma vez.')
        seen.add(key)
        report('Indexando as camadas de ação')
        frame, source = layer(catalog, key)
        if source['workflow']:
            from .publication_target import target
            theme = target(catalog.get(key.split('@')[0]), {'workflow':source['workflow']})['theme']
            if theme in THEMES.values() and theme != THEMES[bit]:
                raise ValueError('O tipo escolhido difere do fluxo que gerou o resultado.')
            if source['workflow'] == 'bra_asv_unused':
                raise ValueError('ASVs não aproveitadas não podem ser usadas como autorizações.')
        groups.setdefault(bit, []).extend(frame.geometry.array)
        inputs.append(dict(source, bit=bit))
    trees = [(bit, sh.STRtree(geoms)) for bit, geoms in sorted(groups.items())]
    report('Preparando limites estaduais e biomas do IBGE')
    zones = []
    bounds = sh.box(*alerts.total_bounds)
    for kind, name, geom in territories():
        if not geom.intersects(bounds):
            continue
        zone = geom
        if not zone.is_valid:
            zone = sh.make_valid(zone)
        sh.prepare(zone)
        zones.append((kind, name, zone))
    db.execute('CREATE TABLE pieces (kind TEXT, region TEXT, rowid_alert INTEGER, code TEXT, mask INTEGER, ha REAL)')
    for i, alert in enumerate(alerts.geometry):
        if i % 50 == 0:
            report('Cruzando alertas e medindo as sobreposições', i, len(alerts))
        code = str(alerts[field].iloc[i]).strip() if field else str(i+1)
        parts = overlap_parts(alert, trees)
        rows = [('all', 'Total', i, code, k, hectares(p)) for k,p in parts.items()]
        for kind, name, zone in zones:
            if not zone.intersects(alert):
                continue
            full = zone.contains_properly(alert)
            for k,p in parts.items():
                area = hectares(p if full else p.intersection(zone))
                if area > 0:
                    rows.append((kind, name, i, code, k, area))
        db.executemany('INSERT INTO pieces VALUES (?,?,?,?,?,?)', rows)
    db.execute('CREATE INDEX region_alert ON pieces(kind,region,rowid_alert)')
    db.execute('CREATE TABLE reviews (created TEXT, status TEXT, note TEXT)')
    return dict(alerts=info, actions=inputs, field=field, created=now(), mask=sum(groups), method='area_positiva_v1')


def run(catalog, body):
    root = catalog.root/'crossings'
    root.mkdir(exist_ok=True)
    uid = uuid4().hex
    path = root/(uid+'.tmp')
    try:
        with closing(sqlite3.connect(path)) as db, db:
            meta = calculate(catalog, body, db)
            meta['id'] = uid
            db.execute('CREATE TABLE meta (payload TEXT)')
            db.execute('INSERT INTO meta VALUES (?)', (json.dumps(meta),))
        path.replace(root/(uid+'.sqlite'))
        return meta
    finally:
        path.unlink(missing_ok=True)

def metadata(db):
    meta = json.loads(db.execute('SELECT payload FROM meta').fetchone()[0])
    review = db.execute('SELECT created,status,note FROM reviews ORDER BY rowid DESC LIMIT 1').fetchone()
    meta['review'] = dict(zip(('created','status','note'), review)) if review else None
    return meta


def query(db, params, download=False):
    meta = metadata(db)
    bit = int(params.get('bit', 15))
    if bit not in (1,2,4,8,15) or not bit & meta['mask']:
        raise ValueError('Tipo de ação indisponível para este cruzamento.')
    kind = params.get('kind', 'uf')
    region = params.get('region','')
    if kind not in ('uf','bioma'):
        raise ValueError('Agrupamento inválido.')
    # A área é dividida em partes disjuntas por alerta. Para contagem, uma linha por alerta e região.
    sql = """SELECT region,rowid_alert,code,sum(ha) total,
      sum(CASE WHEN mask & :bit THEN ha ELSE 0 END) covered,
      sum(CASE WHEN mask & :bit & 1 THEN ha ELSE 0 END) authorized,
      sum(CASE WHEN mask & :bit & 14 THEN ha ELSE 0 END) inspected
      FROM pieces WHERE kind=:kind AND (:region='' OR region=:region)
      GROUP BY region,rowid_alert"""
    args = dict(bit=bit, kind=kind if region else 'all', region=region)
    if download:
        return db.execute(sql+' ORDER BY rowid_alert',args)
    def aggregate(scope):
        rows = db.execute(f"""SELECT region,sum(total),sum(covered),sum(authorized),sum(inspected),
            count(*),sum(covered>0),sum(authorized>0),sum(inspected>0) FROM ({sql}) GROUP BY region""",
            dict(kind=scope,region='',bit=bit))
        return [dict(name=r[0], area=r[1:5], count=r[5:9]) for r in rows]
    page = max(0,int(params.get('page',0)))
    entries = db.execute(sql+' ORDER BY rowid_alert LIMIT 20 OFFSET :offset',dict(args,offset=page*20))
    return dict(meta=meta, total=aggregate('all')[0], groups=aggregate(kind), rows=list(entries), page=page)


def attach(app, catalog, jobs, lock):
    root = catalog.root/'crossings'

    def connect(uid):
        path = root/(uid+'.sqlite')
        if not re.fullmatch('[0-9a-f]{32}',uid) or not path.is_file():
            raise ValueError('Cruzamento não encontrado.')
        return sqlite3.connect(path)

    @app.get('/api/crossings')
    def history():
        results = []
        for path in root.glob('*.sqlite'):
            with closing(connect(path.stem)) as db:
                results.append(metadata(db))
        return jsonify(sorted(results,key=lambda x:x['created'],reverse=True))

    @app.post('/api/crossings')
    def start():
        body = request.get_json()
        def work():
            with lock:
                return run(catalog,body)
        return jsonify(job_id=jobs.start(work)),202

    @app.get('/api/crossings/<uid>')
    def result(uid):
        with closing(connect(uid)) as db:
            return jsonify(query(db, request.args))

    @app.post('/api/crossings/<uid>/review')
    def review(uid):
        body = request.get_json()
        status, note = body.get('status'), str(body.get('note','')).strip()
        if status not in ('Conferido','Revisar') or len(note)>1000 or (status=='Revisar' and not note):
            raise ValueError('Informe a situação e descreva a pendência para revisão.')
        with lock, closing(connect(uid)) as db, db:
            db.execute('INSERT INTO reviews VALUES (?,?,?)',(now(),status,note))
            return jsonify(metadata(db))

    @app.get('/api/crossings/<uid>/csv')
    def download_crossing(uid):
        params = request.args.to_dict()
        with closing(connect(uid)) as db:
            query(db,params,True)
        def generate():
            yield '\ufeffRegião;Linha;Alerta;Total (ha);Com sobreposição (ha);Autorização (ha);Fiscalização (ha);Sem sobreposição (ha)\r\n'
            with closing(connect(uid)) as db:
                for region,i,code,total,covered,auth,fisc in query(db,params,True):
                    buf = io.StringIO()
                    if code.startswith(('=','+','-','@')):
                        code="'"+code
                    areas=[f'{v:.8f}'.replace('.',',') for v in (total,covered,auth,fisc,max(0,total-covered))]
                    csv.writer(buf,delimiter=';').writerow([region,i+1,code,*areas])
                    yield buf.getvalue()
        return Response(stream_with_context(generate()),mimetype='text/csv',
                        headers={'Content-Disposition':f'attachment; filename=cruzamento-{uid}.csv'})
