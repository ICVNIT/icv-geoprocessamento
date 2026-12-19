const $=s=>document.querySelector(s), $$=s=>Array.from(document.querySelectorAll(s));
const token=$('meta[name="icv-token"]').content;
let boundaryLibrary=[], loads=[], view='overview', selected=null, dbConfigured=false;
const n=v=>v==null?'—':Number(v).toLocaleString('pt-BR',{maximumFractionDigits:0});
const a=v=>v==null?'—':Number(v).toLocaleString('pt-BR',{maximumFractionDigits:2});
const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const month=v=>v?`${v.slice(5)}/${v.slice(0,4)}`:'Não informada';
const date=v=>new Date(v).toLocaleString('pt-BR');
const latest=r=>r.versions.at(-1)?.summary;
const inputSummary=r=>r.versions.at(-1)?.workflow?r.versions.at(-1).before:r.original;
let toastTimer;
function hideOverlay(el){if(el.hidePopover&&el.matches(':popover-open'))el.hidePopover();el.hidden=true}
function showOverlay(el){
 const host=$$('dialog[open]').at(-1)||document.body;
 hideOverlay(el);
 host.append(el);
 if(el.showPopover)el.setAttribute('popover','manual');
 el.hidden=false;
 if(el.showPopover)el.showPopover();
}
function toast(message,error=false){
 const el=$('#toast');clearTimeout(toastTimer);el.replaceChildren();
 const messageEl=document.createElement('span');messageEl.textContent=message;
 const close=document.createElement('button');close.type='button';close.className='toast-close';close.textContent='×';close.setAttribute('aria-label','Fechar mensagem');close.onclick=()=>hideOverlay(el);
 el.append(messageEl,close);el.className=error?'error':'';el.setAttribute('role',error?'alert':'status');el.setAttribute('aria-atomic','true');
 showOverlay(el);
 if(!error)toastTimer=setTimeout(()=>hideOverlay(el),9000);
}
async function api(url,body){
 const background=body!==undefined&&url==='/api/crossings'||body!==undefined&&/\/workflow-(preview|run)$/.test(url);
 if(background)body={...body,background:true};
 const opts=body===undefined?{}:{method:'POST',headers:{'X-ICV-Token':token},body:body instanceof FormData?body:JSON.stringify(body)};
 if(body!==undefined&&!(body instanceof FormData))opts.headers['Content-Type']='application/json';
 const res=await fetch(url,opts);const data=await res.json();if(!res.ok)throw Error(data.error||'Falha na operação');
 return background&&data.job_id?await watchJob(data.job_id):data;
}
function progressView(data){
 const bar=$('#busy-progress'),counter=$('#busy-counter');
 $('#busy-stage').textContent=data.stage||'Aguardando atualização da etapa…';
 if(data.total>0&&Number.isFinite(data.current)){bar.max=data.total;bar.value=data.current;counter.textContent=`${n(data.current)} de ${n(data.total)} itens nesta etapa (${Math.floor(100*data.current/data.total)}%)`;}else{bar.removeAttribute('value');counter.textContent='Esta operação não informa percentual.';}
 $('#busy-status').textContent=data.seconds_since_update>30?`Aplicação respondendo. A etapa está há ${n(data.seconds_since_update)} s sem nova atualização; isso não confirma uma parada.`:'Atualização recebida da aplicação.';
}
async function watchJob(id){
 let failures=0;
 while(true){
  let response,data;
  try{response=await fetch(`/api/jobs/${id}`,{headers:{'X-ICV-Token':token},signal:AbortSignal.timeout(15000)});data=await response.json();}
  catch(error){failures++;$('#busy-status').textContent='Sem resposta da aplicação. Tentando restabelecer o acompanhamento; não inicie outra execução.';if(failures>=5)throw Error('Não foi possível acompanhar a execução. Ela pode continuar em andamento. Confira as versões salvas antes de tentar novamente.');await new Promise(resolve=>setTimeout(resolve,1500));continue;}
  if(!response.ok)throw Error(data.error||'Acompanhamento indisponível. Confira as versões salvas.');
  failures=0;progressView(data);
  if(data.status==='failed')throw Error(data.error);
  if(data.status==='complete'){
   const result=await fetch(`/api/jobs/${id}?result=1`,{headers:{'X-ICV-Token':token},signal:AbortSignal.timeout(30000)}).catch(()=>{throw Error('A execução terminou, mas não foi possível receber o resultado. Confira as versões salvas antes de executar novamente.');});const completed=await result.json();if(!result.ok)throw Error(completed.error||'Resultado indisponível. Confira as versões salvas.');return completed.result;
  }
  await new Promise(resolve=>setTimeout(resolve,750));
 }
}
async function task(label,fn){
 hideOverlay($('#toast'));$('#busy-label').textContent=label;$('#busy-stage').textContent='Iniciando…';$('#busy-counter').textContent='';$('#busy-status').textContent='';$('#busy-progress').removeAttribute('value');
 const started=Date.now();const tick=()=>{$('#busy-elapsed').textContent=`Tempo decorrido: ${Math.floor((Date.now()-started)/60000)} min ${Math.floor((Date.now()-started)/1000)%60} s`;};tick();const timer=setInterval(tick,1000);showOverlay($('#busy'));
 try{await fn()}catch(e){toast(e.message,true)}finally{clearInterval(timer);hideOverlay($('#busy'))}
}
async function refresh(){const data=await api('/api/loads');if(!workflowSpecs.length)workflowSpecs=(await api('/api/workflows')).workflows;loads=data.loads;boundaryLibrary=data.library||[];renderBoundaryLibrary();dbConfigured=data.database_configured;fillFilters();render();if(view==="crossings")window.openCrossings()}
function fillFilters(){for(const [selector,values,first,format] of [['#month-filter',[...new Set(loads.map(r=>r.month||'unknown'))].sort().reverse(),'Todas as competências',v=>v==='unknown'?'Não informada':month(v)],['#source-filter',[...new Set(loads.map(r=>r.source))].sort(),'Todas as fontes',v=>v]]){const el=$(selector),old=el.value;el.innerHTML=`<option value="">${first}</option>`+values.map(v=>`<option value="${esc(v)}">${esc(format(v))}</option>`).join('');el.value=old;}$('#source-options').innerHTML=[...new Set([...loads.map(r=>r.source),...workflowSpecs.map(w=>w.label)])].map(v=>`<option value="${esc(v)}"></option>`).join('')}
function filtered(){
 if(view==='history')return loads;
 return loads.filter(r=>(!$('#uf-filter').value||r.uf===$('#uf-filter').value)&&(!$('#source-filter').value||r.source===$('#source-filter').value)&&(!$('#month-filter').value||(r.month||'unknown')===$('#month-filter').value))}
