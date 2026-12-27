"""Local-only voice I/O. SAP SenseVoice, Silero and MOSS, with a Windows voice fallback."""
import base64, os, re, subprocess, threading, queue, time, io, wave
from py import get_setting, moss_tts, sherpa_asr
from engine import HIDDEN, ROOT

PUNCT=' ，。！？.,!?、：:…~～'
def wake_command(text,wake):
    wake=re.sub(r'\s+','',wake)
    pattern='(?:小[灵玲林琳零凌铃菱伶绫]|晓[灵玲林琳])' if wake=='小灵' else re.escape(wake)
    # Match at the beginning so a mention in the middle of a sentence won't activate it.
    match=re.match(r'^(?:(?:嗨|哈喽|喂|你好啊?|嘿|在吗|请问|Hi|Hello)['+PUNCT+r']*)?'+pattern+r'(?:同学|同學)?',text,re.I)
    return None if not match else text[match.end():].strip(PUNCT)

# The microphone supplies 64 ms frames. Endpoints use the audio clock, not
# decode time. An internal ASR chunk is never a command in its own right.
RATE=16000
START_LOOKBACK=.30
WINDOW=30
MAX_TEXT=4500

def clean_voice(text):
    text=re.sub(r'<\|[^<>]{1,40}\|>','',text).strip(PUNCT)
    return re.sub(r'(?<=[\u4e00-\u9fff]) +(?=[\u4e00-\u9fff])','',text)

