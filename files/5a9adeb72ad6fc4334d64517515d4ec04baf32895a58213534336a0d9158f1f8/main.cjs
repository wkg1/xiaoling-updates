// Xiaoling. The renderer stays offline even when the public reader is enabled.
const {app, BrowserWindow, session, ipcMain, dialog, Menu, Tray, nativeImage, screen, protocol, shell} = require('electron');
const {spawn} = require('node:child_process');
const fs = require('node:fs'), path = require('node:path'), readline = require('node:readline');
const root=__dirname, ui=path.join(root,'ui'), data=path.join(root,'data');
const testing=false;
const bootCheck=!testing&&process.env.XIAOLING_SELF_CHECK==='boot';
const custom=testing?path.join(root,'形象','小灵.vrm'):path.join(data,'custom.vrm');
if(testing||bootCheck){
 app.commandLine.appendSwitch('use-fake-device-for-media-stream');
 app.commandLine.appendSwitch('mute-audio');
 if(process.argv.includes('--voice-test')||process.argv.includes('--web-voice')){
   const fixture=testing&&process.argv.includes('--long-voice')?'long-mic.wav':process.argv.includes('--web-voice')?'web-mic.wav':'mic.wav';
   app.commandLine.appendSwitch('use-file-for-fake-audio-capture',path.join(data,'qa',fixture)+'%noloop');
 }
}
app.setName('小灵');
fs.mkdirSync(path.join(data,'profile'),{recursive:true});
app.setPath('userData',path.join(data,testing?'test-ui':'profile'));
app.setAppUserModelId('Xiaoling.Offline.Desktop');
app.commandLine.appendSwitch('disable-background-networking');
app.commandLine.appendSwitch('disable-component-update');
app.commandLine.appendSwitch('disable-sync');
app.commandLine.appendSwitch('disable-domain-reliability');
app.commandLine.appendSwitch('disable-features','MediaRouter,OptimizationHints,AutofillServerCommunication,Translate');
app.commandLine.appendSwitch('autoplay-policy','no-user-gesture-required');
app.commandLine.appendSwitch('host-resolver-rules','MAP * ~NOTFOUND');
protocol.registerSchemesAsPrivileged([{scheme:'ling', privileges:{standard:true,secure:true,supportFetchAPI:true,corsEnabled:true,stream:true}}]);
let win,svc,tray,quitting=false,expanded=true,hideId=null,restoreTimer=null,drag=null;
let online=false;
const channel=require('./updater/host.cjs')
let updates=null
let interactiveTask=false
const sourceUrls=new Set();
function recordSources(msg){
  if(msg.event==='init'||msg.event==='history')sourceUrls.clear();
  const rows=msg.event==='reply'?[msg]:['init','history'].includes(msg.event)?msg.history:[];
  for(const row of rows||[]){
    for(const s of row.web?.sources||[]){
      if(typeof s.url==='string'&&s.url.length<=2048)sourceUrls.add(s.url);
      if(sourceUrls.size>1500)sourceUrls.delete(sourceUrls.values().next().value);
    }
  }
}
function externalSource(raw){
  if(!online||!sourceUrls.has(raw)||!/^https:\/\/[a-z0-9.-]+\//i.test(raw)||/[\s\\\u0000-\u001f]/.test(raw))return false;
  let url;
  try{url=new URL(raw)}catch{return false}
  return url.protocol==='https:'&&!url.username&&!url.password&&!url.port&&
    /\.[a-z][a-z0-9-]+$/.test(url.hostname)&&!/\.(localhost|internal|lan|local|home|invalid|test|arpa|onion)$/.test(url.hostname);
}
function restorePanel(){
  if(!restoreTimer)return;
  clearTimeout(restoreTimer);restoreTimer=null;
  if(!testing&&!quitting&&!win.isDestroyed())win.showInactive();
}
function emit(msg){ if(win&&!win.isDestroyed()) win.webContents.send('event',msg) }
function incoming(cmd){ if(svc?.stdin.writable)svc.stdin.write(JSON.stringify(cmd)+'\n') }
function backend(){
  if(testing)fs.mkdirSync(path.join(data,'qa'),{recursive:true});
  const log=path.join(data,testing?'qa':'','desktop.log');
  const err=fs.openSync(log,'w');
  const env={...process.env,PYTHONUTF8:'1',PYTHONNOUSERSITE:'1'};
  for (let k of Object.keys(env))if(/(_key|_secret|_token|_proxy)$/i.test(k))delete env[k];
  svc=spawn(path.join(root,'runtime/python/python.exe'),['-I','-X','utf8','-u',path.join(root,'bridge.py'),...(testing?['--smoke']:[])],
    {cwd:root,windowsHide:true,stdio:['pipe','pipe',err],env});
  fs.closeSync(err);
  svc.stdin.on('error',()=>{});
  readline.createInterface({input:svc.stdout,crlfDelay:Infinity}).on('line',line=>{
    let msg;
    try{msg=JSON.parse(line)}catch{return}
    if(msg.event==='restore'){restorePanel();return}
    if(msg.event==='preview'||msg.event==='reveal'||msg.event==='show_updates'){
      resize(true);
      if(!testing&&!win.isVisible())win.showInactive();
    }
    if(msg.event==='preview')hideId=msg.hideFor?msg.id:null;
    if(['dismiss','stopped','reply'].includes(msg.event)){hideId=null;interactiveTask=false}
    if(msg.event==='preview')interactiveTask=true
    if(msg.event==='state'&&msg.value!=='question')interactiveTask=['thinking','working'].includes(msg.value)
    recordSources(msg);
    if(msg.event==='settings'||msg.event==='init'){
      online=msg.settings.online===true;
      updates?.change(online)
      win.setAlwaysOnTop(msg.settings.top);
      if(msg.event==='init')resize(msg.settings.listen?false:expanded);
    }
    emit(msg);
  });
  const failure=()=>{online=false;updates?.change(false);if(!quitting)emit({event:'engine',value:'error',text:'服务已停止，请重启小灵。详情见 data/desktop.log。'})};
  svc.on('exit',failure);svc.on('error',failure);
}
function resize(big,first=false){
  drag=null;
  expanded=big;
  const old=win.getBounds();
  const area=(first?screen.getPrimaryDisplay():screen.getDisplayMatching(old)).workArea;
  const width=Math.min(area.width,big?868:308);
  const height=Math.min(area.height,big?668:487);
  const x=Math.max(area.x,Math.min(area.x+area.width-width,first?area.x+area.width-width-20:old.x+old.width-width));
  const y=Math.max(area.y,Math.min(area.y+area.height-height,first?area.y+area.height-height-14:old.y+old.height-height));
  win.setBounds({width,height,x,y});
  win.setIgnoreMouseEvents(false);
  emit({event:'layout',expanded:big});
}
function show(big=true) {
  if(win.isMinimized())win.restore();
  win.show();resize(big);win.focus();
}
function quit(){
  if(quitting)return;
  quitting=true;
  updates?.stop()
  if(svc&&!svc.killed){
    svc.once('exit',()=>app.quit());
    incoming({cmd:'quit'});
    setTimeout(()=>{if(svc?.exitCode===null)svc.kill();app.quit()},3500);
  }else app.quit();
}
function register(){
  protocol.handle('ling',async request=>{
    try{
      const url=new URL(request.url);
      if(url.hostname!=='ui')throw Error('origin');
      const part=decodeURIComponent(url.pathname).slice(1);
      if(!part||part.includes('..')||part.includes('\\')||part.includes(':'))throw Error('path');
      const file=part==='custom.vrm'?custom:path.resolve(ui,part);
      if(file!==custom&&!file.startsWith(ui+path.sep))throw Error('path');
      const mime={'.html':'text/html; charset=utf-8','.js':'text/javascript; charset=utf-8','.css':'text/css; charset=utf-8','.svg':'image/svg+xml','.png':'image/png','.webm':'video/webm','.webp':'image/webp','.vrm':'model/gltf-binary','.wasm':'application/wasm'}[path.extname(file)]||'application/octet-stream';
      const body=await fs.promises.readFile(file);
      return new Response(body,{headers:{'Content-Type':mime,'Cache-Control':'no-store','X-Content-Type-Options':'nosniff'}});
    }catch{return new Response('Not found',{status:404})}
  });
  const s=session.defaultSession;
  s.webRequest.onBeforeRequest((req,done)=>done({cancel:!(/^(ling:\/\/ui\/|blob:ling:\/\/ui\/|data:|devtools:)/.test(req.url))}));
  s.setPermissionCheckHandler((wc,perm,origin)=>wc===win?.webContents&&perm==='media'&&origin.startsWith('ling://ui'));
  s.setPermissionRequestHandler((wc,perm,cb,details)=>{
    cb(wc===win?.webContents&&perm==='media'&&wc.getURL().startsWith('ling://ui/')&&details.mediaTypes?.includes('audio')&&!details.mediaTypes?.includes('video'));
  });
  ipcMain.on('request',async(e,msg)=>{
    if(e.sender!==win.webContents||e.senderFrame!==win.webContents.mainFrame||!msg||typeof msg.cmd!=='string')return;
    try{
      switch(msg.cmd){
        case 'ready':
          emit({event:'layout',expanded});
          if(!svc)backend();else incoming({cmd:'sync'});
          break;
        case 'interface_ready':
          updates.booted()
          if(process.env.XIAOLING_RESTORED==='yes'){
            emit({event:'notice',text:'上次更新未正常启动，已恢复原版程序。'})
            delete process.env.XIAOLING_RESTORED
          }
          break;
        case 'check_update':await updates.check(true);break;
        case 'update_alerts':updates.preference(msg.value===true);break;
        case 'download_update':if(online)await updates.download();break;
        case 'apply_update':
          if(interactiveTask)throw Error('请先完成当前任务，再应用更新。')
          if(online)updates.apply()
          break;
        case 'release_page':if(online&&!testing)await shell.openExternal(channel.PAGE);break;
        case 'panel':resize(!!msg.expanded);break;
        case 'pass':if(!drag)win.setIgnoreMouseEvents(!!msg.value,{forward:true});break;
        case 'petDrag':{
          if(msg.phase==='end'){drag=null;break}
          const point=screen.getCursorScreenPoint();
          if(msg.phase==='begin'){drag={origin:point,box:win.getBounds()};break}
          if(!drag||msg.phase!=='move')break;
          const area=screen.getDisplayNearestPoint(point).workArea,box=drag.box;
          const x=Math.max(area.x,Math.min(area.x+area.width-box.width,box.x+point.x-drag.origin.x));
          const y=Math.max(area.y,Math.min(area.y+area.height-box.height,box.y+point.y-drag.origin.y));
          win.setPosition(Math.round(x),Math.round(y));break;
        }
        case 'hide':win.hide();break;
        case 'quit':quit();break;
        case 'copy':require('electron').clipboard.writeText(String(msg.text||'').slice(0,65000));break;
        case 'openSource':
          if(!externalSource(msg.url))throw Error('当前处于离线模式，或链接不在本次对话的来源里。');
          if(testing)emit({event:'notice',text:'测试中未打开浏览器。'});
          else await shell.openExternal(msg.url);
          break;
        case 'settings':
          if(msg.settings?.online===false){online=false;updates.change(false)}
          incoming(msg);break;
        case 'work':await shell.openPath(path.join(root,'work'));break;
        case 'backups':await shell.openPath(path.join(data,'backups'));break;
        case 'pick_recycle':{
          const result=await dialog.showOpenDialog(win,{title:'选择一个文件，核对后移入回收站',buttonLabel:'查看操作预览',properties:['openFile','dontAddToRecent','noResolveAliases']});
          if(!result.canceled&&result.filePaths.length===1){
            const file=result.filePaths[0];
            if(!/^[A-Za-z]:[\\/]/.test(file)||file.length>245||/[\x00-\x1f]/.test(file))throw Error('请选择本机磁盘上的普通文件。');
            incoming({cmd:'chat',text:'移入回收站 “'+file+'”'});
          }
          break;
        }
        case 'get_winget':
          if(!online)throw Error('请先打开联网开关。');
          if(!testing)await shell.openExternal('https://apps.microsoft.com/detail/9nblggh4nns1');
          break;
        case 'import':{
          const ret=await dialog.showOpenDialog(win,{title:'导入你自己的 VRM 形象',properties:['openFile'],filters:[{name:'VRM',extensions:['vrm']}]});
          if(ret.canceled)return;
          const p=ret.filePaths[0];
          if(!p.toLowerCase().endsWith('.vrm')||p.startsWith('\\')||fs.statSync(p).size>80*1024*1024)throw Error('请选择本机 80 MB 以内的 VRM 文件。');
          const buf=await fs.promises.readFile(p);
          if(buf.toString('ascii',0,4)!=='glTF'||buf.readUInt32LE(8)!==buf.length)throw Error('无法读取这个 VRM 文件。');
          const j=JSON.parse(buf.toString('utf8',20,20+buf.readUInt32LE(12)));
          if(!j.extensions?.VRMC_vrm&&!j.extensions?.VRM)throw Error('请导入具有人形骨骼的 VRM 文件。');
          if([...(j.images||[]),...(j.buffers||[])].some(i=>i.uri&&!String(i.uri).startsWith('data:')))throw Error('请使用贴图已嵌入、无需联网的 VRM 文件。');
          await fs.promises.writeFile(custom,buf);
          emit({event:'imported'});break;
        }
        case 'mic':
          if(tray){
            tray.setToolTip(msg.enabled?'小灵 · 麦克风已开启':'小灵 · 麦克风已关闭');
          }
          incoming(msg);break;
        case 'decision':
          if(msg.approve===true&&hideId&&hideId===msg.id&&!testing){
            win.hide();
            restoreTimer=setTimeout(restorePanel,3500);
            await new Promise(r=>setTimeout(r,290));
          }
          incoming(msg);break;
        default:if(['chat','new_chat','clear','archive','pcm','end_dictation','stop','voice_sample','memory_save','memory_remove','memory_export','life'].includes(msg.cmd))incoming(msg);
      }
    }catch(err){emit({event:'notice',text:err.message})}
  });
}
if(!app.requestSingleInstanceLock())app.quit();
else{
 app.on('second-instance',()=>{if(win)show(true)});
 app.whenReady().then(async()=>{
   updates=channel.manager({root,emit,testing,quiet:bootCheck,source:fs.existsSync(path.join(root,'tools/release/pack.py')),
     reload:()=>win.webContents.reloadIgnoringCache(),
     restart:()=>{app.relaunch();quit()}})
   if(!testing&&require('./updater/core.cjs').pending(root))updates.watch()
   register();
   const icon=nativeImage.createFromPath(path.join(ui,'tray.png'));
   win=new BrowserWindow({width:868,height:668,transparent:true,frame:false,resizable:false,
      backgroundColor:'#00000000',hasShadow:false,autoHideMenuBar:true,show:false,alwaysOnTop:!testing,
      title:'小灵 · 桌面助手',icon,webPreferences:{preload:path.join(root,'preload.cjs'),sandbox:true,
          contextIsolation:true,nodeIntegration:false,webSecurity:true,backgroundThrottling:false,devTools:false,spellcheck:false}});
   win.setMenu(null);resize(true,true);
   win.webContents.setWindowOpenHandler(()=>({action:'deny'}));
   win.webContents.on('will-navigate',e=>e.preventDefault());
   win.on('close',e=>{if(!quitting){e.preventDefault();quit()}});
   if(!testing){
     tray=new Tray(icon);
     tray.setToolTip('小灵 · 麦克风已关闭');
     tray.setContextMenu(Menu.buildFromTemplate([
       {label:'打开对话',click:()=>show(true)},{label:'仅显示桌面角色',click:()=>show(false)},
       {label:'停止回答',click:()=>incoming({cmd:'stop'})},
       {label:'关闭麦克风',click:()=>emit({event:'micOff'})},{type:'separator'},
       {label:'退出小灵',click:quit}]));
     tray.on('click',()=>show(true));
     if(!bootCheck)win.once('ready-to-show',()=>win.show());
     else require('./tools/boot.cjs')(win,quit,tray);
   }

   await win.loadURL('ling://ui/index.html');
 });
 app.on('window-all-closed',quit);
 app.on('will-quit',()=>{tray?.destroy();if(svc?.exitCode===null)svc.kill()});
}