function uniqueCurrent(rows){const map=new Map();for(const r of [...rows].sort((a,b)=>a.created.localeCompare(b.created))){if(r.stage==='original'||r.routine_flow)map.set(`${r.uf}:${r.source}:${r.month}`,r)}return [...map.values()]}
function total(rows,field,processed=false){let count=0,sum=0;for(const r of rows){const s=processed?latest(r):inputSummary(r);if(s&&s[field]!=null){sum+=s[field];count++}}return count?sum:null}
function pill(r){let status=r.validation_state&&r.validation_state!=='Validada'?r.validation_state:r.status;if(!r.error&&(r.diff.added.length||r.diff.removed.length||r.diff.changed.length))status='Campos alterados';return `<span class="pill ${status.includes('Falha')?'error':status==='Reparada'?'fixed':status==='Reparável'||status==='Revisar'||status==='Campos alterados'?'warn':''}">${esc(status)}</span>`}
function issues(r){if(['Reparada','Validada'].includes(r.validation_state))return [];const d=r.diff;return [...(r.validation_error?[r.validation_error]:[]),...(r.error?[r.error]:[]),...(r.original?.warnings||[]),...(d.added.length?[`Campos adicionados: ${d.added.join(', ')}`]:[]),...(d.removed.length?[`Campos ausentes: ${d.removed.join(', ')}`]:[]),...(d.changed.length?[`Tipos alterados: ${d.changed.map(x=>x.field).join(', ')}`]:[]),...((r.status==='Revisar'||r.status==='Falha de leitura')&&!r.error&&!r.original?.warnings?.length?['Entrada requer revisão.']:[])]}
function areaLabel(s){return `${a(s?.area_ha)}${s&& !s.area_complete?' (parcial / indisponível)':''}`}
function sourceName(r){
 const label=String(r.source);
 return label.startsWith(r.uf+' · ')?label:r.uf+' · '+label;
}
function detailButton(r,label='Abrir detalhes'){return `<button class="row-action" data-id="${esc(r.id)}">${label} ↗</button>`}
function executions(){return filtered().flatMap(r=>r.versions.map(v=>({r,v}))).sort((a,b)=>b.v.created.localeCompare(a.v.created))}
function render(){
 $('.filters').hidden=!loads.length||['settings','history','library','crossings'].includes(view);
 const all=filtered();
 const query=$('#base-search').value.trim().toLocaleLowerCase('pt-BR');
 const visible=all.filter(r=>[r.source,r.filename,r.uf].some(v=>String(v).toLocaleLowerCase('pt-BR').includes(query)));
 const hasFilters=$$('.filters select').some(x=>x.value);
 $('#reset-filters').hidden=!hasFilters&&!(view==='bases'&&query);
 $('#welcome').hidden=!!loads.length;
 $('#stats').hidden=!loads.length;
 $('#overview-actions').closest('section').hidden=!loads.length;
 $('#recent-loads').closest('section').hidden=!loads.length;
 $('#export-csv').disabled=!visible.length;
 $('#export-csv').title='Baixa a lista de cargas exibidas.';
 $('#export-csv').textContent='Baixar lista (CSV)';
 const pending=all.filter(r=>issues(r).length), prepared=all.filter(r=>r.versions.length);
 const summaries=[['Cargas recebidas',n(all.length),'Arquivos preservados no acervo'],['Entradas para revisar',n(pending.length),'Alertas da entrada ou mudanças de campos'],['Cargas com preparação',n(prepared.length),'Cópias técnicas disponíveis'],['Sem competência',n(all.filter(r=>!r.month).length),'Aguardando mês de referência']];
 $('#stats').innerHTML=summaries.map(s=>`<article class="stat"><div class="stat-label">${s[0]}</div><div class="stat-value">${s[1]}</div><small>${s[2]}</small></article>`).join('');
 $('#overview-actions').innerHTML=[['validation','Revisar entradas',`${pending.length} cargas com alertas`],['bases','Organizar as cargas','Defina competências e consulte versões'],['reports','Consultar resultados',`${all.reduce((n,r)=>n+r.versions.length,0)} preparações registradas`]].map(([target,title,subtitle])=>`<button class="action-card" data-go="${target}"><b>${title} →</b><span>${subtitle}</span></button>`).join('');
 $('#recent-loads').innerHTML=[...all].sort((a,b)=>b.created.localeCompare(a.created)).slice(0,5).map(r=>`<div class="list-entry"><div><b>${esc(sourceName(r))}</b><p>${esc(r.filename)} · ${date(r.created)}</p></div>${pill(r)}${detailButton(r)}</div>`).join('')||'<p class="empty-state">Nenhuma carga corresponde aos filtros. Clique em Limpar filtros para voltar ao acervo.</p>';
 $('#rows').innerHTML=visible.map(r=>`<tr><td><div class="base-name">${esc(sourceName(r))}</div><div class="file-name">${esc(r.filename)}</div>${r.stage!=='original'?`<span class="pill">${r.routine_flow?'Rotina mensal':r.stage==='reference'?'Referência':'Intermediária recebida'}</span>`:''}</td><td>${month(r.month)}</td><td>${date(r.created)}</td><td>${n(r.versions.length)}</td><td>${pill(r)}</td><td>${detailButton(r,'Gerenciar')}</td></tr>`).join('');
 $('#count-label').textContent=query?visible.length+' de '+all.length+' cargas':all.length+' cargas';
 $('#empty').hidden=!!visible.length;
 $('#empty').textContent=loads.length?'Nenhuma base encontrada. Limpe os filtros ou altere a busca.':'Use Importar base ou Importar em lote para começar.';
 $('#validation-list').innerHTML=pending.map(r=>`<article class="review-card"><div class="section-heading"><div><h3>${esc(sourceName(r))}</h3><p>${esc(r.filename)} · ${month(r.month)}</p></div>${pill(r)}</div><ul>${issues(r).map(x=>`<li>${esc(x)}</li>`).join('')}</ul>${detailButton(r,'Revisar entrada')}</article>`).join('')||'<div class="empty-state">'+(all.length?'Nenhum alerta nas entradas selecionadas.':loads.length?'Nenhuma carga corresponde aos filtros.':'Importe uma base para conferir os alertas.')+'</div>';
 renderReview(all,pending);
 const options=[...new Set(all.filter(r=>r.stage==='original'||r.routine_flow).map(r=>JSON.stringify([r.uf,r.source])))].sort(), old=$('#history-source').value;
 $('#history-source').innerHTML='<option value="">Selecione uma base</option>'+options.map(k=>`<option value="${esc(k)}">${esc(sourceName({uf:JSON.parse(k)[0],source:JSON.parse(k)[1]}))}</option>`).join('');
 $('#history-source').value=options.includes(old)?old:options.length===1?options[0]:'';
 $('#history-source').disabled=!options.length;
 renderHistory();
 const runs=executions();$('#report-rows').innerHTML=runs.map(({r,v})=>`<tr><td><b>${esc(sourceName(r))}</b><div>${month(r.month)} · ${date(v.created)}</div><details><summary>Identificação</summary><small>${esc(v.kind)}<br>${esc(v.id)}</small></details></td><td>${n(v.before.polygons)} → ${n(v.summary.polygons)}</td><td>${areaLabel(v.before)} → ${areaLabel(v.summary)}</td><td>${n(v.repaired)}</td><td><a href="/api/loads/${encodeURIComponent(r.id)}/output/${encodeURIComponent(v.id)}">Baixar GeoPackage</a><br>${detailButton(r,'Abrir base')}${workflowArtifacts(r,v)}</td></tr>`).join('');
 $('#report-empty').textContent=runs.length?'':'Nenhuma preparação executada neste recorte. Os relatórios das entradas estão disponíveis abaixo.';$('#report-empty').hidden=!!runs.length;$('#export-executions').disabled=!runs.length;
 $('#inspection-reports').innerHTML=all.map(r=>`<div class="list-entry"><span>${esc(sourceName(r))} · ${esc(r.filename)}</span><a href="/api/loads/${encodeURIComponent(r.id)}/report">Relatório JSON da base e suas versões</a></div>`).join('')||'<p>Nenhuma entrada disponível.</p>';
 $$('[data-id]').forEach(b=>b.onclick=()=>openDetail(b.dataset.id));$$('[data-go]').forEach(b=>b.onclick=()=>navigate(b.dataset.go));
 if($('#db-state').dataset.active!==String(dbConfigured)){
 $('#db-state').dataset.active=String(dbConfigured);
 $('#db-state').textContent=dbConfigured?'Conexão ativa para as próximas gravações.':'Nenhuma conexão ativa. Preencha os dados e clique em Testar e salvar conexão.';}
}
function renderHistory(){
 const key=$('#history-source').value;
 $('#history-view .legend').hidden=!key;
 if(!key){$('#charts').innerHTML='<div class="empty-state">'+(loads.some(r=>r.stage==='original'||r.routine_flow)?'Escolha uma base acima para comparar os meses.':'Importe uma base e informe o mês de referência para começar.')+'</div>';$('#history-table').innerHTML='';$('#history-note').textContent='';return}
 const [uf,source]=JSON.parse(key),rows=uniqueCurrent(filtered().filter(r=>r.uf===uf&&r.source===source));renderCharts(rows);
 const known=rows.filter(r=>r.month).sort((a,b)=>a.month.localeCompare(b.month));
 $('#history-table').innerHTML=known.length?'<table><thead><tr><th>MÊS</th><th>POLÍGONOS DE ENTRADA</th><th>ÁREA DE ENTRADA (ha)</th><th>POLÍGONOS PREPARADOS</th><th>ÁREA PREPARADA (ha)</th><th></th></tr></thead><tbody>'+known.map(r=>`<tr><td>${month(r.month)}</td><td>${n(inputSummary(r)?.polygons)}</td><td>${areaLabel(inputSummary(r))}</td><td>${n(latest(r)?.polygons)}</td><td>${areaLabel(latest(r))}</td><td>${detailButton(r)}</td></tr>`).join('')+'</tbody></table>':'';
 $('#history-note').textContent=`${rows.filter(r=>!r.month).length} entrada(s) sem competência. Última carga original por mês; última execução de cada carga. Fluxos consolidados comparam a soma das entradas dessa execução com a saída; confira as fontes no relatório. ${known.length<2?'São necessários pelo menos dois meses para comparar a evolução. ':''}Áreas parciais estão identificadas na tabela. Alterações no conteúdo da fonte também podem explicar diferenças.`;
 $$('#history-table [data-id]').forEach(b=>b.onclick=()=>openDetail(b.dataset.id));
}
$('#history-source').onchange=renderHistory;
$('#export-executions').onclick=()=>{const rows=[['Estado','Fonte','Competência','Execução','Data','Polígonos antes','Polígonos depois','Área antes ha','Área depois ha','Área antes completa','Área depois completa','Reparadas'],...executions().map(({r,v})=>[r.uf,r.source,r.month||'',v.id,v.created,v.before.polygons,v.summary.polygons,v.before.area_ha,v.summary.area_ha,v.before.area_complete,v.summary.area_complete,v.repaired])];const csv=rows.map(row=>row.map(value=>{let text=String(value??'');if(/^[=+@\-\t\r]/.test(text))text="'"+text;return '"'+text.replaceAll('"','""')+'"'}).join(';')).join('\r\n');const url=URL.createObjectURL(new Blob(['\ufeff'+csv],{type:'text/csv;charset=utf-8'}));const link=document.createElement('a');link.href=url;link.download='icv_execucoes.csv';link.click();setTimeout(()=>URL.revokeObjectURL(url),1000)};
function renderCharts(rows){const known=rows.filter(r=>r.month),unknown=rows.filter(r=>!r.month);const months=[...new Set(known.map(r=>r.month))].sort();if(!months.length){$('#charts').innerHTML='<div class="empty-chart"><span class="placeholder-chart">▥</span><div><strong>Histórico pronto para receber as competências</strong><p>O acervo disponível não foi distribuído em meses presumidos. Informe a competência de cada carga nos detalhes para iniciar a comparação mensal.</p></div></div>'}else{const groups=months.map(m=>({m,rows:known.filter(r=>r.month===m)}));$('#charts').innerHTML='<div class="chart-grid">'+[['polygons','Quantidade de feições'],['area_ha','Área total (ha)']].map(([key,title])=>{const values=groups.map(g=>({m:g.m,x:total(g.rows,key),y:total(g.rows,key,true)}));const max=Math.max(...values.flatMap(v=>[v.x||0,v.y||0]),1);return `<div class="chart-box"><h3>${title}</h3><div class="bars">${values.map(v=>`<div class="bar-group">${[['original',v.x],['processed',v.y]].map(([type,val])=>val==null?'':`<div class="bar ${type}" style="height:${Math.max(1,(val/max)*100)}px"><span class="bar-val">${n(val)}</span></div>`).join('')}<span class="month">${month(v.m)}</span></div>`).join('')}</div></div>`}).join('')+'</div>'}$('#history-note').textContent=`${unknown.length} entrada(s) sem competência confirmada. Intermediárias recebidas não entram nos totais. Valores preparados podem cobrir apenas parte das fontes; compare cada base no relatório. Áreas podem ser parciais. Bases diferentes entre meses não representam, por si só, aumento ou redução real.`}
const views={crossings:['Cruzamentos','MapBiomas Alerta · Desmatamento, autorizações e fiscalização'],overview:['Acompanhamento das bases','Importe uma base ou reúna vários arquivos do mesmo mês em um lote.'],bases:['Bases e cargas','Abra uma carga para validar, processar ou enviar o resultado ao banco.'],validation:['Validação das entradas','Revise problemas e mudanças antes de preparar os dados.'],history:['Histórico mensal','Compare as entradas e preparações por competência.'],reports:['Relatórios por base','Consulte contagens, áreas, critérios e histórico de cada execução.'],library:['Biblioteca de processamento','Consulte os fluxos por categoria e as referências usadas em cada etapa.'],settings:['Configurações','Ambiente local e critérios de cálculo utilizados.']};
let updateTimer;
async function checkDesktop(manual=false){
 clearTimeout(updateTimer);
 const button=$('#check-update');
 button.disabled=true;
 try{
   const info=await api('/api/desktop-updates',manual?{}:undefined);
   $('#desktop-updates').hidden=false;
   $('#installed-version').textContent='Aplicativo Windows · v'+info.version;
   $('#update-status').textContent=info.message;
   button.disabled=info.running;
   if(info.running&&view==='settings')updateTimer=setTimeout(()=>checkDesktop(),1000);
 }catch{
   button.disabled=false;
   $('#update-status').textContent='Não foi possível consultar a atualização.';
 }
}
$('#check-update').onclick=()=>checkDesktop(true);
function navigate(target){view=target;
 if(view==='settings')checkDesktop();
 else clearTimeout(updateTimer);
 window.scrollTo({top:0,behavior:'instant'});
 document.querySelector('main > .notice').hidden=view!=='overview';
 for(const b of $$('nav button')){if(b.dataset.view===view)b.setAttribute('aria-current','page');else b.removeAttribute('aria-current')}
 document.title=views[view][0]+' · ICV';if(view==='crossings')window.openCrossings();$$('nav button').forEach(x=>x.classList.toggle('active',x.dataset.view===view));$('#page-title').textContent=views[view][0];$('#page-description').textContent=views[view][1];for(const [name,id] of Object.entries({crossings:'crossings-view',overview:'overview',bases:'data-view',validation:'validation-view',history:'history-view',reports:'reports-view',library:'library-view',settings:'settings-view'}))$('#'+id).hidden=view!==name;$('.filters').hidden=['settings','library','crossings','history'].includes(view);$('#export-csv').hidden=view!=='bases';$('#monthly-open').hidden=$('#batch-open').hidden=$('#new-load').hidden=!['overview','bases'].includes(view);render();window.scrollTo({top:0,behavior:'instant'})}