class SpeechTurn:
    """Keep raw audio only for the next bounded recognizer call."""
    def __init__(self,started,lead):
        self.started=started
        self.frames=list(lead)
        self.samples=sum(len(frame) for frame,_ in self.frames)
        self.length=self.samples
        self.peak=max((energy for _,energy in self.frames),default=0.)
        levels=sorted(energy for _,energy in self.frames)
        self.floor=min(.006,(levels[1] if len(levels)>1 else 0.)*1.8)
        self.silence=self.inactive=0
        self.text=''
        self.problem=''
        self.cancelled=False

    def append(self,pcm,energy,detected):
        n=len(pcm)
        self.peak=max(energy,self.peak*.997)
        # At high sensitivity Silero may stay latched on even on digital silence.
        quiet=energy<max(self.floor,.00010,min(.00020,self.peak*.004))
        self.silence=self.silence+n if quiet else 0
        self.inactive=0 if detected else self.inactive+n
        self.length+=n
        if not self.problem and not self.cancelled:
            self.samples+=n
            self.frames.append((pcm,energy))
        # Allow more breathing time for a long explanation than a quick command.
        pause=2.15 if self.length>=RATE*4 else 1.20
        # Speech can resume softly before the VAD detects it. A rising signal
        # after a breath should not end the turn. Steady room noise should.
        if self.silence>=RATE*pause:return True
        if self.inactive>=RATE*pause:
            levels=[v for _,v in self.frames[-24:]]
            return (not levels or max(levels)<max(.00045,1.8*min(levels))
                    or self.inactive>=RATE*6)
        return False

    def recognize(self,recognizer,final=False):
        if self.problem or self.cancelled or not self.frames:return
        if not final and self.samples<RATE*13:return
        import numpy as np
        end=len(self.frames)
        gap=False
        if not final:
            # Cut between words where possible. Retain every sample after the
            # boundary for the next decode, even when it falls inside a frame run.
            levels=[level for _,level in self.frames]
            cut=range(end*2//3,end-3)
            end=min(cut,key=lambda i:(sum(levels[i-1:i+2]),-i))
            gap=max(levels[end-1:end+1])<max(.001,self.peak*.04)
        frames,self.frames=self.frames[:end],self.frames[end:]
        self.samples=sum(len(frame) for frame,_ in self.frames)
        pcm=np.concatenate([frame for frame,_ in frames])
        if final and self.silence:
            # Leave a little trailing context, without decoding seconds of silence.
            pcm=pcm[:max(0,len(pcm)-self.silence+int(.22*RATE))]
        if not len(pcm):return
        if self.text and len(pcm)<RATE*.36 and np.max(np.abs(pcm))<.002:return
        try:
            stream=recognizer.create_stream()
            stream.accept_waveform(RATE,pcm)
            recognizer.decode_stream(stream)
            raw=re.sub(r'<\|[^<>]{1,40}\|>','',stream.result.text).strip()
        except Exception:
            self.problem='这段语音没能完整识别，请再说一次。'
            return
        if not clean_voice(raw):
            # A nearly silent tail after a chunk boundary is common.
            if not final or not self.text or len(pcm)>RATE*1.4:
                self.problem='没听清这段话，请再说一次。'
            return
        if self.text and self.text[-1] not in PUNCT and raw[0] not in PUNCT:
            if getattr(self,'gap_before',False):self.text+='，'
            elif self.text[-1].isascii() and raw[0].isascii():self.text+=' '
        self.text+=raw
        self.gap_before=gap
        if len(self.text)>MAX_TEXT:
            self.problem='这段语音超过 4500 字，请分几次说。'

class Listener:
    def __init__(self,emit,received,interrupt,on_start=None):
        self.emit,self.received,self.interrupt=emit,received,interrupt
        self.on_start=on_start or interrupt
        self.frames=queue.Queue(512)
        self.rec=self.vad=None
        self.active=False
        self.sleeping=False
        self.until=0
        self.since=None
        self.serial=0
        self.turn=None
        self.lock=threading.RLock()
        self.overrun=False
        self.dictated=''
        self.ending=False
        threading.Thread(target=self.loop,daemon=True).start()

    def configure(self,prefs,active):
        with self.lock:
            self.serial+=1
            self.prefs=prefs.copy()
            self.active=active
            self.sleeping=False
            self.until=0
            if self.turn is not None:self.emit('hearing',value=False)
            self.turn=self.since=None
            self.overrun=False
            self.dictated=''
            self.ending=False
            with self.frames.mutex:self.frames.queue.clear()
            if active:self.frames.put((self.serial,None,0))

    def cancel_turn(self):
        with self.lock:
            if self.turn is not None:
                self.turn.cancelled=True
                self.emit('hearing',value=False)

    def feed(self,frame):
        with self.lock:
            if self.active and not self.ending and len(frame)<65536:
                if self.frames.qsize()>=self.frames.maxsize-1:
                    self.overrun=True
                    return
                try:self.frames.put_nowait((self.serial,frame,time.monotonic()))
                except queue.Full:self.overrun=True

    def end_dictation(self):
        with self.lock:
            if not self.active or self.prefs['mode']!='dictation' or self.ending:return
            self.ending=True
            try:self.frames.put_nowait((self.serial,False,time.monotonic()))
            except queue.Full:
                self.overrun=True
                self.emit('dictation_done',text=self.dictated,problem='收音速度跟不上，请核对草稿。')

    def _dictate(self,text,problem='',final=False):
        clean=re.sub(r'<\|[^<>]{1,40}\|>','',text).strip()
        if clean_voice(clean):
            if self.dictated and self.dictated[-1] not in PUNCT:self.dictated+='，'
            self.dictated+=clean
        if len(self.dictated)>MAX_TEXT:
            problem='已到单条 4500 字上限，只保留前 4500 字，请核对后分段发送。'
            self.dictated=self.dictated[:MAX_TEXT]
        if final or problem:
            self.ending=True
            self.emit('dictation_done',text=self.dictated,problem=problem or ('' if self.dictated else '没有听清，请再说一次。'))
        else:self.emit('dictation',text=self.dictated)

    def setup(self,prefs):
        import sherpa_onnx
        self.rec=sherpa_asr._get_recognizer('.')
        if self.rec is None:raise RuntimeError('未加载中文识别模型。')
        cfg=sherpa_onnx.VadModelConfig()
        cfg.silero_vad.model='ui/js/silero_vad_legacy.onnx'
        cfg.silero_vad.threshold=1-prefs['sensitivity']
        cfg.silero_vad.min_silence_duration=.42
        cfg.silero_vad.min_speech_duration=.23
        cfg.silero_vad.max_speech_duration=12
        cfg.sample_rate=RATE
        return sherpa_onnx.VoiceActivityDetector(cfg,buffer_size_in_seconds=32)

    def listening(self,at):
        return not self.sleeping and (self.prefs['mode']!='wake' or (self.until>0 and at<=self.until))

    def loop(self):
        import numpy as np
        from collections import deque
        lead=deque(maxlen=8)
        blocks=0
        while True:
            version,chunk,stamp=self.frames.get()
            if version!=self.serial or not self.active:continue
            try:
                if chunk is None:
                    vad=self.setup(self.prefs)
                    lead.clear()
                    blocks=0
                    if version==self.serial and self.active:
                        self.vad=vad
                        self.emit('ears',value='ready')
                    continue
                if chunk is False:
                    turn=self.turn
                    if turn and not turn.cancelled:turn.recognize(self.rec,True)
                    with self.lock:
                        if version!=self.serial or not self.active:continue
                        self.emit('hearing',value=False)
                        problem='收音速度跟不上，请核对草稿。' if self.overrun else (turn.problem if turn else '')
                        self._dictate(turn.text if turn and not turn.cancelled else '',problem,True)
                        self.turn=self.since=None
                    continue
                pcm=np.frombuffer(base64.b64decode(chunk,validate=True),dtype='<i2').astype(np.float32)/32768.
                if len(pcm)!=1024:continue
                energy=float(np.sqrt(np.mean(pcm*pcm)))
                vad.accept_waveform(pcm)
                speaking=vad.is_speech_detected()
                # Native VAD segments are hints, not independent user messages.
                while not vad.empty():vad.pop()
                with self.lock:
                    if version!=self.serial or not self.active:continue
                    if self.overrun:
                        self.overrun=False
                        if self.turn is None:self.turn=SpeechTurn(stamp,[])
                        self.turn.problem='收音速度跟不上，没能听完整，请再说一次。'
                    turn=self.turn
                    if turn is None:
                        if not speaking:
                            lead.append((pcm,energy))
                            continue
                        # Silero reports speech only after the onset has already
                        # been heard. Anchor to the first captured speech frame.
                        self.since=stamp-min(START_LOOKBACK,(len(lead)+1)*len(pcm)/RATE)
                        turn=self.turn=SpeechTurn(self.since,lead)
                        lead.clear()
                        self.emit('hearing',value=True)
                        if self.listening(turn.started):self.on_start()
                    final=turn.append(pcm,energy,speaking)
                    blocks+=len(pcm)
                # Native recognition can take time. Mic-off and Esc remain usable.
                before=len(turn.text)
                turn.recognize(self.rec,final)
                if not final and len(turn.text)>before and self.prefs['mode']=='dictation':
                    with self.lock:
                        if version==self.serial and self.active and not turn.cancelled:
                            self.emit('dictation',text=(self.dictated+turn.text)[:MAX_TEXT])
                if final or blocks>=RATE*16:
                    vad.reset()
                    blocks=0
                if not final:continue
                lead.clear()
                with self.lock:
                    if version!=self.serial or not self.active or self.turn is not turn:continue
                    self.since=self.turn=None
                    if turn.cancelled:continue
                    self.emit('hearing',value=False)
                    if self.overrun:
                        turn.problem='收音速度跟不上，请核对后再说一次。'
                        self.overrun=False
                    if self.prefs['mode']=='dictation':
                        self._dictate(turn.text,turn.problem)
                    else:self.transcript(turn.text,turn.started,turn.problem)
            except Exception as e:
                with self.lock:
                    if version!=self.serial or not self.active:continue
                    self.active=False
                    self.turn=self.since=None
                    self.emit('hearing',value=False)
                    self.emit('ears',value='error',text='语音识别暂时不可用，'+str(e)[:110])

    def transcript(self,text,started=None,problem=''):
        text=clean_voice(text)
        now=time.monotonic()
        if started is None:started=self.since if self.since is not None else now
        command=wake_command(text,self.prefs['wake']) if text else None
        if command is None and not self.listening(started):return
        if problem or not text or len(text)>MAX_TEXT:
            self.emit('speech_issue',text=problem or ('这段语音超过 4500 字，请分几次说。' if text else '没听清，请再说一次。'))
            return
        if command is not None:text=command
        self.sleeping=False
        if text in ('结束对话','先休息吧','进入待机','再见','不用了谢谢'):
            self.until=0
            self.sleeping=True
            self.interrupt()
            self.emit('standby')
            return
        self.until=now+WINDOW
        self.emit('awake',text=text)
        if not text:
            self.interrupt()
            self.received('我在吗',True)
        elif text in ('停','停下','安静','等一下','别说了','先停一下','停止','打住','暂停','停止生成'):
            self.interrupt()
        else:self.received(text,False)

def to_speech(text):
    text=re.sub(r'(?s)\x60\x60\x60.*?(?:\x60\x60\x60|$)','代码已放在对话里。',text)
    text=re.sub(r'(?i)(?:[a-z]:[\\/][^\n]+|https?://\S+)','',text)
    text=re.sub(r'[\x60*#_<>|~]','',text)
    return re.sub(r'\s+',' ',text).strip()[:350]

def windows_voice(text):
    """Use a fixed command with text passed as UTF-8 data, never executable source."""
    exe=os.path.join(os.environ['SystemRoot'],'System32','WindowsPowerShell','v1.0','powershell.exe')
    code="""$ErrorActionPreference='Stop'
Add-Type -AssemblyName System.Speech
$s = New-Object System.Speech.Synthesis.SpeechSynthesizer
$mem = New-Object System.IO.MemoryStream
try {
$cn=$s.GetInstalledVoices() | Where-Object { $_.Enabled -and $_.VoiceInfo.Culture.Name -eq 'zh-CN' } | Select-Object -First 1
if ($cn){$s.SelectVoice($cn.VoiceInfo.Name)}
$s.SetOutputToWaveStream($mem)
$s.Speak([Text.Encoding]::UTF8.GetString([Convert]::FromBase64String([Console]::ReadLine())))
$s.SetOutputToNull()
[Convert]::ToBase64String($mem.ToArray())
} finally {$s.Dispose()
$mem.Dispose()}"""
    out=subprocess.run([exe,'-NoProfile','-NonInteractive','-Command',code],input=base64.b64encode(text.encode())+b'\n',
                      capture_output=True,check=True,timeout=25,creationflags=HIDDEN)
    with wave.open(io.BytesIO(base64.b64decode(out.stdout)),'rb') as w:
        if w.getnchannels()!=1 or w.getsampwidth()!=2:raise ValueError("系统音频格式不兼容")
        return w.readframes(w.getnframes()),w.getframerate()

class Speaker:
    def __init__(self,emit):
        self.emit=emit
        self.serial=0
        self.q=queue.Queue()
        self.fallback=False
        threading.Thread(target=self.loop,daemon=True).start()
    def clear(self):
        self.serial+=1
        with self.q.mutex:self.q.queue.clear()
        self.emit('silence',serial=self.serial)
    def say(self,text,voice):
        s=to_speech(text)
        # This exact greeting never contains personal information. Pre-rendered
        # responses work even while the larger speech model is warming up.
        if s=='我在，请说。' and voice in ('Lingyu','Xiaoyu','Yuewen','Junhao','Zhiming','Weiguo'):
            try:
                version=self.serial
                with wave.open(str(ROOT/'ui'/'sounds'/(voice+'.wav')),'rb') as f:
                    if f.getnchannels()==1 and f.getsampwidth()==2 and f.getnframes()<4*f.getframerate():
                        pcm=f.readframes(f.getnframes())
                        if version==self.serial:self.emit('audio',data=base64.b64encode(pcm).decode(),rate=f.getframerate(),serial=version)
                        return
            except (OSError,wave.Error,EOFError):pass
        if s:self.q.put((self.serial,s,voice))
    def warm(self):
        self.q.put((self.serial,'','warm'))
    def loop(self):
        while True:
            version,text,voice=self.q.get()
            if version!=self.serial:continue
            def audio(pcm,rate):
                if version==self.serial and pcm:
                    self.emit('audio',data=base64.b64encode(pcm).decode(),rate=rate,serial=version)
            try:
                if voice!='system' and not self.fallback:
                    import numpy as np
                    model=moss_tts._get_moss_runtime()
                    if model is None:raise RuntimeError('MOSS 语音模型未能载入。')
                    if version!=self.serial or voice=='warm':continue
                    def on_audio(arr,rate):
                        s=arr.mean(axis=1) if arr.ndim==2 else arr
                        audio((np.clip(s,-1.,1.)*31000).astype('<i2').tobytes(),rate)
                    cleaned=model.prepare_synthesis_text(text=text,voice=voice)['text']
                    codes=model.resolve_prompt_audio_codes(voice=voice,prompt_audio_path=None)
                    for part in model.split_voice_clone_text(cleaned,max_tokens=60):
                        if version!=self.serial:break
                        model.synthesize_single_chunk(text=part,prompt_audio_codes=codes,streaming=True,
                            on_audio=on_audio,cancelled=lambda:version!=self.serial)
                    continue
            except InterruptedError:continue
            except Exception as e:
                self.fallback=True
                self.emit('notice',text='已改用 Windows 本地语音。'+str(e)[:100])
            if text and version==self.serial:
                try:audio(*windows_voice(text))
                except Exception:self.emit('notice',text='本地语音合成暂时无法使用，可以继续文字对话。')
