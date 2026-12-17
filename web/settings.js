const $=id=>document.getElementById(id)
const keys=['folder','analytics','days','keep_days','reserve']
let saved,field,current,parent,seq=0
const gib=n=>(n/1073741824).toLocaleString('ru-RU',{maximumFractionDigits:1})+' ГиБ'
function message(text,ok=false){
  $('msg').textContent=text
  $('msg').className=ok?'ok':'bad'
}
async function api(path='',body){
  const r=await fetch('/storage'+path,{method:body?'PUT':'GET',headers:{'Content-Type':'application/json','X-BroVMS':'1'},body:JSON.stringify(body)})
  const json=await r.json()
  if(!r.ok)throw Error(typeof json.detail==='string'?json.detail:'Проверьте параметры')
  return json
}
function space(id,s){
  const el=$(id)
  el.className='space'
  el.replaceChildren()
  if(!s){el.textContent='Хранилище недоступно';el.classList.add('bad');return}
  const title=document.createElement('div'),strong=document.createElement('strong'),meter=document.createElement('meter')
  strong.textContent=gib(s.free)
  title.append(strong,' свободно из '+gib(s.total))
  meter.max=s.total;meter.value=s.total-s.free;meter.setAttribute('aria-label','Занято на диске')
  el.append(title,meter)
}
function show(s){
  saved=s
  for(const k of keys)$(k).value=s[k]
  space('videoSpace',s.videoSpace)
  space('dataSpace',s.available?s.dataSpace:null)
  $('database').textContent=s.file+' · '+(s.size/1048576).toFixed(2)+' МиБ'
  $('save').disabled=false
  message(s.available?'':'Подключите прежний диск аналитики, чтобы продолжить работу с его базой.')
}
async function refresh(){
  try{show(await api())}catch(e){message(e.message)}
}
$('refresh').onclick=refresh
$('settings').onsubmit=async e=>{
  e.preventDefault()
  const cfg=Object.fromEntries(keys.map(k=>[k,$(k).type==='number'?$(k).valueAsNumber:$(k).value.trim()]))
  const warning=[]
  if(cfg.days&&cfg.days!==saved.days)warning.push('Удалять видеозаписи старше '+cfg.days+' дн. во всех папках архива?')
  if(cfg.keep_days&&cfg.keep_days!==saved.keep_days)warning.push('Удалять результаты и тревоги старше '+cfg.keep_days+' дн. из активной базы?')
  if(cfg.analytics!==saved.analytics)warning.push('Скопировать результаты аналитики в выбранную папку и переключиться на новую базу?')
  if(warning.length&&!confirm(warning.join('\n\n')))return
  $('save').disabled=true
  message('Сохранение…')
  try{show(await api('',cfg));message('Настройки сохранены',true)}
  catch(err){message(err.message)}
  finally{$('save').disabled=false}
}
async function browse(path){
  const n=++seq
  $('choose').disabled=true
  $('dirs').textContent='Загрузка…'
  try{
    const data=await api('/folders?path='+encodeURIComponent(path))
    if(seq!==n)return
    current=path;parent=data.parent
    $('location').textContent=path||'Локальные диски'
    $('up').disabled=parent===null
    $('error').textContent=''
    $('dirs').replaceChildren()
    for(const item of data.items){
      const b=document.createElement('button')
      b.textContent=path?item.split('\\').pop():item
      b.onclick=()=>browse(item)
      $('dirs').append(b)
    }
    if(!data.items.length)$('dirs').textContent='Нет вложенных папок'
    $('choose').disabled=!path
  }catch(e){
    $('dirs').replaceChildren()
    $('error').textContent=e.message
    $('up').disabled=false;parent=''
  }
}
for(const b of document.querySelectorAll('[data-for]'))b.onclick=()=>{
  field=$(b.dataset.for)
  $('picker').showModal()
  browse('')
}
$('up').onclick=()=>browse(parent)
$('close').onclick=()=>$('picker').close()
$('choose').onclick=()=>{field.value=current;$('picker').close()}
refresh()
