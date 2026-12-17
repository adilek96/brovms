const form=document.querySelector('form'),btn=document.querySelector('button'),msg=document.querySelector('output')
const home=user=>location.replace(user.role==='viewer'?'/':'/live.html')
const {setup,user}=await fetch('/auth/status').then(r=>r.json())
if(user)home(user)
if(setup){
  document.querySelector('h1').textContent='Первый запуск'
  document.querySelector('#help').textContent='Создайте администратора. Для логина используйте буквы, цифры, точку, дефис или подчёркивание. Пароль от 10 символов.'
  form.elements.password.autocomplete='new-password'
  btn.textContent='Создать администратора'
}
btn.disabled=false
form.onsubmit=async e=>{
  e.preventDefault()
  btn.disabled=true
  try{
    const r=await fetch(setup?'/auth/setup':'/auth/login',{method:'POST',headers:{'Content-Type':'application/json','X-BroVMS':'1'},body:JSON.stringify(Object.fromEntries(new FormData(form)))})
    const data=await r.json()
    if(r.ok)home(data)
    else msg.textContent=typeof data.detail==='string'?data.detail:'Проверьте логин и пароль'
  }catch{msg.textContent='Сервер недоступен'}
  finally{btn.disabled=false}
}