$$('nav button').forEach(b=>b.onclick=()=>navigate(b.dataset.view));
$('#export-csv').hidden=true;
$('#base-search').oninput=render;
$('#reset-filters').onclick=()=>{
 for(const field of $$('.filters select'))field.value='';
 if(view==='bases')$('#base-search').value='';
 render();
};
$('#lib-batch').onclick=()=>$('#batch-open').click();
$$('.filters select').forEach(x=>x.onchange=render);
$('#new-load').onclick=()=>{$('#import-error').hidden=true;$('#upload-dialog').showModal()};$$('.close').forEach(b=>b.onclick=()=>b.closest('dialog').close());
$('#upload-form').onsubmit=e=>{e.preventDefault();task('Importando e validando a camada…',async()=>{let r;try{r=await treatImport(await api('/api/upload',new FormData(e.target)),e.target)}catch(error){$('#import-error').textContent=error.message;$('#import-error').hidden=false;$('#import-error').scrollIntoView({block:'nearest'});throw error}$('#upload-dialog').close();e.target.reset();$('#upload-dialog details').open=false;$('#import-advanced-state').textContent='';$('#import-error').hidden=true;await refresh();if(view!=='crossings')openDetail(r.id);toast(r.validation_error||'Carga registrada · '+r.validation_state,!!r.validation_error);})};
$('#export-csv').onclick=()=>{const q=new URLSearchParams({month:$('#month-filter').value,uf:$('#uf-filter').value,source:$('#source-filter').value,search:$('#base-search').value});location.href='/api/report.csv?'+q};
function connectionForm(){return Object.fromEntries(new FormData($('#connection-form')).entries())}
async function loadConnection(){const data=await api('/api/db-settings');for(const [key,value] of Object.entries(data.profile)){const field=$('#connection-'+key);if(field)field.value=value}dbConfigured=data.configured;$('#db-forget').hidden=!data.password_saved;render();$('#connection-password').placeholder=data.password_saved?'Senha salva — deixe vazio para manter':'Digite a senha do banco';if(data.warning)$('#db-state').textContent=data.warning;else if(data.password_saved)$('#db-state').textContent='Conexão restaurada com senha protegida. Pronta para as próximas gravações.'}
$('#db-check').onclick=()=>{if(!$('#connection-form').reportValidity())return;task('Testando os dados preenchidos…',async()=>{const r=await api('/api/db-check',connectionForm());toast(r.message+' Para usar esta conexão, clique em Testar e salvar conexão.');$('#db-state').textContent=r.message+' Dados testados, ainda não aplicados.'})};
$('#connection-form').onsubmit=e=>{e.preventDefault();task('Testando e aplicando conexão…',async()=>{const r=await api('/api/db-settings',connectionForm());$('#connection-password').value='';$('#connection-password').placeholder='Senha salva — deixe vazio para manter';dbConfigured=true;$('#db-forget').hidden=false;render();$('#db-state').textContent=r.message;toast(r.message)})};

