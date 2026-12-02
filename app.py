"""Baya Studio Web — local-only API. Run with launch.py, not a public server."""
import os, re, json, shutil, uuid, threading, hashlib, time, secrets
from pathlib import Path
from contextlib import contextmanager
from fastapi import FastAPI, UploadFile, File, Form, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from engine import Engine, MODEL_NAME, SAMPLE, read_text, Cancelled, ffmpeg_path
from media import pptx_text, render_pptx, normalize_image, find_lo, silent_wav, duration, embed_audio, assemble_video, run
from PIL import Image
ROOT=Path(__file__).resolve().parent; DATA=ROOT/'workspace'; DATA.mkdir(exist_ok=True)
MODEL=ROOT/'models'/MODEL_NAME; TOKEN=secrets.token_urlsafe(32)
app=FastAPI(docs_url=None,redoc_url=None,openapi_url=None); app.mount('/static',StaticFiles(directory=ROOT/'static'),name='static')
from voices import MultiEngine, all_voices, get as get_voice, public as public_voices, fingerprint, SAMPLES, vv_list, add as add_voice, remove as remove_voice
import voices
JOBS={}; LOCK=threading.Lock(); ENGINE=MultiEngine(); BUSY=False
VOICES=['baya','xenia','kseniya','aidar']
@app.middleware('http')
async def local_only(req:Request,call_next):
    host=req.headers.get('host','').split(':')[0]
    if host not in ('127.0.0.1','localhost','testserver'):return JSONResponse({'detail':'Localhost only'},403)
    if req.method not in ('GET','HEAD') and req.headers.get('x-baya-token')!=TOKEN:return JSONResponse({'detail':'Invalid local session. Reload the page.'},403)
    r=await call_next(req);r.headers['X-Content-Type-Options']='nosniff';r.headers['Referrer-Policy']='no-referrer';r.headers['Cache-Control']='no-store';return r
@app.get('/')
def index():return HTMLResponse((ROOT/'static'/'index.html').read_text('utf-8').replace('__TOKEN__',TOKEN))
def project_dir(pid):
    if not re.fullmatch(r'[a-f0-9]{32}',pid):raise HTTPException(404,'Проект не найден')
    p=DATA/pid
    if not (p/'project.json').exists():raise HTTPException(404,'Проект не найден')
    return p
def load(p):return json.loads((p/'project.json').read_text('utf-8'))
def save(p,d):
    tmp=p/'project.tmp';tmp.write_text(json.dumps(d,ensure_ascii=False,indent=2),'utf-8');os.replace(tmp,p/'project.json')
def make(kind,title):
    p=DATA/uuid.uuid4().hex;p.mkdir();(p/'assets').mkdir();d={'id':p.name,'kind':kind,'title':title,'items':[],'options':{}};save(p,d);return p,d
async def upload(f,p,maxsize=200*1024*1024):
    size=0
    with p.open('wb') as out:
        while True:
            block=await f.read(1024*1024)
            if not block:break
            size+=len(block)
            if size>maxsize:raise ValueError(f'Файл превышает лимит {maxsize//1024//1024} МБ.')
            out.write(block)
    await f.close()
def natural(s):return [int(x) if x.isdigit() else x.lower() for x in re.split(r'(\d+)',s)]
@app.get('/api/status')
def status():return {'model':MODEL.exists(),'libreoffice':bool(find_lo()),'threads':os.cpu_count() or 4,'sample':SAMPLE,'voices':public_voices()}
@app.get('/api/voices')
def voice_list():return public_voices()
@app.get('/api/voices/voicevox')
def voicevox_list():
    try:return vv_list()
    except Exception as e:raise HTTPException(400,str(e))
@app.post('/api/voices/voicevox')
def register_voicevox(body:dict):
    try:
        speaker=int(body['speaker']);entry=next(x for x in vv_list() if x['speaker']==speaker)
        row={'id':uuid.uuid4().hex,'name':str(body.get('name') or entry['name'])[:100],'language':'ja','gender':'','backend':'voicevox','speaker':speaker,'builtin':False}
        add_voice(row);return row
    except Exception as e:raise HTTPException(400,str(e) or 'Голос не найден')
