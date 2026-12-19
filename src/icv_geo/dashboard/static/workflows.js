let workflowSpecs=[];
function workflowInputChoices(w){
 const options=[...boundaryLibrary,...loads];
 if(w.stage_kind)for(const load of loads)for(const v of load.versions||[]){
  options.push({...load,id:load.id+'@'+v.id,filename:'Resultado salvo',versionLabel:(v.kind||v.workflow||'Versão')+' · '+(v.created||'').slice(0,10)});
 }
 return options;
}
function workflowPanel(r){
 if(r.routine_flow)return '<p class="notice">Resultado da rotina mensal. Consulte o mapa, os arquivos e o envio ao PostgreSQL nas versões abaixo.</p>';
 if(r.stage==='reference')return '';
 const choices=workflowSpecs.filter(w=>w.uf===r.uf),d=r.defaults||{},w=choices.find(x=>x.id===d.workflow);
 if(!choices.length)return '<div class="detail-section"><h3>Processamento estadual</h3><p>O limite IBGE 2024 deste estado está na biblioteca. As regras específicas desta fonte ainda não foram implementadas.</p></div>';
 const refs=boundaryLibrary.concat(loads).filter(x=>x.uf===r.uf&&x.stage==='reference'&&x.kind!=='biomes');
 return `<div class="detail-section" id="workflow-panel"><h3>Processamento padrão da base</h3>${d.message?`<div class="${d.workflow?'notice':'warning'}">${esc(d.message)}</div>`:''}<p>${w?esc(w.label)+' — obrigatório para esta fonte.':'Defina uma vez o fluxo correspondente a esta fonte.'} O limite é reutilizado nas cargas desta abrangência. A execução começa somente ao clicar em Executar.</p><details ${!w||!d.limite?'open':''}><summary>Configurar padrão da fonte e limite territorial</summary><label>Fluxo desta fonte<select id="default-workflow"><option value="">Selecione uma vez</option>${choices.map(x=>`<option value="${esc(x.id)}" ${x.id===d.workflow?'selected':''}>${esc(x.label)}</option>`).join('')}</select></label><label>Limite territorial IBGE 2024<select id="default-limit"><option value="">Limite da biblioteca ou referência importada</option>${refs.map(x=>`<option value="${esc(x.id)}" ${x.id===d.limite?'selected':''}>${esc(x.source)} · ${esc(x.filename)}</option>`).join('')}</select></label><p>${r.uf==='BRA'?'Limite nacional IBGE 2024 e biomas IBGE 2019 já estão incluídos. Cada etapa usa automaticamente a referência correspondente.':'A biblioteca fornece o limite IBGE 2024 automaticamente.'} Uma referência importada pode ser definida como exceção explícita. Alterar este padrão afeta as próximas execuções do estado; versões anteriores são preservadas.</p><label class="toggle-label"><input type="checkbox" id="default-confirm">Confirmo o fluxo desta fonte e, nas etapas de preparação, o limite territorial IBGE 2024</label><button id="save-workflow-default" class="secondary">Salvar padrão para próximas cargas</button></details><select id="workflow-select" hidden disabled><option value="${esc(d.workflow||'')}"></option></select><div id="workflow-form"></div></div>`;
}
function bindWorkflow(r){
 if(r.routine_flow||r.stage==='reference'||!workflowSpecs.some(w=>w.uf===r.uf))return;
 $('#save-workflow-default').onclick=()=>task('Salvando padrão de processamento…',async()=>{await api(`/api/loads/${r.id}/workflow-defaults`,{workflow:$('#default-workflow').value,limite:$('#default-limit').value,confirm_ibge2024:$('#default-confirm').checked});await refresh();openDetail(r.id);toast('Padrão salvo para as próximas cargas desta fonte e estado.');});
 function renderWorkflow(){
 const w=workflowSpecs.find(w=>w.id===$('#workflow-select').value);
 if(w?.blocked){$('#workflow-form').innerHTML=`<p class="warning">${esc(w.blocked)} Não execute este fluxo até esclarecer a regra.</p>`;return}
 if(!w||(!w.biomes&&!r.defaults?.limite)){$('#workflow-form').innerHTML='<p class="warning">Processamento bloqueado até definir o fluxo e o limite IBGE 2024.</p>';return}
 $('#workflow-form').innerHTML=`<details class="technical-details"><summary>Regras e referências deste fluxo</summary><p style="margin-top:16px">Referência: ${esc(w.script)}${w.engine?" · Biblioteca Python 0.3.6":""}</p>${w.notes?`<div class="warning">${esc(w.notes)}</div>`:''}<p>${w.biomes?'Esta etapa usa lm_bioma_250 — IBGE 2019 da biblioteca automaticamente.':'Fluxo e limite IBGE 2024 carregados conforme o padrão da fonte e da abrangência.'}</p></details>${w.roles.map(role=>`<div class="workflow-role" ${['limite','biomas'].includes(role.key)?'hidden':''}><label>${esc(role.label)}${role.optional?' (opcional)':''}<select ${role.multiple?'multiple size="4"':''} data-role="${esc(role.key)}" ${(['limite','biomas'].includes(role.key)||(role.key==='base'&&!role.multiple&&!w.stage_kind))?'disabled':''}>${role.multiple?'':'<option value="">Selecione a carga importada</option>'}${workflowInputChoices(w).filter(x=>(x.uf===r.uf||(w.prepared&&!['limite','biomas'].includes(role.key)))&&(role.key==='biomas'?x.id==='ibge2019-biomas':role.key==='limite'?x.stage==='reference'&&x.kind!=='biomes':x.stage!=='reference')).map(x=>`<option value="${esc(x.id)}" ${((role.key==='base'&&!w.stage_kind&&x.id===r.id)||(role.key==='limite'&&x.id===r.defaults.limite)||(role.key==='biomas'&&x.id==='ibge2019-biomas'))?'selected':''}>${esc(x.source)} · ${esc(x.filename)} · ${month(x.month)}${x.versionLabel?' · '+esc(x.versionLabel):''}</option>`).join('')}</select></label>${role.dated?`<label>Data de obtenção desta fonte<input data-date="${role.key}" type="date" required></label><small data-date-status="${role.key}" role="status"></small>`:''}${role.fields.length?`<details><summary>Campos exigidos</summary><small>Campos exigidos: ${esc(role.fields.join(', '))}. O mapeamento salvo em cada entrada é respeitado.</small></details>`:''}</div>`).join('')}${w.biomes?'<label class="toggle-label"><input type="checkbox" id="confirm-biomes" checked disabled>Referência oficial da biblioteca: lm_bioma_250 — IBGE 2019</label>':''}<div class="processing-policy"><b id="processing-policy-title">Tratamento padrão</b><p>Reparar geometrias quando necessário e aproveitar as partes poligonais. O original é preservado; alterações ficam registradas. Registros sem geometria utilizável exigem decisão.</p><small>Saída em SIRGAS 2000 · áreas em Albers/SIRGAS 2000 · versão para homologação.</small></div><details id="workflow-advanced" class="technical-details"><summary>Ajustes avançados e tratamento de exceções</summary><label>CRS métrico para operações internas<input id="workflow-crs" value="" ${w.engine?'disabled title="A biblioteca 0.3.6 usa Albers/SIRGAS 2000 nas operações"':''} placeholder="Padrão: Albers / SIRGAS 2000"></label><p>Áreas são sempre calculadas após reprojeção para Albers/SIRGAS 2000 (parâmetros em homologação), mesmo ao escolher outro CRS para as operações. Datas de ações posteriores à obtenção de cada fonte recebem NULL, sem excluir registros. Vencimentos podem ser futuros. A saída final em GeoPackage e PostGIS é obrigatoriamente SIRGAS 2000 (EPSG:4674), preservando as áreas calculadas.</p><label class="toggle-label"><input type="checkbox" id="workflow-repair" checked>Reparar geometrias nas cópias (padrão)</label><label class="toggle-label"><input type="checkbox" id="workflow-parts" checked>Aproveitar partes poligonais após reparo (padrão)</label><label class="toggle-label"><input type="checkbox" id="workflow-quarantine">Separar registros sem geometria utilizável, registrando o motivo; manter os originais</label><label class="toggle-label"><input type="checkbox" id="workflow-text">Conferi a codificação e aceito preservar textos com alerta de acentuação, sem corrigi-los</label><div class="warning">Códigos de saída usam a posição original da feição. Não reproduzem IDs temporários do ArcGIS. Reparo, área e resultados ainda precisam de comparação com o fluxo legado.</div></details><div id="workflow-error" class="warning" role="alert" hidden></div><button id="workflow-preview" class="primary">1. Conferir processamento e ver mapa</button><div id="workflow-preview-result" role="status"></div><div id="workflow-confirmation" hidden><p>Confira o resumo e o mapa antes de processar. A versão será salva para homologação.</p><label class="toggle-label"><input type="checkbox" id="workflow-publish" ${dbConfigured?"checked":"disabled"}>Enviar somente o resultado ao PostgreSQL após processar</label><p ${dbConfigured?'hidden':''}>Sem conexão configurada. O resultado ficará no acervo e poderá ser enviado depois em Bases e cargas.</p><p ${dbConfigured?'':'hidden'}>A conexão salva em Configurações será usada. A geometria enviada será SIRGAS 2000 (EPSG:4674); as áreas calculadas serão preservadas. Se o envio falhar, o resultado ficará salvo com envio pendente.</p><button id="workflow-run" class="primary" disabled>2. Processar e enviar resultado</button></div>`;
 for(const select of $$('#workflow-form select[multiple]')){
  const hint=document.createElement('small');
  hint.textContent=w.stage_kind?'Segure Ctrl para selecionar vários resultados estaduais. Escolha uma versão por fonte.':'Use Ctrl para selecionar arquivos da mesma fonte e data de obtenção. Mantenha a carga aberta selecionada quando ela for a principal.';
  select.after(hint);
 }
 const dateSaves=new Map();
 if(r.validation_copy){
   const options=r.validation_copy.options;
   $('#workflow-repair').checked=options.repair;
   $('#workflow-parts').checked=options.polygon_parts;
   $('#workflow-quarantine').checked=options.quarantine;
   if(options.quarantine){
     $('#processing-policy-title').nextElementSibling.textContent='Separação de registros sem geometria utilizável ativada conforme a validação. Confira os ajustes avançados antes de processar.';
   }
 }
 function dateRecord(role){const select=$('#workflow-form [data-role="'+role+'"]');if(select?.multiple&&select.selectedOptions.length>1)return null;const id=select?.value;return id===r.id?r:loads.find(x=>x.id===id)}
 function restoreDate(role){const el=$('#workflow-form [data-date="'+role+'"]');if(!el)return;const record=dateRecord(role);el.value=record?.collection_date||'';const select=$('#workflow-form [data-role="'+role+'"]');el.disabled=!select?.selectedOptions.length||!select.value;$('#workflow-form [data-date-status="'+role+'"]').textContent=el.value?'Data salva neste acervo.':''}
 function saveDate(el){
  const role=el.dataset.date,record=dateRecord(role),status=$('#workflow-form [data-date-status="'+role+'"]');
  if(!record||el.validity.badInput||el.validity.rangeOverflow||el.validity.rangeUnderflow)return Promise.resolve();
  const value=el.value;status.textContent='Salvando data…';
  const previous=dateSaves.get(record.id)||Promise.resolve();
  const pending=previous.catch(()=>{}).then(()=>api(`/api/loads/${record.id}/collection-date`,{collection_date:value})).then(data=>{
   record.collection_date=data.collection_date;
   const cached=loads.find(x=>x.id===record.id);if(cached)cached.collection_date=data.collection_date;
   if(dateRecord(role)?.id===record.id&&el.value===value)status.textContent=value?'Data salva neste acervo.':'Data removida.';
  }).catch(error=>{status.textContent='Não foi possível salvar. Tente novamente.';toast(error.message,true);throw error});
  dateSaves.set(record.id,pending);pending.catch(()=>{});return pending;
 }
 $$('#workflow-form [data-date]').forEach(el=>{restoreDate(el.dataset.date);el.addEventListener('change',()=>saveDate(el))});
 $$('#workflow-form [data-role]').forEach(el=>el.addEventListener('change',()=>restoreDate(el.dataset.role)));
 function payload(){const inputs={},dates={};$$('#workflow-form [data-role]').forEach(x=>inputs[x.dataset.role]=x.multiple?[...x.selectedOptions].map(o=>o.value):x.value);$$('#workflow-form [data-date]').forEach(x=>dates[x.dataset.date]=x.value);return {workflow:w.id,inputs,dates,confirm_biomes_2019:!!$('#confirm-biomes')?.checked,analysis_crs:$('#workflow-crs').value,repair:$('#workflow-repair').checked,polygon_parts:$('#workflow-parts').checked,quarantine:$('#workflow-quarantine').checked,accept_text_warning:$('#workflow-text').checked,publish_result:$('#workflow-publish').checked,acknowledge:true}}
 let reviewed=null;
 function signature(){const data=payload();delete data.publish_result;return JSON.stringify(data)}
 function invalidate(){$('#processing-policy-title').textContent=$('#workflow-repair').checked&&$('#workflow-parts').checked?'Tratamento padrão':'Tratamento personalizado — confira os ajustes avançados';reviewed=null;$('#workflow-confirmation').hidden=true;$('#workflow-run').disabled=true;$('#workflow-preview-result').innerHTML='';$('#workflow-error').hidden=true;}
 async function guarded(fn){try{await fn()}catch(e){reviewed=null;$('#workflow-confirmation').hidden=true;$('#workflow-error').textContent=e.message;$('#workflow-error').hidden=false;$('#workflow-advanced').open=true;$('#workflow-error').scrollIntoView({block:'nearest'});throw e}}
 $('#workflow-preview').onclick=()=>task('Conferindo o processamento…',()=>guarded(async()=>{
 const data=payload();for(const el of $$('#workflow-form [data-date]')){if(!el.reportValidity())throw Error('Informe a data de obtenção de cada fonte.');}
 const snapshot=signature();await Promise.all($$('#workflow-form [data-date]').map(saveDate));
 if(snapshot!==signature())throw Error('As entradas mudaram durante o salvamento. Confira novamente.');
 const p=await api(`/api/loads/${r.id}/workflow-preview`,{...data,visual_preview:true});
 if(snapshot!==signature())throw Error('As opções mudaram durante a conferência. Confira novamente.');
 reviewed=snapshot;$('#workflow-error').hidden=true;
 $('#workflow-preview-result').innerHTML=`<div class="review-card"><h3>Conferência pronta — nada gravado</h3><p>Polígonos: ${n(p.before.polygons)} → ${n(p.summary.polygons)} · Área: ${areaLabel(p.before)} → ${areaLabel(p.summary)} ha</p><p>Reparos: ${n(p.repaired)} · Extrações poligonais: ${n(p.audit?.polygon_extractions||0)} · Registros separados: ${n(p.exclusions_count)} · Datas de ação posteriores à obtenção deixadas em branco: ${n(p.future_dates_count||0)}.</p><button id="reopen-preview" class="secondary">Ver mapa e detalhes</button></div>`;
 $('#reopen-preview').onclick=()=>openVisualPreview(p,r);$('#workflow-confirmation').hidden=false;$('#workflow-run').disabled=false;openVisualPreview(p,r);
 }));
 $('#workflow-form').oninput=e=>{if(e.target.id!=='workflow-publish')invalidate()};
 $('#workflow-form').onchange=e=>{if(e.target.id!=='workflow-publish')invalidate()};
 $('#workflow-publish').onchange=()=>{$('#workflow-run').textContent=$('#workflow-publish').checked?'2. Processar e enviar resultado':'2. Processar e salvar no acervo'};
 $('#workflow-publish').onchange();
 $('#workflow-run').onclick=()=>task('Processando a base…',()=>guarded(async()=>{
 if(!reviewed||reviewed!==signature())throw Error('Confira o processamento antes de continuar.');
 const result=await api(`/api/loads/${r.id}/workflow-run`,payload());await refresh();openDetail(r.id);const publication=result.versions.at(-1)?.publication;toast(publication?.message||'Resultado salvo no acervo.',publication?.status==='pending');
 }));
}renderWorkflow();}
function workflowArtifacts(r,v){return v.artifacts?`<details class="workflow-downloads"><summary>Arquivos e motivos das exclusões</summary>${Object.entries(v.artifacts).map(([file,label])=>`<a href="/api/loads/${encodeURIComponent(r.id)}/artifacts/${encodeURIComponent(v.id)}/${encodeURIComponent(file)}">↓ ${esc(label)}</a>`).join('')}</details><p>${n(v.exclusions_count)} registros separados · ${n(v.unused_count)} não utilizados pelo filtro.</p>`:''}

function publicationStatus(r,v){
 const p=v.publication;
 return `<div class="review-card"><b>PostgreSQL: ${!p?'Não enviado':p.status==='published'?'Enviado':'Envio pendente'}</b>${p?`<p>${esc(p.message||'Envio pendente')}<br>${esc(p.schema)}.${esc(p.view||p.table)}${p.mode==='history'?` · Histórico: ${esc(p.schema)}.${esc(p.table)}`:''}</p>`:''}<button class="secondary" data-publish-version="${esc(v.id)}" data-publish-load="${esc(r.id)}">${p?.status==='published'?'Reenviar/verificar no banco configurado':'Enviar este resultado ao PostgreSQL'}</button></div>`;
}
function bindPublicationButtons(){
 $$('[data-publish-version]').forEach(button=>button.onclick=()=>task('Enviando resultado ao PostgreSQL…',async()=>{
 const id=button.dataset.publishLoad;
 const result=await api(`/api/loads/${id}/publish`,{version_id:button.dataset.publishVersion,acknowledge:true});
 await refresh();openDetail(id);toast(result.publication.message,result.publication.status==='pending');
 }));
}
