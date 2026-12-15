/* Biblioteca: referências disponíveis não significam migração homologada. */
let scriptEntries=[], packageLayers=[], currentEngines=[];
const libraryStatuses={implemented:'Disponível para testes',pending:'Migração pendente',empty:'Script sem operações',unfinished:'Script não finalizado',out_of_scope:'Fora do escopo atual'};
async function loadScriptLibrary(){
 const data=await api('/api/script-library');scriptEntries=data.scripts;currentEngines=data.engines||[];setReceivedPackage(data.package);renderScriptLibrary();
}
function renderScriptLibrary(){
 const uf=$('#scripts-uf').value,theme=$('#scripts-theme').value,status=$('#scripts-status').value;
 $('#lib-script-total').textContent=scriptEntries.length+' referências';
 renderFlowCatalog();
 const rows=scriptEntries.filter(r=>(!uf||r.uf===uf)&&(!theme||r.theme===theme)&&(!status||r.status===status)&&(!$('#scripts-geometry').value||r.geometry===$('#scripts-geometry').value));
 $('#scripts-summary').textContent=`${rows.length} de ${scriptEntries.length} scripts recebidos · nenhum fluxo homologado nesta biblioteca.`;
 const groups=[...new Set(rows.map(r=>r.uf))];
 $('#script-cards').innerHTML=groups.map(scope=>`<details class="detail-section" ${uf?'open':''}><summary>${scope==='BRA'?'BRA — Federal':esc(scope)} · ${rows.filter(r=>r.uf===scope).length} scripts</summary>${rows.filter(r=>r.uf===scope).map(r=>`<article class="review-card"><b>${esc(r.name)}</b><p>${esc(r.theme)} · ${esc(r.geometry)} · <strong>${esc(libraryStatuses[r.status])}</strong></p><p>${esc(r.note)}</p>${r.workflow?`<small>Fluxo: ${esc(r.workflow)}. Importe a base correspondente em Bases e cargas.</small>`:''}<details><summary>Entradas e operações do script</summary><p>${esc(r.operations.join(', ')||'Sem operações')}</p><ul>${r.parameters.map(p=>`<li><b>${esc(p.name)}</b>: ${esc(p.reference)}</li>`).join('')}</ul><small>Referências originais do ModelBuilder; não são caminhos exigidos no seu computador.</small><p style="overflow-wrap:anywhere">SHA-256 da cópia: ${esc(r.sha256)}<br>SHA-256 do original: ${esc(r.original_sha256)}</p></details><a href="/api/script-library/${encodeURIComponent(r.id)}/download">Baixar referência como texto</a></article>`).join('')}</details>`).join('')||'<p>Nenhum script corresponde aos filtros.</p>';
}
function setReceivedPackage(data){packageLayers=data.layers||[];$('#package-name').textContent=data.name?`${data.name} · ${packageLayers.length} camadas encontradas`:'Nenhum pacote de bases adicionado neste acervo.';renderPackageLayers()}
function renderPackageLayers(){
 const query=$('#package-search').value.toLocaleLowerCase('pt-BR');
 const rows=packageLayers.filter(r=>r.location.join(' / ').toLocaleLowerCase('pt-BR').includes(query));
 $('#package-count').textContent=`${rows.length} camadas. Escolha uma para importar e validar. Pastas e nomes não confirmam a geometria nem a competência.`;
 $('#package-rows').innerHTML=rows.map(r=>`<tr><td><b>${esc(r.name)}</b><details><summary>Local no pacote</summary>${esc(r.location.join(' → '))}</details></td><td>${(r.size/1048576).toLocaleString('pt-BR',{maximumFractionDigits:1})} MB</td><td><button type="button" class="secondary package-import" data-layer="${esc(r.id)}">Importar esta base</button></td></tr>`).join('');
 $$('.package-import').forEach(b=>b.onclick=()=>{const row=packageLayers.find(r=>r.id===b.dataset.layer);$('#package-import-id').value=row.id;$('#package-import-name').textContent=row.location.join(' → ');$('#package-import-error').hidden=true;$('#package-import-dialog').showModal()});
}
for(const id of ['scripts-uf','scripts-theme','scripts-status','scripts-geometry'])$('#'+id).onchange=renderScriptLibrary;
$('#package-search').oninput=renderPackageLayers;
$('#package-upload-form').onsubmit=e=>{e.preventDefault();task('Copiando e catalogando o pacote no acervo…',async()=>{setReceivedPackage(await api('/api/received-package',new FormData(e.target)));e.target.reset();toast('Pacote preservado no acervo. Escolha a camada que deseja importar.');})};
$('#package-import-form').onsubmit=e=>{e.preventDefault();task('Importando e validando a base recebida…',async()=>{try{const body=Object.fromEntries(new FormData(e.target));const result=await treatImport(await api(`/api/received-package/${encodeURIComponent(body.id)}/import`,body),e.target);$('#package-import-dialog').close();e.target.reset();await refresh();openDetail(result.id);toast('Base importada. Confira a validação e o fluxo correspondente.');}catch(error){$('#package-import-error').textContent=error.message;$('#package-import-error').hidden=false;throw error}})};
const catalogSections=[
 ['ASVs','Autorizações (ASVs)','M5 20V5h14v14H5 M9 9h6 M9 13h3 M14 16l2 2 5-6'],
 ['Embargos','Embargos','M3 8l5-5h8l5 5v8l-5 5H8l-5-5Z M7 12h10'],
 ['Autos de infração','Autos de infração','M8 5H5v16h14V5h-3 M9 3h6v4H9Z M9 12h6 M9 16h4'],
 ['consolidacao','Consolidações nacionais','M2 7l10-5 10 5-10 5Z M2 12l10 5 10-5 M2 17l10 5 10-5'],
 ['integracao','Integração histórica','M3 12a9 9 0 1 0 3-6L3 9 M3 3v6h6 M12 7v6l4 2']
];
const libFold=s=>String(s||'').normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase();
// Os buffers preparados continuam associados à geometria de origem.
const libGeometry=w=>w.points||w.engine_flow==='br_autos_consolidar_pontos'?'Pontos':'Polígonos';
function flowDetail(w){
 const origin=w.theme==='Autos de infração'?'Migração de autos de infração · '+w.revision:'Biblioteca Python 0.3.1';
 const input=w.roles.filter(r=>!['limite','biomas'].includes(r.key)).map(r=>r.label+(r.optional?' (opcional)':'')).join(' · ');
 return `<details class="lib-flow"><summary><span>${esc(w.label)}</span><small class="${w.blocked?'lib-warn':''}">${w.blocked?'Pendente de regra':'Disponível para testes'}</small></summary>
 ${w.blocked?`<p class="warning">${esc(w.blocked)}</p>`:''}
 <dl><dt>Implementação</dt><dd>${esc(origin)}</dd><dt>Referência</dt><dd>${esc(w.script)}</dd>
 <dt>Entradas</dt><dd>${esc(input)}</dd><dt>Geometria</dt><dd>${libGeometry(w)==='Pontos'?(w.prepared?'Pontos · entrada em buffers de 60 m já preparados':'Pontos com buffer de 60 m'):'Polígonos'}</dd></dl>
 ${w.monthly===false?'<p>Fora da rotina mensal.</p>':''}</details>`;
}
function renderFlowCatalog(){
 const uf=$('#lib-uf').value,state=$('#lib-state').value,query=libFold($('#lib-query').value.trim());
 const area=$('#current-engines');
 const opened=new Set($$('#current-engines .lib-group[open]').map(g=>g.dataset.group));
 const all=currentEngines.filter(w=>w.engine);
 const matches=all.filter(w=>(!uf||w.uf===uf)&&(!state||(w.blocked?'blocked':'ready')===state)
  &&libFold([w.label,libGeometry(w),w.theme,w.script,w.engine_flow,w.uf==='BRA'?'Federal Brasil':'',catalogSections.find(([k])=>k===(w.stage_kind||w.theme))?.[1]].join(' ')).includes(query));
 const geometry=$('.lib-geos [aria-pressed="true"]').dataset.geo;
 for(const button of $$('.lib-geos button')){
   const type=button.dataset.geo;
   button.querySelector('span').textContent=matches.filter(w=>!type||libGeometry(w)===type).length;
 }
 const shown=matches.filter(w=>!geometry||libGeometry(w)===geometry);
 $('#lib-count').textContent=shown.length===all.length?all.length+' fluxos catalogados':shown.length+' de '+all.length+' fluxos';
 $('#lib-clear').hidden=!(uf||state||query||geometry);
 area.innerHTML=catalogSections.map(([key,title,path],i)=>{
  const items=shown.filter(w=>(w.stage_kind||w.theme)===key).sort((a,b)=>a.label.localeCompare(b.label,'pt-BR'));
  if(!items.length)return '';
  const pending=items.filter(w=>w.blocked).length;
  return `<details data-group="${i}" class="lib-group" ${opened.has(String(i))||query||state==='blocked'||uf?'open':''}>
  <summary><span class="lib-icon"><svg aria-hidden="true" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linejoin="round" stroke-linecap="round" stroke-width="1.7"><path d="${path}"/></svg></span>
  <b>${title}</b>${pending?`<small class="lib-warn">${pending} pendente</small>`:''}<span class="lib-number">${items.length} ${items.length===1?'fluxo':'fluxos'}</span></summary>
  ${['Polígonos','Pontos'].map(type=>{
    const flows=items.filter(w=>libGeometry(w)===type);
    return flows.length?`<div class="lib-subset"><h3>${type} · ${flows.length}</h3>${flows.map(flowDetail).join('')}</div>`:'';
  }).join('')}</details>`;
 }).join('')||'<p class="lib-empty">Nenhum fluxo encontrado. Tente outra busca ou limpe os filtros.</p>';
}
$('#lib-query').oninput=renderFlowCatalog;
$('#lib-state').onchange=$('#lib-uf').onchange=renderFlowCatalog;
function chooseGeometry(type){
 for(const b of $$('.lib-geos button'))b.setAttribute('aria-pressed',String(b.dataset.geo===type));
}
for(const b of $$('.lib-geos button'))b.onclick=()=>{chooseGeometry(b.dataset.geo);renderFlowCatalog()};
$('#lib-clear').onclick=()=>{
 chooseGeometry('');
 for(const id of ['lib-uf','lib-state','lib-query'])$('#'+id).value='';
 $$('.lib-group').forEach(g=>g.open=false);
 renderFlowCatalog();
};
$('#lib-bases').onclick=()=>navigate('bases');
function toggleGeography(show){
 $('#lib-boundaries').hidden=!show;
 $('#lib-show-geo').setAttribute('aria-expanded',String(show));
 if(show)$('#lib-boundaries').scrollIntoView({block:'start'});
 else $('#lib-show-geo').focus();
}
$('#lib-show-geo').onclick=()=>toggleGeography($('#lib-boundaries').hidden);
$('#lib-hide-geo').onclick=()=>toggleGeography(false);

loadScriptLibrary().catch(e=>toast(e.message,true));
