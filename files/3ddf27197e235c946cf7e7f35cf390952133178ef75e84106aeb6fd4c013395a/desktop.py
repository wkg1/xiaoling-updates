"""Explicit single-item Windows tasks. These are never offered as model tools."""
from __future__ import annotations
import base64, ctypes, datetime, json, os, re, stat, subprocess, threading, time, uuid
from pathlib import Path
from engine import Cancelled,HIDDEN,ROOT

FOLDERS={
    '桌面':'B4BFCC3A-DB2C-424C-B029-7FE99A87C641',
    '下载':'374DE290-123F-4565-9164-39C4925E467B',
    '文档':'FDD39AD0-238F-46AF-ADB4-6C85480369C7',
    '图片':'33E28130-4E1E-4676-835A-98395C3BC3BB',
    '视频':'18989B1D-99B5-455B-841C-AB7C74E4DDFC',
    '音乐':'4BD8D571-6D19-48D3-BE97-422220080E43',
}
PREFIX=re.compile(r'^(?:请你|请|麻烦你|麻烦|帮我|帮忙|我想|我要|你|能否|能不能|可以|现在|给我|从|[ ,，])*+')
BAD=re.compile(r'[\x00-\x1f\x7f\u200b-\u200f\u202a-\u202e\u2066-\u2069<>*?"|]|(?:密码|私钥|密钥|助记词|口令)|\.(?:pem|key|env|pfx|p12|kdbx)$',re.I)
PROTECTED={'windows','programdata','program files','program files (x86)','windowsapps','system volume information',
           'appdata','recovery','boot','system32','syswow64','perflogs','efi','program files (arm)'}
HELP_FILE='请一次指定一个普通文件，例如“把桌面的草稿.txt移到回收站”。也可以在设置的“电脑操作”里点“选择文件”。不支持批量清理或永久删除。'
HELP_APP='请一次指定一款已安装的软件，例如“更新 VS Code”。可以先说“查看可更新软件”，再用列表里的软件 ID。'
CAPABILITIES='我可以把一个普通文件移到 Windows 回收站，也能在联网时查询和更新 WinGet 支持的软件。你可以说“把桌面的草稿.txt移到回收站”或“查看可更新软件”。移动文件和安装更新都要你在窗口点确认。'
OFFLINE='目前是离线模式。请先打开上方的“联网”开关，再检查软件更新。'
MISSING='这台电脑尚未找到可用的 WinGet。请在设置的“电脑操作”里查看微软应用安装程序，安装或更新后再试。'
ALIASES={
 '微信':'Tencent.WeChat','电脑版微信':'Tencent.WeChat','qq':'Tencent.QQ','谷歌浏览器':'Google.Chrome','chrome':'Google.Chrome',
 '火狐浏览器':'Mozilla.Firefox','edge':'Microsoft.Edge','微软浏览器':'Microsoft.Edge','vscode':'Microsoft.VisualStudioCode',
 'visualstudiocode':'Microsoft.VisualStudioCode','githubcli':'GitHub.cli','git':'Git.Git','7zip':'7zip.7zip',
 '钉钉':'Alibaba.DingTalk','腾讯会议':'Tencent.TencentMeeting','网易云音乐':'NetEase.CloudMusic',
 'steam':'Valve.Steam','vlc':'VideoLAN.VLC','nodejs':'OpenJS.NodeJS.LTS','飞书':'ByteDance.Feishu',
}

