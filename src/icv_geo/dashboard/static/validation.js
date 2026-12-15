// A validação não grava versões de fluxo nem envia dados ao banco.
function treatmentOptions(host) {
  return Object.fromEntries([...host.querySelectorAll('[data-treatment]')]
    .map(input => [input.dataset.treatment, input.checked]));
}

async function treatImport(record, host) {
  const options = treatmentOptions(host);
  if (record.stage !== 'original' || !record.original ||
      !(record.original.invalid && options.repair || record.original.null_empty && options.quarantine)) return record;
  try {
    return await api('/api/loads/'+record.id+'/review', options);
  } catch {
    return {...record, validation_error:'Carga salva. Confira o tratamento na aba Validação.', validation_state:'Revisar'};
  }
}

function reviewNote(r) {
  const copy = r.validation_copy;
  if (r.validation_error) return '<div class="warning">'+esc(r.validation_error)+'</div>';
  if (copy) return '<p class="review-note">Cópia de validação · Registros: '+n(copy.records)+' · Reparos: '+
    n(copy.repaired)+' · Separados: '+n(copy.separated.length)+'. Motivos no relatório JSON. '+
    '<a href="/api/loads/'+encodeURIComponent(r.id)+'/validation-copy">Baixar cópia</a></p>';
  return r.validation_state==='Reparada' ? '<p class="review-note">Geometrias tratadas em uma versão salva. Original preservado.</p>' : '';
}

function renderReview(all, pending) {
  const labels = ['Validada','Reparada','Reparável','Revisar','Falha de leitura'];
  const titles = ['Validadas','Reparadas','Reparáveis','Revisão manual','Falhas de leitura'];
  $('#review-counts').innerHTML=labels.map((state,i)=>'<div><b>'+n(all.filter(r=>r.validation_state===state).length)+
    '</b>'+titles[i]+'</div>').join('');
  const select=$('#review-select'), repair=$('#repair-all'), retry=$('#review-pending');
  const list=$('#validation-list');
  const summary=$('#review-summary');
  summary.replaceChildren();
  let selecting=false;
  const chosen=()=>[...list.querySelectorAll('input:checked')].map(el=>el.value);
  const scope=()=>{ const ids=new Set(chosen()); return selecting ? pending.filter(r=>ids.has(r.id)) : all; };
  function update(){
    const size=scope().length;
    repair.disabled=!size;
    retry.disabled=!(selecting?size:pending.length);
    select.disabled=!pending.length;
    repair.textContent=(selecting?'Validar e reparar selecionadas':'Validar e reparar todas')+' ('+size+')';
    if(!$('#review-options [data-treatment="repair"]').checked)
      repair.textContent=(selecting?'Validar selecionadas':'Validar todas')+' ('+size+')';
    retry.textContent=selecting?'Revalidar selecionadas':'Revalidar pendentes ('+pending.length+')';
    select.textContent=selecting?'Cancelar seleção':'Selecionar bases';
  }
  for(const [index,card] of [...list.querySelectorAll('.review-card')].entries()){
    const label=document.createElement('label');
    label.className='pick-entry';
    label.hidden=true;
    const box=document.createElement('input');
    box.type='checkbox';box.value=pending[index].id;
    box.setAttribute('aria-label','Selecionar '+pending[index].filename);
    label.append(box,' Selecionar');
    card.prepend(label);
  }
  list.onchange=update;
  $('#review-options').onchange=update;
  select.onclick=()=>{
    selecting=!selecting;
    for(const label of list.querySelectorAll('.pick-entry')){
      label.hidden=!selecting;
      label.querySelector('input').checked=false;
    }
    update();
  };
  async function run(treat){
    const rows=selecting?scope():treat?all:pending;
    if(!rows.length)return;
    const options=treat?treatmentOptions($('#review-options')):{};
    const failed=[];
    repair.disabled=retry.disabled=select.disabled=true;
    await task('Validando entradas…',async()=>{
      const bar=$('#busy-progress');
      bar.max=rows.length;
      bar.value=0;
      for(const [index,r] of rows.entries()){
        $('#busy-label').textContent='Validando '+(index+1)+' de '+rows.length;
        $('#busy-stage').textContent=sourceName(r)+' · '+r.filename;
        try { await api('/api/loads/'+r.id+'/review',options); }
        catch { failed.push(r.filename); }
        bar.value=index+1;
        $('#busy-counter').textContent=bar.value+' de '+rows.length+' entradas verificadas';
      }
      $('#review-options [data-treatment="quarantine"]').checked=false;
      await refresh();
      const ids=new Set(rows.map(r=>r.id));
      const checked=loads.filter(r=>ids.has(r.id));
      const rest=checked.filter(r=>issues(r).length).length;
      summary.textContent='Lote concluído · Entradas verificadas: '+(rows.length-failed.length)+' · Com tratamento: '+
        checked.filter(r=>r.validation_state==='Reparada').length+' · Pendências: '+rest+'.'+
        (failed.length?' Falha na solicitação de '+failed.join(', '):'');
    });
    if(repair.disabled && select.disabled && retry.disabled)update();
  }
  repair.onclick=()=>run(true);
  retry.onclick=()=>run(false);
  update();
}