function openDetail(id){selected=id;const r=loads.find(x=>x.id===id),o=r.original;$('#detail-title').textContent=r.source;$('#detail-eyebrow').textContent=`${r.uf} · ${r.filename}`;const changes=r.diff;const schema=o?.schema||{};$('#detail-content').innerHTML=`${pill(r)} ${reviewNote(r)}<a class="download-link" href="/api/loads/${id}/report">↓ Relatório JSON</a><p class="muted" style="margin-top:12px">${esc(r.note||'Entrada preservada; sem alteração do arquivo original.')}</p>${r.error?`<div class="warning">${esc(r.error)}</div>`:''}<div class="metrics"><div class="metric"><b>${n(o?.records)}</b><span>${r.routine_flow?'Registros da saída':'Registros de entrada'}</span></div><div class="metric"><b>${n(o?.polygons)}</b><span>Feições poligonais</span></div><div class="metric"><b>${a(o?.area_ha)}</b><span>Hectares ${o?.area_complete?'calculados':'parciais / indisponíveis'}</span></div></div><div class="detail-section"><h3>Competência da carga</h3><div class="two-col"><label>Mês de referência<input type="month" id="record-month" value="${esc(r.month||'')}"></label><div><button class="secondary" id="save-month">Salvar competência</button></div></div><p>Informe a competência da fonte, não a data em que o arquivo foi importado.</p></div><details class="detail-section technical-details" ${o?.warnings?.length&&r.validation_state!=='Reparada'?'open':''}><summary>Validação da entrada${r.validation_state==='Reparada'?' — alertas do original':o?.warnings?.length?' — atenção necessária':' — ver detalhes'}</summary>${o?.text_encoding?`<p><b>Textos: ${esc(o.text_encoding.source_encoding)} → UTF-8.</b> ${esc(o.text_encoding.decision)} ${n(o.text_encoding.damaged_cells)} campos/textos com trechos ilegíveis.</p>`:''}<ul class="checks"><li>CRS: <b>${esc(o?.crs||'Não identificado')}</b></li><li>Geometrias inválidas: <b>${n(o?.invalid)}</b> · ausentes/vazias: <b>${n(o?.null_empty)}</b></li><li>Tipos: ${esc(Object.entries(o?.geometry_types||{}).map(([k,v])=>`${k}: ${n(v)}`).join(' · '))}</li></ul>${(o?.warnings||[]).map(w=>`<div class="warning">${esc(w)}</div>`).join('')}<p>Área: ${esc(o?.area_method||'Não calculada')}. ${n(o?.area_features)} feições incluídas. Não soma geometria inválida silenciosamente.</p></details>${workflowPanel(r)}<details class="detail-section technical-details"><summary>Configurações avançadas — campos e codificação</summary><p>Selecione os nomes de destino explicitamente. Nenhum campo é associado automaticamente por semelhança.</p><div class="diff-list">${!changes.baseline?'Nenhum esquema de referência aprovado para esta fonte.':changes.added.length+changes.removed.length+changes.changed.length===0?'Esquema compatível com a referência aprovada.':`Adicionados: ${esc(changes.added.join(', ')||'nenhum')}<br>Ausentes: ${esc(changes.removed.join(', ')||'nenhum')}<br>Tipos alterados: ${esc(changes.changed.map(c=>`${c.field}: ${c.before} → ${c.after}`).join('; ')||'nenhum')}`}</div><details style="margin:15px 0"><summary>Revisar ${Object.keys(schema).length} campos</summary><table class="mapping-table"><thead><tr><th>CAMPO ORIGINAL / TIPO</th><th>NOME DE DESTINO</th></tr></thead><tbody>${Object.entries(schema).map(([key,type])=>`<tr><td>${esc(key)}<br><span class="muted">${esc(type)}</span></td><td><input class="map-field" data-field="${esc(key)}" value="${esc(r.mapping[key]||'')}" placeholder="Manter original" aria-label="Destino de ${esc(key)}"></td></tr>`).join('')}</tbody></table></details><label>Codificação de origem (saída sempre UTF-8)<select id="encoding"><option value="auto">Detectar e converter para UTF-8</option><option>UTF-8</option><option>ISO-8859-1</option><option>Windows-1252</option></select></label><div class="dialog-actions"><button class="secondary" id="validate-record">Salvar mapeamento e validar</button><button class="secondary" id="baseline" ${!o?'disabled':''}>Usar estes campos como referência</button></div></details><div class="detail-section" ${r.defaults?.workflow?'hidden':''}><h3>Preparação técnica simples (sem fluxo estadual)</h3><p>Cria uma cópia em GeoPackage e relatório antes/depois. Ainda não aplica filtros, recortes ou regras específicas dos modelos ICV. A cópia é exportada obrigatoriamente em SIRGAS 2000 (EPSG:4674); o cálculo de área usa Albers/SIRGAS 2000.</p><label class="toggle-label"><input type="checkbox" id="repair">Reparar geometrias inválidas</label><label class="toggle-label"><input type="checkbox" id="acknowledge">Entendo que a saída é técnica e não homologada</label><button class="primary" id="prepare-record" ${!o?'disabled':''}>Preparar cópia e gerar relatório</button></div><details class="detail-section versions technical-details" ${r.routine_flow?'open':''}><summary>Versões e resultados (${r.versions.length})</summary>${r.versions.length?r.versions.slice().reverse().map(v=>`<div class="version"><button class="secondary" data-saved-map="${esc(v.id)}" data-load="${esc(id)}">Ver mapa</button> ${r.month&&workflowSpecs.some(w=>w.id===v.workflow&&!w.stage_kind&&['ASVs','Embargos'].includes(w.theme))? `<button class="secondary" data-round="${esc(id)}@${esc(v.id)}">Relatório e etapas nacionais</button>`:''}<br><b>${date(v.created)}</b> · ${esc(v.kind)}<br>Feições: ${n(v.before.polygons)} → ${n(v.summary.polygons)} · Área: ${areaLabel(v.before)} → ${areaLabel(v.summary)} ha<br>Reparos efetuados: ${n(v.repaired)} · Mudanças de tipo geométrico: ${v.changed_geometry_types==null?"—":n(v.changed_geometry_types)}<br><a href="/api/loads/${id}/output/${v.id}">Baixar GeoPackage interno</a>${workflowArtifacts(r,v)}${publicationStatus(r,v)}</div>`).join(''):'<p>Nenhuma versão preparada. Resultados não são preenchidos com estimativas.</p>'}</details>${r.versions.length?`<details class="detail-section technical-details"><summary>Envio manual ao PostgreSQL</summary><p>Envio manual da última versão salva, com histórico por tema e consulta atual por UF. Somente o resultado será enviado em EPSG:4674, preservando os valores de área. As tabelas antigas são preservadas. Informe a competência. Deixe o nome vazio para usar a sugestão; cada mês fica no histórico, sem criar outra tabela.</p><div class="two-col"><label>Schema<input id="db-schema" value="${esc(r.versions.at(-1).publication_target.schema)}"></label><label>Nome da consulta (ou destino legado)<input id="db-table" placeholder="${esc(r.versions.at(-1).publication_target.view)}"></label></div><label class="toggle-label"><input type="checkbox" id="publish-ack">Confirmo a gravação da versão interna no banco configurado</label><button class="secondary" id="publish">Gravar versão no banco</button></details>`:''}<details class="detail-section technical-details"><summary>Registro de ações e identificação</summary>${r.events.slice().reverse().map(ev=>`<p><b>${date(ev.time)}</b> · ${esc(ev.action)}</p>`).join('')}<details><summary>Identificação da entrada</summary><p class="muted" style="word-break:break-all">SHA-256: ${esc(r.sha256||'Indisponível')}</p></details></details>`;bindWorkflow(r);bindPublicationButtons();if(r.routine_flow){for(const sel of ['#record-month','#validate-record','#prepare-record']){const section=$(sel)?.closest('.detail-section');if(section)section.hidden=true;}}$('#encoding').value=r.encoding;$('#save-month').onclick=()=>mutate('metadata',{month:$('#record-month').value},'Salvando competência…');$('#validate-record').onclick=()=>{const mapping={};$$('.map-field').forEach(x=>{if(x.value.trim())mapping[x.dataset.field]=x.value.trim()});mutate('validate',{mapping,encoding:$('#encoding').value},'Validando e comparando campos…')};$('#baseline').onclick=()=>{if(confirm('Adotar este esquema como referência? Isso registra uma decisão do operador para as próximas cargas desta fonte. Salve o mapeamento antes.'))mutate('baseline',{},'Registrando referência…')};$('#prepare-record').onclick=()=>mutate('prepare',{repair:$('#repair').checked,acknowledge:$('#acknowledge').checked},'Preparando uma cópia e o relatório…');if($('#publish'))$('#publish').onclick=()=>mutate('publish',{schema:$('#db-schema').value,table:$('#db-table').value,acknowledge:$('#publish-ack').checked},'Gravando versão técnica no PostGIS…');if(!$('#detail-dialog').open){$('#detail-dialog').showModal();$('#detail-dialog').scrollTop=0}}
function mutate(action,body,label){task(label,async()=>{const id=selected;const result=await api(`/api/loads/${id}/${action}`,body);await refresh();openDetail(id);toast(result.publication?.message||'Operação concluída. Registro atualizado.',result.publication?.status==='pending');})}
task('Carregando o acervo…',async()=>{await refresh();await loadConnection()});

