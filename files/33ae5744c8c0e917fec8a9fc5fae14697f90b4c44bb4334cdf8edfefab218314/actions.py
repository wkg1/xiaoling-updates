"""Windows actions with local previews, single-use decisions and revision checks."""
from __future__ import annotations
import asyncio, base64, csv, ctypes, datetime, hashlib, io, json, os, re
import shutil, stat, subprocess, sys, tempfile, threading, zipfile
from pathlib import Path
from engine import HIDDEN, ROOT, new_job, Cancelled
import desktop

APPS={'calculator':'计算器','notepad':'记事本','explorer':'工作区','vscode':'VS Code','paint':'画图','backups':'备份目录'}
readonly={'read_file','list_files','time_now'}
BLOCKED=re.compile(r'(^\.|[\x00-\x1f<>:"|?*\u202a-\u202e\u2066-\u2069]|[. ]$|~\d|^(?:aux|prn|con|nul|com\d|lpt\d)(?:\.|$)|(?:password|token|secret|api_key|credential|私钥|密码|密钥)|\.(?:pem|key|pfx|env|p12)$|^(?:node_modules|__pycache__|venv)$)',re.I)
def stamp():return datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f')
def check(p):
    try:s=p.lstat()
    except FileNotFoundError:return
    if s.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT or (p.is_file() and s.st_nlink!=1):
        raise ValueError('已跳过链接文件或目录。')
    return s

def primary_image():
    from PIL import ImageGrab
    ctypes.windll.user32.SetProcessDPIAware()
    return ImageGrab.grab(all_screens=False).convert('RGB')

def screen_jpeg(image):
    small=image.copy()
    small.thumbnail((1152,720))
    out=io.BytesIO()
    small.save(out,format='JPEG',quality=90)
    return base64.b64encode(out.getvalue()).decode()

def ensure_unchanged(before,after,x,y):
    """Re-check the target just before acting, since the desktop can change."""
    from PIL import ImageChops,ImageStat
    if before.size!=after.size:raise ValueError('屏幕尺寸改变了，未点击。')
    w,h=before.size
    px,py=int(x*w/1000),int(y*h/1000)
    if not (1<=x<=999 and 1<=y<=999):raise ValueError('请选择主屏幕内的位置。')
    box=(max(px-65,0),max(py-36,0),min(px+65,w),min(py+36,h))
    diff=ImageChops.difference(before.crop(box),after.crop(box))
    if max(ImageStat.Stat(diff).mean)>4:raise ValueError('目标附近的画面已改变，未点击。请重新指定目标。')

def click_target(image,point,cancel):
    from py import computer_use_tool
    if not computer_use_tool._check_gui():raise ValueError('无法使用鼠标。')
    if not isinstance(point,dict) or any(type(point.get(k)) is not int for k in ('x','y')):
        raise ValueError('没有指定点击位置。')
    x,y=point['x'],point['y']
    ensure_unchanged(image,primary_image(),x,y)
    if cancel.is_set():raise Cancelled()
    try:
        result=asyncio.run(computer_use_tool.mouse_click(x=x,y=y))
    except Exception:
        raise ValueError('鼠标动作中止。请检查屏幕位置。') from None
    if 'LAST_ACTION: CLICK' not in result:raise ValueError('本次单击未完成。')
    return f'已在主屏幕左起 {x/10:g}%、上起 {y/10:g}% 处单击一次。'

def window_map():
    import win32gui
    items={}
    def collect(hwnd,_):
        if win32gui.IsWindowVisible(hwnd):
            title=win32gui.GetWindowText(hwnd).strip()
            if title and title!='Program Manager':items[hwnd]=title
    win32gui.EnumWindows(collect,None)
    return items

