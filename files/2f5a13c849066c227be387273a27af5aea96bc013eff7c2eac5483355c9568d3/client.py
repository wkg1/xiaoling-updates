"""Private, cancellable IPC between the loopback-only assistant and the public reader."""
from __future__ import annotations
import json,os,subprocess,sys,threading,time
from pathlib import Path
from engine import Cancelled,HIDDEN,new_job
from .routing import validate_url

WORKER=Path(__file__).with_name('worker.py').resolve()
FAILED='暂时没能读取公开资料。请检查网络或稍后重试，本地聊天仍然可用。'
class LookupFailed(Exception):pass

class WebClient:
    def __init__(self):
        self.lock=threading.RLock()
        self.proc=None
    def abort(self):
        with self.lock:
            if self.proc and self.proc.poll() is None:
                try:self.proc.kill()
                except OSError:pass
    def lookup(self,request,stop,timeout=16):
        if request.kind not in ('search','page','weather','news','probe'):raise LookupFailed('不支持这个查询。')
        if request.kind=='probe' and request.query:raise LookupFailed('联网检测不接收自定义内容。')
        payload=json.dumps(request.payload(),ensure_ascii=False).encode('utf-8')
        # Do not pass desktop settings, arbitrary environment variables, proxy
        # credentials, a saved user profile, memory, or dialog context.
        env={k:v for k,v in os.environ.items() if k.upper() in {'SYSTEMROOT','WINDIR','TEMP','TMP','SYSTEMDRIVE'}}
        args=[sys.executable,'-I','-B','-X','utf8','-u',str(WORKER)]
        proc=job=None
        try:
            with self.lock:
                if stop.is_set():raise Cancelled()
                proc=self.proc=subprocess.Popen(args,cwd=WORKER.parent,env=env,creationflags=HIDDEN,
                    stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL)
                if os.name=='nt':job=new_job(proc)
            end=time.monotonic()+timeout
            while True:
                if stop.is_set():raise Cancelled()
                if time.monotonic()>=end:raise LookupFailed('查询超时，已停止访问。你仍然可以和我离线聊天。')
                try:
                    raw,_=proc.communicate(input=payload,timeout=.2)
                    break
                except subprocess.TimeoutExpired:payload=None
            if stop.is_set():raise Cancelled()
            if proc.returncode or not 0<len(raw)<110000:raise LookupFailed(FAILED)
            packet=json.loads(raw)
            if packet.get('error'):raise LookupFailed(str(packet['error'])[:160])
            rows=packet['sources']
            if not isinstance(rows,list) or not 0<len(rows)<=5:raise LookupFailed(FAILED)
            for item in rows:
                if validate_url(item['url'])!=item['url']:raise ValueError()
                if not all(isinstance(item.get(k,''),str) for k in ('title','kind','body','date','excerpt')):raise ValueError()
            return packet
        except (OSError,TypeError,ValueError,KeyError,AttributeError,subprocess.SubprocessError) as e:
            if stop.is_set():raise Cancelled() from None
            raise LookupFailed(FAILED) from e
        finally:
            if proc:
                with self.lock:
                    if self.proc is proc:self.proc=None
                    if proc.poll() is None:
                        try:proc.kill()
                        except OSError:pass
                try:proc.communicate(timeout=1)
                except (ValueError,OSError,subprocess.SubprocessError):pass
            if job:job.Close()