$('#db-forget').onclick=()=>confirm('Esquecer a senha salva neste computador? Para reconectar, será preciso informá-la novamente.')&&task('Removendo senha salva…',async()=>{const r=await api('/api/db-forget',{});$('#connection-password').value='';await loadConnection();toast(r.message)});

function renderBoundaryLibrary(){
 $('#library-rows').innerHTML=boundaryLibrary.map(r=>`<tr><td><b>${esc(r.uf)}</b> · ${esc(r.name)}</td><td>IBGE ${r.year}</td><td>${esc(r.crs)}</td><td>${r.kind==='biomes'?'Referência para seleção de ASVs por interseção com Caatinga':workflowSpecs.some(w=>w.uf===r.uf)?`<b>Há fluxos implementados</b><details><summary>Consultar bases atendidas</summary><ul>${workflowSpecs.filter(w=>w.uf===r.uf).map(w=>`<li>${esc(w.label)}</li>`).join('')}</ul><small>Somente as bases listadas estão contempladas. Resultados ainda dependem de homologação.</small></details>`:'Limite pronto; nenhum fluxo específico implementado para este estado'}</td><td><a href="/api/library/${encodeURIComponent(r.key||r.uf)}/download">Baixar ZIP</a> · <a href="${esc(r.url)}" target="_blank" rel="noopener">Fonte IBGE</a><details><summary>Identificação do arquivo</summary><small style="overflow-wrap:anywhere">SHA-256: ${esc(r.sha256)}</small></details></td></tr>`).join('');
}

function importAdvancedState(){const changed=$('#import-stage').value!=='original'||$('#import-encoding').value!=='auto';$('#import-advanced-state').textContent=changed?'· personalizadas':''}
$('#import-stage').onchange=importAdvancedState;$('#import-encoding').onchange=importAdvancedState;
