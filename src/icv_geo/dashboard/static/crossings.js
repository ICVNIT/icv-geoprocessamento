(()=>{
const el=id=>document.getElementById('cx-'+id);
const themes={asvs:1,embargos:2,autos_infracao:4};
let kind='uf',unit='area',region='',page=0,bit=15,uid='',result=null,shapes=[],serial=0;
const choices=()=>loads.filter(r=>r.stage!=='reference').flatMap(r=>[
 {key:r.id,label:sourceName(r)+' · '+r.filename+' · '+month(r.month),schema:r.original?.schema,polygons:r.original?.polygons},
 ...r.versions.filter(v=>v.workflow!=='bra_asv_unused').map(v=>({key:r.id+'@'+v.id,label:sourceName(r)+' · '+month(r.month)+' · '+(v.kind||'Processada')+' · '+date(v.created),bit:themes[v.publication_target?.theme],schema:v.summary?.schema,polygons:v.summary?.polygons}))
]).filter(x=>x.polygons>0);
function options(list){return '<option value="">Selecione uma camada</option>'+list.map(x=>'<option value="'+esc(x.key)+'">'+esc(x.label)+'</option>').join('')}
function fields(){
 const schema=choices().find(x=>x.key===el('alert').value)?.schema||{};
 el('field').replaceChildren(new Option('Número da linha original',''));
 for(const c of Object.keys(schema))el('field').add(new Option(c,c));
}
function addAction(){
 const row=document.createElement('div');row.className='cx-action';
 row.innerHTML='<label>Camada de ação<select>'+options(choices().sort((a,b)=>Number(!!b.bit)-Number(!!a.bit)))+'</select></label><label>Tipo de ação<select>'+el('type').innerHTML+'</select></label><button class="icon" aria-label="Remover camada">×</button>';
 const [layer,type]=row.querySelectorAll('select');
 type.options[0].value='';type.options[0].textContent='Selecione o tipo';
 for(const opt of type.options)opt.disabled=false;
 layer.onchange=()=>{const item=choices().find(x=>x.key===layer.value);type.value=item?.bit||'';type.disabled=!!item?.bit};
 row.querySelector('button').onclick=()=>row.remove();el('actions').append(row);
}
function setup(){
 if(choices().length<2)return;
 el('config').hidden=false;el('alert').innerHTML=options(choices());fields();el('actions').replaceChildren();addAction();
}
el('new').onclick=setup;el('close').onclick=()=>el('config').hidden=true;
el('import').onclick=()=>$('#new-load').click();el('alert').onchange=fields;el('add').onclick=addAction;
el('run').onclick=()=>task('Cruzando alertas e ações…',async()=>{
 const actions=[...el('actions').children].map(row=>{const [x,y]=row.querySelectorAll('select');return {key:x.value,bit:Number(y.value)}});
 if(!el('alert').value||!actions.length||actions.some(x=>!x.key||!x.bit))throw Error('Selecione os alertas, as camadas de ação e o tipo de cada uma.');
 if(actions.some(x=>x.key===el('alert').value))throw Error('A camada de alertas também foi escolhida como ação. Selecione outra camada.');
 if(new Set(actions.map(x=>x.key)).size!==actions.length)throw Error('Há uma camada de ação repetida. Remova a repetição antes de continuar.');
 const meta=await api('/api/crossings',{alerts:el('alert').value,field:el('field').value,actions});
 uid=meta.id;bit=15;region='';page=0;el('config').hidden=true;await init();toast('Cruzamento salvo no acervo.');
});
const pct=v=>v?Math.min(100,100*v[1]/v[0]):null;
const label=p=>p==null?'Sem dados':a(p)+'%';
const scale=['#fae8dc','#f3cfb9','#e6a482','#d67c56','#b85131','#92341f','#6b2118'];
function showMap(){
 const data=new Map((result?.groups||[]).map(g=>[g.name,g[unit]]));
 const zoneName=f=>kind==='uf'?f.properties.uf:f.properties.Bioma;
 const names=shapes.map(zoneName).sort((a,b)=>a.localeCompare(b,'pt-BR'));
 el('zone').replaceChildren(new Option(kind==='uf'?'Todos os estados':'Todos os biomas',''));
 for(const name of names)el('zone').add(new Option(name,name));
 el('zone').value=region;el('zone-label').querySelector('span').textContent=kind==='uf'?'Estado':'Bioma';
 const xy=([x,y])=>[(x+74.7)*11.1+7,(6.1-y)*11.1+8];
 const paths=[],labels=[];
 for(const f of shapes){
  const name=zoneName(f),value=data.get(name),p=pct(value),color=p===null?'#e3ebe6':scale[Math.min(6,Math.floor(p*7/100))];
  const polygons=f.geometry.type==='Polygon'?[f.geometry.coordinates]:f.geometry.coordinates;
  const d=polygons.flatMap(poly=>poly.map(ring=>'M'+ring.map(q=>xy(q).map(x=>x.toFixed(2)).join(',')).join('L')+'Z')).join('');
  const title=(f.properties.nome||name)+' · '+label(p);
  const [x,y]=xy(f.properties.label);
  paths.push('<path fill-rule="evenodd" role="button" tabindex="0" aria-label="'+esc(title)+'" data-zone="'+esc(name)+'" class="'+(name===region?'picked':region?'dim':'')+'" fill="'+color+'" d="'+d+'"><title>'+esc(title)+'</title></path>');
  labels.push('<text x="'+x+'" y="'+y+'" fill="'+(p!==null&&p>=57?'white':'#314e45')+'">'+esc(name)+'</text>');
 }
 el('svg').innerHTML=paths.join('')+labels.join('');
 const hint=()=>el('hint').textContent=region?region+' · '+label(pct(data.get(region))):'Selecione um território no mapa ou no gráfico';
 hint();
 for(const path of el('svg').querySelectorAll('path')){
  path.onclick=()=>pick(path.dataset.zone);path.onkeydown=e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();path.onclick()}};
  path.onmouseenter=path.onfocus=()=>el('hint').textContent=path.getAttribute('aria-label');path.onmouseleave=path.onblur=hint;
 }
}
function draw(){
 const item=region?result?.groups.find(g=>g.name===region):result?.total;
 const values=item?.[unit],fmt=v=>v==null?'—':unit==='area'?a(v)+' ha':n(v);
 el('map-title').textContent='Cobertura por '+(kind==='uf'?'estado':'bioma');
 el('chart-title').textContent=unit==='area'?'Área com sobreposição (%)':'Alertas com sobreposição (%)';
 const mask=(result?.meta.mask||0)&bit;
 const cards=[[unit==='area'?'Área dos alertas':'Alertas',values?.[0]],['Sem sobreposição',values?Math.max(0,values[0]-values[1]):null],['Com autorização',mask&1?values?.[2]:null],['Com fiscalização',mask&14?values?.[3]:null]];
 el('kpis').innerHTML=cards.map(([title,v])=>'<div><span>'+title+'</span><b>'+fmt(v)+'</b></div>').join('');
 el('bars').replaceChildren();
 const groups=(result?.groups||[]).slice().sort((x,y)=>pct(y[unit])-pct(x[unit]));
 if(!groups.length)el('bars').innerHTML='<div class="cx-empty"><b>'+(uid?'Nenhum território com dados':'Comece com uma base de alertas')+'</b><p>'+(uid?'Confira os limites e as coordenadas das entradas.':'Importe os polígonos do MapBiomas Alerta e selecione uma ou mais camadas de ação do acervo.')+'</p></div>';
 for(const g of groups){
  const p=pct(g[unit]),bar=document.createElement('button');
  bar.className='cx-bar'+(region&&region!==g.name?' dim':'');bar.title=g.name+' · '+label(p);
  bar.innerHTML='<i><b style="height:'+p+'%"></b></i><span>'+esc(g.name)+'</span>';bar.onclick=()=>pick(g.name);el('bars').append(bar);
 }
 el('bars').classList.toggle('biome',kind==='bioma');
 showMap();
 el('inspection').hidden=!result;
 if(!result)return;
 const m=result.meta;
 for(const opt of el('type').options)opt.disabled=!(Number(opt.value)&m.mask);
 el('inputs').innerHTML=[m.alerts,...m.actions].map(x=>'<p><strong>'+esc(x.bit?el('type').querySelector('[value="'+x.bit+'"]').textContent:'Alertas')+'</strong> · '+esc(x.uf+' · '+x.source+' · '+x.filename)+' · '+month(x.month)+' · '+n(x.records)+' registros · '+esc(x.key)+'</p>').join('');
 el('rows').innerHTML=result.rows.map(([,i,code,t,c,au,fi])=>'<tr><td>'+esc(code)+'</td><td>'+a(t)+'</td><td>'+(mask&1?a(au):'—')+'</td><td>'+(mask&14?a(fi):'—')+'</td><td>'+a(Math.max(0,t-c))+'</td><td>'+label(pct([t,c]))+'</td></tr>').join('')||'<tr><td colspan="6">Nenhum alerta neste recorte.</td></tr>';
 const count=item?.count[0]||0;
 el('page').textContent=count?n(20*page+1)+'–'+n(20*page+result.rows.length)+' de '+n(count):'Sem registros';
 el('prev').disabled=!page;el('next').disabled=(page+1)*20>=count;
 el('csv').href='/api/crossings/'+uid+'/csv?'+params();
 el('status').textContent=m.review?m.review.status+' · '+date(m.review.created):'Aguardando conferência';
}
function params(){return new URLSearchParams({kind,region,bit,page})}
const maps={};
async function update(){
 const id=++serial;
 const map=kind==='uf'?'brasil':'biomas';
 const [geo,data]=await Promise.all([maps[map]||fetch('/static/'+map+'-contexto.geojson').then(r=>r.json()),uid?api('/api/crossings/'+uid+'?'+params()):null]);
 if(id!==serial)return;
 maps[map]=geo;shapes=geo.features;result=data;draw();
}
function reload(){update().catch(e=>toast(e.message,true))}
function pick(value){region=region===value?'':value;page=0;reload()}
el('zone').onchange=e=>pick(e.target.value);el('reset').onclick=()=>pick('');
el('type').onchange=e=>{bit=Number(e.target.value);page=0;reload()};
el('next').onclick=()=>{page++;reload()};el('prev').onclick=()=>{page--;reload()};
for(const btn of $$('#crossings-view .cx-switch button'))btn.onclick=()=>{
 for(const b of btn.parentNode.children)b.setAttribute('aria-pressed',String(b===btn));
 if(btn.dataset.kind){kind=btn.dataset.kind;region='';page=0;reload()}else{unit=btn.dataset.unit;draw()}
};
async function init(){
 const runs=await api('/api/crossings');
 if(!runs.some(x=>x.id===uid))uid=runs[0]?.id||'';
 el('history').replaceChildren(...runs.map(x=>new Option(x.alerts.source+' · '+month(x.alerts.month)+' · '+date(x.created)+' · '+(x.review?.status||'A conferir'),x.id)));
 const count=choices().length;
 el('new').disabled=count<2;
 el('history').disabled=!uid;
 el('results').hidden=!uid;
 el('guide').hidden=count>=2;
 el('guide').textContent=count?'Importe mais uma camada poligonal para comparar alertas e ações.':'Para começar, importe uma camada de alertas e outra de autorizações ou fiscalização. Use polígonos ou pontos já convertidos em áreas.';
 if(!uid){
   el('history').add(new Option('Nenhum cruzamento salvo',''));
   if(count>=2)setup();else el('config').hidden=true;
 }
 el('history').value=uid;el('type').value=String(bit);
 el('note').value=runs.find(x=>x.id===uid)?.review?.note||'';
 await update();
}
el('history').onchange=e=>{uid=e.target.value;page=0;region='';bit=15;init().catch(e=>toast(e.message,true))};
for(const b of $$('#crossings-view [data-review]'))b.onclick=()=>task('Registrando conferência…',async()=>{
 await api('/api/crossings/'+uid+'/review',{status:b.dataset.review,note:el('note').value});await init();toast('Conferência registrada.');
});
window.openCrossings=()=>init().catch(e=>toast(e.message,true));
})();
