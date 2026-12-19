(()=>{
 const dialog=$('#monthly'), consent=$('#monthly-confirm'), run=$('#monthly-run');
 let month, revision;
 function reset(){consent.checked=false;run.disabled=true}
 function info(){
   reset();
   return task('Conferindo configuração…',async()=>{
     if(!dialog.open)dialog.showModal();
     consent.disabled=true;
     const data=await api('/api/monthly/info',{});
     consent.disabled=false;
     month=data.month;revision=data.revision;
     $('#monthly-path').textContent=data.folder;
     $('#monthly-dates-label').textContent=month+' · '+data.count+' etapas · Consultar datas por fluxo';
     $('#monthly-dates').textContent=data.dates.join('\n');
     $('#monthly-changes').replaceChildren();
   });
 }
 $('#monthly-open').onclick=info;
 $('#monthly-refresh').onclick=info;
 $('#monthly-close').onclick=()=>dialog.close();
 consent.onchange=()=>run.disabled=!consent.checked;
 dialog.querySelectorAll('[data-monthly]').forEach(button=>button.onclick=()=>task('Abrindo pasta…',()=>api('/api/monthly/'+button.dataset.monthly,{})));
 function line(container,text,bold=false){
   const row=document.createElement(bold?'h4':'p');row.textContent=text;container.append(row);
 }
 function start(preview){
   const confirm=consent.checked, result=$('#monthly-result'), changes=$('#monthly-changes');
   reset();result.replaceChildren();changes.replaceChildren();
   task(preview?'Conferindo nomes…':'Executando rotina mensal…',async()=>{
     const job=await api('/api/monthly/'+(preview?'preview':'run'),{month,revision,confirm,step:$('#monthly-step').value});
     const data=await watchJob(job.job_id);
     const warnings=data.changes.filter(x=>x.situacao==='não reconhecido').length;
     line(changes,data.changes.length?data.changes.length+' arquivos novos · '+warnings+' para conferir':'Nenhum arquivo novo com nome diferente do padrão.',true);
     for(const x of data.changes)line(changes,x.pasta+' / '+x.arquivo+' — '+(x.motivo||x.situacao+' → '+x.nome_padrao));
     if(!preview){
       await refresh();
       const count=s=>data.results.filter(x=>x.status===s).length;
       line(result,count('ok')+' concluídas · '+count('pulado')+' puladas · '+count('erro')+' com erro · '+count('sem saída')+' sem saída · '+warnings+' nomes para conferir',true);
       line(result,'Confira o painel, os relatórios e os logs em '+data.output);
       for(const r of data.results){
         if(r.status!=='ok'||r.erro)line(result,r.nome+' — '+r.erro);
         if(r.load){
           const b=document.createElement('button');b.className='secondary';b.textContent='Abrir '+r.nome;
           b.onclick=()=>{dialog.close();openDetail(r.load)};result.append(b);
         }
       }
     }
     (preview?changes:result).scrollIntoView({block:'nearest'});
   });
 }
 $('#monthly-preview').onclick=()=>start(true);
 run.onclick=()=>start(false);
})();
async function openCatalogRound(initial,selected=[]){
 const dialog=$('#round'),period=$('#round-month'),list=$('#round-list'),run=$('#round-run'),output=$('#round-output');
 let revision,rows=[];
 const checked=()=>[...list.querySelectorAll('input:checked')];
 function update(){
   const count=checked().length, unique=new Set(checked().map(x=>x.dataset.flow)).size;
   $('#round-count').textContent=count===unique?(count===1?'1 versão selecionada':count+' versões selecionadas'):'Selecione só uma versão de cada fluxo';
   run.disabled=!count||count!==unique;
 }
 async function reload(){
   list.replaceChildren();output.replaceChildren();run.disabled=true;
   const month=period.value;
   if(!month){list.textContent='Processe uma base com competência para começar.';update();return}
   const data=await api('/api/monthly/choices',{month});
   if(period.value!==month)return;
   rows=data.rows.sort((a,b)=>b.created.localeCompare(a.created));
   const seen=new Set();
   for(const r of rows){
     const label=document.createElement('label'),box=document.createElement('input');
     label.className='toggle-label';label.style.padding='9px 4px';label.style.borderBottom='1px solid #dce7de';
     box.type='checkbox';box.value=r.ref;box.dataset.flow=r.flow;
     box.checked=selected.includes(r.ref)||(!seen.has(r.flow)&&selected.includes(r.ref.split('@')[0]));
     seen.add(r.flow);
     label.append(box,document.createTextNode(r.label+' · '+r.filename+' · '+date(r.created)+' · '+n(r.records)+' registros'));
     list.append(label);
   }
   if(!rows.length)list.textContent='Sem resultados de preparação de ASVs ou embargos nesta competência.';
   update();
 }
 list.onchange=update;
 $('#round-all').onclick=()=>{const seen=new Set();for(const box of list.querySelectorAll('input')){box.checked=!seen.has(box.dataset.flow);seen.add(box.dataset.flow)}update()};
 $('#round-none').onclick=()=>{for(const x of checked())x.checked=false;update()};
 $('#round-close').onclick=()=>dialog.close();
 $('#round-step').value='report';$('#round-help').hidden=true;
 $('#round-step').onchange=()=>{
   const step=$('#round-step').value;
   $('#round-help').hidden=!['history','folders'].includes(step);
   $('#round-help').textContent=step==='folders'?'A ação copia as entradas originais com o nome padrão. Arquivos substituídos vão para _anteriores. Revise as datas do config.toml antes da próxima execução.':'Coloque a base histórica anterior em bases/historico. A integração sem histórico será pulada.';
 };
 period.onchange=()=>task('Consultando versões…',reload);
 period.replaceChildren(...[...new Set(loads.filter(r=>r.month&&r.versions.length).map(r=>r.month))].sort().reverse().map(x=>new Option(month(x),x)));
 if(initial&&[...period.options].some(o=>o.value===initial))period.value=initial;
 dialog.querySelectorAll('[data-monthly]').forEach(b=>b.onclick=()=>task('Abrindo pasta…',()=>api('/api/monthly/'+b.dataset.monthly,{})));
 run.onclick=()=>task('Executando etapas selecionadas…',async()=>{
   output.replaceChildren();
   const step=$('#round-step').value,refs=checked().map(x=>x.value);
   if(step==='folders'&&!confirm('Copiar as entradas para a rotina e arquivar versões anteriores? As cargas originais do acervo serão preservadas.'))return;
   const job=await api('/api/monthly/selected',{refs,month:period.value,step,revision,confirm:true});
   const result=await watchJob(job.job_id);
   await refresh();
   const line=document.createElement('p');line.textContent='Pasta desta execução · '+result.output;output.append(line);
   for(const item of result.results.slice(step==="folders"?0:refs.length)){
     const el=document.createElement(item.load?'button':'p');el.className=item.load?'secondary':'attention';
     el.textContent=item.nome+' · '+item.status+' '+(item.erro||'');
     if(item.load)el.onclick=()=>{dialog.close();openDetail(item.load)};
     output.append(el);
   }
   output.scrollIntoView({block:'nearest'});
 });
 await task('Carregando resultados do mês…',async()=>{
   revision=(await api('/api/monthly/info',{})).revision;
   await reload();dialog.showModal();
 });
}
$('#round-open').onclick=()=>openCatalogRound($('#month-filter').value);
document.addEventListener('click',event=>{
 const button=event.target.closest('[data-round],[data-saved-map]');
 if(!button)return;
 if(button.dataset.round){
   const ref=button.dataset.round;
   return openCatalogRound(loads.find(r=>r.id===ref.split('@')[0])?.month,[ref]);
 }
 const r=loads.find(r=>r.id===button.dataset.load),v=r.versions.find(x=>x.id===button.dataset.savedMap);
 task('Preparando mapa da versão salva…',async()=>{
   const job=await api('/api/loads/'+r.id+'/map/'+v.id,{});
   const map=await watchJob(job.job_id);
   await openVisualPreview({...v,map,saved:true,audit:{stages:v.audit?.stages||[],adaptations:v.audit?.adaptations||[],repair_features:[]},exclusions_count:v.exclusions_count||0},r);
 });
});
