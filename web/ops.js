const $=s=>document.querySelector(s)
const roleNames={admin:'Администратор',operator:'Оператор',viewer:'Наблюдатель'}
const elem=(tag,text)=>{const node=document.createElement(tag);node.textContent=text;return node}
function action(text,fn){
  const b=elem('button',text)
  b.onclick=fn
  return b
}
async function api(url,method='GET',data){
  const headers={'X-BroVMS':'1'}
  const blob=data instanceof Blob
  if(data&&!blob)headers['Content-Type']='application/json'
  const r=await fetch(url,{method,headers,body:blob?data:JSON.stringify(data)})
  if(r.status===401)location.replace('/login.html')
  const result=await r.json()
  if(!r.ok)throw Error(typeof result.detail==='string'?result.detail:'Проверьте введённые данные')
  return result
}
const {user}=await api('/auth/status')
if(!user){location.replace('/login.html');throw Error('Требуется вход')}
const admin=user.role==='admin',operate=user.role!=='viewer'
document.body.dataset.role=user.role
for(const el of document.querySelectorAll('[data-admin]'))el.hidden=!admin
for(const el of document.querySelectorAll('[data-operate]'))el.hidden=!operate
if(!admin&&$('#remember')){
  $('#remember').closest('label').hidden=true
  $('#remember').closest('label').nextElementSibling.hidden=true
}
window.dispatchEvent(new Event('account'))
const head=elem('div','')
head.className='session'
const bell=elem('a','Тревоги')
bell.href='/ops.html#alarms'
const logout=action('Выйти',async()=>{
  await api('/auth/logout','POST')
  location.replace('/login.html')
})
head.append(bell,elem('span',user.name),logout)
$('header').append(head)
window.addEventListener('pageshow',e=>{if(e.persisted)location.reload()})
const pref='broVMS.notify.'+user.id
let latest=null,signature='',rows=[]
function updateLog(){
  if(!$('#log'))return
  const filter=$('#filter').value
  const selected=rows.filter(r=>!filter||(filter==='new'?!r.ack:r.kind===filter))
  $('#log').replaceChildren()
  if(!selected.length)$('#log').textContent='Нет событий для показа'
  for(const r of selected){
    const entry=elem('article','')
    const link=elem('a','К записи')
    link.href='/?camera='+encodeURIComponent(r.camera)+'&at='+r.stamp
    const details=elem('div',new Date(r.stamp*1000).toLocaleString('ru-RU'))
    const title=elem('strong',r.title+' · '+r.kind)
    entry.append(title,details,link)
    if(r.ack)entry.append(elem('span','Принял '+r.ack))
    else if(operate)entry.append(action('Принять',async()=>{
      try{await api('/alerts/ack','POST',{id:r.id});await poll()}
      catch(e){$('#alarmMsg').textContent=e.message}
    }))
    $('#log').append(entry)
  }
}
async function poll(){
  try{
    const list=await api('/alerts')
    const count=list.filter(r=>!r.ack).length
    bell.textContent='Тревоги · '+count
    bell.classList.toggle('hot',count>0)
    const top=list[0]
    if(top&&latest!==null&&top.id>latest){
      const toast=elem('a',top.title+' · '+top.kind)
      toast.className='toast';toast.href=bell.href;toast.setAttribute('role','alert')
      document.body.append(toast)
      setTimeout(()=>toast.remove(),6000)
      if(localStorage.getItem(pref)&&window.Notification?.permission==='granted'){
        try{new Notification('broVMS',{body:toast.textContent,tag:'broVMS-'+top.id})}catch{}
      }
    }
    latest=top?.id||0
    const key=JSON.stringify(list)
    if(key!==signature){
      rows=list;signature=key
      const filter=$('#filter')
      if(filter)for(const r of rows)if(![...filter.options].some(o=>o.value===r.kind))filter.add(new Option(r.kind,r.kind))
      updateLog()
    }
  }catch{bell.textContent='Тревоги · нет связи'}
}
poll()
setInterval(poll,5000)
if($('#ops')){
  $('#filter').onchange=updateLog
  function notifyState(){
    $('#notify').textContent=localStorage.getItem(pref)&&window.Notification?.permission==='granted'?'Выключить уведомления':'Включить уведомления'
  }
  notifyState()
  $('#notify').onclick=async()=>{
    if(localStorage.getItem(pref)&&window.Notification?.permission==='granted')localStorage.removeItem(pref)
    else if(window.Notification&&await Notification.requestPermission()==='granted'){
      localStorage.setItem(pref,'1')
      $('#alarmMsg').textContent='Уведомления включены, пока открыт broVMS.'
    }else $('#alarmMsg').textContent='Разрешите уведомления в браузере. Журнал работает без них.'
    notifyState()
  }
  const board=$('#board'),pin=$('#pin'),msg=$('#mapMsg')
  let items=[]
  function highlight(){
    for(const m of $('#markers').children)m.classList.toggle('chosen',m.value===pin.value)
    $('#unpin').disabled=items.find(i=>String(i.id)===pin.value)?.x==null
  }
  pin.onchange=highlight
  async function loadPlan(){
    const plan=await api('/map')
    items=plan.items
    const selected=pin.value
    pin.replaceChildren()
    $('#markers').replaceChildren()
    if(plan.image){
      $('#floor').hidden=false
      if(!$('#floor').src)$('#floor').src='/map/image'
      board.classList.add('has-image')
    }
    $('#instruction').textContent=!items.length?'Сначала сохраните камеру в разделе наблюдения.':admin?'Выберите камеру и нажмите на план для размещения. Стрелки перемещают выбранную метку.':'Выберите камеру, чтобы выделить её на плане.'
    items.forEach((c,i)=>{
      pin.add(new Option((i+1)+' · '+c.title,c.id))
      if(c.x==null)return
      const marker=action(i+1,()=>{pin.value=c.id;highlight()})
      marker.value=c.id
      marker.title=c.title
      marker.setAttribute('aria-label',c.title)
      marker.style.left=c.x*100+'%'
      marker.style.top=c.y*100+'%'
      $('#markers').append(marker)
    })
    if(items.some(c=>String(c.id)===selected))pin.value=selected
    highlight()
  }
  async function place(x,y){
    if(!admin||!pin.value)return
    try{
      const clamp=v=>Math.max(0,Math.min(1,v))
      await api('/map','PUT',{id:+pin.value,x:clamp(x),y:clamp(y)})
      await loadPlan()
      msg.textContent='Положение сохранено'
    }catch(e){msg.textContent=e.message}
  }
  board.onclick=e=>{
    if(e.target.closest('button'))return
    const rect=board.getBoundingClientRect()
    place((e.clientX-rect.left)/rect.width,(e.clientY-rect.top)/rect.height)
  }
  board.onkeydown=e=>{
    const dir={ArrowLeft:[-1,0],ArrowRight:[1,0],ArrowUp:[0,-1],ArrowDown:[0,1]}[e.key]
    if(!dir||!admin)return
    e.preventDefault()
    const p=items.find(i=>String(i.id)===pin.value)
    place((p?.x??.5)+dir[0]*.02,(p?.y??.5)+dir[1]*.02)
  }
  $('#unpin').onclick=async()=>{
    try{await api('/map/'+pin.value,'DELETE');await loadPlan();msg.textContent='Метка снята'}
    catch(e){msg.textContent=e.message}
  }
  $('#upload').onclick=()=>$('#file').click()
  $('#file').onchange=async e=>{
    const f=e.target.files[0]
    if(!f)return
    try{
      if(!['image/png','image/jpeg'].includes(f.type)||f.size>12000000)throw Error('Выберите PNG или JPEG до 12 МБ')
      if($('#floor').src&&!confirm('Заменить план с сохранением положения меток?'))return
      const bmp=await createImageBitmap(f)
      const canvas=document.createElement('canvas'),ratio=Math.min(1,1800/Math.max(bmp.width,bmp.height))
      canvas.width=bmp.width*ratio;canvas.height=bmp.height*ratio
      canvas.getContext('2d').drawImage(bmp,0,0,canvas.width,canvas.height)
      bmp.close()
      const image=await new Promise(resolve=>canvas.toBlob(resolve))
      await api('/map/image','PUT',image)
      $('#floor').src='/map/image?v='+Date.now()
      await loadPlan()
      msg.textContent='План загружен'
    }catch(e){msg.textContent=e.message}
    finally{e.target.value=''}
  }
  loadPlan().catch(e=>msg.textContent=e.message)
  async function accounts(){
    const users=await api('/users')
    $('#users').replaceChildren()
    for(const u of users){
      const row=elem('div',u.name+' · '+roleNames[u.role])
      row.append(action('Изменить',()=>{
        const form=$('#editUser')
        form.dataset.id=u.id
        form.reset()
        form.elements.role.value=u.role
        form.elements.role.disabled=u.id===user.id
        $('#editTitle').textContent=u.name
        $('#editMsg').textContent=''
        $('#edit').showModal()
      }))
      if(u.id!==user.id)row.append(action('Удалить',async()=>{
        if(!confirm('Удалить пользователя '+u.name+' и завершить его сеансы?'))return
        try{await api('/users/'+u.id,'DELETE');await accounts()}
        catch(e){$('#userMsg').textContent=e.message}
      }))
      $('#users').append(row)
    }
  }
  if(admin)accounts()
  $('#cancelEdit').onclick=()=>$('#edit').close()
  $('#editUser').onsubmit=async e=>{
    e.preventDefault()
    const form=e.target
    const data={role:form.elements.role.value,password:form.elements.password.value||null}
    try{
      await api('/users/'+form.dataset.id,'PUT',data)
      form.reset()
      $('#edit').close()
      if(+form.dataset.id===user.id)location.replace('/login.html')
      else await accounts()
    }catch(err){$('#editMsg').textContent=err.message}
  }
  $('#create').onsubmit=async e=>{
    e.preventDefault()
    try{
      await api('/users','POST',Object.fromEntries(new FormData(e.target)))
      e.target.reset()
      await accounts()
      $('#userMsg').textContent='Пользователь создан'
    }catch(err){$('#userMsg').textContent=err.message}
  }
}
