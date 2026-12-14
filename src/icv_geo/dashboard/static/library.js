/* Biblioteca: referências disponíveis não significam migração homologada. */
let scriptEntries=[], packageLayers=[], currentEngines=[];
const libraryStatuses={implemented:'Disponível para testes',pending:'Migração pendente',empty:'Script sem operações',unfinished:'Script não finalizado',out_of_scope:'Fora do escopo atual'};
async function loadScriptLibrary(){
 const data=await api('/api/script-library');scriptEntries=data.scripts;currentEngines=data.engines||[];setReceivedPackage(data.package);renderScriptLibrary();
}
function renderScriptLibrary(){
 const uf=$('#scripts-uf').value,theme=$('#scripts-theme').value,status=$('#scripts-status').value;
 const engines=currentEngines.filter(e=>e.engine&&(!uf||e.uf===uf)&&(!theme||(theme==='ASVs'?e.engine_flow.includes('asvs'):theme==='Embargos'?e.engine_flow.includes('embargos'):theme==='Autos de infração'?e.engine_flow.includes('autos'):false)));
 $('#current-engines').innerHTML=`<details class="detail-section" open><summary>Biblioteca Python 0.3.1 · ${engines.length} fluxos catalogados neste recorte</summary><p>Disponíveis em Bases e cargas → Processamento padrão da base. Regras recebidas do ICV; homologação por fonte pendente. As quatro consolidações e quatro integrações históricas de ASVs/embargos estão disponíveis nos fluxos BRA. Use resultados preparados, não bases brutas.</p>${engines.map(e=>`<p><b>${esc(e.label)}</b>${e.blocked?`<p class="warning">${esc(e.blocked)}</p>`:""}<br><small>${esc(e.script)}</small></p>`).join('')}</details>`;
 const rows=scriptEntries.filter(r=>(!uf||r.uf===uf)&&(!theme||r.theme===theme)&&(!status||r.status===status));
 $('#scripts-summary').textContent=`${rows.length} de ${scriptEntries.length} scripts recebidos · nenhum fluxo homologado nesta biblioteca.`;
 const groups=[...new Set(rows.map(r=>r.uf))];
 $('#script-cards').innerHTML=groups.map(scope=>`<details class="detail-section" ${uf?'open':''}><summary>${scope==='BRA'?'BRA — Federal':esc(scope)} · ${rows.filter(r=>r.uf===scope).length} scripts</summary>${rows.filter(r=>r.uf===scope).map(r=>`<article class="review-card"><b>${esc(r.name)}</b><p>${esc(r.theme)} · ${esc(r.geometry)} · <strong>${esc(libraryStatuses[r.status])}</strong></p><p>${esc(r.note)}</p>${r.workflow?`<small>Fluxo: ${esc(r.workflow)}. Importe a base correspondente em Bases e cargas.</small>`:''}<details><summary>Entradas e operações do script</summary><p>${esc(r.operations.join(', ')||'Sem operações')}</p><ul>${r.parameters.map(p=>`<li><b>${esc(p.name)}</b>: ${esc(p.reference)}</li>`).join('')}</ul><small>Referências originais do ModelBuilder; não são caminhos exigidos no seu computador.</small><p style="overflow-wrap:anywhere">SHA-256: ${esc(r.sha256)}</p></details><a href="/api/script-library/${encodeURIComponent(r.id)}/download">Baixar script original como texto</a></article>`).join('')}</details>`).join('')||'<p>Nenhum script corresponde aos filtros.</p>';
}
function setReceivedPackage(data){packageLayers=data.layers||[];$('#package-name').textContent=data.name?`${data.name} · ${packageLayers.length} camadas encontradas`:'Nenhum pacote de bases adicionado neste acervo.';renderPackageLayers()}
function renderPackageLayers(){
 const query=$('#package-search').value.toLocaleLowerCase('pt-BR');
 const rows=packageLayers.filter(r=>r.location.join(' / ').toLocaleLowerCase('pt-BR').includes(query));
 $('#package-count').textContent=`${rows.length} camadas. Escolha uma para importar e validar. Pastas e nomes não confirmam a geometria nem a competência.`;
 $('#package-rows').innerHTML=rows.map(r=>`<tr><td><b>${esc(r.name)}</b><details><summary>Local no pacote</summary>${esc(r.location.join(' → '))}</details></td><td>${(r.size/1048576).toLocaleString('pt-BR',{maximumFractionDigits:1})} MB</td><td><button type="button" class="secondary package-import" data-layer="${esc(r.id)}">Importar esta base</button></td></tr>`).join('');
 $$('.package-import').forEach(b=>b.onclick=()=>{const row=packageLayers.find(r=>r.id===b.dataset.layer);$('#package-import-id').value=row.id;$('#package-import-name').textContent=row.location.join(' → ');$('#package-import-error').hidden=true;$('#package-import-dialog').showModal()});
}
for(const id of ['scripts-uf','scripts-theme','scripts-status'])$('#'+id).onchange=renderScriptLibrary;
$('#package-search').oninput=renderPackageLayers;
$('#package-upload-form').onsubmit=e=>{e.preventDefault();task('Copiando e catalogando o pacote no acervo…',async()=>{setReceivedPackage(await api('/api/received-package',new FormData(e.target)));e.target.reset();toast('Pacote preservado no acervo. Escolha a camada que deseja importar.');})};
$('#package-import-form').onsubmit=e=>{e.preventDefault();task('Importando e validando a base recebida…',async()=>{try{const body=Object.fromEntries(new FormData(e.target));const result=await api(`/api/received-package/${encodeURIComponent(body.id)}/import`,body);$('#package-import-dialog').close();e.target.reset();await refresh();openDetail(result.id);toast('Base importada. Confira a validação e o fluxo correspondente.');}catch(error){$('#package-import-error').textContent=error.message;$('#package-import-error').hidden=false;throw error}})};
loadScriptLibrary().catch(e=>toast(e.message,true));
