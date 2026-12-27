import {icon} from './icons.js'
import {Voice} from './audio.js'
import {createMascot} from './mascot.js'
import {createJournal} from './life.js'
import {createOnline} from './online.js'
const $=id=>document.getElementById(id)
const all=s=>[...document.querySelectorAll(s)]
const txt=(id,t)=>$(id).textContent=t
const post=(cmd,fields={})=>window.ling.post({cmd,...fields})
function node(tag,cls='',value=''){
 const e=document.createElement(tag)
 e.className=cls
 if(value)e.textContent=value
 return e
}
for(const e of all('[data-icon],[data-i]'))icon(e,e.dataset.icon||e.dataset.i)
let prefs=null,items=[],editing=null,review=null,draft=null,avatar=null,ready=false
let tab='chat',expanded=true,pass=false,engine='loading',state='idle',hint='',bubble='',speaking=false
let hearing=false,ears='off',single=false,standby=false,awakeUntil=0,manualTimer,toastTimer,poseTimer
let heardSince=0
let dictating=false,dictationEnding=false
const labels={idle:'随时待命',listening:'我在听',thinking:'正在思考',done:'已完成',working:'正在处理',question:'等你回答',error:'需要处理'}
const messages={listening:'我在听。',thinking:'让我想一想…',working:'正在帮你处理。',question:'想跟你确认一下。',error:'有一步没做好。',idle:'需要帮忙，随时叫我。'}
function notice(text){
 if(!text)return
 clearTimeout(toastTimer);txt('toast',text);$('toast').hidden=false
 toastTimer=setTimeout(()=>$('toast').hidden=true,4500)
}
function dialog(title,content,callback=null,label='确认'){
 const dlg=$('dialog')
 if(dlg.open)dlg.close()
 txt('heading',title)
 if(typeof content==='string')txt('info',content)
 else $('info').replaceChildren(content)
 $('ok').hidden=!callback
 txt('ok',label)
 $('ok').onclick=()=>{dlg.close();callback?.()}
 dlg.showModal()
 $('info').scrollTop=0
}
$('back').onclick=$('close').onclick=()=>$('dialog').close()
function switchTab(next){
 tab=next
 for(const btn of all('[data-tab]'))btn.classList.toggle('active',btn.dataset.tab===next)
 for(const pane of all('.pane'))pane.hidden=pane.id!==next
 if(next==='chat')bottom()
 if(next==='memory')journal.open()
}
for(const b of all('[data-tab]'))b.onclick=()=>switchTab(b.dataset.tab)
for(const b of all('[data-folder]'))b.onclick=()=>post(b.dataset.folder)
function layout(big){
 expanded=big
 pass=false
 document.body.classList.toggle('compact',!big)
 $('toggle').title=big?'收起对话，仅保留角色':'展开对话'
 icon($('toggle'),big?'fold':'expand')
 if(big)bottom()
}
window.addEventListener('mousemove',e=>{
 if(expanded||avatar?.captured)return
 const under=document.elementFromPoint(e.clientX,e.clientY)
 const through=!under?.closest('#petTools,#petStatus,#bubble,#figure,#petDrag,#toast,dialog')
 if(pass!==through){pass=through;post('pass',{value:pass})}
})
$('toggle').onclick=()=>post('panel',{expanded:!expanded})
$('bubble').onclick=()=>{if(!expanded)post('panel',{expanded:true})}
$('hide').onclick=()=>post('hide')
$('quit').onclick=()=>post('quit')
$('engine').onclick=()=>{switchTab('settings');$('modelInfo').scrollIntoView({block:'center'})}
function refresh(){
 const mic=ears==='ready'
 const awake=Date.now()<awakeUntil
 const active=state==='thinking'||state==='working'
 const pose=hearing?'listening':state
 const seconds=hearing?Math.floor((performance.now()-heardSince)/1000):0
 const label=hearing?'正在听你说'+(seconds>=3?' · '+Math.floor(seconds/60)+':'+String(seconds%60).padStart(2,'0'):''):speaking?'正在说话':(hint||labels[state])
 const idle=state==='idle'&&!hearing&&!speaking
 document.body.dataset.state=pose
 txt('stateText',idle&&engine!=='ready'?(engine==='error'?'模型未就绪':'正在启动'):label)
 let content=dictating?(dictationEnding?'正在整理听写…':'长语音听写中，可以停顿。'):hearing?'我在听。':active?messages[pose]:bubble||messages[pose]||messages.idle
 if(!expanded&&content.length>34)content=content.slice(0,33)+'…'
 txt('bubble',content)
 $('bubble').title=bubble||''
 $('busy').hidden=!active||!!draft||!!review
 $('busy').querySelector('span').textContent=hint||labels[state]
 $('stop').classList.toggle('on',active||speaking||hearing||!!review)
 const name=prefs?.wake||'小灵'
 const micText=!mic?ears==='loading'?'正在准备语音…':'麦克风已关闭':hearing&&(single||awake||prefs.mode==='continuous'&&!standby)?'说完后自动发送':single?'说完后自动关闭':!standby&&prefs.mode==='continuous'?'连续听说中':awake?'可以继续说':'说“'+name+'”唤醒'
 txt('micStatus',dictating?'点“结束听写”后核对并发送':micText)
 let status=$('stateText')
 if(!expanded&&idle&&engine==='ready')status.textContent=micText
 $('micToggle').classList.toggle('on',ears!=='off')
 $('talk').classList.toggle('on',ears!=='off')
 $('micToggle').title=ears!=='off'?'关闭麦克风':prefs?.mode==='manual'?'按一下说话':'打开麦克风'
 $('talk').title=ears!=='off'?'关闭麦克风':'说一句，自动结束'
 icon($('micToggle'),ears!=='off'?'mic':'micOff')
 $('voiceToggle').title=prefs?.readAloud?'关闭朗读':'开启朗读'
 icon($('voiceToggle'),prefs?.readAloud?'volume':'mute')
 $('voiceToggle').classList.toggle('on',!!prefs?.readAloud)
}
function pose(kind,text=''){
 clearTimeout(poseTimer)
 state=kind;hint=text
 if(kind==='idle')bubble=''
 if(kind==='question'&&review)bubble='请看一下操作预览。'
 avatar?.act(hearing?'listening':kind,text)
 refresh()
 if(kind==='done'||kind==='listening'||kind==='error'){
  poseTimer=setTimeout(()=>{if(!speaking&&!hearing)pose('idle');else poseTimer=setTimeout(()=>{if(!review&&state===kind)pose('idle')},12000)},kind==='error'?11500:5800)
 }
}
function shutdownMic(){
 if(dictating){closeDictation(false);return}
 clearTimeout(manualTimer);awakeUntil=0;single=false
 voice.stopInput()
 if(prefs?.listen)post('settings',{settings:{listen:false}})
}
const voice=new Voice(post,(v,on)=>{
 avatar?.level(v,on)
 if(speaking!==on){speaking=on;refresh()}
},(value,error)=>{
 if(value==='error'){shutdownMic();notice(error);return}
 ears=value
 if(value==='off'){hearing=false;awakeUntil=0;standby=false}
 refresh()
},notice)
function once(){
 if(!prefs)return
 if(ears!=='off'){shutdownMic();return}
 single=true
 voice.startInput('manual')
 clearTimeout(manualTimer)
 manualTimer=setTimeout(()=>{if(single&&!hearing){shutdownMic();notice('没有听到说话声，麦克风已关闭。')}},32000)
}
function showDictation(){
 $('dictate').setAttribute('aria-pressed',String(dictating))
 $('dictate').textContent=dictationEnding?'整理中…':dictating?'结束听写':'长语音'
 $('dictate').disabled=dictationEnding
 $('message').readOnly=dictating
 $('send').disabled=$('guest').disabled=dictating
 refresh()
}
function closeDictation(resume=true){
 dictating=false;dictationEnding=false
 voice.stopInput()
 showDictation()
 if(resume&&prefs.listen&&prefs.mode!=='manual')voice.startInput(prefs.mode)
 else if(!resume&&prefs.listen)post('settings',{settings:{listen:false}})
}
$('dictate').onclick=()=>{
 if(!prefs||review||dictationEnding)return
 if(dictating){
  if(ears!=='ready'){closeDictation();return}
  dictationEnding=true;showDictation()
  post('end_dictation');return
 }
 if($('message').value.trim()){notice('请先处理输入框里的草稿。');return}
 if(hearing||state==='thinking'||state==='working'){notice('请先结束当前说话或任务。');return}
 clearTimeout(manualTimer);single=false
 dictating=true
 showDictation()
 voice.startInput('dictation')
}
$('talk').onclick=once
$('micToggle').onclick=()=>{
 if(!prefs)return
 if(ears!=='off'){shutdownMic();return}
 if(prefs.mode==='manual')once()
 else post('settings',{settings:{listen:true}})
}
$('voiceToggle').onclick=()=>{if(prefs)post('settings',{settings:{readAloud:!prefs.readAloud}})}
function stop(){
 if(dictating){closeDictation();notice('已停止听写，已识别的文字留在草稿中。');return}
 voice.silence();post('stop')
 if(single)shutdownMic()
}
$('stop').onclick=stop
document.addEventListener('keydown',e=>{
 if(e.key==='Escape'&&!$('dialog').open){e.preventDefault();stop()}
})
setInterval(()=>{
 if(hearing){refresh();return}
 if(awakeUntil&&Date.now()>=awakeUntil){awakeUntil=0;refresh()}
},800)
function bottom(){
 const feed=$('feed')
 feed.scrollTop=feed.scrollHeight
}
function newRow(role){
 const el=node('article','entry '+role)
 if(role!=='user')el.append(icon(node('span','badge'),'spark'))
 const content=node('div','copy')
 el.append(content)
 $('thread').append(el)
 $('intro').hidden=true;$('feed').hidden=false
 return content
}
function inline(target,text){
 for(const part of text.split(/(\*\*[^*\n]+\*\*|\x60[^\x60\n]+\x60)/g)){
  if(part.startsWith('**')&&part.endsWith('**')&&part.length>4)target.append(node('strong','',part.slice(2,-2)))
  else if(part.startsWith('\x60')&&part.endsWith('\x60')&&part.length>2)target.append(node('code','',part.slice(1,-1)))
  else target.append(document.createTextNode(part))
 }
}
const online=createOnline({$,all,ask,node,notice,dialog,post})
function format(el,text,web){
 el.replaceChildren()
 if(web?.sources?.length){
  el.textContent=text
  online.sources(el,web)
  return
 }
 const chunks=text.split(/\x60{3}/)
 chunks.forEach((part,i)=>{
  if(!(i%2)){inline(el,part);return}
  const split=part.indexOf('\n')
  const name=split>=0?part.slice(0,split).trim().slice(0,24):''
  const code=part.slice(split+1).replace(/\n$/,'')
  const box=node('div','code'),head=node('div','strip'),copy=node('button','','复制代码')
  copy.onclick=()=>{post('copy',{text:code});notice('代码已复制。')}
  head.append(node('span','',name||'代码'),copy)
  box.append(head,node('pre','',code))
  el.append(box)
 })
}
function showHistory(history){
 $('thread').replaceChildren()
 draft=null
 $('intro').hidden=!!history.length;$('feed').hidden=!history.length
 for(let row of history){
  const el=newRow(row.role)
  if(row.role==='user')el.textContent=row.content
  else format(el,row.content,row.web)
 }
 bottom()
}
function reset(){
 draft?.parentElement.remove();draft=null
}
function answer(e){
 const follow=!draft||$('feed').scrollHeight-$('feed').scrollTop-$('feed').clientHeight<100
 if(e.save!==false)format(draft||newRow('assistant'),e.text,e.web)
 draft=null
 bubble=e.text.replace(/\x60{3}[\s\S]*/g,'代码在对话里。').replace(/[*#\x60]/g,'').split('\n')[0].slice(0,80)
 if(e.web?.kind==='search')bubble='找到了 '+e.web.sources.length+' 条来源，可以点开查看。'
  if(e.web?.kind==='probe')bubble='刚才连通了，来源在对话里。'
 if(e.web?.kind==='page')bubble='我把这页的重点整理好了。'
 if(e.web?.kind==='news')bubble='这里有 '+e.web.sources.length+' 条新闻。'
 if(follow)bottom()
}
function ask(text){
 if(dictating){notice('请先结束听写。');return}
 if(!ready||!text.trim()||review)return
 switchTab('chat')
 post('chat',{text:text.trim()})
 $('message').value=''
}
$('compose').onsubmit=e=>{e.preventDefault();ask($('message').value)}
$('message').onkeydown=e=>{
 if(e.key==='Enter'&&!e.shiftKey&&!e.isComposing&&e.keyCode!==229){
  e.preventDefault()
  $('compose').requestSubmit()
 }
}
for(let b of all('[data-ask]'))b.onclick=()=>ask(b.dataset.ask)
$('testOnline').onclick=()=>{
 if(!ready||!prefs?.online){notice('请先开启联网查询。');return}
 if(review||draft||state==='working'||state==='thinking'){notice('请先完成或停止当前任务。');return}
 if($('message').value.trim()){notice('对话里还有草稿，请先处理后再测试。');return}
 ask('测试联网')
}
$('past').onclick=()=>post('archive')
$('new').onclick=()=>{
 if(dictating){notice('请先结束听写。');return}
 const start=()=>{post('new_chat');$('message').value=''}
 if(review||state==='working'||state==='thinking')dialog('新建对话','将停止当前任务。之前的对话可以在历史中查看。',start,'新建')
 else start()
}
function desktopReady(){
 if(!ready||dictating||hearing||review||draft||state==='working'||state==='thinking'){
  notice('请先完成当前对话或任务。');return false
 }
 if($('message').value.trim()){notice('对话里有未发送的草稿，请先处理。');return false}
 return true
}
$('pickRecycle').onclick=()=>{if(desktopReady())post('pick_recycle')}
$('listUpgrades').onclick=()=>{
 if(!prefs?.online){notice('请先开启联网查询。');return}
 if(desktopReady())ask('查看可更新软件')
}
$('getWinget').onclick=()=>{
 if(!prefs?.online){notice('请先开启联网查询。');return}
 dialog('获取 WinGet','将在默认浏览器打开微软的“应用安装程序”页面。请根据提示安装或更新。',()=>post('get_winget'),'打开微软官网')
}
function preview(p){
 review=p
 $('review').hidden=!p;$('compose').hidden=!!p
 $('picker').hidden=!p?.picture
 $('shot').removeAttribute('src')
 if($('info').querySelector('.largePicker')){$('dialog').close();$('info').replaceChildren()}
 if(!p)return
 if($('dialog').open)$('dialog').close()
 switchTab('chat')
 txt('action',p.title)
 txt('approve',p.action==='recycle_file'?'确认移入回收站':p.action==='upgrade_app'?'确认更新':'确认执行')
 txt('detail',p.detail)
 txt('stepResult',p.results||'')
 $('stepResult').hidden=!p.results
 txt('then',p.next||'请先核对操作内容')
 $('detail').scrollTop=0
 $('approve').disabled=$('deny').disabled=false
 if(p.picture){
  $('shot').src='data:image/jpeg;base64,'+p.picture
  bindPicker($('picker'))
 }
 bottom()
}
function updatePoint(){
 if(!review?.picture)return
 const pt=review.point
 for(const mark of all('#picker b,.largePicker b')){
  mark.hidden=!pt
  if(pt){mark.style.left=(pt.x/10)+'%';mark.style.top=(pt.y/10)+'%'}
 }
 $('approve').disabled=!pt
 txt('then',pt?'左起 '+pt.x/10+'% · 上起 '+pt.y/10+'% · 60 秒内有效':'请在图中点选目标')
}
function bindPicker(box){
 box.onclick=e=>{
  if(!review?.picture)return
  const r=box.querySelector('img').getBoundingClientRect()
  const norm=v=>Math.min(999,Math.max(1,Math.round(v*1000)))
  review.point={x:norm((e.clientX-r.left)/r.width),y:norm((e.clientY-r.top)/r.height)}
  updatePoint()
 }
 updatePoint()
}
$('enlarge').onclick=()=>{
 if(!review)return
 if(!review.picture){dialog(review.title,node('pre','',review.detail));return}
 const picker=node('div','largePicker'),img=node('img')
 img.src=$('shot').src;img.draggable=false
 picker.append(img,node('b'))
 dialog('单击预览图可重新标记，返回后确认执行',picker)
 bindPicker(picker)
}
function decide(approve){
 if(!review)return
 $('approve').disabled=$('deny').disabled=true
 post('decision',{id:review.id,approve,point:review.point})
}
$('approve').onclick=()=>decide(true)
$('deny').onclick=()=>decide(false)
function edit(row=null){
 editing=row?.id||null
 $('memo').value=row?.text||''
 $('cancelEdit').hidden=!row
 txt('memSave',row?'保存修改':'添加记忆')
 if(row)$('memo').focus()
}
function renderMemory(){
 const list=$('memoList'),q=$('filter').value.toLowerCase().trim()
 list.replaceChildren()
 txt('count',items.length+' 条记忆')
 for(const row of items.filter(i=>i.text.toLowerCase().includes(q))){
  const line=node('div','memory-row'),a=node('button','ico'),b=node('button','ico warn')
  a.title='编辑';b.title='删除'
  a.onclick=()=>edit(row)
  b.onclick=()=>dialog('删除记忆',row.text,()=>post('memory_remove',{id:row.id}),'删除')
  line.append(node('p','',row.text),icon(a,'edit'),icon(b,'trash'))
  list.append(line)
 }
 if(!list.childElementCount)list.append(node('p','empty',q?'没有找到相关记忆。':'可以先让我记住你希望被怎样称呼。'))
}
$('remember').onsubmit=e=>{
 e.preventDefault()
 if($('memo').value.trim())post('memory_save',{text:$('memo').value.trim(),id:editing})
}
$('cancelEdit').onclick=()=>edit()
$('filter').oninput=renderMemory
$('export').onclick=()=>post('memory_export')
$('clear').onclick=()=>dialog('清空所有对话','将删除聊天记录并停止当前任务。手动记忆、自动记忆和工作区文件会保留。自动记忆可在记忆页单独清空。此操作无法撤销。',()=>{post('clear');notice('已清空对话。')},'清空对话')
const journal=createJournal({$,node,post,dialog,notice,switchTab,ask,visible:()=>tab==='memory',canChat:()=>ready&&!review})
const fields=['name','user','persona','mode','wake','voice','sensitivity','listen','readAloud','top']
function reflect(value){
 const prev=prefs
 prefs=value
 journal.settings(value)
 online.reflect(value.online)
 for(const f of fields){
  if(prev&&prev[f]===value[f])continue
  const el=$(f)
  if(el.type==='checkbox')el.checked=value[f]
  else el.value=value[f]
 }
 for(const el of all('[data-name]'))el.textContent=value.name
 document.title=value.name+' · 桌面助手'
 $('figure').setAttribute('aria-label',value.name+(value.avatar==='shenshen'?' · 大肥鱼桌宠深深':'的三维形象'))
 $('credit').hidden=value.avatar!=='shenshen'
 for(const id of ['shenshen','original','import'])$(id).setAttribute('aria-pressed',String(value.avatar===(id==='import'?'custom':id)))
 txt('welcome',value.mode==='manual'?'可以直接打字，或点输入框旁的麦克风说一句。':value.mode==='continuous'?'可以直接打字，或打开麦克风和我连续对话。':'可以直接打字，或打开麦克风叫我“'+value.wake+'”。')
 if(!prev||prev.avatar!==value.avatar)avatar?.load(value.avatar)
 if(!prev||prev.listen!==value.listen||prev.mode!==value.mode){
  clearTimeout(manualTimer);single=false
  if(value.listen&&value.mode!=='manual')voice.startInput(value.mode)
  else if(ears!=='off')voice.stopInput()
 }
 $('listen').disabled=$('mode').value==='manual'
 refresh()
}
$('mode').onchange=()=>{
 $('listen').disabled=$('mode').value==='manual'
 if($('listen').disabled)$('listen').checked=false
}
let saving=false
$('prefs').onsubmit=e=>{
 e.preventDefault()
 const settings={}
 for(const f of fields){
  const el=$(f)
  settings[f]=el.type==='checkbox'?el.checked:el.type==='range'?Number(el.value):el.value.trim()
 }
 if(!settings.name||!settings.wake){notice('请填好助手名字和唤醒词。');return}
 saving=true;post('settings',{settings})
}
$('sample').onclick=()=>post('voice_sample',{voice:$('voice').value})
for(const id of ['original','shenshen'])$(id).onclick=()=>{
 if(prefs?.avatar!==id)post('settings',{settings:{avatar:id}})
 else avatar.load(id,true)
}
$('import').onclick=()=>post('import')
let release=null,applyWhenReady=false,checkOnEnable=false
function focusUpdates(){
 if(!expanded)post('panel',{expanded:true})
 switchTab('settings')
 $('releaseBox').scrollIntoView({block:'center',behavior:'smooth'})
}
function safeToRefresh(){
 if(!desktopReady())return false
 if(single||speaking||saving||$('memo').value.trim()||$('dialog').open||fields.some(f=>{
  const el=$(f)
  return el.type==='checkbox'?el.checked!==prefs[f]:String(el.value)!==String(prefs[f])
 })){notice('请先保存编辑内容，等语音和任务结束后再更新。');return false}
 return true
}
function showRelease(msg){
 release=msg
 const {version,target,mode,phase}=msg
 const offered=['available','full','staged'].includes(phase)
 $('updateAlerts').checked=msg.enabled
 $('checkUpdate').disabled=['checking','downloading','applying','staged'].includes(phase)
 $('checkUpdate').textContent=phase==='checking'?'正在检查…':'检查更新'
 txt('releaseVersion','v'+version)
 txt('footVersion',version)
 txt('releaseInfo',msg.message)
 $('releaseOffer').hidden=!offered
 document.querySelector('[data-tab=settings]').classList.toggle('hasUpdate',offered)
 if(offered){
  const size=msg.bytes?(' · '+(msg.bytes<1024*1024?Math.max(1,Math.ceil(msg.bytes/1024))+' KB':(msg.bytes/1024**2).toFixed(1)+' MB')):''
  txt('releaseTitle','v'+target+size)
  txt('releaseNotes',msg.notes||'已通过签名和文件校验。')
  txt('applyUpdate',mode==='full'||msg.publisher?'查看发布说明':mode==='hot'?'更新并刷新界面':'更新并重启小灵')
 }
 if(msg.announce)notice('小灵 '+target+' 可用，在设置中查看更新。')
 if(phase==='updated')notice(msg.message)
 if(phase==='staged'&&applyWhenReady){
  applyWhenReady=false
  if(safeToRefresh())post('apply_update')
 }else if(!['downloading','staged'].includes(phase))applyWhenReady=false
}
$('checkUpdate').onclick=()=>{
 if(prefs?.online&&$('onlineSettings').checked)post('check_update')
 else if($('onlineSettings').checked){
  checkOnEnable=true
  txt('releaseInfo','联网设置生效后将自动检查…')
 }
 else notice('请先打开“允许查网”。离线时不会访问更新服务器。')
}
$('updateAlerts').onchange=()=>post('update_alerts',{value:$('updateAlerts').checked})
$('applyUpdate').onclick=()=>{
 if(!release||!prefs?.online)return
 if(release.publisher||release.mode==='full'){
  dialog('查看发布说明','将在浏览器打开小灵的 GitHub 更新仓库。',()=>post('release_page'),'打开发布页')
  return
 }
 if(!safeToRefresh())return
 const snapshot=release
 const method=release.mode==='hot'?'界面会重新加载，后台模型保持运行。':'小灵会退出并自动重新启动。'
 dialog('更新至 '+release.target,method+'更新前会备份变动的程序文件，保留本机记忆、设置和工作区。',()=>{
  if(release!==snapshot||!prefs?.online||!safeToRefresh())return
  applyWhenReady=true
  if(release.phase==='staged'){applyWhenReady=false;post('apply_update')}
  else post('download_update')
 },'确认更新')
}
window.ling.listen(e=>{
 switch(e.event){
  case 'layout':layout(e.expanded);break
  case 'init':
   ready=true
   items=e.items;renderMemory()
   reflect(e.settings)
   showHistory(e.history)
   txt('path',e.workspace)
   txt('modelInfo','Qwen3.5-4B · 加载中')
   txt('device','正在检测')
   if(e.history.length){bubble='你回来啦，我们接着聊。';refresh()}
   post('interface_ready')
   break
  case 'updates':showRelease(e);break
  case 'show_updates':focusUpdates();if(prefs?.online)post('check_update');break
  case 'engine':
   engine=e.value
   $('engine').querySelector('.led').className=engine==='ready'?'led':engine==='error'?'led bad':'led wait'
   txt('model',engine==='ready'?e.model+'   ·   '+e.device:'本地模型未启动')
   txt('modelInfo',engine==='ready'?e.model+(e.vision?' · 支持看屏':''):e.text)
   txt('device',e.device||'不可用')
   if(e.text&&engine==='error'){notice(e.text);$('engine').title=e.text}
   refresh();break
  case 'user':newRow('user').textContent=e.text;bottom();break
  case 'token':{
   const follow=!draft||$('feed').scrollHeight-$('feed').scrollTop-$('feed').clientHeight<95
   if(!draft){draft=newRow('assistant');$('busy').hidden=true}
   draft.append(document.createTextNode(e.text))
   if(follow)bottom()
   break
  }
  case 'reset_draft':reset();break
  case 'reply':answer(e);break
  case 'state':pose(e.value,e.text);break
  case 'stopped':reset();preview(null);break
  case 'preview':preview(e);break
  case 'dismiss':preview(null);break
  case 'reveal':switchTab('chat');break
  case 'settings':
   reflect(e.settings)
   if(checkOnEnable){
    checkOnEnable=false
    if(prefs.online)post('check_update')
   }
   if(saving){notice('设置已保存。');saving=false}
   break
  case 'imported':if(prefs.avatar==='custom')avatar?.load('custom',true);else post('settings',{settings:{avatar:'custom'}});break
  case 'history':showHistory(e.history);break
  case 'archive':{
   let sid=-1,rows=[]
   for(let r of e.history){
    if(sid!==r.session){sid=r.session;rows.push('—— '+new Date(r.ts*1000).toLocaleString('zh-CN')+' ——')}
    rows.push((r.role==='user'?'我':prefs.name)+'\n'+r.content)
    if(r.web?.sources?.length)rows.push('来源 · '+r.web.stamp+'\n'+r.web.sources.map((s,i)=>(i+1)+'. '+s.title+'\n'+s.url).join('\n'))
   }
   dialog('最近的对话',rows.join('\n\n')||'还没有对话。');$('info').scrollTop=$('info').scrollHeight;break
  }
  case 'memory':items=e.items;edit();renderMemory();if(e.fallback)notice('本地语义检索暂不可用，已切换为关键词匹配。');break
  case 'life':journal.receive(e);break
  case 'life_dirty':if(tab==='memory')journal.open();break
  case 'hearing':
   if(e.value&&ears==='off')break
   if(e.value&&!hearing){heardSince=performance.now();clearTimeout(manualTimer)}
   hearing=e.value
   avatar?.act(hearing?'listening':state,hint);refresh();break
  case 'speech_issue':
   if(single)shutdownMic()
   notice(e.text)
   break
  case 'dictation':
  case 'dictation_done':
   if(!dictating)break
   $('message').value=e.text
   $('message').scrollTop=$('message').scrollHeight
   if(e.event==='dictation_done'){
    closeDictation()
    $('message').focus()
    notice(e.problem||'听写已完成。请核对文字，确认后发送。')
   }
   break
  case 'ears':if(ears!=='off'){if(e.value==='error'){shutdownMic();notice(e.text)}else{ears=e.value;refresh()}}break
  case 'standby':awakeUntil=0;standby=true;if(single)shutdownMic();pose('idle');break
  case 'awake':standby=false;if(single)shutdownMic();else awakeUntil=Date.now()+30000;refresh();break
  case 'micOff':shutdownMic();break
  case 'audio':voice.play(e);break
  case 'silence':voice.silence(e.serial);break
  case 'notice':saving=false;checkOnEnable=false;notice(e.text);break
 }
})
avatar=createMascot({frame:$('figure'),rig:$('rig'),host:$('fish'),notice,post})
window.ling.post({cmd:'ready'})