@app.post('/api/voices/import')
async def import_voice(name:str=Form(...),language:str=Form(...),backend:str=Form(...),speaker:str=Form(''),trusted:str=Form(''),model:UploadFile=File(...),config:UploadFile|None=File(None)):
    if backend not in ('silero','piper') or language not in voices.LANG or not name.strip():raise HTTPException(400,'Проверьте название, язык и движок.')
    if trusted!='yes':raise HTTPException(400,'Подтвердите доверие к источнику модели.')
    ext=Path(model.filename or '').suffix.lower()
    if ext!=('.pt' if backend=='silero' else '.onnx'):raise HTTPException(400,'Silero: .pt; Piper: .onnx')
    if backend=='silero' and not speaker.strip():raise HTTPException(400,'Укажите точный speaker ID модели Silero.')
    if backend=='piper' and (not config or not (config.filename or '').lower().endswith('.json')):raise HTTPException(400,'Piper требует парный файл .onnx.json')
    mid=uuid.uuid4().hex;folder=voices.MODELS/'custom'/mid;folder.mkdir(parents=True);mp=folder/('voice'+ext)
    try:
        await upload(model,mp,1500*1024*1024)
        if mp.stat().st_size==0:raise ValueError('Пустой файл модели.')
        row={'id':mid,'name':name.strip()[:100],'language':language,'gender':'','backend':backend,'speaker':speaker.strip()[:100],'model':str(mp.relative_to(voices.MODELS)),'builtin':False}
        if backend=='piper':
            cp=folder/'voice.onnx.json';await upload(config,cp,5*1024*1024)
            cfg=json.loads(cp.read_text('utf-8-sig'));assert int(cfg['audio']['sample_rate'])>0,'Неверная частота модели'
            n=int(cfg.get('num_speakers',1));sp=int(speaker or 0)
            if not 0<=sp<n:raise ValueError('Speaker ID вне диапазона модели.')
            row['speaker']=sp;row['config']=str(cp.relative_to(voices.MODELS))
        add_voice(row);return row
    except Exception as e:shutil.rmtree(folder,ignore_errors=True);raise HTTPException(400,str(e))
@app.post('/api/voices/{vid}/remove')
def delete_voice(vid:str):
    if BUSY:raise HTTPException(409,'Сначала завершите генерацию.')
    try:remove_voice(vid);return {'ok':True}
    except ValueError as e:raise HTTPException(400,str(e))
@app.get('/api/projects')
def projects():
    out=[]
    for p in DATA.iterdir():
        if (p/'project.json').is_file():
            try:
                d=load(p);out.append({k:d[k] for k in ('id','title','kind') }|{'count':len(d['items']),'modified':(p/'project.json').stat().st_mtime})
            except Exception:pass
    return sorted(out,key=lambda a:a['modified'],reverse=True)
@app.post('/api/text')
def new_text():
    p,d=make('audio','Новый аудиопроект');d['items']=[{'id':'1','title':'Текст','text':'','image':None}];save(p,d);return d
@app.post('/api/import')
async def import_files(kind:str=Form(...),files:list[UploadFile]=File(...)):
    if kind not in ('pptx','images'):raise HTTPException(400,'Неверный тип проекта')
    if not files or len(files)>500 or (kind=='pptx' and len(files)!=1):raise HTTPException(400,'Выберите одну презентацию или до 500 изображений.')
    p,d=make(kind,Path(files[0].filename or 'Проект').stem if kind=='pptx' else 'Видеопрезентация')
    try:
        if kind=='pptx':
            if Path(files[0].filename or '').suffix.lower()!='.pptx':raise ValueError('Нужен файл PPTX.')
            src=p/'assets'/'source.pptx';await upload(files[0],src);d['items']=pptx_text(src)
            if not d['items']:raise ValueError('Презентация не содержит слайдов.')
        else:
            for i,f in enumerate(sorted(files,key=lambda f:natural(f.filename or '')),1):
                if Path(f.filename or '').suffix.lower() not in ('.jpg','.jpeg','.png'):raise ValueError('Допустимы JPG, JPEG, PNG.')
                raw=p/'assets'/f'raw{i}';await upload(f,raw);dst=p/'assets'/f'{i:04}.png'
                # Preserve aspect ratio; retain the original pixels for final video.
                from PIL import ImageOps
                with Image.open(raw) as im:ImageOps.exif_transpose(im).convert('RGBA').save(dst)
                raw.unlink();d['items'].append({'id':str(i),'title':Path(f.filename or '').name,'text':'','image':dst.name})
        save(p,d);return d
    except Exception as e:shutil.rmtree(p,ignore_errors=True);raise HTTPException(400,str(e))
@app.post('/api/readtext')
async def read_doc(file:UploadFile=File(...)):
    import tempfile
    ext=Path(file.filename or '').suffix.lower()
    if ext not in ('.txt','.md','.docx','.json'):raise HTTPException(400,'Допустимы TXT, MD, DOCX, JSON')
    with tempfile.TemporaryDirectory() as t:
        p=Path(t)/('document'+ext)
        try:await upload(file,p,20*1024*1024);return {'text':read_text(p)}
        except Exception as e:raise HTTPException(400,str(e))
