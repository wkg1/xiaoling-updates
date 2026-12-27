"""Private desktop bridge. Only Electron stdin/stdout carry assistant events."""
from __future__ import annotations
import json, time, os, sys, threading, traceback
from pathlib import Path
ROOT=Path(__file__).resolve().parent
os.chdir(ROOT)
sys.path.insert(0,str(ROOT))
pipe=sys.stdout.buffer
sys.stdout=sys.stderr
os.environ.update(HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1',HF_HUB_DISABLE_TELEMETRY='1',
                  MEM0_TELEMETRY='False',OPENBLAS_NUM_THREADS='1',OMP_NUM_THREADS='2',TOKENIZERS_PARALLELISM='false')
def require_loopback(event,args):
    """Prevent accidental remote service calls from the Python assistant."""
    if event in ('socket.connect','socket.sendto','socket.bind'):
        addr=args[-1]
        if not isinstance(addr,tuple) or addr[0] not in ('127.0.0.1','::1'):
            raise PermissionError('助手只允许本机回环连接。')
    if event in ('socket.getaddrinfo','socket.gethostbyname') and args[0] not in ('127.0.0.1','::1','localhost'):
        raise PermissionError('离线模式不解析外部地址。')
sys.addaudithook(require_loopback)
from agent import Agent
from memory import VOICES
from speech import Listener
outlock=threading.Lock()

def send(kind,**payload):
    raw=(json.dumps(dict(event=kind,**payload),ensure_ascii=False,allow_nan=False)+'\n').encode()
    with outlock:
        try:pipe.write(raw);pipe.flush()
        except (OSError,ValueError):os._exit(0)

def packets():
    # Do not hold a Python/CRT stdin lock during a blocking read. Native Windows
    # libraries initialized by speech and vision workers can also use the CRT.
    import win32file,msvcrt,pywintypes
    handle=msvcrt.get_osfhandle(sys.stdin.fileno())
    pending=b''
    while True:
        try:_,chunk=win32file.ReadFile(handle,65536)
        except pywintypes.error as error:
            if error.winerror in (6,109,232,233):return
            raise
        if not chunk:return
        pending+=chunk
        while b'\n' in pending:
            row,pending=pending.split(b'\n',1)
            yield row
        if len(pending)>110000:pending=b''

def main():
    # Load native modules on one thread. Parallel first imports of pywin32 and
    # NumPy can deadlock the Windows DLL loader. The voice weights stay lazy.
    import win32api, win32job, numpy, onnxruntime, sherpa_onnx
    test='--smoke' in sys.argv
    data=ROOT/'data'/'qa' if test else ROOT/'data'
    agent=Agent(send,data,(data/'work' if test else ROOT/'work'))
    if test:
        import actions
        from PIL import Image
        from memory import DEFAULTS
        agent.prefs=agent.db.settings(DEFAULTS|{'readAloud':False,'listen':False})
        # An integration test can review the app's own screenshot. No actual GUI action.
        actions.primary_image=lambda: Image.open(data/'home.png').convert('RGB')
        actions.app_launch=lambda name,*_:'测试中未打开 '+name
        import agent as module
        module.click_target=lambda *_:'测试中未操作鼠标。'
        actions.window_map=lambda:{}
    def heard(text,awake):
        if awake and agent.pending:
            send('reveal')
            agent.speak('还有一个操作在等你确认。')
            return
        agent.submit(text,woken=awake,voice=True)
    def interrupt():
        if agent.pending:
            agent.speaker.clear()
        elif agent.state in ('thinking','working'):
            agent.cancel_current()
        else:
            agent.speaker.clear()
    # A tentative voice onset can pause audio, but only a confirmed command
    # may cancel a task. Background noise must not erase an in-flight reply.
    listener=Listener(send,heard,interrupt,agent.speaker.clear)
    def initialize():
        version=json.loads((ROOT/'package.json').read_text('utf-8'))['version']
        send('init',settings=agent.prefs,history=agent.db.history(),items=agent.db.memories(),
             workspace=str(agent.ops.work),version=version+' · 本地版')
    initialize()
    def start_engine():
        agent.llm.start()
        send('engine',value=agent.llm.state,device=agent.llm.device,vision=agent.llm.vision,
             text=agent.llm.error,model='Qwen3.5-4B · Q4')
        if agent.prefs['readAloud'] and agent.prefs['voice']!='system':agent.speaker.warm()
        if agent.llm.state=='ready':
            while not agent.llm.closing.wait(1.5):
                if agent.llm.proc.poll() is not None:
                    agent.llm.state='error'
                    agent.llm.error='本地模型已停止，请退出后重启。'
                    send('engine',value='error',text=agent.llm.error)
                    break
    threading.Thread(target=start_engine,daemon=True).start()
    try:
        for raw in packets():
            try:
                if len(raw)>110000:continue
                packet=json.loads(raw.decode())
                cmd=packet.get('cmd')
                if cmd=='quit':break
                if cmd=='sync':
                    initialize()
                    send('engine',value=agent.llm.state,device=agent.llm.device,vision=agent.llm.vision,
                         text=agent.llm.error,model='Qwen3.5-4B · Q4')
                    continue
                if cmd=='chat':
                    listener.cancel_turn()
                    agent.submit(packet['text'])
                elif cmd=='stop':
                    listener.cancel_turn()
                    agent.cancel_current()
                elif cmd=='decision':agent.decide(packet.get('id'),packet.get('approve') is True,packet.get('point'))
                elif cmd=='pcm':listener.feed(packet['data'])
                elif cmd=='end_dictation':listener.end_dictation()
                elif cmd=='mic':
                    opts=agent.prefs.copy()
                    if packet.get('mode') in ('manual','dictation'):opts['mode']=packet['mode']
                    listener.configure(opts,packet.get('enabled') is True)
                elif cmd=='settings':
                    before=agent.prefs
                    agent.settings(packet['settings'])
                    if listener.active and any(before[k]!=agent.prefs[k] for k in ('sensitivity','wake','mode')):
                        listener.configure(agent.prefs,True)
                elif cmd=='voice_sample':
                    agent.speaker.clear()
                    voice=packet.get('voice')
                    agent.speaker.say('你好，我是'+agent.prefs['name']+'。需要帮忙的时候，叫我就好。',voice if voice in VOICES else agent.prefs['voice'])
                elif cmd=='memory_save':
                    agent.db.remember(packet['text'],packet.get('id'))
                    send('memory',items=agent.db.memories(),fallback=agent.db.emb.error)
                elif cmd=='memory_remove':
                    agent.db.forget(packet['id'])
                    send('memory',items=agent.db.memories())
                elif cmd=='life':agent.life_panel(packet)
                elif cmd=='memory_export':
                    dest=agent.ops.save/('记忆-'+time.strftime('%Y%m%d-%H%M%S')+'.json')
                    with dest.open('x',encoding='utf-8') as f:json.dump(agent.db.memories(),f,ensure_ascii=False,indent=2)
                    send('notice',text='已导出到备份目录。')
                elif cmd in ('new_chat','clear'):
                    listener.cancel_turn()
                    agent.cancel_current()
                    with agent.mutex:agent.db.new_chat(cmd=='clear')
                    send('history',history=[])
                elif cmd=='archive':send('archive',history=agent.db.history(400,True))
            except Exception as e:
                traceback.print_exc()
                send('notice',text=str(e)[:180] or '操作没有完成，请重试。')
    finally:
        agent.cancel_current()
        agent.llm.stop()
        os._exit(0)
if __name__=='__main__':
    main()
