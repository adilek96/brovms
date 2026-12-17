const $=s=>document.querySelector(s),wall=$('#wall'), dialog=$('dialog'), form=$('form')
const cameras=new Map()
let size=4,slot=0
function button(text,fn){
  const b=document.createElement('button')
  b.textContent=text;b.onclick=fn;return b
}
function open(i,profile){
  slot=i;form.reset();$('form output').textContent=''
  form.elements.title.value='Камера '+(i+1)
  if(profile){
    for(const field of ['title','host','port','path','login'])form.elements[field].value=profile[field]
  }
  dialog.showModal()
  if(profile)form.elements.password.focus()
}
function summary(){
  const labels=[...cameras.values()].flatMap(c=>c.online?c.labels:[])
  $('#people').textContent=labels.filter(v=>v==='Человек').length
  $('#cars').textContent=labels.filter(v=>v==='Автомобиль').length
  $('#summary').textContent='В сети '+[...cameras.values()].filter(c=>c.online).length+' / '+cameras.size
}
function render(){
  wall.style.setProperty('--cols',Math.sqrt(size))
  wall.replaceChildren()
  for(let i=0;i<size;i++){
    if(cameras.has(i)){wall.append(cameras.get(i).tile);continue}
    const tile=button('Подключить камеру',()=>open(i))
    tile.dataset.channel='Канал '+String(i+1).padStart(2,'0')
    tile.className='tile';wall.append(tile)
  }
  for(const b of $('#layouts').children)b.classList.toggle('active',Number(b.value)===size)
  summary()
}
for(const n of [1,4,9,16]){
  const b=button(Math.sqrt(n)+'×'+Math.sqrt(n),()=>{size=n;render()})
  b.value=n;$('#layouts').append(b)
}
$('#add').onclick=()=>choose()
function choose(profile){
  for(let i=0;i<16;i++)if(!cameras.has(i)){open(i,profile);return}
  alert('Все 16 каналов заняты')
}
$('#cancel').onclick=()=>dialog.close()
function remove(i){
  const c=cameras.get(i)
  cameras.delete(i)
  const selected=$('#channel').value===c.id
  for(const opt of [...$('#channel').options])if(opt.value===c.id)opt.remove()
  if(selected)resetControl()
  summary();clearTimeout(c.timer);c.abort.abort()
  if(c.src)URL.revokeObjectURL(c.src)
  fetch(c.url,{method:'DELETE',headers:{'X-BroVMS':'1'},keepalive:true}).catch(()=>{})
  render()
}
function attach(i,id,title){
  const tile=document.createElement('div')
  tile.className='tile'
  tile.innerHTML='<div>Подключение…</div><img hidden alt=""><div class="bar"><strong></strong></div>'
  const [message,img,bar]=tile.children
  bar.firstChild.textContent=title
  bar.append(button('⛶',()=>document.fullscreenElement?document.exitFullscreen():tile.requestFullscreen()),button('×',()=>remove(i)))
  bar.lastChild.title='Убрать с экрана. Запись продолжится'
  const rec=button('●',()=>runAction(async()=>{
    const auto=$('#autoRecord').checked
    await api('/jobs','POST',{stream:id,title,auto})
    $('#autoRecord').checked=false
    await refreshJobs()
  }))
  rec.className='rec'
  rec.title='Начать запись на диск'
  bar.insertBefore(rec,bar.children[1])
  const c={tile,id,labels:[],url:'/live/'+id,abort:new AbortController()}
  cameras.set(i,c)
  const badge=document.createElement('div')
  badge.className='objects'
  badge.style.cssText='max-width:92%;max-height:32%;overflow:auto;overflow-wrap:anywhere;white-space:pre-wrap'
  tile.append(badge)
  $('#channel').add(new Option((i+1)+' · '+title,id))
  if(cameras.size===1){$('#channel').value=id;resetControl()}
  while(i>=size)size=(Math.sqrt(size)+1)**2
  render()
  async function poll(){
    if(cameras.get(i)!==c)return
    try{
      const r=await fetch(c.url,{cache:'no-store',signal:c.abort.signal})
      if(r.status===404){message.textContent='Сеанс завершён. Подключите заново';badge.textContent='';img.hidden=true;c.online=false;summary();return}
      if(r.status!==200)throw Error()
      c.labels=JSON.parse(r.headers.get('X-Objects')||'[]')
      badge.textContent=[...new Set(c.labels)].map(label=>label+' × '+c.labels.filter(x=>x===label).length).join('   ')
      const details=JSON.parse(r.headers.get('X-Details')||'[]')
      if(details.length)badge.textContent+=' · '+details.join(' · ')
      const blob=await r.blob()
      if(cameras.get(i)!==c)return
      if(c.src)URL.revokeObjectURL(c.src)
      img.src=c.src=URL.createObjectURL(blob)
      img.hidden=false;c.online=true
    }catch{
      if(c.abort.signal.aborted)return
      badge.textContent='';img.hidden=true;c.online=false;message.textContent='Нет кадра · повтор подключения…'
    }
    summary()
    c.timer=setTimeout(poll,i>=size||document.hidden?5000:c.online?200:1000)
  }
  poll()
}
form.onsubmit=async e=>{
  e.preventDefault()
  const remember=$('#remember').checked
  const {title,...data}=Object.fromEntries(new FormData(form))
  if(!title.trim() || (remember && data.path.includes('?'))){
    $('form output').textContent='Укажите название. Путь с параметрами можно использовать без сохранения.'
    return
  }
  $('#submit').disabled=true
  $('#cancel').disabled=true
  const target=slot
  try{
    const r=await fetch('/live',{method:'POST',headers:{'Content-Type':'application/json','X-BroVMS':'1'},body:JSON.stringify({title,...data})})
    if(!r.ok)throw Error(r.status===409?'Лимит подключений':r.status===422||r.status===400?'Проверьте локальный IP, порт и путь':'Запустите start-broVMS.cmd')
    attach(target,(await r.json()).id,title)
    if(remember){
      const {host,port,path,login}=data
      try{
        await profileRequest('', 'POST', {title,host,port,path,login})
        await loadProfiles()
      }catch{
        $('#notice').textContent='Подключение запущено, но сохранение камеры не подтверждено.'
      }
    }
    dialog.close()
  }catch(err){$('form output').textContent=err.message}
  finally{$('#submit').disabled=false;$('#cancel').disabled=false}
}
dialog.onclose=()=>form.reset()
window.onpagehide=()=>{for(const i of cameras.keys())remove(i)}
render()
dialog.oncancel=e=>{if($('#submit').disabled)e.preventDefault()}
async function profileRequest(path='',method='GET',body){
  const r=await fetch('/profiles'+path,{
    method,headers:{'X-BroVMS':'1','Content-Type':'application/json'},
    body:JSON.stringify(body),signal:AbortSignal.timeout(8000)
  })
  if(!r.ok)throw Error()
  return r
}
async function loadProfiles(){
  const list=await (await profileRequest()).json()
  $('#items').replaceChildren()
  for(const profile of list){
    const row=document.createElement('div')
    const connect=button(profile.title+' · '+profile.host,()=>choose(profile))
    connect.title='Подключить '+profile.path
    const del=button('×',async()=>{
      if(!confirm('Удалить «'+profile.title+'» из списка? Активный поток продолжит работу.'))return
      try{
        await profileRequest('/'+profile.id,'DELETE')
        await loadProfiles()
      }catch{$('#notice').textContent='Не удалось подтвердить удаление. Обновите страницу.'}
    })
    del.title='Удалить из списка'
    row.append(connect)
    if(document.body.dataset.role==="admin")row.append(del)
    $('#items').append(row)
  }
  $('#saved').hidden=!list.length
  $('#notice').textContent=''
}
window.addEventListener('account',()=>loadProfiles().catch(()=>$('#notice').textContent='Список камер недоступен.'))
if(document.body.dataset.role)loadProfiles().catch(()=>{})
try{
  const layout=Number(localStorage.getItem('broVMS.layout'))
  if([1,4,9,16].includes(layout)){size=layout;render()}
  $('#layouts').addEventListener('click',()=>localStorage.setItem('broVMS.layout',size))
}catch{}