@app.get('/api/project/{pid}')
def get_project(pid:str):return load(project_dir(pid))
@app.post('/api/project/{pid}')
def update_project(pid:str,body:dict):
    p=project_dir(pid);d=load(p);old={i['id']:i for i in d['items']};ids=[str(i.get('id')) for i in body.get('items',[])]
    if len(ids)!=len(old) or set(ids)!=set(old) or (d['kind']=='pptx' and ids!=list(old)):raise HTTPException(400,'Неверный порядок или состав слайдов.')
    d['title']=str(body.get('title',d['title']))[:200];d['items']=[old[i]|{'text':str(j.get('text',''))[:1000000]} for i,j in zip(ids,body['items'])];d['options']=body.get('options',{});save(p,d);return d
@app.get('/api/asset/{pid}/{name}')
def asset(pid:str,name:str):
    p=project_dir(pid)
    if not re.fullmatch(r'\d{4}\.png',name):raise HTTPException(404)
    f=p/'assets'/name
    if not f.is_file():f=p/'rendered'/name
    if not f.is_file():raise HTTPException(404)
    return FileResponse(f,media_type='image/png')
def opts(o):
    def n(key,default,low,high,cast=float):
        value=cast(o.get(key,default))
        if not low<=value<=high:raise ValueError('Неверное значение: '+key)
        return value
    v=o.get('voice','baya');r=int(o.get('rate',24000));fmt=o.get('format','mp3');resolution=o.get('resolution','720');preset=o.get('preset','ultrafast')
    get_voice(v)
    if r not in (24000,48000) or fmt not in ('mp3','wav') or resolution not in ('720','1080') or preset not in ('ultrafast','veryfast','medium'):raise ValueError('Неверные настройки.')
    return {'voice':v,'rate':r,'format':fmt,'resolution':resolution,'preset':preset,'speed':n('speed',1,.75,1.35),'pause':n('pause',.35,0,2),'tail':n('tail',.4,0,5),'blank':n('blank',3,1,30),'threads':n('threads',min(8,os.cpu_count() or 4),1,max(1,os.cpu_count() or 4),int),'autoplay':bool(o.get('autoplay',True)),'advance':bool(o.get('advance',False))}
def check(e):
    if e.is_set():raise Cancelled()
