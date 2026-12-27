// Minimal, stable entry point. Recovery is independent of UI and Python code.
'use strict'
const control=require('./updater/core.cjs')
const {app,dialog}=require('electron')
let start
try{
 const isolated=process.argv.includes('--smoke')&&require('node:fs').existsSync(require('node:path').join(__dirname,'tools/smoke.cjs'))
 start=isolated?'none':control.recover(__dirname)
 if(start==='restored')process.env.XIAOLING_RESTORED='yes'
 require('./main.cjs')
}catch(e){
 try{
  if(start==='trying'&&control.rollback(__dirname)){
   app.relaunch()
   app.exit(0)
  }else throw e
 }catch{
  dialog.showErrorBox('小灵启动提示','无法正常启动。请保留程序目录里的 data 和 work，再用可信的完整包恢复程序。')
  app.exit(1)
 }
}