def intent(text,bot='小灵'):
    # Only whole, direct owner requests enter this path. No contextual object
    # resolution from conversations, model output, clipboard or remote pages.
    if not isinstance(text,str) or len(text)>450:return
    t=text.strip(' \t。！？!?，,')
    if bot:t=re.sub('^'+re.escape(bot)+r'[，, ]+','',t)
    t=PREFIX.sub('',t,count=1)
    if not t or re.search('不要|别给|不许|先别|不用|怎么做|如何|假如|比如|能做到吗|什么意思|翻译|举例',t):return
    if re.fullmatch(r'(?:有|有没有|具备|能|会|支持|可以)?(?:帮我)?(?:删除(?:电脑上(?:的)?)?文件|操作(?:我的)?电脑|控制(?:我的)?电脑|更新软件|管理软件)(?:的)?(?:功能|能力)?(?:吗|么|不|嘛|了(?:吗|么)?)',t):
        return 'desktop_help',{'message':CAPABILITIES}
    if re.fullmatch(r'(?:查看|查一下|看一下|看看|检查|列出|显示|查询)?(?:电脑上|本机|已安装)?(?:有哪[些个])?(?:可以|可|能|待|需要)?(?:更新|升级)(?:的)?(?:软件|应用)(?:列表|有哪些|有哪些呢)?',t):
        return 'list_upgrades',{}
    if re.fullmatch(r'(?:检查|查看|查找|获取)(?:小灵|本应用|应用自身|助手|你自己|'+re.escape(bot)+r')?(?:的)?(?:新版本|更新)(?:情况)?',t):
        return 'self_update',{}
    if re.fullmatch(r'(?:检查|查看)(?:软件|应用)更新',t):return 'list_upgrades',{}
    recycle=re.fullmatch(r'(?:删除掉?|删掉|删一下|删去|清理掉|移入回收站|移到回收站|放入回收站|扔进回收站)(?:一下)?\s*(.*)',t)
    if not recycle:
        recycle=re.fullmatch(r'(?:把|将)?(.+?)(?:给我|给)?(?:删除掉?|删掉|删了|删除|移入回收站|(?:移到|放进|丢进|丢到|放到|扔进|移至)(?:系统|电脑|Windows)?回收站)(?:里|吧|一下)?',t)
    if recycle:
        obj=re.sub(r'^(?:(?:文件[：: ]+|这份文件|这个文件|我的|(?:我|这台)?电脑上(?:的)?)\s*)+','',recycle[1].strip()).strip(' “”。"「」')
        if obj.startswith(('别','不','先别')):return
        if re.search(r'记忆|对话|历史|聊天记录|账户|账号|软件|应用|好友|背景|文字|代码|空格|多余的行',obj) and not re.search(r'[.:/\\]|桌面|下载|工作区',obj):return
        if not obj or re.search(r'全部|批量|所有|整个|文件夹$|永久|彻底|然后|还有|以及|[、；;*?\n]|^它$|^这个$|^文件$|^东西$|^垃圾$',obj):
            return 'desktop_help',{'message':HELP_FILE}
        return 'recycle_file',{'path':obj}
    update=re.fullmatch(r'(?:升级|更新)(?:一下)?(?:电脑上|这台电脑上|本机上|我的|已安装的|软件[：: ]|应用[：: ])*\s*(.*)',t)
    if not update:update=re.fullmatch(r'(?:把|将)(.+?)(?:升级|更新)(?:一下)?(?:到最新版|到最新版本|至最新版本|至最新版)?',t)
    if update:
        title=re.sub(r'(?:到|至|为)(?:最新版本|最新版)$','',update[1]).strip(' “”。"「」')
        if title in {'你','自己','你自己','小灵',bot,'本应用','本软件','桌面助手'}:return 'self_update',{}
        if re.search('记忆|工作区|对话|文档|文件|记录|表格|网页|资料|代码|脚本|文案|天气|新闻|数据库|^内容|^数据',title):return
        if not title or len(title)>100 or re.search('全部|所有|批量|系统|驱动|固件|软件包管理器|^应用$|^软件$|然后|以及|[，,；;、\n]|^它$|^这个$',title):
            return 'desktop_help',{'message':HELP_APP}
        return 'upgrade_app',{'app':title}

def known_folder(name):
    buf=ctypes.c_wchar_p()
    guid=(ctypes.c_byte*16).from_buffer_copy(uuid.UUID(FOLDERS[name]).bytes_le)
    if ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(guid),0,None,ctypes.byref(buf)):
        raise ValueError('找不到这台电脑上的'+name+'目录，请在设置中选择文件。')
    try:return Path(buf.value)
    finally:ctypes.windll.ole32.CoTaskMemFree(buf)

