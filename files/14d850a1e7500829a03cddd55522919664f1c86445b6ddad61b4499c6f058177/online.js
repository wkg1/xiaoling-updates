import {icon} from './icons.js'

// Only local text is rendered here. Even the source preview is an offline view.
export function createOnline({$,all,ask,node,notice,dialog,post}){
 let enabled=null
 const change=value=>post('settings',{settings:{online:value}})
 const toggle=$('online'), setting=$('onlineSettings')
 toggle.onclick=()=>change(!enabled)
 setting.onchange=()=>change(setting.checked)
 function reflect(value){
  const on=value===true
  if(on===enabled)return
  toggle.disabled=false
  toggle.setAttribute('aria-checked',String(on))
  toggle.title=on?'已允许联网查询，点击切回离线':'允许搜资料、查天气及阅读公开网页。查询内容会发送给相应网站'
  setting.checked=on
  $('netStatus').textContent=on?'本地模型 · 可查网':'本机离线运行'
  for(const el of all('[data-offline]'))el.hidden=on
  for(const el of all('[data-online]'))el.hidden=!on
  $('message').placeholder=on?'可以说“联网查…”或发一个公开网页链接':'把你的想法告诉我…'
  if(enabled!==null)notice(on?'已允许查网。可在设置中管理更新提醒。':'已切回离线模式。')
  enabled=on
 }
 function preview(item,web){
  const box=node('div','source-preview')
  box.append(node('strong','',item.title))
  if(item.excerpt)box.append(node('p','',item.excerpt))
  box.append(node('p','source-meta',[item.kind,item.date,'查询于 '+web.stamp].filter(Boolean).join(' · ')))
  box.append(node('div','source-url',item.url))
  const bar=node('div','line')
  const copy=node('button','plain','复制链接')
  copy.onclick=()=>{post('copy',{text:item.url});copy.textContent='已复制'}
  bar.append(copy)
  if(enabled&&web.kind!=='weather'){
   const read=node('button','plain',web.kind==='page'?'重新读取':'让小灵读这篇')
   read.onclick=()=>{
    if(!enabled){notice('请先开启联网查询。');return}
    if(!$('review').hidden||$('message').value.trim()){
     read.textContent='请先处理当前输入或任务'
     return
    }
    $('dialog').close()
    ask('请总结这个网页 '+item.url)
   }
   bar.append(read)
  }
  box.append(bar)
  box.append(node('p','source-note',enabled?'打开原文将使用系统浏览器，浏览器会按自己的设置访问该网站。':'当前为离线模式，只显示保存在本机的来源信息。'))
  dialog('查看来源',box,enabled?()=>{
    if(enabled)post('openSource',{url:item.url})
    else notice('请先开启联网查询。')
  }:null,'在浏览器打开')
 }
 function sources(el,web){
  const rows=web.sources.slice(0,5)
  const group=node('div','web-results')
  group.setAttribute('role','group')
  group.setAttribute('aria-label','网页来源')
  const head=node('div','web-label')
  const time=web.stamp?.slice(0,10)===new Date().toLocaleDateString('sv-SE')?web.stamp.slice(-5):web.stamp
  head.append(icon(node('i'),'globe'),node('span','',web.label+' · '+rows.length+' 个来源'),node('time','',time+' 查询'))
  group.append(head)
  rows.forEach((item,index)=>{
   let url
   try{url=new URL(item.url)}catch{return}
   if(url.protocol!=='https:'||url.username||url.password)return
   const row=node('button','source-row')
   const domain=url.hostname.replace(/^www\./,'')
   row.title=item.title+'\n'+domain+' · 查看来源'
   row.setAttribute('aria-label','查看来源 '+(index+1)+'，'+item.title+'，'+domain)
   row.append(node('b','',String(index+1)),node('span','',item.title),node('small','',domain),icon(node('i'),'arrowOut'))
   row.onclick=()=>preview(item,web)
   group.append(row)
  })
  el.append(group)
 }
 return {reflect,sources}
}
