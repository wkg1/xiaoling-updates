'use strict'
// Only the main process can contact the fixed public release channel.
const fs=require('node:fs'),path=require('node:path'),https=require('node:https')
const core=require('./core.cjs')
const {REPO}=core
const PAGE='https://github.com/'+REPO
const INTERVAL=60*60*1000
function get(url,signal,max){
 return new Promise((resolve,reject)=>{
  const req=https.get(url,{signal,agent:false,headers:{
   'User-Agent':'Xiaoling-Desktop-Updater','Accept':'application/vnd.github.raw+json','Accept-Encoding':'identity'
  }},res=>{
   if(res.statusCode!==200||Number(res.headers['content-length'])>max){
    res.destroy();reject(Error('更新服务暂时不可用。'));return
   }
   const chunks=[];let size=0
   res.on('data',chunk=>{
    size+=chunk.length
    if(size>max){res.destroy();reject(Error('更新文件大小异常。'));return}
    chunks.push(chunk)
   })
   res.on('error',reject)
   res.on('end',()=>res.complete?resolve(Buffer.concat(chunks)):reject(Error('下载中断。')))
  })
  const kill=setTimeout(()=>req.destroy(Error('连接更新服务超时。')),16000)
  req.once('close',()=>clearTimeout(kill))
  req.on('error',reject)
 })
}
async function readChannel(rel,limit,signal){
 if(!/^(?:channel\.json|files\/[a-f0-9]{64}\/[A-Za-z0-9_-]+\.[a-z0-9]+)$/.test(rel))throw Error('更新地址无效。')
 const suffix=rel==='channel.json'?'?t='+Math.floor(Date.now()/300000):''
 for(const base of ['https://raw.githubusercontent.com/'+REPO+'/main/'+rel+suffix,
                    'https://api.github.com/repos/'+REPO+'/contents/'+rel+'?ref=main']){
  if(signal.aborted)break
  try{return await get(base,signal,limit)}catch{}
 }
 throw Error('无法连接 GitHub 更新通道，请稍后重试。本机功能仍可使用。')
}
function manager({root,emit,reload,restart,testing=false,quiet=false,source=false,fetch=readChannel}){
 let online=false,enabled=true,timer=null,watchdog=null,busy=null,candidate=null,staged=null,closed=false
 let state={phase:'idle',message:'开启联网后可以检查更新。'}
 const alertFile=testing?'data/qa/updates/alerts-off':'data/updates/alerts-off'
 const alerts=path.join(root,alertFile)
 try{enabled=!fs.existsSync(alerts)}catch{}
 const local=()=>core.installed(root)
 function render(){
  if(!closed)emit({event:'updates',...state,enabled,online,version:local(),publisher:source})
 }
 function show(phase,message,extra={}){
  state={phase,message,...extra}
  render()
 }
 function present(announce=false){
  const {job,manifest}=candidate
  show(job.mode==='full'?'full':'available',job.mode==='full'?'此版本需要新版完整包，请查看发布说明。':'发现新版本。仅下载本机有变化的程序文件。',
    {target:manifest.version,mode:job.mode,bytes:job.bytes,notes:manifest.notes,announce})
 }
 async function check(manual=false){
  if(!online){show('idle','请先开启联网。');return}
  if(busy||staged||closed||state.phase==='applying'||(!manual&&(!enabled||testing||quiet)))return
  const controller=busy=new AbortController()
  if(manual)show('checking','正在验证公开版本清单…')
  try{
   const raw=await fetch('channel.json',131072,controller.signal)
   if(busy!==controller||!online)return
   const manifest=core.decode(raw)
   const job=core.plan(root,manifest)
   if(job.mode==='current'){
    candidate=null
    show('current','已是最新版本。',{checked:Date.now()})
   }else{
    const changed=manifest.version!==candidate?.manifest.version
    candidate={raw,manifest,job}
    present(changed)
   }
  }catch(e){
   if(busy===controller&&online){
    candidate=null
    show('error',e.message||'检查更新失败。')
   }
  }finally{if(busy===controller)busy=null}
 }
 async function download(){
  if(!online||!candidate||busy||source||staged||candidate.job.mode==='full')return
  const {raw,job,manifest}=candidate,controller=busy=new AbortController()
  try{
   const data=new Map()
   let bytes=0
   for(const f of job.files){
    if(!online||busy!==controller)return
    show('downloading','正在校验更新文件 '+(data.size+1)+' / '+job.files.length,{bytes:job.bytes,received:bytes})
    const file=await fetch(core.blob(f),f.bytes,controller.signal)
    if(!online||busy!==controller)return
    core.validateFile(f,file,manifest.version)
    data.set(f.path,file)
    bytes+=file.length
   }
   staged={raw,data}
   show('staged','更新已验证，等待应用。',{mode:job.mode,target:manifest.version,notes:manifest.notes})
  }catch(e){
   if(busy===controller&&online)show('error',e.message||'下载失败，未更改程序。')
  }finally{if(busy===controller)busy=null}
 }
 function apply(){
  if(!online||!staged||busy||source)return
  const {raw,data}=staged
  staged=null
  try{
   const result=core.install(root,raw,data)
   candidate=null
   show('applying',result.mode==='hot'?'正在刷新界面…':'正在重启小灵…')
   if(result.mode==='hot'){
    watch()
    reload()
   }else restart()
  }catch(e){show('error',e.message||'未能应用更新。')}
 }
 function watch(){
  clearTimeout(watchdog)
  watchdog=setTimeout(()=>{
   try{
    const record=core.pending(root)
    if(!record||record.pid!==process.pid)return
    core.rollback(root)
    if(record.step==='hot'){show('error','新界面未正常加载，已恢复旧版。');reload()}
    else restart()
   }catch(e){show('error','启动检查失败。请保留更新备份并重新打开应用。')}
  },45000)
  watchdog.unref?.()
 }
 function booted(){
  try{
   if(!testing&&core.confirm(root)){
    clearTimeout(watchdog)
    show('updated','已更新到 '+local()+'，对话、设置和记忆已保留。')
   }else render()
  }catch(e){show('error','新版文件核验未通过，正在准备恢复。')}
 }
 function disarm(){
  clearInterval(timer);timer=null
  busy?.abort();busy=null;candidate=null;staged=null
 }
 function schedule(){
  clearInterval(timer);timer=null
  if(!online||testing||quiet||!enabled||closed)return
  timer=setInterval(()=>check(false),INTERVAL)
  timer.unref?.()
  check(false)
 }
 function change(value){
  if(value===online)return
  online=value
  if(!online){disarm();show('idle','离线模式下不检查更新。')}
  else{show('idle','可以检查新版本。');schedule()}
 }
 function preference(value){
  const p=core.child(root,alertFile,true)
  if(value){if(fs.existsSync(p))fs.unlinkSync(p)}
  else if(!fs.existsSync(p))fs.writeFileSync(p,'1',{flag:'wx'})
  enabled=value
  if(!enabled&&busy&&state.phase!=='downloading'){
   busy.abort();busy=null
   if(state.phase==='checking')state={phase:'idle',message:'已关闭自动提醒，仍可手动检查。'}
  }
  render();schedule()
 }
 function stop(){closed=true;disarm();clearTimeout(watchdog)}
 return {change,preference,check,download,apply,booted,render,watch,stop}
}
module.exports={manager,readChannel,PAGE}
