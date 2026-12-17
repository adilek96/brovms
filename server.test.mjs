import test from 'node:test'
import assert from 'node:assert/strict'
import {server} from './server.mjs'
test('Local player serves public assets only',async t=>{
  await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve))
  t.after(()=>server.close())
  const get=path=>fetch('http://127.0.0.1:'+server.address().port+path)
  assert.match(await (await get('/')).text(),/<video controls/)
  for(const path of ['/style.css','/app.js'])assert.equal((await get(path)).status,200)
  for(const path of ['/ai/main.py','/health','/package.json'])assert.equal((await get(path)).status,404)
})