def app_launch(app,work,save):
    system=Path(os.environ['SystemRoot'])
    if app in ('explorer','backups'):
        args=[system/'explorer.exe',work if app=='explorer' else save]
    elif app=='vscode':
        cmd=shutil.which('code.cmd')
        if not cmd or not (exe:=Path(cmd).parent.parent/'Code.exe').is_file():raise ValueError('电脑上没有找到 VS Code。')
        args=[exe,work]
    else:
        args=[system/'System32'/dict(notepad='notepad.exe',calculator='calc.exe',paint='mspaint.exe')[app]]
    subprocess.Popen([str(x) for x in args],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,cwd=system)
    return '已请求 Windows 打开'+APPS[app]+'。'

def run_script(p,source,work,cancel):
    # The gate sees exactly the source displayed to the user, even if the file changes.
    with tempfile.TemporaryFile() as sink:
        proc=subprocess.Popen([sys.executable,'-I','-B','-u','-X','utf8',str(ROOT/'run_local.py'),str(p)],
            cwd=work, stdin=subprocess.PIPE,stdout=sink,stderr=subprocess.STDOUT,creationflags=HIDDEN,
            env={k:v for k,v in os.environ.items() if k.upper() in {'TEMP','TMP','WINDIR','SYSTEMROOT','NUMBER_OF_PROCESSORS','PROCESSOR_ARCHITECTURE'}})
        job=None
        try:
            job=new_job(proc)
            proc.stdin.write(source)
            proc.stdin.close()
            for _ in range(250):
                if cancel.wait(.1):raise Cancelled()
                if os.fstat(sink.fileno()).st_size>1024*1024:raise ValueError('输出太多，已终止运行。')
                if proc.poll() is not None:break
            else:raise ValueError('脚本运行超过 25 秒，已停止。')
            sink.seek(0)
            result=sink.read(12000).decode('utf-8','replace').strip()
            return ('运行成功' if proc.returncode==0 else '运行失败，退出码 '+str(proc.returncode))+' · '+p.name+'\n'+(result or '没有控制台输出。')
        finally:
            if job:job.Close()
            if proc.poll() is None:proc.kill()
            proc.wait(timeout=3)