async function api(path,method='GET',data){
  const r=await fetch('/archive'+path,{method,cache:'no-store',headers:{'X-BroVMS':'1','Content-Type':'application/json'},body:JSON.stringify(data),signal:AbortSignal.timeout(8000)})
  if(!r.ok){
    const msg=(await r.json().catch(()=>({}))).detail
    throw Error(typeof msg==='string'?msg:'Проверьте параметры и запуск сервера')
  }
  return r.json()
}
async function runAction(fn){
  try{$('#recError').textContent='';await fn()}
  catch(e){$('#recError').textContent=e.message}
}
let configured=false, previous=''
async function refreshJobs(){
  const s=await api('/status')
  if(!configured){
    $('#folder').value=s.folder;$('#days').value=s.days;configured=true
  }
  $('#free').textContent=(s.free==null?'Диск недоступен':(s.free/1024**3).toFixed(1)+' ГБ свободно')+' · '+(s.days?s.days+' дн.':'Без удаления')+' '+s.warning
  const key=JSON.stringify(s.jobs)
  if(previous===key)return
  previous=key
  const box=$('#jobs')
  box.replaceChildren()
  if(!s.jobs.length)box.textContent='Нажмите ● на плитке камеры, чтобы начать запись.'
  for(const j of s.jobs){
    const row=document.createElement('div')
    row.textContent=j.title+(j.auto?' · Автозапуск':'')+' · '+j.status+' '
    row.append(button(j.auto?'Остановить и отключить автозапуск':'Остановить',()=>runAction(async()=>{
      await api('/jobs/'+j.camera,'DELETE')
      await refreshJobs()
    })))
    box.append(row)
  }
}
$('#apply').onclick=()=>runAction(async()=>{
  const days=$('#days').valueAsNumber
  if(!Number.isInteger(days)||days<0||days>3650)throw Error('Введите целое число от 0 до 3650')
  if(days&&!confirm('Автоматически удалять все записи broVMS старше '+days+' дн., включая записи в предыдущих папках?'))return
  await api('/settings','PUT',{folder:$('#folder').value.trim(),days})
  await refreshJobs()
  $('#recError').textContent='Сохранено. Новая папка применяется со следующего фрагмента.'
})
async function monitor(){
  try{await refreshJobs()}catch{$('#free').textContent='Сервер записи недоступен';previous='';$('#jobs').replaceChildren()}
  setTimeout(monitor,2500)
}
monitor()
const channel=$('#channel'),profile=$('#profile'),pad=$('#pad'),info=$('#ptzInfo'),probe=$('#probe')
let version=0
function resetControl(){
  version++
  profile.hidden=true
  profile.replaceChildren()
  pad.disabled=true
  probe.disabled=!channel.value
  info.textContent=channel.value?'Получите профили ONVIF для выбранной камеры.':'Выберите подключённую камеру.'
}
channel.onchange=resetControl
$('#port').oninput=resetControl
async function onvif(path,data){
  const r=await fetch('/onvif/'+path,{method:'POST',headers:{'X-BroVMS':'1','Content-Type':'application/json'},body:JSON.stringify({stream:channel.value,...data}),signal:AbortSignal.timeout(9000)})
  const body=await r.json()
  if(!r.ok)throw Error(typeof body.detail==='string'?body.detail:'Проверьте параметры ONVIF')
  return body
}
profile.onchange=()=>{
  pad.disabled=profile.selectedOptions[0]?.dataset.ptz!=='true'
  info.textContent=pad.disabled?'Профиль без PTZ':'Каждое нажатие двигает камеру на 0,5 секунды.'
}
probe.onclick=async()=>{
  resetControl()
  const v=version
  probe.disabled=true
  info.textContent='Запрос профилей…'
  try{
    const items=await onvif('profiles',{port:$('#port').valueAsNumber})
    if(v!==version)return
    for(const item of items){
      const opt=new Option(item.name+(item.ptz?' · PTZ':''),item.token)
      opt.dataset.ptz=item.ptz
      profile.add(opt)
    }
    if(!items.length)throw Error('Камера не вернула профили')
    profile.hidden=false
    profile.value=(items.find(p=>p.ptz)||items[0]).token
    profile.onchange()
  }catch(e){if(v===version)info.textContent=e.message}
  finally{if(v===version)probe.disabled=false}
}
pad.onclick=async e=>{
  const action=e.target.dataset.action
  if(!action||pad.disabled)return
  const v=version
  const token=profile.value
  try{
    info.textContent='Отправка…'
    await onvif('move',{action,token})
    if(v===version)info.textContent=action==='stop'?'Стоп подтверждён':'Команда принята'
  }catch(err){if(v===version)info.textContent=err.message}
}
function tick(){$('#clock').textContent=new Date().toLocaleTimeString('ru-RU')}
tick();setInterval(tick,1000)
fetch('/health').then(r=>r.json()).then(s=>$('#model').textContent=s.live?'YOLOX Nano · локальный анализ':'Модель недоступна').catch(()=>$('#model').textContent='Сервер недоступен')
$('#discover').onclick=async()=>{
  const panel=$('#results')
  panel.hidden=false
  panel.textContent='Поиск ONVIF в локальной сети…'
  $('#discover').disabled=true
  try{
    const r=await fetch('/discover',{method:'POST',headers:{'X-BroVMS':'1'}})
    if(!r.ok)throw Error()
    const found=await r.json()
    panel.textContent=found.length?'Выберите камеру. Уточните путь RTSP при подключении.':'Камеры не ответили. Проверьте ONVIF или добавьте камеру вручную.'
    for(const device of found){
      panel.append(button(device.title+' · '+device.host,()=>{
        $('#port').value=device.port
        resetControl()
        choose({...device,port:554,path:'/Streaming/Channels/102',login:''})
      }))
    }
  }catch{panel.textContent='Поиск недоступен. Проверьте подключение к сети.'}
  finally{$('#discover').disabled=false}
}
