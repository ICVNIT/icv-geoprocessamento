// A fila usa as mesmas rotas e validações da operação individual.
(()=>{
 const dialog=$('#batch'), el=id=>$('#batch-'+id);
 let rows=[], flows=[], running=false, finished=false;
 const roles=w=>w?.roles.filter(r=>!['limite','biomas'].includes(r.key))||[];
 const day=r=>r.date||el('date').value;
 const mode=()=>el('mode').value==='run';
 const flow=r=>flows.find(f=>f.id===r.workflow);
 const selectedRows=()=>rows.filter(r=>r.selected);
 const groupRows=list=>{
   const groups=new Map();
   for(const r of list){
     if(!groups.has(r.workflow))groups.set(r.workflow,[]);
     groups.get(r.workflow).push(r);
   }
   return [...groups.values()];
 };
 function groupIssues(group){
   const issues=[];
   const w=flow(group[0]);
   if(!w)return ['Selecione o fluxo.'];
   for(const role of roles(w)){
     const part=group.filter(r=>r.role===role.key);
     if(!part.length&&!role.optional)issues.push('Falta a entrada '+role.label+'.');
     if(part.length>1&&!role.multiple)issues.push('Escolha apenas um arquivo para '+role.label+'.');
     if(role.dated&&part.some(r=>!day(r)))issues.push('Informe a data de obtenção de '+role.label+'.');
     else if(role.dated&&new Set(part.map(day)).size>1)issues.push('Use a mesma data para '+role.label+' ou separe os lotes.');
   }
   return issues;
 }
 function check(){
   const chosen=selectedRows(), groups=groupRows(chosen);
   el('count').textContent=`${chosen.length} de ${rows.length} arquivos selecionados`;

   el('start').textContent=mode()?'Importar e processar':'Importar e validar';
   let error=!chosen.length?'Selecione ao menos uma base.':!el('month').value?'Informe a competência.':
     chosen.some(r=>!flow(r))?'Escolha o fluxo dos arquivos selecionados.':'';
   const problems=new Map();
   if(mode())for(const group of groups){
     const issues=groupIssues(group);
     if(issues.length)problems.set(group[0].workflow,issues);
   }
   for(const tr of el('rows').rows){
     const row=rows[Number(tr.dataset.i)];
     tr.classList.toggle('needs-review',row.selected&&problems.has(row.workflow));
   }
   if(!error&&problems.size)error=Array.from(problems,([key,items])=>{
     const w=flows.find(item=>item.id===key);
     return (w?.label||'Arquivo sem fluxo')+' — '+items.join(' ');
   }).join('\n');

   el('info').textContent=error||`${groups.length} ${groups.length===1?'fluxo':'fluxos'} · ${chosen.length} ${chosen.length===1?'arquivo':'arquivos'} na fila.`;
   el('info').className=error?'attention':'';
   el('start').disabled=!!error;
   return !error;
 }
 function draw(){
   el('review').hidden=!rows.length;
   el('restore').disabled=!!rows.length;
   el('selection').hidden=finished;
   el('info').className='';
   el('toml').disabled=!!rows.length;
   el('setup').hidden=finished;
   for(const key of ['options','uf','geo','all','none','start'])el(key).hidden=finished;
   el('report').hidden=!finished;
   el('round').hidden=!finished||!rows.some(r=>r.done&&r.output&&['ASVs','Embargos'].includes(flow(r)?.theme));
   el('round').onclick=()=>openCatalogRound(el('month').value,rows.filter(r=>r.done).map(r=>r.output));
   const scopes=[...new Set(rows.map(r=>flow(r)?.uf).filter(Boolean))].sort();
   const scope=el('uf').value;
   el('uf').innerHTML='<option value="">Todas as UFs</option>'+scopes.map(uf=>`<option>${esc(uf)}</option>`).join('');
   el('uf').value=scope;
   el('rows').innerHTML=rows.map((r,i)=>{
     const w=flow(r), inputs=roles(w);
     const label=inputs.find(a=>a.key===r.role)?.label;
     const opts=items=>items.map(a=>`<option value="${esc(a.id)}" ${a.id===r.workflow?'selected':''}>${esc(a.label)}</option>`).join('');
     return `<tr data-i="${i}"><td><label><input type="checkbox" data-k="selected" ${r.selected?'checked':''} ${finished?'disabled':''}>${esc(r.name)}</label>
      <small class="${r.error?'attention':''}">${esc(finished&&!r.selected?'Não selecionado':r.status||r.hint)}</small></td>
      <td>${finished?esc(w?.label||'—'):`<select data-k="workflow" aria-label="Fluxo de ${esc(r.name)}"><option value="">Escolher fluxo…</option>${opts(flows)}</select>`}</td>
      <td>${finished||inputs.length<2?esc(label||'—'):`<select data-k="role" aria-label="Entrada de ${esc(r.name)}">${inputs.map(a=>`<option value="${esc(a.key)}" ${r.role===a.key?'selected':''}>${esc(a.label)}</option>`).join('')}</select>`}</td>
      <td>${finished?esc(day(r)||'—'):`<input type="date" data-k="date" aria-label="Obtenção de ${esc(r.name)}" value="${esc(day(r))}">`}</td></tr>`;
   }).join('');
   if(!finished)check();
 }
 el('rows').onchange=e=>{
   const k=e.target.dataset.k;
   if(!k||finished)return;
   const r=rows[Number(e.target.closest('tr').dataset.i)];
   r[k]=k==='selected'?e.target.checked:e.target.value;
   if(k==='workflow'){
     r.role='base';r.selected=!!r.workflow;r.hint='Escolha manual';draw();
   }else check();
 };
 function matchesScope(r){
   const spec=flow(r), uf=el('uf').value, geo=el('geo').value;
   return !!spec&&(!uf||spec.uf===uf)&&(!geo||(spec.points?'point':'polygon')===geo);
 }
 el('uf').onchange=el('geo').onchange=()=>{
   rows.forEach(r=>r.selected=matchesScope(r));
   draw();
 };
 el('date').onchange=draw;
 el('month').onchange=el('mode').onchange=check;
 for(const key of ['all','none'])el(key).onclick=()=>{
   el('geo').value=el('uf').value='';
   rows.forEach(r=>r.selected=key==='all'&&!!flow(r));draw();
 };
 el('toml').onchange=()=>el('custom').textContent=el('toml').files.length?'· configuração personalizada':'';
 el('clear').onclick=()=>{
   if(!confirm(finished?'Iniciar novo lote? Baixe o resumo antes se quiser guardá-lo. As cargas já importadas ficam no acervo.':'Limpar a seleção e começar outro lote? Os arquivos originais serão preservados.'))return;
   el('separate').checked=el('text-ok').checked=false;
   el('retry').hidden=true;
   el('custom').textContent='';el('toml').closest('details').open=false;el('month').value='';
   el('geo').value=el('uf').value='';el('text-review').replaceChildren();rows=[];finished=false;el('options').querySelectorAll('[data-treatment]').forEach(x=>x.checked=x.defaultChecked);el('date').value='';el('toml').value='';draw();
 };
 function localFiles(list){
   const path=f=>f.webkitRelativePath||f.name;
   const stems=new Map(), output=[];
   for(const f of list){
     const stem=path(f).replace(/\.[^.]+$/,'').toLowerCase();
     if(/\.(shp|shx|dbf|prj|cpg)$/i.test(f.name)){
       if(!stems.has(stem))stems.set(stem,[]);
       stems.get(stem).push(f);
     }else if(/\.(zip|gpkg|geojson|kml|xlsx?|csv)$/i.test(f.name)&&!f.name.startsWith('~$')){
       output.push({name:path(f),files:[f]});
     }
   }
   for(const parts of stems.values()){
     const shp=parts.find(f=>/\.shp$/i.test(f.name));
     if(shp)output.push({name:path(shp),files:[shp,...parts.filter(f=>f!==shp)]});
   }
   return output;
 }
 async function append(files){
   if(!files.length)throw Error('Nenhuma camada disponível. Confira a pasta ou o pacote ativo da Biblioteca.');
   const toml=el('toml').files[0];
   if(toml?.size>1048576)throw Error('Configuração acima de 1 MB.');
   const names=new Set(rows.map(r=>r.name));
   const fresh=files.filter(r=>!names.has(r.name)&&names.add(r.name));
   if(!fresh.length)throw Error('Arquivos já incluídos neste lote.');
   const plan=await api('/api/batch/plan',{files:fresh.map(f=>f.name),config:toml?await toml.text():''});
   for(const [i,f] of fresh.entries()){
     if(plan.rows[i].workflow||!f.files)continue;
     const parts=f.name.split('/').slice(0,-1).reverse().map(p=>p.toUpperCase());
     const uf=parts.find(p=>p==='BR'||flows.some(w=>w.uf===p))||el('uf').value;
     if(!uf)continue;
     const form=new FormData();
     form.append('uf',uf==='BR'?'BRA':uf);
     for(const file of f.files)form.append('file',file);
     $('#busy-stage').textContent='Conferindo campos e geometria · '+f.name;
     try{plan.rows[i]=await api('/api/batch/identify',form)}
     catch{plan.rows[i]={hint:'Não foi possível conferir o conteúdo. Revise a entrada.'}}
   }
   fresh.forEach((f,i)=>{
     const item=plan.rows[i];
     rows.push({...f,...item,role:item.role||'base',selected:matchesScope(item),
       hint:item.message||item.hint||(item.configured?'Configuração TOML':item.workflow?'Sugestão pelo nome':'Escolha o fluxo para incluir')});
   });
   draw();
 }
 for(const key of ['folder','files']){
   el(key+'-btn').onclick=()=>el(key).click();
   el(key).onchange=()=>task('Identificando arquivos…',async()=>{
     const list=localFiles(el(key).files);el(key).value='';await append(list);
   });
 }
 el('package').onclick=()=>task('Lendo pacote da biblioteca…',async()=>{
   const data=await api('/api/script-library');
   if(!data.package?.layers?.length)throw Error('Nenhum pacote no acervo. Abra Biblioteca → Bases recebidas para adicionar o ZIP do instituto.');
   await append(data.package.layers.map(l=>({name:l.location.join('/'),layer:l.id})));
 });
 async function upload(r){
   const w=flow(r), fields={uf:w.uf,source:w.label,month:el('month').value};
   let data;
   if(r.layer)data=await api('/api/received-package/'+r.layer+'/import',fields);
   else{
     const form=new FormData();
     for(const f of r.files)form.append('file',f);
     for(const [key,value] of Object.entries(fields))form.append(key,value);
     data=await api('/api/upload',form);
   }
   data=await treatImport(data,el('options'));
   r.id=data.id;
   if(day(r))await api('/api/loads/'+r.id+'/collection-date',{collection_date:day(r)});
   r.review=!['Reparada','Validada'].includes(data.validation_state);
   if(!data.original||data.error)throw Error(data.error||'Falha na leitura.');
   if(mode() && (data.validation_error || data.diff.removed.length || data.diff.changed.length))
     throw Error(data.validation_error||'Campos incompatíveis com o esquema. Revise a entrada.');
   r.sha=data.sha256;
   r.suspect=data.original.suspect_text_cells||0;
   if(data.defaults?.workflow&&data.defaults.workflow!==r.workflow)throw Error('Fluxo divergente. Revise a identificação da carga.');
   if(mode()&&!data.defaults?.workflow&&r.role==='base')throw Error(data.defaults.message||'Revise o fluxo da fonte.');
   r.status='Importado · '+(data.validation_error||data.validation_state);
 }
 async function processGroup(group,acceptText=false,options=treatmentOptions(el('options')),resume=false){
   const inputs={},dates={};
   for(const r of group){
     (inputs[r.role]??=[]).push(r.id);
     dates[r.role]=day(r);
   }
   const id=inputs.base[0];
   const result=await api('/api/loads/'+id+'/workflow-run',{
     workflow:group[0].workflow,inputs,dates,...options,resume_batch:resume,
     accept_text_warning:acceptText,publish_result:false,acknowledge:true
   });
   for(const r of group){
     r.done=true;r.error=false;r.output=id;
     const v=result.versions.at(-1);
     r.status='Processado · registros no fluxo: '+n(v.summary.records)+' · separados por geometria: '+n(v.audit?.quarantined||0);
   }
 }
 el('start').onclick=()=>task('Iniciando lote…',async()=>{
   if(finished||running||!check())return;
   running=true;
   const list=selectedRows(), groups=groupRows(list);
   try{
     let i=0;
     for(const r of list){
       $('#busy-label').textContent=`Importando ${++i}/${list.length} · ${r.name}`;
       $('#busy-stage').textContent='Copiando e validando a base…';
       $('#busy-progress').max=list.length;$('#busy-progress').value=i-1;
       try{await upload(r)}catch(e){r.error=true;r.status=e.message}
     }
     if(mode())for(const [index,group] of groups.entries()){
       const seen=new Set();
       for(const r of group){
         if(r.sha&&seen.has(r.sha)){r.error=true;r.status='Conteúdo repetido no fluxo. Confira as cargas antes de processar.'}
         if(r.sha)seen.add(r.sha);
       }
       if(group.some(r=>r.error)){
         for(const r of group)if(!r.error)r.status='Importado · fluxo incompleto';
         continue;
       }
       $('#busy-label').textContent=`Processando ${index+1}/${groups.length} · ${flow(group[0]).label}`;
       if(group.some(r=>r.suspect)){
         for(const r of group){
           r.pendingText=true;
           r.status=r.suspect?'Revisar acentuação · campos com alerta: '+r.suspect:'Aguardando revisão do fluxo';
         }
         continue;
       }
       try{await processGroup(group)}catch(e){
         for(const r of group){r.error=true;r.status='Importado · '+e.message}
       }
     }
   }finally{
     running=false;finished=true;el('separate').checked=treatmentOptions(el('options')).quarantine;
     showResults();dialog.scrollTop=0;
     await refresh();
   }
 });
 async function resumeText(groups){
   if(running||!finished||!groups.length)return;
   running=true;
   try{
     await task('Retomando fluxos…',async()=>{
       let completed=0;
       try{
         for(const [index,group] of groups.entries()){
           if(!group.every(r=>r.selected&&r.pendingText&&!r.done&&!r.error))continue;
           $('#busy-label').textContent=`Processando fluxo ${index+1} de ${groups.length} · ${flow(group[0]).label}`;
           for(const r of group)r.pendingText=false;
           try{
             await processGroup(group,true,{...treatmentOptions(el('options')),quarantine:el('separate').checked},true);
             completed++;
           }catch(error){
             for(const r of group){
               r.error=true;
               r.status='Importado · '+error.message;
             }
           }
         }
       }finally{
         showResults();
         await refresh();
       }
       const failed=groups.length-completed;
       toast(`${completed} de ${groups.length} fluxos concluídos.`+(failed?' Confira as pendências na tabela ou no CSV.':''),!!failed);
     });
   }finally{
     running=false;
   }
 }
 function retryPanel(list){
   const pending=list.filter(r=>mode()?!r.done:r.error||r.review);
   el('retry').hidden=!pending.length;
   el('restore').disabled=!!rows.length;
   if(!pending.length)return;
   const groups=groupRows(pending);
   el('reason').textContent=mode()?'Fluxos pendentes: '+groups.length+' · Arquivos: '+pending.length:'Entradas para revalidar: '+pending.length;
   const causes=new Map();
   for(const r of pending){
     const status=r.status||'';
     if(/fluxo incompleto|aguardando revisão/i.test(status))continue;
     const reason=/sem componente poligonal/i.test(status)?'Sem parte poligonal':
       /reparo geométrico não concluído/i.test(status)?'Reparo incompleto':
       /geometria ausente|ilegível por anéis/i.test(status)?'Geometria ausente ou ilegível':
       /leitura falhou|falha de leitura/i.test(status)?'Falha de leitura':
       /acentuação/i.test(status)?'Acentuação':'Outras pendências';
     if(!causes.has(reason))causes.set(reason,new Set());
     causes.get(reason).add(flow(r).uf);
   }
   el('blockers').textContent=Array.from(causes,([reason,ufs])=>reason+': '+[...ufs].join(', ')).join(' · ');
   el('text-ok').parentElement.hidden=!mode();
   if(mode()&&pending.some(r=>r.pendingText||r.suspect||loads.find(x=>x.id===r.id)?.original?.suspect_text_cells)){
     el('blockers').textContent+=' · Há também textos com alerta de acentuação.';
   }
   el('retry-start').textContent=mode()?'Continuar fluxos pendentes ('+groups.length+')':'Revalidar pendentes ('+pending.length+')';
 }
 el('restore').onclick=()=>el('csv').click();
 el('csv').onchange=()=>{
   const file=el('csv').files[0];el('csv').value='';
   if(!file||rows.length||running)return;
   task('Conferindo resumo com o acervo…',async()=>{
     const form=new FormData();form.append('file',file);
     const plan=await api('/api/batch/resume',form);
     await refresh();
     if(plan.rows.some(r=>!flow(r)))throw Error('Há fluxos indisponíveis nesta versão.');
     el('month').value=plan.month;el('date').value='';el('mode').value='run';
     rows=plan.rows;finished=true;
     el('separate').checked=false;el('text-ok').checked=false;
     showResults();dialog.scrollTop=0;
   });
 };
 async function retryGroup(group,options,acceptText,byId){
   if(group.some(r=>r.done))throw Error('Parte do fluxo já foi processada. Confira o resultado salvo.');
   const problems=mode()?groupIssues(group):[];
   if(problems.length)throw Error(problems.join(' '));
   const seen=new Set();
   for(const r of group){
     const saved=byId.get(r.id);
     if(!saved)throw Error('Arquivo sem carga no acervo. Importe a entrada ausente.');
     if(saved.month!==el('month').value||saved.source!==flow(r).label||
        (saved.collection_date&&saved.collection_date!==day(r)))throw Error('Confira competência, fonte e data de obtenção.');
     if(mode()&&seen.has(saved.sha256))throw Error('Conteúdo repetido no fluxo. Confira as cargas.');
     seen.add(saved.sha256);
   }
   for(const r of group){
     let data=byId.get(r.id);
     if(!mode()||data.error||data.validation_error||!data.original){
       data=await api('/api/loads/'+r.id+'/review',options);
     }
     if(!data.original||data.error||data.validation_error)
       throw Error(r.name+' · '+(data.error||data.validation_error||'Falha na leitura.'));
     if(data.diff.removed.length||data.diff.changed.length)throw Error('Campos incompatíveis. Revise o mapeamento.');
     if(day(r)&&!data.collection_date)await api('/api/loads/'+r.id+'/collection-date',{collection_date:day(r)});
     r.suspect=data.original.suspect_text_cells||0;
     r.review=!['Validada','Reparada'].includes(data.validation_state);
     r.status=data.validation_state;r.error=false;r.pendingText=false;
   }
   if(!mode())return;
   if(!acceptText&&group.some(r=>r.suspect)){
     for(const r of group){r.pendingText=true;r.status='Revisar acentuação antes de continuar';}
     return;
   }
   await processGroup(group,acceptText,options,true);
 }
 el('retry-start').onclick=async()=>{
   if(!finished||running)return;
   const list=selectedRows();
   const groups=mode()?groupRows(list).filter(g=>g.some(r=>!r.done)):list.filter(r=>r.error||r.review).map(r=>[r]);
   const options={...treatmentOptions(el('options')),quarantine:el('separate').checked};
   const acceptText=mode()&&el('text-ok').checked;
   running=true;
   try{
     await task('Retomando pendências…',async()=>{
       await refresh();
       const byId=new Map(loads.map(r=>[r.id,r]));
       for(const [index,group] of groups.entries()){
         $('#busy-label').textContent='Retomando '+(index+1)+' de '+groups.length+' · '+flow(group[0]).label;
         $('#busy-stage').textContent='Conferindo entradas do acervo…';
         $('#busy-progress').max=groups.length;$('#busy-progress').value=index;
         try{await retryGroup(group,options,acceptText,byId)}
         catch(error){
           for(const r of group)if(!r.done){r.error=true;r.pendingText=false;r.status=error.message;}
         }
       }
       showResults();await refresh();dialog.scrollTop=0;
       toast(el('count').textContent);
     });
   }finally{running=false;}
 };
 function showResults(){
     draw();
     const list=selectedRows();
     retryPanel(list);
     const success=list.filter(r=>mode()?r.done:!r.error&&!r.review).length;
     el('count').textContent=`${mode()?'Processados':'Validados'}: ${success} de ${list.length} · Para revisar: ${list.length-success}`;
     el('info').textContent=!mode()?'Consulte as pendências em Validação e as cópias nos detalhes da carga.':'Consulte as cargas em Bases e cargas. Cada resultado fica na primeira entrada principal do fluxo.';
     el('text-review').replaceChildren();
     const pending=groupRows(list).filter(group=>group.every(r=>r.pendingText&&!r.done&&!r.error));
     if(pending.length>1){
       const summary=document.createElement('div');
       summary.className='batch-pick';
       const title=document.createElement('strong');
       title.textContent=`${pending.length} fluxos aguardam revisão de acentuação`;
       const hint=document.createElement('p');
       hint.textContent='Continue todos com uma única confirmação ou revise cada fluxo abaixo. Outros erros continuam pendentes.';
       const resume=document.createElement('button');
       resume.id='batch-continue-all';
       resume.className='primary';
       resume.textContent=`Continuar todos os fluxos (${pending.length})`;
       resume.onclick=()=>{
         if(running)return;
         const message=`Continuar os ${pending.length} fluxos com alerta de acentuação?\n\nOs textos serão mantidos sem correção. Trechos ilegíveis podem aparecer como �. Os arquivos originais serão preservados.\n\nOs fluxos já concluídos não serão repetidos.`;
         if(confirm(message))resumeText(pending);
       };
       summary.append(title,hint,resume);
       el('text-review').append(summary);
     }
     for(const group of pending){
       const panel=document.createElement('div');
       panel.className='batch-pick';
       const title=document.createElement('strong');
       title.textContent=flow(group[0]).label+' · revisão de acentuação';
       const detail=document.createElement('p');
       detail.textContent=group.filter(r=>r.suspect).map(r=>r.name+' ('+r.suspect+')').join(' · ');
       const label=document.createElement('label');
       const check=document.createElement('input');
       check.type='checkbox';
       label.append(check,' Aceito manter os textos com alerta neste fluxo. Trechos ilegíveis podem aparecer como �. Os arquivos originais serão preservados.');
       const run=document.createElement('button');
       run.className='primary';run.disabled=true;run.textContent='Continuar este fluxo';
       check.onchange=()=>{run.disabled=!check.checked};
       run.onclick=()=>{if(check.checked)resumeText([group])};
       panel.append(title,detail,label,run);
       el('text-review').append(panel);
     }
 }
 el('report').onclick=()=>{
   const quote=v=>'"'+String(v??'').replace(/^[\s]*[=+@-]/,"'$&").replaceAll('"','""')+'"';
   const data=selectedRows().map(r=>[r.name,flow(r).label,r.role,el('month').value,day(r),r.id,r.output,r.status].map(quote).join(';'));
   const a=document.createElement('a');
   a.href=URL.createObjectURL(new Blob(['\ufeffArquivo;Fluxo;Entrada;Competência;Obtenção;Carga;Carga principal;Situação\r\n'+data.join('\r\n')],{type:'text/csv;charset=utf-8'}));
   a.download='lote-icv-'+el('month').value+'.csv';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1500);
 };
 dialog.oncancel=e=>{if(running)e.preventDefault()};
 el('close').onclick=()=>{if(!running)dialog.close()};
 el('open').onclick=async()=>{
   if(!workflowSpecs.length)await refresh();
   flows=workflowSpecs.filter(w=>w.engine_flow&&!w.prepared&&!w.blocked&&w.monthly!==false)
     .sort((a,b)=>a.label.localeCompare(b.label,'pt-BR'));
   dialog.showModal();
 };
})();
