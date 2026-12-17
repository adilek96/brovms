const $=s=>document.querySelector(s)
const video=$('video'), mark=$('#mark'), detect=$('#detect'), out=$('output')
let ready=false, busy=false, generation=0
function controls(){
  mark.disabled=video.readyState<2
  detect.disabled=mark.disabled||!ready||busy
}
fetch('/health').then(r=>r.json()).then(data=>{ready=data.ready===true}).catch(()=>{}).finally(()=>{
  $('#status').textContent=ready?'AI · Подключён':'PP-YOLOE+ · Нет модели'
  controls()
})
function openVideo(file,source){
  if(!file)return
  generation++
  if(video.src.startsWith('blob:')) URL.revokeObjectURL(video.src)
  current=null
  video.onloadedmetadata=null
  if(!source)clips.value=""
  video.src=source||URL.createObjectURL(file)
  video.hidden=false
  $('#intro').hidden=true
  $('#name').textContent=file.name
  $('#events').replaceChildren()
  $('#count').textContent='0'
  out.textContent=''
  controls()
}
$('input[type=file]').onchange=e=>openVideo(e.target.files[0])
window.ondragover=e=>e.preventDefault()
window.ondrop=e=>{e.preventDefault();openVideo(e.dataTransfer.files[0])}
video.onloadeddata=controls
video.onerror=()=>{out.textContent='Не удалось открыть видео. Попробуйте MP4/H.264.';controls()}
function add(time,title){
  const row=document.createElement('button')
  row.textContent=[Math.floor(time/3600),Math.floor(time/60)%60,Math.floor(time)%60].map(n=>String(n).padStart(2,'0')).join(':')+' · '+title
  row.onclick=()=>{video.pause();video.currentTime=time}
  $('#events').prepend(row)
  $('#count').textContent=$('#events').childElementCount
}
mark.onclick=()=>add(video.currentTime,'Закладка')
detect.onclick=async()=>{
  video.pause()
  const id=generation,time=video.currentTime
  busy=true;controls();out.textContent='Анализ…'
  try{
    const canvas=document.createElement('canvas')
    canvas.width=canvas.height=640
    canvas.getContext('2d').drawImage(video,0,0,640,640)
    const body=await new Promise(resolve=>canvas.toBlob(resolve,'image/jpeg',.92))
    const r=await fetch('/detect',{method:'POST',headers:{'X-BroVMS':'1'},body,signal:AbortSignal.timeout(30000)})
    if(!r.ok)throw Error()
    const data=await r.json()
    if(id!==generation)return
    out.textContent='Объектов найдено: '+data.length
    for(const obj of data)add(time,obj.label+' '+Math.round(obj.score*100)+'%')
  }catch{if(id===generation)out.textContent='Ошибка анализа кадра'}
  finally{busy=false;controls()}
}
let current=null,rows=[],filtered=[],from=0,to=0,seq=0
const day=$('#day'),camera=$('#camera'),clips=$('#clips'),canvas=$('#timeline'),hint=$('#hint')
const clock=t=>new Date(t*1000).toTimeString().slice(0,8)
const now=new Date()
day.value=new Date(now-now.getTimezoneOffset()*60000).toISOString().slice(0,10)
function draw(){
  const ctx=canvas.getContext('2d')
  canvas.width=Math.max(1,canvas.clientWidth*2)
  const x=t=>(t-from)/(to-from)*canvas.width
  ctx.fillStyle='#07111f';ctx.fillRect(0,0,canvas.width,34)
  ctx.fillStyle='#273b54'
  for(let h=0;h<24;h++)ctx.fillRect(canvas.width*h/24,0,2,34)
  ctx.fillStyle='#43d6bf'
  for(const r of filtered)ctx.fillRect(x(r.started),5,Math.max(2,x(from+r.duration)),24)
  ctx.fillStyle='#f5ae54'
  for(const event of alerts)ctx.fillRect(x(event.row.started+event.offset),0,3,13)
  if(current&&filtered.some(r=>r.id===current.id)){
    ctx.fillStyle='#ffbf60';ctx.fillRect(x(current.started+video.currentTime),0,4,34)
  }
}
let alerts=[]
function showAlerts(){
  alerts=[]
  const kind=$('#kind'),oldKind=kind.value
  kind.replaceChildren(new Option('Все типы',''))
  for(const label of new Set(filtered.flatMap(r=>(r.events||[]).map(e=>e[1]))))kind.add(new Option(label,label))
  kind.value=oldKind
  if(kind.selectedIndex<0)kind.selectedIndex=0
  const list=$('#alerts')
  list.replaceChildren()
  for(const row of filtered){
    for(const [offset,label] of row.events||[]){
      if($('#kind').value&&label!==$('#kind').value)continue
      alerts.push({row,offset,label})
    }
  }
  list.add(new Option('События · '+alerts.length,''))
  alerts.forEach(({row,offset,label},i)=>list.add(new Option(clock(row.started+offset)+' · '+label,i)))
  const pending=filtered.filter(r=>r.pending).length
  const errors=filtered.filter(r=>r.events===null).length
  $('#analysis').textContent=(pending?'В очереди '+pending+' · Обновите позже':'Люди, автомобили и движение')+(errors?' · Ошибок '+errors:'')
  draw()
}
$('#kind').onchange=showAlerts
$('#alerts').onchange=e=>{
  const event=alerts[e.target.value]
  if(event)playClip(event.row,event.offset)
}
function chooseCamera(){
  filtered=rows.filter(r=>r.camera===camera.value)
  clips.replaceChildren(new Option('Выбрать фрагмент',''))
  for(const r of filtered)clips.add(new Option(clock(r.started)+' – '+clock(r.started+r.duration),r.id))
  $('#total').textContent=filtered.length?'Фрагментов '+filtered.length+' · '+(filtered.reduce((n,r)=>n+r.bytes,0)/1048576).toFixed(1)+' МБ':'Нет завершённых записей'
  hint.textContent=''
  showAlerts()
}
async function loadDay(){
  const n=++seq
  if(!day.value)return
  const d=new Date(day.value+'T00:00:00'),start=d.getTime()/1000
  d.setDate(d.getDate()+1)
  const end=d.getTime()/1000
  try{
    const r=await fetch('/archive/clips?start='+start+'&end='+end,{headers:{'X-BroVMS':'1'},cache:'no-store'})
    if(r.status===404&&$('#library').hidden)return
    if(!r.ok)throw Error()
    const data=await r.json()
    if(n!==seq)return
    $('#library').hidden=false
    from=start;to=end;rows=data
    const old=camera.value
    const names=new Map(rows.map(r=>[r.camera,r.title]))
    camera.replaceChildren()
    for(const [id,title] of names)camera.add(new Option(title,id))
    if(names.has(old))camera.value=old
    chooseCamera()
  }catch{if(n===seq){$('#library').hidden=false;rows=[];camera.replaceChildren();chooseCamera();hint.textContent='Архив недоступен'}}
}
function playClip(r,offset=0){
  if(!r)return
  openVideo({name:r.title+' · '+clock(r.started)},'/archive/video/'+r.id)
  current=r;clips.value=r.id;hint.textContent=''
  video.onloadedmetadata=()=>{
    video.currentTime=offset
    video.play().catch(()=>{})
  }
  draw()
}
function seek(t,tolerance=0){
  const r=filtered.find(a=>a.started<=t&&t<a.started+a.duration)||filtered.find(a=>a.started>=t&&a.started-t<=tolerance)
  if(r)playClip(r,Math.max(0,t-r.started))
  else hint.textContent='Нет записи в '+clock(t)
}
day.onchange=loadDay
$('#reload').onclick=loadDay
camera.onchange=chooseCamera
clips.onchange=()=>playClip(filtered.find(r=>r.id===clips.value))
canvas.onclick=e=>seek(from+e.offsetX/canvas.clientWidth*(to-from),(to-from)/canvas.clientWidth)
$('#go').onclick=()=>{if($('#moment').value)seek(new Date(day.value+'T'+$('#moment').value).getTime()/1000,1)}
video.ontimeupdate=()=>{if(current)draw()}
video.onended=()=>{
  if(!current)return
  const i=filtered.findIndex(r=>r.id===current.id)
  if(i>=0&&filtered[i+1]&&filtered[i+1].started-current.started-current.duration<2)playClip(filtered[i+1])
}
window.addEventListener('resize',draw)
const query=new URLSearchParams(location.search)
const stamp=Number(query.get('at'))
if(stamp>0&&stamp<4102444800){
  const when=new Date(stamp*1000)
  day.value=new Date(when-when.getTimezoneOffset()*60000).toISOString().slice(0,10)
}
loadDay().then(()=>{
  if(!stamp)return
  camera.value=query.get('camera')
  chooseCamera()
  seek(stamp,1)
})