class Actions:
    def __init__(self,work,storage):
        self.work=Path(work).absolute()
        self.online=lambda:False
        self.save=Path(storage).absolute()/'backups'
        for folder in [self.work,self.save]:
            folder.mkdir(parents=True,exist_ok=True)
            check(folder)
            if folder.resolve()!=folder:raise ValueError('工作区路径已改变。')

    def path(self,name):
        if not isinstance(name,str) or len(name)>220 or name.startswith(('/','\\')):raise ValueError('请使用工作区里的相对路径。')
        path=self.work
        check(path)
        for part in name.replace('\\','/').split('/'):
            if part in ('.',''):continue
            if BLOCKED.search(part) or (hasattr(os.path,'isreserved') and os.path.isreserved(part)):
                raise ValueError('无法访问该路径，请使用工作区内普通文件的相对路径。')
            path=path/part
            check(path)
        if not path.resolve().is_relative_to(self.work):raise ValueError('请把需要处理的文件放进工作区。')
        return path

    def inventory(self,root,recursive):
        rows=[]; stack=[root]; skipped=0
        while stack:
            folder=stack.pop()
            if not folder.is_dir():raise ValueError('没有找到这个文件夹。')
            for p in folder.iterdir():
                if len(rows)+skipped>=5000:raise ValueError('目录超过 5000 个条目，请缩小工作范围。')
                if BLOCKED.search(p.name):
                    skipped+=1
                    continue
                try:s=check(p)
                except (ValueError,OSError):
                    skipped+=1
                    continue
                if not s:continue
                directory=p.is_dir()
                if directory and recursive:stack.append(p)
                rows.append((p.relative_to(self.work).as_posix(),directory,s.st_size,s.st_mtime_ns))
        return sorted(rows),skipped

    def prepare(self,name,arg,cancel=None):
        ctx={}
        check(self.save)
        check(self.work)
        if name=='recycle_file':
            title,detail,ctx=desktop.recycle_preview(arg['path'],self.work)
        elif name=='upgrade_app':
            title,detail,ctx=desktop.upgrade_preview(arg['app'],lambda:self.online() and not (cancel and cancel.is_set()))
        elif name in ('read_file','write_file','run_python'):
            p=self.path(arg.get('path'))
            if p==self.work or p.is_dir():raise ValueError('请指定一个文件名。')
            if p.exists() and p.stat().st_size>65536:raise ValueError('只支持 64 KB 以内的文本文件。')
            raw=p.read_bytes() if p.exists() else None
            if raw is None and name!='write_file':raise ValueError('工作区里没有找到 '+p.name)
            try:body=(raw or b'').decode('utf-8-sig')
            except UnicodeError:raise ValueError('文件不是 UTF-8 文本。') from None
            ctx=dict(path=str(p),old=body,sha=hashlib.sha256(raw).hexdigest() if raw is not None else None)
            if name=='write_file':
                new=arg.get('content')
                if not isinstance(new,str) or '\x00' in new or len(new.encode())>65536:raise ValueError('内容为空、过大或含有二进制数据。')
                if p.suffix.lower() not in ('.py','.js','.ts','.json','.txt','.csv','.md','.html','.css','.xml','.yaml','.yml','.toml','.sql','.cpp','.c','.rs','.go','.java','.log','.ini','.vue','.jsx','.tsx','.svg','.srt'):
                    raise ValueError('请使用常见文本、代码或数据文件扩展名。')
                title=('新建 ' if raw is None else '覆盖 ')+arg['path']
                detail=('覆盖前会将旧版保存到备份目录。\n' if raw is not None else '')+'完整内容\n\n'+new
            elif name=='run_python':
                if p.suffix.lower()!='.py':raise ValueError('这里只能运行工作区内的 Python 脚本。')
                title='运行 '+arg['path']
                detail='请检查完整代码。将使用本机 Python，限制常用网络和外部进程调用，限时 25 秒。脚本没有系统级沙盒保护。\n\n'+body
            else:title,detail='读取 '+arg['path'],body
        elif name in ('list_files','backup','report'):
            root=self.path(arg.get('path','.') if name=='list_files' else '.')
            rows,skip=self.inventory(root,name!='list_files')
            ctx=dict(rows=rows,skip=skip)
            total=sum(r[2] for r in rows if not r[1])
            files=sum(not r[1] for r in rows)
            if name=='list_files':
                detail='\n'.join(k+('/' if d else '  '+str(n)+' 字节') for k,d,n,_ in rows[:120]) or '这个文件夹里没有可列出的文件。'
                if len(rows)>120:detail+='\n仅显示前 120 个条目。'
                title='工作区文件'
            else:
                if name=='backup' and total>256*1024**2:raise ValueError('单次最多备份 256 MB。')
                title='备份工作区' if name=='backup' else '生成文件清单'
                detail=('将在备份目录创建 ZIP 压缩包。' if name=='backup' else '将在工作区里生成 CSV 文件，包含文件名、大小与修改时间。')+f'\n共 {files} 个文件，{total:,} 字节。跳过 {skip} 个隐藏、依赖、敏感或链接条目。'
        elif name=='open_app':
            if arg.get('app') not in APPS:raise ValueError('这个应用暂未加入常用软件。')
            title='打开'+APPS[arg['app']]
            detail=title
        elif name=='time_now':
            title=detail=datetime.datetime.now().strftime('%Y年%m月%d日 %H:%M')
        elif name=='list_windows':
            title,detail='查看窗口列表','读取当前可见窗口标题。'
        elif name=='focus_window':
            label=arg.get('title','').strip()
            hits=[(h,t) for h,t in window_map().items() if label and label.lower() in t.lower()]
            if len(hits)!=1:raise ValueError('没有唯一匹配的窗口。请说“查看窗口列表”，再指定完整标题。')
            ctx['hwnd']=hits[0][0]
            title,detail='切换窗口',hits[0][1]
        elif name in ('screen','locate'):
            title='查看主屏幕' if name=='screen' else '定位屏幕上的目标'
            detail='请先把目标窗口放在主屏幕。确认后小灵会短暂隐藏，在本机截取并分析画面，不保存截图。'
            if name=='locate':
                detail+='\n目标为“'+arg['target']+'”。我会先标出位置，再等你确认点击。点击前会再次取图，核对目标是否变化。'
        else:raise ValueError('该操作暂未支持。')
        key=hashlib.sha256(json.dumps([name,arg,ctx],sort_keys=True).encode()).hexdigest()
        return dict(title=title,detail=detail,stamp=key,ctx=ctx)

    def execute(self,name,arg,key,cancel=None):
        if cancel is None:cancel=threading.Event()
        prev=self.prepare(name,arg,cancel)
        if prev['stamp']!=key:
            if name=='upgrade_app':raise ValueError('软件或可用版本在预览后发生了变化，已停止更新，请重新核对。')
            raise ValueError('文件或窗口在预览后发生了变化，请重新发起任务。')
        if cancel.is_set():raise Cancelled()
        ctx=prev['ctx']
        if name=='recycle_file':return desktop.recycle(ctx)
        if name=='upgrade_app':return desktop.upgrade(ctx,lambda:self.online() and not cancel.is_set())
        if name in readonly:return prev['detail']
        if name=='open_app':return app_launch(arg['app'],self.work,self.save)
        if name=='write_file':
            p=Path(ctx['path'])
            p.parent.mkdir(parents=True,exist_ok=True)
            self.path(arg['path'])
            data=arg['content'].encode()
            if ctx['sha'] is None:
                with p.open('xb') as f:f.write(data)
                return '已创建 '+str(p)
            backup=self.save/(stamp()+'-'+p.name+'.bak')
            shutil.copyfile(p,backup)
            with tempfile.NamedTemporaryFile(dir=p.parent,delete=False) as f:
                f.write(data); temp=Path(f.name)
            try:
                if self.prepare(name,arg)['stamp']!=key:raise ValueError('原文件已被修改，未覆盖。')
                os.replace(temp,p)
            finally:temp.unlink(missing_ok=True)
            return '已更新 '+str(p)+'\n原件已备份至 '+str(backup)
        if name=='run_python':return run_script(Path(ctx['path']),ctx['old'].encode(),self.work,cancel)
        if name in ('report','backup'):
            if name=='report':
                target=self.work/('文件清单-'+stamp()+'.csv')
                with target.open('x',encoding='utf-8-sig',newline='') as f:
                    csvout=csv.writer(f)
                    csvout.writerow(['文件名','字节数','修改时间'])
                    for file,d,n,t in ctx['rows']:
                        if not d:csvout.writerow([("'"+file if file.lstrip().startswith(('=','+','-','@')) else file),n,datetime.datetime.fromtimestamp(t/1e9).isoformat(' ','seconds')])
            else:
                target=self.save/('工作区-'+stamp()+'.zip')
                try:
                    with zipfile.ZipFile(target,'x',zipfile.ZIP_DEFLATED,compresslevel=3) as z:
                        for file,d,n,t in ctx['rows']:
                            if cancel.is_set():raise Cancelled()
                            src=self.path(file)
                            if src.stat().st_mtime_ns!=t:raise ValueError('文件内容已改变，已取消备份。')
                            z.write(src,file)
                except Exception:
                    target.unlink(missing_ok=True)
                    raise
            return '已保存至 '+str(target)
        if name=='list_windows':return '\n'.join(list(window_map().values())[:90]) or '当前没有可见窗口。'
        if name=='focus_window':
            import win32gui,win32con
            handle=ctx['hwnd']
            if win32gui.IsIconic(handle):win32gui.ShowWindow(handle,win32con.SW_RESTORE)
            win32gui.SetForegroundWindow(handle)
            return '已切换到 '+prev['detail']
        if name in ('screen','locate'):return primary_image()
