import {createServer} from 'node:http'
import {readFileSync} from 'node:fs'
const files = new Map(['index.html','app.js','style.css','live.html','live.js','live.css'].map((name,i)=>[
  i ? '/'+name : '/', [['text/html','text/javascript','text/css'][i%3],readFileSync(new URL('./web/'+name,import.meta.url))]
]))
export const server=createServer((req,res)=>{
  const file=files.get(req.url)
  if(!file || req.method!=='GET') return res.writeHead(404).end()
  res.writeHead(200,{'Content-Type':file[0]+'; charset=utf-8'}).end(file[1])
})
if(process.argv[1]?.endsWith('server.mjs')) server.listen(8787,'127.0.0.1',()=>console.log('http://127.0.0.1:8787'))