def _local_file(p,work):
    """Check every component before and after the preview. No link traversal."""
    if (not p.is_absolute() or not re.fullmatch('[a-zA-Z]:',p.drive) or len(str(p))>245 or
        ctypes.windll.kernel32.GetDriveTypeW(p.anchor)!=3):
        raise ValueError('只能将本机固定磁盘上的普通文件移入回收站。')
    if (p.is_relative_to(ROOT) and not p.is_relative_to(work)) or (p.is_relative_to(Path(os.environ['SystemRoot']))):
        raise ValueError('不能移除系统文件或助手自身的程序、设置和记忆。')
    cur=Path(p.anchor)
    if len(p.parts)<3:raise ValueError('不能处理磁盘根目录里的项目。')
    for part in p.parts[1:]:
        if (part.startswith(('.','$')) or part.endswith((' ','.')) or ':' in part or BAD.search(part)
            or part.casefold() in PROTECTED or re.search(r'~\d|^(?:con|prn|aux|nul|com\d|lpt\d)(?:\.|$)',part,re.I)):
            raise ValueError('不能处理受保护、隐藏或含特殊标记的路径。')
        cur/=part
        try:s=cur.lstat()
        except FileNotFoundError:raise ValueError('没有找到该文件。请检查名称和扩展名，或在设置中点“选择文件”。') from None
        if s.st_file_attributes & (stat.FILE_ATTRIBUTE_REPARSE_POINT|stat.FILE_ATTRIBUTE_SYSTEM|stat.FILE_ATTRIBUTE_HIDDEN):
            raise ValueError('不能处理系统项、隐藏项、链接或云端占位文件。')
    if not stat.S_ISREG(s.st_mode) or s.st_nlink!=1 or s.st_file_attributes & stat.FILE_ATTRIBUTE_READONLY:
        raise ValueError('只能处理一个可写的普通文件，不支持文件夹、链接或只读文件。')
    if p.resolve()!=p or s.st_size>2*1024**3:raise ValueError('文件路径异常或文件超过 2 GB。请在资源管理器中手动处理。')
    return s

def target(query,work):
    if not isinstance(query,str) or not query or BAD.search(query) or '..' in Path(query).parts or query.startswith(('\\','/')):
        raise ValueError(HELP_FILE)
    if re.match(r'^[a-zA-Z]:[\\/]',query):return Path(query)
    m=re.fullmatch(r'(桌面|下载|文档|工作区|图片|音乐|视频)(?:文件夹|目录)?(?:上|里|中|下)?(?:面)?(?:的)?[ /\\：:]*(.*)',query)
    folder=work if not m or m[1]=='工作区' else known_folder(m[1])
    if not re.fullmatch('[a-zA-Z]:',folder.drive) or ctypes.windll.kernel32.GetDriveTypeW(folder.anchor)!=3:
        raise ValueError('请选择本机固定磁盘上的文件，不能访问网络目录。')
    leaf=(m[2] if m else query).strip(' “”。"「」')
    if not leaf or Path(leaf).drive or Path(leaf).root or ':' in leaf or '..' in Path(leaf).parts:raise ValueError(HELP_FILE)
    p=folder/leaf
    # Extension-free spoken names may resolve only within the requested folder.
    if not p.suffix and p.parent==folder and not folder.is_symlink() and not folder.is_junction() and not p.exists():
        hits=[x for x in folder.iterdir() if x.stem.casefold()==leaf.casefold() and stat.S_ISREG(x.lstat().st_mode) and not BAD.search(x.name)]
        if len(hits)>1:raise ValueError('有多个同名文件。请补充扩展名或在设置中点“选择文件”。')
        if len(hits)==1:p=hits[0]
    return p