def job_worker(jid,p,d,mode,o,event):
    global BUSY
    job=JOBS[jid];folder=p/'jobs'/jid;folder.mkdir(parents=True,exist_ok=True)
    def progress(pct,msg):job.update(progress=round(pct,1),message=msg)
    try:
        if mode=='render':
            progress(10,'Преобразование презентации в изображения…');ims=render_pptx(p/'assets'/'source.pptx',p/'rendered',event)
            if len(ims)!=len(d['items']):raise ValueError('Число изображений отличается от числа слайдов (возможно, есть скрытые слайды).')
            current=load(p)
            for item,im in zip(current['items'],ims):item['image']=im.name
            save(p,current);job.update(state='done',progress=100,message='Превью готовы');return
        spec=get_voice(o['voice'])
        signature=fingerprint(spec,MODEL)
        model=MODEL if spec.get('builtin') else ({'backend':spec['backend'],'path':voices.MODELS/spec.get('model',''),'config_path':voices.MODELS/spec.get('config','')})
        if mode=='preview':
            items=[{'text':d.get('sample') or SAMPLES.get(spec['language'],SAMPLE)}]
        else:items=d['items']
        if mode=='audio' and not any(i['text'].strip() for i in items):raise ValueError('Введите текст.')
        images=[]
        if mode=='video':
            if d['kind']=='pptx':
                progress(1,'Рендеринг PPTX…');images=render_pptx(p/'assets'/'source.pptx',p/'rendered',event)
                if len(images)!=len(items):raise ValueError('Число кадров не совпало со слайдами. Уберите скрытые слайды или экспортируйте их вручную в PNG.')
            else:images=[p/'assets'/i['image'] for i in items]
        cache=p/'cache';cache.mkdir(exist_ok=True);audios=[];n=len(items);base=3;span=95 if mode in ('preview','audio') else 65
        for idx,item in enumerate(items):
            check(event);txt=item['text'].strip();key=hashlib.sha256(json.dumps([txt,{k:o[k] for k in ('voice','rate','speed','pause','tail','blank')},signature,mode in ('video','pptx')],ensure_ascii=False).encode()).hexdigest();wav=cache/(key+'.wav')
            if wav.exists():
                try:
                    if duration(wav)<=0:wav.unlink()
                except Exception:wav.unlink(missing_ok=True)
            if not wav.exists():
                tmp=folder/f'{idx}.wav'
                if txt:
                    ENGINE.export(txt,tmp,model=model,voice=spec['speaker'],rate=o['rate'],threads=o['threads'],speed=o['speed'],pause=o['pause'],cancel=event,progress=lambda a,b,c,m:progress(base+span*(idx+a/max(1,b))/n,f'{idx+1}/{n} · {m}'))
                else:silent_wav(tmp,o['rate'],o['blank'])
                if mode in ('video','pptx') and txt and o['tail']:
                    import wave
                    # append silence to a separate file, preserving WAV header
                    tail=folder/f'{idx}-tail.wav'
                    with wave.open(str(tmp),'rb') as r,wave.open(str(tail),'wb') as w:
                        w.setparams(r.getparams());w.writeframes(r.readframes(r.getnframes()));w.writeframes(b'\0'*int(r.getframerate()*o['tail'])*2)
                    tmp.unlink();tmp=tail
                check(event);os.replace(tmp,wav)
            audios.append(wav);progress(base+span*(idx+1)/n,f'Озвучено {idx+1}/{n}')
        check(event)
        if mode in ('audio','preview'):
            ext='wav' if mode=='preview' else o['format'];out=folder/('result.'+ext)
            if ext=='wav':shutil.copyfile(audios[0],out)
            else:run([ffmpeg_path(),'-y','-loglevel','error','-i',audios[0],'-c:a','libmp3lame','-b:a','160k',out],event)
        elif mode=='pptx':
            pairs=[]
            for i,a in enumerate(audios):
                mp3=folder/f'{i:04}.mp3';run([ffmpeg_path(),'-y','-loglevel','error','-i',a,'-c:a','libmp3lame','-b:a','128k',mp3],event);pairs.append((mp3,duration(a)));progress(70+20*(i+1)/n,'Подготовка встроенной озвучки…')
            out=folder/'result.pptx';embed_audio(p/'assets'/'source.pptx',out,pairs,o['autoplay'],o['advance']);check(event)
        else:
            out=folder/'result.mp4';assemble_video(images,audios,out,folder/'video',size=(1920,1080) if o['resolution']=='1080' else (1280,720),preset=o['preset'],cancel=event,progress=lambda a,b,m:progress(70+28*a/max(1,b),m));check(event)
            shutil.rmtree(folder/'video',ignore_errors=True)
        job.update(state='done',progress=100,message='Готово',file=out.name,seconds=sum(duration(a) for a in audios))
    except Cancelled:job.update(state='cancelled',message='Отменено. Готовая озвучка сохранена в кэше.')
    except Exception as e:job.update(state='error',message=str(e))
    finally:
        with LOCK:BUSY=False
@app.post('/api/job/{pid}')
def start_job(pid:str,body:dict):
    global BUSY
    p=project_dir(pid);d=load(p);mode=body.get('mode');allowed={'audio':['audio','preview'],'pptx':['pptx','video','preview','render'],'images':['video','preview']}[d['kind']]
    if mode not in allowed:raise HTTPException(400,'Режим недоступен для этого проекта.')
    try:o=opts({**body.get('options',{}),'voice':'baya'} if mode=='render' else body.get('options',{}))
    except (ValueError,TypeError) as e:raise HTTPException(400,str(e))
    with LOCK:
        if BUSY:raise HTTPException(409,'Дождитесь завершения текущей задачи или отмените её.')
        BUSY=True;jid=uuid.uuid4().hex;event=threading.Event();JOBS[jid]={'id':jid,'pid':pid,'mode':mode,'state':'running','message':'Подготовка…','progress':0,'event':event};d['sample']=str(body.get('sample',''))[:2000]
        threading.Thread(target=job_worker,args=(jid,p,d,mode,o,event),daemon=True).start()
    return {'id':jid}
@app.get('/api/job/{jid}')
def get_job(jid:str):
    if jid not in JOBS:raise HTTPException(404,'Задача не найдена')
    return {k:v for k,v in JOBS[jid].items() if k!='event'}
@app.post('/api/job/{jid}/cancel')
def cancel(jid:str):
    if jid not in JOBS:raise HTTPException(404)
    JOBS[jid]['event'].set();return {'ok':True}
@app.get('/api/result/{pid}/{jid}')
def result(pid:str,jid:str,download:bool=False):
    p=project_dir(pid)
    if not re.fullmatch(r'[a-f0-9]{32}',jid):raise HTTPException(404)
    for ext in ('wav','mp3','pptx','mp4'):
        f=p/'jobs'/jid/('result.'+ext)
        if f.is_file() and (jid not in JOBS or JOBS[jid]['state']=='done'):
            return FileResponse(f,filename=(re.sub(r'[^\w .-]','_',load(p)['title'])[:100]+'.'+ext) if download or ext=='pptx' else None)
    raise HTTPException(404,'Результат не найден')
