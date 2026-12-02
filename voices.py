"""Local voice registry and adapters. Model packages are trusted executable data."""
import io, json, os, re, threading, uuid, wave, urllib.request, urllib.parse
from pathlib import Path
from engine import Engine, MODEL_NAME
ROOT=Path(__file__).resolve().parent
MODELS=ROOT/'models'; REGISTRY=MODELS/'voices.json'
LOCK=threading.RLock()
LANG={'ru':'Русский','en':'English','uk':'Українська','ja':'日本語','other':'Другой'}
SAMPLES={'ru':'Привет! Сегодня мы узнаем что-то новое. Я расскажу всё спокойно и понятно.', 'en':'Hello! It is lovely to meet you. Today we are going to learn something new together.', 'uk':'Привіт! Сьогодні ми дізнаємося щось нове. Я розповім усе спокійно та зрозуміло.', 'ja':'こんにちは。今日は一緒に新しいことを学びましょう。ゆっくり、わかりやすくお話しします。','other':'Hello!'}
BUILTIN=[{'id':v,'name':v.capitalize(),'language':'ru','gender':g,'backend':'silero','speaker':v,'model':MODEL_NAME,'builtin':True} for v,g in [('baya','Женский'),('xenia','Женский'),('kseniya','Женский'),('aidar','Мужской')]]
def custom():
    with LOCK:
        return json.loads(REGISTRY.read_text('utf-8')) if REGISTRY.exists() else []
def store(rows):
    MODELS.mkdir(parents=True,exist_ok=True)
    t=REGISTRY.with_suffix('.tmp');t.write_text(json.dumps(rows,ensure_ascii=False,indent=2),'utf-8');os.replace(t,REGISTRY)
def all_voices():return BUILTIN+custom()
def get(vid):
    for v in all_voices():
        if v['id']==vid:return v
    raise ValueError('Голос не найден. Выберите установленный голос.')
def public():
    return [v|{'ready':v['backend']=='voicevox' or (MODELS/v['model']).is_file()} for v in all_voices()]
def add(row):
    with LOCK:store(custom()+[row])
def remove(vid):
    with LOCK:
        rows=custom();v=next((x for x in rows if x['id']==vid),None)
        if not v:raise ValueError('Встроенные голоса нельзя удалить.')
        # Retain model files, because multiple profiles can share one model.
        store([x for x in rows if x['id']!=vid])
def local_call(endpoint,params=None,data=None,method='GET'):
    # No proxy, redirects, arbitrary hosts, or cloud calls.
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self,*args,**kwargs):raise RuntimeError('VOICEVOX: перенаправление запрещено')
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
    url='http://127.0.0.1:50021/'+endpoint
    if params:url+='?'+urllib.parse.urlencode(params)
    request=urllib.request.Request(url,data=data,method=method,headers={'Content-Type':'application/json'})
    try:
        with opener.open(request,timeout=120 if endpoint=='synthesis' else 15) as r:return r.read()
    except Exception as e:raise RuntimeError('VOICEVOX недоступен. Запустите локальный VOICEVOX (порт 50021): '+str(e)) from e
def vv_list():
    return [{'name':s['name']+' / '+x['name'],'speaker':x['id']} for s in json.loads(local_call('speakers')) for x in s.get('styles',[]) if x.get('type','talk')=='talk']
def fingerprint(v,default_model=None):
    if v['backend']=='voicevox':return [v,local_call('version').decode('utf-8')]
    path=default_model if v.get('builtin') and default_model is not None else MODELS/v['model']
    if not path.is_file():raise FileNotFoundError('Модель не установлена. Запустите SETUP.bat или добавьте модель в Голоса.')
    paths=[path]
    if v['backend']=='piper':paths.append(MODELS/v['config'])
    return [v,[(p.stat().st_size,p.stat().st_mtime_ns) for p in paths]]
class MultiEngine(Engine):
    def __init__(self):super().__init__();self.backend='silero';self.adapter=None;self.spec=None;self.native_key=None
    def load(self,path,threads):
        spec=path if isinstance(path,dict) else {'backend':'silero','path':path}
        self.backend=spec['backend'];self.spec=spec
        if self.backend=='silero':
            self.adapter=None;self.native_key=None
            return super().load(spec['path'],threads)
        self.model=None;self.path=None
        if self.backend=='piper':
            try:from piper import PiperVoice
            except ImportError as e:raise RuntimeError('Установите Piper: INSTALL_PIPER.bat') from e
            key=(str(spec['path']),str(spec['config_path']),threads)
            if key!=self.native_key:
                self.adapter=PiperVoice.load(str(spec['path']),config_path=str(spec['config_path']),use_cuda=False);self.native_key=key
        else:self.adapter=None;self.native_key=None
    def synth(self,text,voice,rate):
        if self.backend=='silero':return super().synth(text,voice,rate)
        import numpy as np
        if self.backend=='piper':
            from piper import SynthesisConfig
            mem=io.BytesIO()
            with wave.open(mem,'wb') as w:self.adapter.synthesize_wav(text,w,syn_config=SynthesisConfig(speaker_id=int(voice) if str(voice).strip() else None))
            raw=mem.getvalue()
        else:
            query=json.loads(local_call('audio_query',{'text':text,'speaker':int(voice)},b'',method='POST'))
            query['outputSamplingRate']=rate;query['outputStereo']=False
            raw=local_call('synthesis',{'speaker':int(voice)},json.dumps(query).encode(),method='POST')
        with wave.open(io.BytesIO(raw),'rb') as w:
            sr=w.getframerate();ch=w.getnchannels();width=w.getsampwidth();pcm=w.readframes(w.getnframes())
        if width!=2:raise ValueError('Ожидался PCM 16-bit WAV от движка.')
        if not pcm:raise ValueError('Движок вернул пустой звук.')
        if sr==rate and ch==1:return pcm
        # FFmpeg high-quality conversion for a non-native sample rate / stereo.
        import subprocess
        from engine import ffmpeg_path
        p=subprocess.run([ffmpeg_path(),'-loglevel','error','-f','wav','-i','pipe:0','-f','s16le','-ac','1','-ar',str(rate),'pipe:1'],input=raw,stdout=subprocess.PIPE,stderr=subprocess.PIPE,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        if p.returncode or not p.stdout:raise RuntimeError('Не удалось преобразовать частоту аудио.')
        return p.stdout