def recycle_preview(query,work):
    p=target(query,work)
    s=_local_file(p,work)
    stamp=datetime.datetime.fromtimestamp(s.st_mtime).strftime('%Y-%m-%d %H:%M:%S')
    detail=f'{p}\n\n大小  {s.st_size:,} 字节\n上次修改  {stamp}\n\n仅移动这一个文件。可从 Windows 回收站还原。'
    ctx=dict(path=str(p),size=s.st_size,modified=s.st_mtime_ns,identity=s.st_ino,drive=s.st_dev,ctime=s.st_ctime_ns)
    return '移入回收站 · '+p.name,detail,ctx

def recycle(ctx):
    p=Path(ctx['path'])
    payload=base64.b64encode(str(p).encode('utf-8'))+('\n%d\n%d\n%d\n'%(ctx['size'],ctx['identity'],ctx['modified']//100+116444736000000000)).encode('ascii')
    try:
        proc=subprocess.run([str(ROOT/'native/Recycle.exe')],input=payload,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                            timeout=35,creationflags=HIDDEN,cwd=ROOT)
    except (OSError,subprocess.TimeoutExpired):raise ValueError('无法确认结果，请先查看原位置和回收站。') from None
    if proc.returncode==0 and not p.exists():return '已把“'+p.name+'”移入 Windows 回收站。需要时可以在回收站里还原。'
    if proc.returncode==2:raise ValueError('文件在核对后已改变或正被占用，请重新检查。')
    if not p.exists():raise ValueError('原位置已变化，无法确认结果，请查看回收站。')
    raise ValueError('Windows 无法将这个文件移入回收站，已停止，不会改用永久删除。')

PACKAGE=re.compile(r'[A-Za-z0-9][A-Za-z0-9_-]*(?:\.[A-Za-z0-9][A-Za-z0-9_-]*)+')
VERSION=re.compile(r'[A-Za-z0-9][A-Za-z0-9._+-]{0,75}')
def parse_upgrades(output):
    lines=re.sub(r'\x1b\[[0-9;?]*[A-Za-z]','',output).splitlines()
    start=next((i+1 for i,v in enumerate(lines) if re.fullmatch(r'\s*-{10,}\s*',v)),None)
    if not start:return []
    items=[]
    for line in lines[start:]:
        if re.fullmatch(r'\s*-{10,}\s*',line):break
        columns=line.strip().split()
        if columns and columns[-1].lower()=='winget':columns.pop()
        if len(columns)<4:continue
        ident,current,new=columns[-3:]
        if (not PACKAGE.fullmatch(ident) or len(ident)>120 or not VERSION.fullmatch(current)
            or not VERSION.fullmatch(new) or current.lower()=='unknown' or current==new or any(c in line for c in ['\u202e','\x00'])):continue
        name=' '.join(columns[:-3])
        items.append({'app':name[:120],'id':ident,'old':current,'new':new})
    return items

def winget_path():
    local=os.environ.get('LOCALAPPDATA')
    if not local:raise ValueError(MISSING)
    exe=Path(local)/'Microsoft/WindowsApps/winget.exe'
    if not exe.is_absolute() or not exe.is_file():raise ValueError(MISSING)
    return exe

def _winget(exe,args,allowed,install=False):
    if not allowed():raise ValueError(OFFLINE)
    try:
        proc=subprocess.Popen([str(exe),*args],stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,
                              cwd=os.environ['SystemRoot'],creationflags=HIDDEN)
    except OSError:raise ValueError(MISSING) from None
    deadline=time.monotonic()+(1800 if install else 80)
    while True:
        try:out=proc.communicate(timeout=.5)[0];break
        except subprocess.TimeoutExpired:
            if not install and (not allowed() or time.monotonic()>deadline):
                proc.kill()
                proc.communicate()
                raise ValueError(OFFLINE if not allowed() else 'WinGet 查询超时，请稍后再试。')
            if install and time.monotonic()>deadline:
                raise ValueError('Windows 安装程序仍可能在运行，请在系统中检查进度，暂时不要重复执行。')
    return proc.returncode&0xffffffff,out.decode('utf-8-sig','replace')

def upgrades(allowed,ident=None):
    exe=winget_path()
    rc,out=_winget(exe,['source','export','-n','winget'],allowed)
    try:src=json.loads(out)
    except ValueError:src={}
    if (rc or not isinstance(src,dict) or src.get('Name')!='winget' or
        src.get('Arg','').rstrip('/')!='https://cdn.winget.microsoft.com/cache' or
        src.get('Identifier','').lower()!='microsoft.winget.source_8wekyb3d8bbwe'):
        raise ValueError('无法核对微软 WinGet 源，未继续。请先更新“应用安装程序”并检查软件源。')
    args=['list','--source','winget','--upgrade-available','--disable-interactivity']
    if ident is not None:
        if not PACKAGE.fullmatch(ident):raise ValueError(HELP_APP)
        args+=['--id',ident,'--exact']
    rc,output=_winget(exe,args,allowed)
    if rc in (0x8a150014,0x8a15002b):return []
    if rc:
        raise ValueError('WinGet 未能列出更新。请检查网络、应用安装程序版本或软件源许可。未安装任何软件。')
    items=parse_upgrades(output)
    if not items and re.search(r'(?m)^-{10,}\s*$',output):
        raise ValueError('无法确认 WinGet 返回的版本信息，未执行更新。')
    return items

def normal(text):return re.sub(r'[-_. ]','',text.casefold())
def choose(items,query):
    label=normal(query)
    if not label or len(query)>100:raise ValueError(HELP_APP)
    key=ALIASES.get(label,query).casefold()
    hits=[v for v in items if v['id'].casefold()==key]
    if not hits:hits=[v for v in items if normal(v['app'])==label]
    if not hits and len(label)>=2:
        suggestions=[v for v in items if label in normal(v['app']) or label in normal(v['id'])]
        if suggestions:
            raise ValueError('请用准确的软件 ID 指定一款，例如“更新 '+suggestions[0]['id']+'”。\n'+'\n'.join(v['app']+' · '+v['id'] for v in suggestions[:4]))
    if not hits:raise ValueError('没有找到匹配的可用升级。软件可能已是最新版、未安装或不由 WinGet 管理。可以说“查看可更新软件”。')
    if len(hits)!=1:raise ValueError('有多个安装项，无法唯一确认软件，已停止。')
    return hits[0]

def upgrade_preview(query,allowed):
    if not allowed():raise ValueError(OFFLINE)
    key=ALIASES.get(normal(query),query)
    items=upgrades(allowed,key if PACKAGE.fullmatch(key) else None)
    app=choose(items,query)
    detail=(app['app']+'\n软件 ID  '+app['id']+'\n当前版本  '+app['old']+'\n目标版本  '+app['new']+
            '\n\n通过 Windows 的 WinGet 源更新这一款软件。请先保存工作，安装时可能需要关闭软件、安装依赖或确认系统提示。')
    return '更新软件 · '+app['app'],detail,app

_install_lock=threading.Lock()
def upgrade(item,allowed):
    if not PACKAGE.fullmatch(item['id']) or not VERSION.fullmatch(item['new']):raise ValueError(HELP_APP)
    exe=winget_path()
    args=['upgrade','--id',item['id'],'--exact','--version',item['new'],'--source','winget','--disable-interactivity']
    if not _install_lock.acquire(blocking=False):raise ValueError('另一项软件更新正在运行，请等它完成后再试。')
    try:rc,_=_winget(exe,args,allowed,install=True)
    finally:_install_lock.release()
    if rc:raise ValueError('WinGet 未确认更新成功（0x%08X）。请检查软件是否正在运行、授权提示或系统权限。'%rc)
    return 'WinGet 报告更新成功，'+item['app']+' 已更新至 '+item['new']+'。'

def listing(allowed):
    if not allowed():raise ValueError(OFFLINE)
    items=upgrades(allowed)
    if not items:return 'WinGet 没有列出可用的已知版本升级。'
    rows=[f"{v['app']}  ·  {v['id']}\n{v['old']} → {v['new']}" for v in items[:40]]
    return '可更新的软件（'+str(len(items))+' 款）\n\n'+'\n\n'.join(rows)+'\n\n一次更新一款。请说“更新”加软件 ID，核对后再点确认。'
