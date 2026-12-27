// Signed, file-by-file updates. This file and public.pem are part of the
// bootstrap trust root. Changing either requires a new trusted distribution.
'use strict'
const fs=require('node:fs'),path=require('node:path'),crypto=require('node:crypto')
const KEY=fs.readFileSync(path.join(__dirname,'public.pem'))
const REPO='wkg1/xiaoling-updates'
const ID='xiaoling-offline', PLATFORM='windows-x64-local-1'
const PROTECTED=new Set(['entry.cjs','updater/public.pem','updater/core.cjs'])
const NAMES=/^(?:package\.json|(?:entry|main|preload)\.cjs|(?:agent|actions|desktop|bridge|memory|speech|engine|run_local)\.py|(?:recollection\/(?:companion\/)?|localweb\/)[a-z0-9_]+\.py|ui\/[a-z0-9_-]+\.(?:css|html|js|svg|webp|png)|native\/Recycle\.(?:exe|cs)|updater\/(?:public\.pem|core\.cjs|host\.cjs)|tools\/boot\.cjs)$/
const digest=data=>crypto.createHash('sha256').update(data).digest('hex')
const sha=s=>typeof s==='string'&&/^[0-9a-f]{64}$/.test(s)
const requireThat=(v,t='更新清单格式无效。')=>{if(!v)throw Error(t)}
const version=v=>typeof v==='string'&&/^(?:0|[1-9]\d{0,4})(?:\.(?:0|[1-9]\d{0,4})){2}$/.test(v)
function compare(a,b){
 requireThat(version(a)&&version(b),'无法识别版本号。')
 const x=a.split('.'),y=b.split('.')
 for(let i=0;i<3;i++)if(+x[i]!==+y[i])return Math.sign(+x[i]- +y[i])
 return 0
}
function approvedName(s){
 return typeof s==='string'&&s.length<125&&NAMES.test(s)&&!/(?:^|\/)(?:com\d|lpt\d|con|prn|nul|aux)\./i.test(s)
}
function decode(envelope,key=KEY){
 requireThat(Buffer.isBuffer(envelope)&&envelope.length<=131072)
 let body
 try{
  const raw=JSON.parse(envelope.toString('utf8'))
  const bytes=Buffer.from(raw.payload,'base64')
  const sig=Buffer.from(raw.signature,'base64')
  requireThat(sig.length===64&&bytes.toString('base64')===raw.payload&&sig.toString('base64')===raw.signature)
  requireThat(crypto.verify(null,bytes,key,sig))
  body=JSON.parse(bytes.toString('utf8'))
 }catch{throw Error('更新签名无法验证，已拒绝安装。')}
 requireThat(body.format===1&&body.product===ID&&body.channel==='stable'&&version(body.version)&&version(body.minimum))
 requireThat(typeof body.notes==='string'&&body.notes.length<=1400&&typeof body.platform==='string')
 requireThat(Array.isArray(body.files)&&body.files.length>0&&body.files.length<=180)
 const found=new Set()
 let total=0
 for(const file of body.files){
  requireThat(approvedName(file.path)&&!found.has(file.path.toLowerCase()),'清单包含未获准或重复的文件。')
  requireThat(sha(file.sha256)&&Number.isSafeInteger(file.bytes)&&file.bytes>=0&&file.bytes<=8*1024*1024)
  found.add(file.path.toLowerCase())
  total+=file.bytes
 }
 requireThat(total<=32*1024*1024&&found.has('package.json'))
 return body
}
function ensureNormal(p,folder=false){
 const st=fs.lstatSync(p)
 requireThat(!st.isSymbolicLink()&&(folder?st.isDirectory():st.isFile()&&st.nlink===1),'程序路径存在链接或异常文件。')
}
function child(base,relative,create=false){
 // All callers supply only allow-listed ASCII program paths or local journal names.
 const parts=relative.split('/')
 requireThat(parts.every(x=>/^[A-Za-z0-9_-][A-Za-z0-9._-]*$/.test(x)),'更新路径无效。')
 let out=base
 ensureNormal(base,true)
 for(let i=0;i<parts.length;i++){
  out=path.join(out,parts[i])
  const folder=i+1<parts.length
  if(create&&folder&&!fs.existsSync(out))fs.mkdirSync(out)
  try{ensureNormal(out,folder)}catch(e){if(e.code!=='ENOENT')throw e}
 }
 return out
}
function readIfPresent(p){
 try{
  ensureNormal(p)
  requireThat(fs.statSync(p).size<=8*1024*1024,'程序文件异常过大。')
  return fs.readFileSync(p)
 }catch(e){if(e.code==='ENOENT')return null;throw e}
}
function installed(root){
 const pkg=JSON.parse(fs.readFileSync(child(root,'package.json'),'utf8'))
 requireThat(pkg.name===ID&&version(pkg.version)&&['main.cjs','entry.cjs'].includes(pkg.main),'请选择解压后的“小灵”程序目录。')
 return pkg.version
}
function plan(root,manifest,bootstrap=false){
 const current=installed(root)
 if(compare(manifest.version,current)<=0)return {mode:'current',current,files:[],bytes:0}
 if(manifest.platform!==PLATFORM||compare(current,manifest.minimum)<0)return {mode:'full',current,files:[],bytes:0}
 let mode='hot',bytes=0
 const files=[]
 for(const f of manifest.files){
  const previous=readIfPresent(child(root,f.path))
  const old=previous===null?null:digest(previous)
  if(old===f.sha256)continue
  if(PROTECTED.has(f.path)&&!(bootstrap&&compare(current,'0.6.0')<0&&previous===null)){
   return {mode:'full',current,files:[],bytes:0}
  }
  if(!f.path.startsWith('ui/')&&f.path!=='package.json')mode='restart'
  bytes+=f.bytes
  files.push({...f,old})
 }
 requireThat(files.some(f=>f.path==='package.json'),'版本记录不一致，已停止。')
 return {mode,current,files,bytes}
}
function validateFile(file,bytes,target){
 requireThat(Buffer.isBuffer(bytes)&&bytes.length===file.bytes&&digest(bytes)===file.sha256,'更新文件校验失败，未应用。')
 if(file.path==='package.json'){
  const pkg=JSON.parse(bytes.toString('utf8'))
  requireThat(pkg.name===ID&&pkg.version===target&&pkg.main==='entry.cjs','应用版本与清单不一致。')
 }
}
function put(p,bytes){
 const tmp=p+'.'+crypto.randomUUID()+'.new'
 let created=false
 try{
  const fd=fs.openSync(tmp,'wx')
  created=true
  try{fs.writeFileSync(fd,bytes);fs.fsyncSync(fd)}finally{fs.closeSync(fd)}
  fs.renameSync(tmp,p)
  created=false
 }finally{if(created&&fs.existsSync(tmp))fs.unlinkSync(tmp)}
}
function journal(root,create=false){return child(root,'data/updates/pending.json',create)}
function pending(root){
 const content=readIfPresent(journal(root))
 if(!content)return null
 const p=JSON.parse(content.toString())
 requireThat(/^backup-[0-9a-f-]{36}$/.test(p.dir)&&version(p.target)&&version(p.original)&&Array.isArray(p.files)&&p.files.length<=180)
 for(const f of p.files)requireThat(approvedName(f.path)&&sha(f.sha256)&&(f.old===null||sha(f.old)))
 return p
}
function backupPath(root,p,f,create=false){
 return child(root,'data/updates/'+p.dir+'/'+f.path,create)
}
function rollback(root){
 const p=pending(root)
 if(!p)return false
 const tasks=[]
 for(const f of p.files){
  const dest=child(root,f.path)
  const cur=readIfPresent(dest),value=cur===null?null:digest(cur)
  if(value===f.old)continue
  requireThat(value===f.sha256,'更新后文件又被修改，已保留备份并停止自动恢复。')
  const old=f.old===null?null:readIfPresent(backupPath(root,p,f))
  requireThat(f.old===null||(old&&digest(old)===f.old),'更新备份校验失败。')
  tasks.push({dest,old})
 }
 for(const {dest,old} of tasks)if(old===null)fs.unlinkSync(dest);else put(dest,old)
 fs.unlinkSync(journal(root))
 return true
}
function recover(root){
 const p=pending(root)
 if(!p)return 'none'
 if(p.pid!==process.pid){
  try{process.kill(p.pid,0);return 'busy'}catch(e){if(e.code!=='ESRCH')return 'busy'}
 }
 if(p.step==='restart'&&installed(root)===p.target){
  p.step='starting';p.pid=process.pid
  put(journal(root),Buffer.from(JSON.stringify(p)))
  return 'trying'
 }
 rollback(root)
 return 'restored'
}
function confirm(root){
 const p=pending(root)
 if(!p||p.pid!==process.pid||!['hot','starting'].includes(p.step))return false
 requireThat(installed(root)===p.target)
 for(const f of p.files)requireThat(digest(fs.readFileSync(child(root,f.path)))===f.sha256)
 fs.unlinkSync(journal(root))
 return true
}
function install(root,envelope,payload,options={}){
 const manifest=decode(envelope,options.key||KEY)
 const job=plan(root,manifest,options.bootstrap===true)
 requireThat(job.mode==='restart'||job.mode==='hot','没有可以直接应用的增量更新。')
 requireThat(!pending(root),'另一次更新未完成，请重启小灵。')
 requireThat(payload instanceof Map&&payload.size===job.files.length)
 job.files.sort((a,b)=>Number(a.path==='package.json')-Number(b.path==='package.json'))
 for(const f of job.files)validateFile(f,payload.get(f.path),manifest.version)
 const p={pid:process.pid,dir:'backup-'+crypto.randomUUID(),target:manifest.version,original:job.current,step:'writing',files:job.files}
 for(const f of p.files){
  const previous=readIfPresent(child(root,f.path))
  requireThat((previous===null?null:digest(previous))===f.old,'程序在下载期间已改变，请重新检查。')
  if(previous!==null)put(backupPath(root,p,f,true),previous)
 }
 put(child(root,'data/updates/'+p.dir+'/backup.json',true),Buffer.from(JSON.stringify(p,null,2)))
 const mark=()=>put(journal(root,true),Buffer.from(JSON.stringify(p)))
 mark()
 try{
  for(const f of p.files){
   const dest=child(root,f.path,true)
   const last=readIfPresent(dest)
   requireThat((last===null?null:digest(last))===f.old,'程序文件已变化，停止更新。')
   put(dest,payload.get(f.path))
   requireThat(digest(fs.readFileSync(dest))===f.sha256,'写入后校验失败。')
  }
  p.step=options.bootstrap?'restart':job.mode
  mark()
  return {...job,target:p.target}
 }catch(e){rollback(root);throw e}
}
function blob(f){return 'files/'+f.sha256+'/'+path.posix.basename(f.path)}
module.exports={REPO,ID,PLATFORM,KEY,compare,version,digest,approvedName,decode,child,plan,validateFile,
  installed,install,pending,confirm,recover,rollback,blob}
