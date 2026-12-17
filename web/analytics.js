const $=id=>document.getElementById(id)
const groups=[
  ['Люди и транспорт',{people:'Детекция людей',countPeople:'Подсчёт проходов',vehicles:'Детекция транспорта',countCars:'Подсчёт проездов',objects:'Другие классы объектов'}],
  ['Распознавание',{faces:'Детекция лиц',recognize:'Сравнение с галереей',plates:'Чтение номеров'}],
  ['Контроль территории',{activity:'Присутствие и подвижность',intrusion:'Человек в зоне',dwell:'Долгое присутствие',crowd:'Скопление людей',motion:'Движение в кадре',wrong:'Против направления стрелки',parking:'Длительная остановка транспорта',queue:'Возможная очередь',density:'Карта присутствия людей'}],
  ['Состояние камеры',{signal:'Потеря сигнала',blocked:'Низкий контраст',blur:'Возможная расфокусировка'}]
]
const flags=[]
for(const [title,items] of groups){
  const heading=document.createElement('h3')
  heading.textContent=title
  $('switches').append(heading)
  for(const [key,text] of Object.entries(items)){
    flags.push(key)
    const row=document.createElement('label'),input=document.createElement('input')
    row.className='toggle'
    row.textContent=text
    input.type='checkbox';input.id=key
    row.append(input);$('switches').append(row)
  }
  if(items.objects){
    const details=document.createElement('details')
    details.innerHTML='<summary>Выбрать классы объектов</summary><p>Пустой список включает все дополнительные классы.</p><div id="classes"></div>'
    $('switches').append(details)
  }
  if(items.activity){
    const note=document.createElement('p')
    note.textContent='Подвижность оценивается по изменению положения и изображения человека. Низкая подвижность не означает простой.'
    $('switches').append(note)
  }
}
const now=new Date()
$('date').value=new Date(now-now.getTimezoneOffset()*60000).toISOString().slice(0,10)
let heat=[]
let cams=[],key='',rule,tool='line',pic=null,points=[],dirty=false
const canvas=$('scene'),ctx=canvas.getContext('2d')
const info=t=>$('msg').textContent=t
async function api(path,method='GET',data,headers={}){
  const binary=data instanceof Blob
  const res=await fetch('/analytics'+path,{method,headers:{'X-BroVMS':'1',...headers,...(binary?{}:{'Content-Type':'application/json'})},body:binary?data:JSON.stringify(data)})
  if(res.status===401)location.replace('/login.html')
  const body=await res.json()
  if(!res.ok)throw Error(typeof body.detail==='string'?body.detail:'Проверьте параметры, линию и многоугольники.')
  return body
}
function draw(){
  const w=canvas.width,h=canvas.height
  ctx.fillStyle='#08131e';ctx.fillRect(0,0,w,h)
  if(pic)ctx.drawImage(pic,0,0,w,h)
  else{
    ctx.strokeStyle='#213348';ctx.lineWidth=1
    for(let i=1;i<16;i++){
      ctx.beginPath();ctx.moveTo(w*i/16,0);ctx.lineTo(w*i/16,h);ctx.moveTo(0,h*i/16);ctx.lineTo(w,h*i/16);ctx.stroke()
    }
    ctx.fillStyle='#b0c5de';ctx.font='22px Segoe UI';ctx.fillText('Откройте камеру на видеостене для предпросмотра',24,44)
  }
  if($('density').checked&&heat.length){
    const max=Math.max(1,...heat.flat())
    heat.forEach((row,y)=>row.forEach((v,x)=>{
      if(!v)return
      ctx.fillStyle='rgba(255,104,38,'+Math.sqrt(v/max)*.8+')'
      ctx.fillRect(x*w/32,y*h/18,w/32+1,h/18+1)
    }))
  }
  for(const [mode,color] of [['zone','#43e5b5'],['exclude','#ff707c'],['line','#ffcb67']]){
    const pts=mode===tool&&points.length?points:rule[mode]
    if(!pts.length)continue
    ctx.strokeStyle=color;ctx.lineWidth=4;ctx.beginPath()
    for(const [x,y] of pts)ctx.lineTo(x*w,y*h)
    if(mode!=='line'&&pts.length>=3){
      ctx.closePath();ctx.fillStyle=color+'33';ctx.fill()
    }
    ctx.stroke()
    ctx.fillStyle=color
    for(const [x,y] of pts){ctx.beginPath();ctx.arc(x*w,y*h,7,0,Math.PI*2);ctx.fill()}
    if(mode==='line'&&pts.length===2){
      const [[a,b],[c,d]]=pts
      const angle=Math.atan2(-(c-a)*w,(d-b)*h)
      ctx.save();ctx.translate((a+c)*w/2,(b+d)*h/2);ctx.rotate(angle)
      ctx.beginPath();ctx.moveTo(0,0);ctx.lineTo(62,0);ctx.lineTo(48,-10);ctx.moveTo(62,0);ctx.lineTo(48,10);ctx.stroke();ctx.restore()
    }
  }
}
function mode(value){
  tool=value;points=[]
  for(const b of document.querySelectorAll('[data-tool]'))b.classList.toggle('active',b.dataset.tool===tool)
  $('guide').textContent=value==='line'?'Нажмите две точки. Стрелка показывает вход. Обратное пересечение считается выходом.':'Нажмите три или более точек по контуру. Первый щелчок начинает новую зону. Без рабочей зоны используется весь кадр.'
  draw()
}
function totals(){
  $('total').textContent='Включено '+flags.filter(k=>$(k).checked).length+' / '+flags.length
  $('percent').textContent=Math.round(100*$('threshold').value)+'%'
}
function changed(){dirty=true;totals();info('Изменения не сохранены')}
for(const b of document.querySelectorAll('[data-tool]'))b.onclick=()=>mode(b.dataset.tool)
canvas.onclick=e=>{
  const box=canvas.getBoundingClientRect()
  if(points.length>=32)return
  points.push([(e.clientX-box.left)/box.width,(e.clientY-box.top)/box.height])
  if(tool==='line'&&points.length===2){rule.line=points;points=[]}
  if(tool!=='line')rule[tool]=points.slice()
  changed();draw()
}
$('clear').onclick=()=>{rule[tool]=tool==='line'?[[.5,.1],[.5,.9]]:[];points=[];changed();draw()}
$('reverse').onclick=()=>{rule.line.reverse();points=[];changed();draw()}
for(const id of [...flags,'threshold','group','seconds','start','end','notifyEvents'])$(id).oninput=changed
async function snapshot(){
  const id=key
  const res=await fetch('/analytics/preview/'+id)
  const next=res.status===200?await createImageBitmap(await res.blob()):null
  if(key!==id){next?.close();return}
  pic?.close();pic=next
  canvas.height=pic?Math.round(960*pic.height/pic.width):540
  $('connection').textContent=pic?'Кадр · '+new Date().toLocaleTimeString('ru-RU'):'Без кадра'
  draw()
}
async function stats(){
  if(!key)return
  const id=key,day=$('date').value
  const s=await api('/stats/'+id+'?day='+encodeURIComponent(day))
  if(id!==key||day!==$('date').value)return
  for(const [type,prefix] of [['live','l'],['archive','a']]){
    const v=s.totals[type]||[0,0,0,0]
    $(prefix+'p').textContent=v.slice(0,2).join(' / ')
    $(prefix+'c').textContent=v.slice(2).join(' / ')
  }
  heat=s.heat||[]
  draw()
  $('observations').textContent=s.labels.length?'Сейчас в эфире · '+[...new Set(s.labels)].join(' · '):'Сейчас нет результатов прямого эфира'
}
function select(){
  key=$('camera').value
  const current=cams.find(c=>c.key===key)
  rule=structuredClone(current.rules)
  heat=[]
  for(const el of document.querySelectorAll('#classes input'))el.checked=rule.types.includes(el.value)
  for(const k of flags)$(k).checked=rule[k]
  for(const k of ['threshold','seconds','group','start','end'])$(k).value=rule[k]
  $('notifyEvents').checked=rule.notify
  $('copy').replaceChildren(new Option('Копировать на…',''))
  for(const c of cams)if(c.key!==key)$('copy').add(new Option(c.title+' · '+c.host,c.key))
  pic?.close();pic=null;dirty=false;info('');totals();mode('line')
  snapshot().catch(e=>info(e.message));stats().catch(e=>info(e.message))
}
async function refresh(){
  cams=await api('')
  $('camera').replaceChildren()
  for(const c of cams)$('camera').add(new Option(c.title+' · '+c.host,c.key))
  $('desk').hidden=!cams.length
  $('save').disabled=!cams.length
  if(!cams.length){key='';info('Сначала сохраните камеру или откройте её на видеостене. Затем нажмите «Обновить».');return}
  if(cams.some(c=>c.key===key))$('camera').value=key
  select()
}
async function save(target){
  if(!target)return info('Выберите камеру для копирования')
  if((rule.zone.length>0&&rule.zone.length<3)||(rule.exclude.length>0&&rule.exclude.length<3))return info('В каждой зоне нужно не меньше трёх точек')
  if(tool==='line'&&points.length===1)return info('Укажите вторую точку линии')
  if(target!==key&&!confirm('Заменить все правила и зоны выбранной камеры?'))return
  const draft=structuredClone(rule)
  for(const k of flags)draft[k]=$(k).checked
  for(const k of ['threshold','seconds','group'])draft[k]=$(k).valueAsNumber
  for(const k of ['start','end'])draft[k]=$(k).value
  draft.types=[...document.querySelectorAll('#classes input:checked')].map(el=>el.value)
  draft.notify=$('notifyEvents').checked
  const saved=await api('/rules/'+target,'PUT',draft)
  const c=cams.find(c=>c.key===target)
  c.rules=saved
  if(target===key){dirty=false;rule=structuredClone(saved)}
  info('Правила сохранены · '+c.title)
}
$('camera').onchange=()=>{
  if(dirty&&!confirm('Отменить несохранённые изменения?')){$('camera').value=key;return}
  select()
}
$('reload').onclick=()=>{if(!dirty||confirm('Отменить несохранённые изменения?'))refresh().catch(e=>info(e.message))}
$('date').onchange=()=>stats().catch(e=>info(e.message))
$('snapshot').onclick=()=>snapshot().catch(e=>info(e.message))
$('save').onclick=()=>save(key).catch(e=>info(e.message))
$('duplicate').onclick=()=>save($('copy').value).catch(e=>info(e.message))
async function gallery(){
  const rows=await api('/faces')
  $('gallery').replaceChildren()
  for(const row of rows){
    const el=document.createElement('div'),del=document.createElement('button')
    el.textContent=row.name;del.textContent='Удалить'
    del.onclick=async()=>{
      if(confirm('Удалить образец '+row.name+'?')){
        await api('/faces/'+row.id,'DELETE')
        await gallery()
        $('faceMsg').textContent='Образец удалён'
      }
    }
    el.append(del);$('gallery').append(el)
  }
}
$('enroll').onsubmit=async e=>{
  e.preventDefault()
  try{
    const photo=$('photo').files[0]
    if(photo.size>4000000)throw Error('Размер портрета до 4 МБ')
    await api('/faces','POST',photo,{'X-Person':encodeURIComponent($('person').value)})
    e.target.reset();await gallery();$('faceMsg').textContent='Образец добавлен'
  }catch(err){$('faceMsg').textContent=err.message}
}
async function boot(){
  for(const item of await api('/types')){
    const label=document.createElement('label'),box=document.createElement('input')
    box.type='checkbox';box.value=item;box.onchange=changed
    label.append(box,item);$('classes').append(label)
  }
  await refresh()
}
boot().catch(e=>info(e.message))
gallery().catch(e=>info(e.message))
setInterval(()=>stats().catch(()=>{}),3500)
