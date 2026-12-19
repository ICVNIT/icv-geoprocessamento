/* Fundos externos são opcionais; nenhuma geometria ou atributo é enviado. */
const ICV_BASEMAPS = {
 satellite: {label:'Satélite', maxZoom:17, url:'https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}', credit:'Esri, Vantor, Earthstar Geographics, GIS User Community'},
 map: {label:'Mapa', maxZoom:20, apiKey:'', url:'https://{s}.basemaps.cartocdn.com/rastertiles/voyager/{z}/{x}/{y}{r}.png', credit:'© OpenStreetMap contributors · © CARTO'},
 labels: {label:'Nomes de lugares', maxZoom:17, url:'https://server.arcgisonline.com/ArcGIS/rest/services/Reference/World_Boundaries_and_Places/MapServer/tile/{z}/{y}/{x}', credit:'Esri, HERE, Garmin, OpenStreetMap contributors, GIS User Community'}
};
// O destaque reutiliza exatamente a amostra e a geometria do resultado.
function previewDisplayLayers(source){
 const result=source.find(l=>l.id==='result');
 const highlighted=(result?.features||[]).filter(f=>f.properties.reparada===true);
 return source.map(l=>l.id==='result'?{...l,label:'Resultado processado (prévia)'}:l.id==='repaired'?{
  ...l,label:'Destacar polígonos reparados',features:highlighted,displayed:highlighted.length,
  omitted:Math.max(0,l.total-highlighted.length),
  simplified:highlighted.filter(f=>f.properties.simplificacao_m>0).length
 }:l);
}
function previewGeometryLayers(layers){return layers.filter(l=>l.id!=='repaired')}
function previewHighlight(item,active){return item.layer==='result'&&active.has('repaired')&&item.feature.properties.reparada===true}
function previewRepairLines(g){
 if(!g)return [];
 if(g.type==='LineString')return [g.coordinates];
 if(g.type==='MultiLineString'||g.type==='Polygon')return g.coordinates;
 if(g.type==='MultiPolygon')return g.coordinates.flat();
 if(g.type==='GeometryCollection')return g.geometries.flatMap(previewRepairLines);
 return [];
}
async function openVisualPreview(p,r){
 let context=null;
 try{const response=await fetch('/static/brasil-contexto.geojson');if(response.ok)context=await response.json()}catch(error){/* A prévia permanece disponível sem o contexto. */}
 const contextLayer=context?{id:'brazil',label:'Brasil · estados IBGE 2024 (contexto)',features:context.features,total:context.features.length,displayed:context.features.length,omitted:0,simplified:context.features.length}:null;
 const dataLayer=id=>!['boundary','brazil'].includes(id);
 let dialog=document.getElementById('visual-preview');
 if(dialog)dialog.remove();
 dialog=document.createElement('dialog');dialog.id='visual-preview';
 const colors={brazil:'#8ca7a0',boundary:'#788c87',original:'#2563eb',excluded:'#d24d3e',result:'#138568',repaired:'#b77908'};
 const order=['boundary','original','excluded','result','repaired'];
 const displayLayers=previewDisplayLayers(p.map.layers);
 const layers=[contextLayer,...order.map(id=>displayLayers.find(l=>l.id===id))].filter(Boolean);
 const fmt=v=>Number(v).toLocaleString('pt-BR',{maximumFractionDigits:2});
 const stamp=new Date().toLocaleString('pt-BR');
 dialog.innerHTML=`<div class="pv-head"><div><small>ICV · PRÉVIA ESPACIAL</small><h2>${esc(sourceName(r))}</h2><p>${esc(month(r.month))} · ${esc(stamp)} · ${p.saved?'Versão salva · em homologação':'Não gravada / não homologada'}</p></div><button type="button" class="secondary" id="pv-close">Fechar prévia</button></div><div class="pv-metrics"><div><small>Polígonos</small><b>${n(p.before.polygons)} → ${n(p.summary.polygons)}</b></div><div><small>Área calculada (ha)</small><b>${areaLabel(p.before)} → ${areaLabel(p.summary)}</b></div><div><small>Registros separados</small><b>${n(p.exclusions_count)}</b></div><div><small>Operações de reparo</small><b>${n(p.repaired)}</b></div></div><div class="pv-grid"><section><div class="pv-toolbar"><label>Fundo<select id="pv-basemap"><option value="offline">Simples (offline)</option><option value="satellite">Satélite · Esri</option><option value="map">Mapa · CARTO</option></select></label><label><input id="pv-labels" type="checkbox"> Nomes de lugares (online)</label><button id="pv-fit">Enquadrar dados</button><button id="pv-state">Ver limite</button><button id="pv-brazil" ${context?'':'disabled'}>Ver Brasil</button><button id="pv-in" aria-label="Aproximar mapa">+</button><button id="pv-out" aria-label="Afastar mapa">−</button><button id="pv-image" class="primary">Baixar imagem PNG</button></div><div class="pv-canvas-wrap"><canvas id="pv-map" tabindex="0" aria-label="Mapa da prévia. Arraste para mover, use mais e menos para zoom ou selecione uma feição na lista de detalhes."></canvas><div class="pv-map-note">Arraste para mover · Role para zoom · Clique para consultar</div></div><p class="pv-caption" id="pv-position"></p><p class="pv-caption" id="pv-tiles-status" role="status"></p><p class="pv-caption">Fundos online consultam os provedores para a região visível. Não enviam arquivos ou atributos. Imagens têm datas e resolução variáveis; ampliar além do zoom 17 não aumenta o detalhe do satélite.</p><p class="pv-caption">${esc(p.map.note.replace('Mapa de diagnóstico offline, sem imagem de satélite.', 'Prévia vetorial com fundo opcional.'))}</p><p class="pv-caption">${context?'Contexto: limites estaduais IBGE 2024 simplificados, apenas para localização. Não altera o limite nem o processamento da base.':'Contexto do Brasil indisponível. Reaplique a atualização para incluir o mapa.'}</p>${!p.before.area_complete?'<p class="pv-caption">A área original está parcial: a diferença para a saída não representa, por si só, ganho ou perda de área.</p>':''}<p class="pv-caption">A imagem exportada inclui o enquadramento e as camadas visíveis. Ausências e amostragens são informadas na legenda.</p></section><aside class="pv-side"><h3>Camadas</h3>${p.saved?'<p>Amostra da versão salva. A numeração corresponde à saída processada.</p>':p.map.sampling==='paired_by_input_lineage'?'<p class="pv-caption"><b>Comparação vinculada:</b> original e resultado mostram os mesmos registros. Exclusões ficam na camada vermelha. A prévia continua parcial.</p>':''}${layers.map(l=>`<label class="pv-layer"><input type="checkbox" data-pv-layer="${l.id}" ${l.id==='original'?'':'checked'}><span style="background:${colors[l.id]}"></span><div>${esc(l.label)}<small>${n(l.displayed)} de ${n(l.total)} ${l.id==='repaired'?'polígonos reparados presentes na amostra do resultado':'feições exibidas'}${l.omitted?' · visualização parcial':''}${l.simplified?` · ${n(l.simplified)} simplificadas`:''}</small></div></label>`).join('')}<p class="pv-caption">O amarelo destaca polígonos já exibidos no resultado; não acrescenta registros. Os reparados têm prioridade sobre os demais registros na amostra. Desmarque o destaque para ver todos os exibidos em verde.</p>${p.map.repaired_omitted?`<p class="warning">${n(p.map.repaired_omitted)} reparados não puderam ser exibidos com seus originais devido aos limites de visualização ou à geometria. Consulte o relatório; o mapa não mostra todos os reparos.</p>`:''}<label>Consultar reparos<select id="pv-repair-picker"><option value="">Selecione um reparo</option>${(p.audit.repair_features||[]).map((e,i)=>`<option value="${i}">${esc(e.role)} · linha ${n(e.input_row)} · ${esc(e.reason||'Reparo')}</option>`).join('')}</select></label><h3>Consultar feições</h3><input id="pv-search" placeholder="Buscar código/processo da prévia" aria-label="Buscar código ou processo"><select id="pv-feature" aria-label="Feição para consultar"><option value="">Selecione uma feição</option></select><small id="pv-search-note"></small><div id="pv-detail" class="pv-detail">Clique em uma feição ou escolha na lista para ver campos técnicos. Nomes de detentores e CPF/CNPJ não são incluídos.</div></aside></div><details class="pv-audit" ${p.saved?"hidden":""}><summary>Etapas, exclusões e observações do processamento</summary><ul>${p.audit.stages.map(s=>`<li>${esc(s.role)} · ${esc(s.operation)}: ${n(s.records)} registros; ${n(s.removed)} separados.</li>`).join('')}</ul><p>Datas sem valor (NULL): ${esc(JSON.stringify(p.audit.date_blanks))}</p><p>Datas de ações posteriores à obtenção: ${n(p.future_dates_count||0)} substituídas por NULL; registros preservados.</p><p>Exclusões listadas: ${n(p.map.exclusions_shown)} de ${n(p.map.exclusions_total)}. Registros sem geometria não aparecem no mapa.</p><div class="table-wrap"><table><thead><tr><th>Entrada</th><th>Linha original (inicia em 0)</th><th>Motivo</th></tr></thead><tbody>${p.map.exclusions.map(e=>`<tr><td>${esc(e.role)}</td><td>${n(e.input_row)}</td><td>${esc(e.reason)}</td></tr>`).join('')}</tbody></table></div><ul>${p.audit.adaptations.map(x=>`<li>${esc(x)}</li>`).join('')}</ul></details>`;
 document.body.append(dialog);dialog.showModal();
 const q=s=>dialog.querySelector(s),canvas=q('#pv-map'),ctx=canvas.getContext('2d');
 const active=new Set(layers.filter(l=>l.id!=='original').map(l=>l.id));
 const merc=coord=>[coord[0]*Math.PI/180,Math.log(Math.tan(Math.PI/4+Math.max(-85,Math.min(85,coord[1]))*Math.PI/360))];
 const inverse=xy=>[xy[0]*180/Math.PI,(2*Math.atan(Math.exp(xy[1]))-Math.PI/2)*180/Math.PI];
 function polygons(g){if(g.type==='Polygon')return [g.coordinates];if(g.type==='MultiPolygon')return g.coordinates;if(g.type==='GeometryCollection')return g.geometries.flatMap(polygons);return []}
 const items=previewGeometryLayers(layers).flatMap(l=>l.features.map((f,i)=>{const rings=polygons(f.geometry).map(poly=>poly.map(ring=>ring.map(merc)));const points=(f.geometry.type==='Point'?[f.geometry.coordinates]:f.geometry.type==='MultiPoint'?f.geometry.coordinates:[]).map(merc);const pts=[...rings.flat(2),...points];return {key:l.id+':'+i,layer:l.id,feature:f,rings,points,bounds:pts.length?[Math.min(...pts.map(x=>x[0])),Math.min(...pts.map(x=>x[1])),Math.max(...pts.map(x=>x[0])),Math.max(...pts.map(x=>x[1]))]:null}})).filter(i=>i.bounds);
 let center=[0,0],scale=1,paths=[],selected=null,repairView=null,drag=null,moved=false;
 let basemap='offline',showLabels=false,closed=false,redraw=null,tileMissing=0,tileErrors=0;
 const tileCache=new Map();
 const credit=()=>[basemap==='offline'?'IBGE 2024 (contexto)':ICV_BASEMAPS[basemap].credit,showLabels?ICV_BASEMAPS.labels.credit:''].filter(Boolean).join(' | ');
 function requestDraw(){if(!closed&&!redraw)redraw=requestAnimationFrame(()=>{redraw=null;if(!closed)draw()})}
 function tiles(kind){
  const config=ICV_BASEMAPS[kind],z=Math.max(0,Math.min(config.maxZoom,Math.floor(Math.log2(scale*2*Math.PI/256))));
  const count=2**z,unit=2*Math.PI/count;
  const left=world([0,0])[0],right=world([canvas.width,0])[0],top=world([0,0])[1],bottom=world([0,canvas.height])[1];
  const x0=Math.max(0,Math.floor((left+Math.PI)/unit)),x1=Math.min(count-1,Math.floor((right+Math.PI)/unit));
  const y0=Math.max(0,Math.floor((Math.PI-top)/unit)),y1=Math.min(count-1,Math.floor((Math.PI-bottom)/unit));
  for(let x=x0;x<=x1;x++)for(let y=y0;y<=y1;y++){
   const key=`${kind}/${z}/${x}/${y}`;let tile=tileCache.get(key);
   if(!tile){
    if(tileCache.size>512){for(const [old,value] of tileCache){if(value.state!=='loading'){tileCache.delete(old);break}}}
    const img=new Image();tile={img,state:'loading'};tileCache.set(key,tile);
    img.crossOrigin='anonymous';img.referrerPolicy='no-referrer';
    img.onload=()=>{tile.state='ready';requestDraw()};img.onerror=()=>{tile.state='error';requestDraw()};
    img.src=config.url.replace('{s}','abcd'[(x+y)%4]).replace('{z}',z).replace('{x}',x).replace('{y}',y).replace('{r}','')+(config.apiKey?'?key='+encodeURIComponent(config.apiKey):'');
   }
   if(tile.state==='ready'){const xy=screen([-Math.PI+x*unit,Math.PI-y*unit]);ctx.drawImage(tile.img,xy[0],xy[1],unit*scale+.5,unit*scale+.5)}
   else if(tile.state==='error')tileErrors++;else tileMissing++;
  }
 }
 if(!ICV_BASEMAPS.map.apiKey){const option=q('#pv-basemap option[value="map"]');option.disabled=true;option.textContent='Mapa · CARTO (requer chave)'}
 q('#pv-basemap').onchange=()=>{basemap=q('#pv-basemap').value;draw()};
 q('#pv-labels').onchange=()=>{showLabels=q('#pv-labels').checked;draw()};
 function screen(pt){return [canvas.width/2+(pt[0]-center[0])*scale,canvas.height/2-(pt[1]-center[1])*scale]}
 function world(pt){return [center[0]+(pt[0]-canvas.width/2)/scale,center[1]-(pt[1]-canvas.height/2)/scale]}
 function fit(group){if(!group.length)group=items; if(!group.length){draw();return}const b=[Math.min(...group.map(i=>i.bounds[0])),Math.min(...group.map(i=>i.bounds[1])),Math.max(...group.map(i=>i.bounds[2])),Math.max(...group.map(i=>i.bounds[3]))];center=[(b[0]+b[2])/2,(b[1]+b[3])/2];scale=Math.min(canvas.width/Math.max(b[2]-b[0],1e-6),canvas.height/Math.max(b[3]-b[1],1e-6))*.84;draw()}
 function draw(){
 ctx.clearRect(0,0,canvas.width,canvas.height);ctx.fillStyle='#f0f6f3';ctx.fillRect(0,0,canvas.width,canvas.height);paths=[];tileMissing=0;tileErrors=0;
 if(basemap!=='offline')tiles(basemap);
 if(basemap==='offline'){
 ctx.strokeStyle='#d8e4df';ctx.fillStyle='#647e72';ctx.font='12px sans-serif';
 const ll=inverse(world([0,canvas.height])),ur=inverse(world([canvas.width,0]));
 const range=Math.max(ur[0]-ll[0],ur[1]-ll[1]);const step=[.001,.005,.01,.05,.1,.5,1,2,5,10,30,60].find(v=>range/v<14)||60;
 for(let lon=Math.ceil(ll[0]/step)*step;lon<=ur[0]&&lon<=180;lon+=step){const x=screen(merc([lon,0]))[0];ctx.beginPath();ctx.moveTo(x,0);ctx.lineTo(x,canvas.height);ctx.stroke();ctx.fillText(lon.toFixed(step<1?3:0)+'°',x+3,17)}
 for(let lat=Math.max(-85,Math.ceil(ll[1]/step)*step);lat<=ur[1]&&lat<=85;lat+=step){const y=screen(merc([0,lat]))[1];ctx.beginPath();ctx.moveTo(0,y);ctx.lineTo(canvas.width,y);ctx.stroke();ctx.fillText(lat.toFixed(step<1?3:0)+'°',6,y-4)}
 }
 for(const item of items){if(!active.has(item.layer)||(repairView?.map_shapes&&dataLayer(item.layer)))continue;const path=new Path2D();for(const poly of item.rings)for(const ring of poly){ring.forEach((pt,j)=>{const xy=screen(pt);if(j)path.lineTo(...xy);else path.moveTo(...xy)});path.closePath()}
 for(const point of item.points||[]){const xy=screen(point);path.moveTo(xy[0]+4,xy[1]);path.arc(xy[0],xy[1],4,0,Math.PI*2)}
 const itemColor=previewHighlight(item,active)?colors.repaired:colors[item.layer];
 ctx.fillStyle=itemColor+(item.layer==='brazil'?(item.feature.properties.uf===r.uf?'65':'25'):item.layer==='boundary'?'0a':'35');ctx.strokeStyle=itemColor;ctx.lineWidth=item.layer==='boundary'?1:1.5;if(basemap==='offline'||dataLayer(item.layer))ctx.fill(path,'evenodd');ctx.stroke(path);paths.push({path,item});
 if(item.layer==='brazil'&&basemap==='offline'){
  const xy=screen(merc(item.feature.properties.label));
  const width=(item.bounds[2]-item.bounds[0])*scale;
  if(width>25&&xy[0]>15&&xy[0]<canvas.width-15&&xy[1]>20&&xy[1]<canvas.height-10){
   ctx.save();ctx.font='bold 12px sans-serif';ctx.textAlign='center';ctx.strokeStyle='#fff';ctx.lineWidth=3;ctx.strokeText(item.feature.properties.uf,...xy);ctx.fillStyle='#47665c';ctx.fillText(item.feature.properties.uf,...xy);ctx.restore();
  }
 }
 }
 if(repairView){
  for(const [kind,color] of [['after','#e49600'],['before','#2563eb']]){
   if(!q('#repair-'+kind)?.checked||!repairView.map_shapes?.[kind])continue;
   ctx.beginPath();for(const ring of previewRepairLines(repairView.map_shapes[kind])){ring.forEach((coord,index)=>{const xy=screen(merc(coord));if(index)ctx.lineTo(...xy);else ctx.moveTo(...xy)})}
   ctx.strokeStyle=color;ctx.lineWidth=kind==='before'?2:4;ctx.setLineDash(kind==='before'?[6,4]:[]);ctx.stroke();ctx.setLineDash([]);
  }
  if(repairView.location){const xy=screen(merc(repairView.location));ctx.strokeStyle='#dc2626';ctx.lineWidth=2;ctx.beginPath();ctx.arc(...xy,8,0,2*Math.PI);ctx.moveTo(xy[0]-13,xy[1]);ctx.lineTo(xy[0]+13,xy[1]);ctx.moveTo(xy[0],xy[1]-13);ctx.lineTo(xy[0],xy[1]+13);ctx.stroke();}
 }
 if(showLabels)tiles('labels');
 const picked=paths.find(x=>x.item===selected);if(picked){ctx.strokeStyle='#111827';ctx.lineWidth=4;ctx.stroke(picked.path);ctx.strokeStyle='#ffe66a';ctx.lineWidth=2;ctx.stroke(picked.path)}
 ctx.fillStyle='#274d41';ctx.font='bold 14px sans-serif';ctx.fillText('N ↑',canvas.width-45,28);
 if(!items.length){ctx.font='18px sans-serif';ctx.fillText('Sem geometrias representáveis nesta prévia.',24,60)}
 const c=inverse(center);q('#pv-position').textContent=`Centro: ${c[1].toFixed(5)}°, ${c[0].toFixed(5)}° · ${basemap==='offline'?'Mapa simples':ICV_BASEMAPS[basemap].label} · Contagens e áreas acima não dependem do zoom.`;
 q('#pv-tiles-status').textContent=tileErrors?'Fundo incompleto: falha no serviço ou na conexão. Use Simples (offline) ou reabra a prévia para tentar novamente.':tileMissing?'Carregando fundo…':credit();
 q('#pv-image').disabled=Boolean(tileMissing||tileErrors);
 ctx.save();ctx.font='10px sans-serif';const lines=[basemap==='offline'?'IBGE 2024':ICV_BASEMAPS[basemap].credit,showLabels?ICV_BASEMAPS.labels.credit:''].filter(Boolean);ctx.fillStyle='#ffffffe8';ctx.fillRect(0,canvas.height-lines.length*15-5,canvas.width,lines.length*15+5);ctx.fillStyle='#243d33';lines.forEach((line,i)=>ctx.fillText(line,6,canvas.height-(lines.length-1-i)*15-5));ctx.restore();
 }
 function locate(item){repairView=null;selected=item;q('#pv-feature').value=item.key;const labels={entrada:'Entrada',linha_original:p.saved?'Linha do resultado (inicia em 0)':'Linha original (inicia em 0)',motivo:'Motivo da exclusão',reparada:'Polígono passou por reparo no processamento',src_cd_pro:'Processo',source_cod:'Código de saída',descriptio:'Descrição',author_dat:'Data de autorização',expira_dat:'Validade',embargo_dt:'Data do embargo',charged_at:'Data da autuação',infrac_dat:'Data da infração',aif_area:'Área calculada do auto (ha)',asv_area:'Área calculada (ha)',embarg_are:'Área calculada (ha)',simplificacao_m:'Simplificação para exibição (m)'};q('#pv-detail').innerHTML=`<b>${esc(layers.find(l=>l.id===item.layer).label)}</b><dl>${Object.entries(item.feature.properties).map(([k,v])=>`<dt>${esc(labels[k]||k)}</dt><dd>${esc(typeof v==='boolean'?(v?'Sim':'Não'):typeof v==='number'?fmt(v):v===''?'—':v)}</dd>`).join('')}</dl>`;
 const reports=(p.audit.repair_features||[]).filter(e=>e.role===item.feature.properties.entrada&&e.input_row===item.feature.properties.linha_original);
 if(reports.length){q('#pv-detail').insertAdjacentHTML('beforeend',`<h4>Diagnóstico dos reparos</h4>${reports.map((e,i)=>`<article class="review-card"><b>${esc(e.reason||'Reparo registrado em versão anterior')}</b><p>${esc(e.stage||'Etapa não informada')}</p>${e.before?`<table><tr><th></th><th>Antes</th><th>Depois</th></tr><tr><td>Válida</td><td>${e.before.valid?'Sim':'Não'}</td><td>${e.after.valid?'Sim':'Não'}</td></tr><tr><td>Tipo</td><td>${esc(e.before.type)}</td><td>${esc(e.after.type)}</td></tr><tr><td>Partes</td><td>${n(e.before.parts)}</td><td>${n(e.after.parts)}</td></tr><tr><td>Anéis</td><td>${n(e.before.rings)}</td><td>${n(e.after.rings)}</td></tr><tr><td>Área (ha)</td><td>${e.before.area_ha==null?'Não confiável':fmt(e.before.area_ha)}</td><td>${e.after.area_ha==null?'Indisponível':fmt(e.after.area_ha)}</td></tr></table><p>Diferença de área: ${e.area_delta_ha==null?'não calculada, pois a geometria original era inválida.':fmt(e.area_delta_ha)+' ha'}</p><p>${esc(e.map_note)}</p><button class="secondary" data-repair-detail="${i}" ${e.location||e.map_shapes?'':'disabled'}>${e.map_shapes?'Ver alteração no mapa':'Ver localização do defeito'}</button>`:'<p>Gere uma nova prévia para obter o diagnóstico detalhado.</p>'}</article>`).join('')}<div id="repair-controls" hidden><label><input type="checkbox" id="repair-before" checked> Antes — azul tracejado</label><label><input type="checkbox" id="repair-after" checked> Depois — amarelo</label><p>Alvo vermelho: localização informada pelo validador. Quando disponíveis, os contornos mostram somente esta operação. Sem detalhe geométrico, permanece a prévia simplificada; ela não comprova a alteração.</p><button class="secondary" id="repair-close">Voltar à prévia</button></div>`);
 q('#repair-before').onchange=draw;q('#repair-after').onchange=draw;q('#repair-close').onclick=()=>{repairView=null;q('#repair-controls').hidden=true;draw()};
 q('#pv-detail').querySelectorAll('[data-repair-detail]').forEach(button=>button.onclick=()=>{repairView=reports[Number(button.dataset.repairDetail)];q('#repair-controls').hidden=false;for(const kind of ['before','after']){q('#repair-'+kind).disabled=!repairView.map_shapes?.[kind];q('#repair-'+kind).checked=true;}if(!repairView.map_shapes)toast('Este diagnóstico contém apenas a localização. Gere nova prévia com a atualização para obter o detalhe local.',true);if(repairView.location){center=merc(repairView.location);scale=Math.min(canvas.width,canvas.height)*6378137*Math.cos(repairView.location[1]*Math.PI/180)/240;}else fit([item]);draw()});
 }
 draw()}
 function list(){const term=q('#pv-search').value.toLocaleLowerCase();const matches=items.filter(i=>active.has(i.layer)&&dataLayer(i.layer)&&JSON.stringify(i.feature.properties).toLocaleLowerCase().includes(term));q('#pv-feature').innerHTML='<option value="">Selecione uma feição</option>'+matches.slice(0,200).map(i=>`<option value="${i.key}">${esc(layers.find(l=>l.id===i.layer).label)} · ${esc(i.feature.properties.src_cd_pro||i.feature.properties.source_cod||'linha '+i.feature.properties.linha_original)}</option>`).join('');q('#pv-search-note').textContent=`${Math.min(200,matches.length)} de ${matches.length} feições da prévia na lista. Refine a busca para localizar outras.`}
 dialog.querySelectorAll('[data-pv-layer]').forEach(el=>el.onchange=()=>{el.checked?active.add(el.dataset.pvLayer):active.delete(el.dataset.pvLayer);if(el.dataset.pvLayer==='repaired'&&el.checked){active.add('result');q('[data-pv-layer="result"]').checked=true;}list();draw()});
 q('#pv-repair-picker').onchange=()=>{const v=q('#pv-repair-picker').value;if(v==='')return;const e=p.audit.repair_features[Number(v)];const item=items.find(i=>i.layer==='result'&&i.feature.properties.entrada===e.role&&i.feature.properties.linha_original===e.input_row)||items.find(i=>i.feature.properties.entrada===e.role&&i.feature.properties.linha_original===e.input_row);if(item){active.add(item.layer);q('[data-pv-layer="'+item.layer+'"]').checked=true;list();fit([item]);locate(item);}else toast('Este registro não está representado no mapa. Consulte o relatório de reparos da execução.',true)};
 q('#pv-search').oninput=list;q('#pv-feature').onchange=()=>{const item=items.find(i=>i.key===q('#pv-feature').value);if(item){fit([item]);locate(item)}};
 function zoom(factor,point=[canvas.width/2,canvas.height/2]){const before=world(point);scale=Math.max(20,Math.min(1e10,scale*factor));const after=world(point);center=[center[0]+before[0]-after[0],center[1]+before[1]-after[1]];draw()}
 const position=e=>{const b=canvas.getBoundingClientRect();return [(e.clientX-b.left)*canvas.width/b.width,(e.clientY-b.top)*canvas.height/b.height]};
 canvas.addEventListener('wheel',e=>{e.preventDefault();zoom(e.deltaY<0?1.2:1/1.2,position(e))},{passive:false});
 canvas.onpointerdown=e=>{drag=position(e);moved=false;canvas.setPointerCapture(e.pointerId)};
 canvas.onpointermove=e=>{if(!drag)return;const pt=position(e);if(Math.hypot(pt[0]-drag[0],pt[1]-drag[1])>2)moved=true;center[0]-=(pt[0]-drag[0])/scale;center[1]+=(pt[1]-drag[1])/scale;drag=pt;draw()};
 canvas.onpointerup=e=>{if(!moved){const pt=position(e);const found=[...paths].reverse().find(x=>dataLayer(x.item.layer)&&(ctx.isPointInPath(x.path,...pt,'evenodd')||ctx.isPointInStroke(x.path,...pt)));if(found)locate(found.item)}drag=null};canvas.onpointercancel=()=>drag=null;
 canvas.onkeydown=e=>{if(['+','=','-','ArrowLeft','ArrowRight','ArrowUp','ArrowDown','Home'].includes(e.key)){e.preventDefault();if(['+','='].includes(e.key))zoom(1.5);else if(e.key==='-')zoom(1/1.5);else if(e.key==='Home')fit(items.filter(i=>dataLayer(i.layer)));else{center[0]+=(e.key==='ArrowRight'?100:e.key==='ArrowLeft'?-100:0)/scale;center[1]+=(e.key==='ArrowUp'?100:e.key==='ArrowDown'?-100:0)/scale;draw()}}};
 q('#pv-in').onclick=()=>zoom(1.5);q('#pv-out').onclick=()=>zoom(1/1.5);q('#pv-fit').onclick=()=>fit(items.filter(i=>dataLayer(i.layer)));q('#pv-state').onclick=()=>fit(items.filter(i=>i.layer==='boundary'));
 q('#pv-brazil').onclick=()=>{active.add('brazil');const check=q('[data-pv-layer="brazil"]');if(check)check.checked=true;fit(items.filter(i=>i.layer==='brazil'));list()};
 q('#pv-image').onclick=()=>{if(tileMissing||tileErrors)return;const out=document.createElement('canvas');out.width=1800;out.height=1340;const c=out.getContext('2d');c.fillStyle='#fff';c.fillRect(0,0,out.width,out.height);c.fillStyle='#123f32';c.font='bold 30px sans-serif';c.fillText(('ICV · '+r.uf+' · '+r.source).slice(0,85),45,48);c.font='20px sans-serif';c.fillText(`PRÉVIA — NÃO GRAVADA / NÃO HOMOLOGADA · ${stamp}`,45,84);c.fillText(`Polígonos: ${n(p.before.polygons)} → ${n(p.summary.polygons)} | Área: ${areaLabel(p.before)} → ${areaLabel(p.summary)} ha | Separados: ${n(p.exclusions_count)}`,45,116);c.font='17px sans-serif';if(selected)c.fillText(('Selecionada: '+(selected.feature.properties.src_cd_pro||selected.feature.properties.source_cod||selected.feature.properties.linha_original)+' · '+layers.find(l=>l.id===selected.layer).label+' · '+(selected.feature.properties.motivo||'Consulte os detalhes no mapa interativo')).slice(0,165),45,146);const ratio=Math.min(1710/canvas.width,840/canvas.height);c.drawImage(canvas,45,175,canvas.width*ratio,canvas.height*ratio);c.font='19px sans-serif';let y=1045;for(const l of layers.filter(l=>active.has(l.id)&&(l.id!=='repaired'||active.has('result')))){c.fillStyle=colors[l.id];c.fillRect(45,y-14,18,18);c.fillStyle='#273d35';c.fillText(`${l.label}: ${l.displayed}/${l.total} exibidas · ${l.omitted} não exibidas · ${l.simplified} simplificadas`,80,y);y+=28}c.fillStyle='#555';c.font='16px sans-serif';c.fillText(credit(),45,1282);c.fillText('Fundo apenas visual. Imagens não são em tempo real. Métricas calculadas sobre os dados vetoriais completos.',45,1310);out.toBlob(blob=>{if(!blob)return;const url=URL.createObjectURL(blob),a=document.createElement('a');a.href=url;a.download=`ICV_previa_${r.uf}_${r.month||'sem_competencia'}.png`;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000)},'image/png')};
 const observer=new ResizeObserver(()=>{const b=canvas.getBoundingClientRect();const oldWidth=canvas.width,oldHeight=canvas.height;canvas.width=Math.round(b.width);canvas.height=Math.round(b.height);if(oldWidth&&oldHeight)scale*=Math.min(canvas.width/oldWidth,canvas.height/oldHeight);draw()});observer.observe(canvas);
 q('#pv-close').onclick=()=>dialog.close();dialog.onclose=()=>{closed=true;if(redraw)cancelAnimationFrame(redraw);for(const tile of tileCache.values()){tile.img.onload=null;tile.img.onerror=null}tileCache.clear();observer.disconnect();dialog.remove()};
 canvas.width=Math.round(canvas.getBoundingClientRect().width);canvas.height=Math.round(canvas.getBoundingClientRect().height);fit(items.filter(i=>dataLayer(i.layer)));list();
}
