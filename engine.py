"""Offline Silero synthesis. No network calls in this module."""
import io, os, re, shutil, subprocess, tempfile, time, wave, zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

MODEL_NAME='v5_4_ru.pt'
VOICES={'Baya — женский (по умолчанию)':'baya','Xenia — женский':'xenia','Kseniya — женский':'kseniya','Aidar — мужской':'aidar'}
SAMPLE='Привет! Я очень рада тебя слышать. Устраивайся поудобнее. Сегодня мы узнаем что-то новое, а я постараюсь объяснить всё спокойно и понятно.'

class Cancelled(Exception): pass

def read_text(path):
    p=Path(path)
    if p.suffix.lower()=='.docx':
        ns='{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
        with zipfile.ZipFile(p) as z: root=ET.fromstring(z.read('word/document.xml'))
        return '\n'.join(''.join(n.text or '' for n in para.iter(ns+'t')) for para in root.iter(ns+'p'))
    data=p.read_bytes()
    if data.startswith((b'\xff\xfe',b'\xfe\xff')):return data.decode('utf-16')
    try:return data.decode('utf-8-sig')
    except UnicodeDecodeError:return data.decode('cp1251')

def chunks(text, limit=350):
    """Keep paragraph boundaries and split long passages without dropping text."""
    out=[]
    for paragraph in re.split(r'\n\s*\n',text.strip()):
        buf=''
        for sentence in re.split(r'(?<=[.!?…])\s+|(?<=[。！？])\s*',re.sub(r'\s+',' ',paragraph).strip()):
            if not sentence:continue
            if len(sentence)<=limit:
                if buf and len(buf)+len(sentence)+1>limit:out.append((buf,False));buf=''
                buf=(buf+' '+sentence).strip()
            else:
                if buf:out.append((buf,False));buf=''
                for word in sentence.split():
                    if len(word)>limit:
                        if buf:out.append((buf,False));buf=''
                        while len(word)>limit:out.append((word[:limit],False));word=word[limit:]
                        buf=word
                    else:
                        if buf and len(buf)+len(word)+1>limit:out.append((buf,False));buf=''
                        buf=(buf+' '+word).strip()
        if buf:out.append((buf,True))
        elif out:out[-1]=(out[-1][0],True)
    return out

def ffmpeg_path():
    path=shutil.which('ffmpeg')
    if path:return path
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:raise RuntimeError('Для MP3 и изменения скорости требуется FFmpeg. Запустите SETUP.bat.')

class Engine:
    def __init__(self):self.model=None;self.path=None;self.torch=None
    def load(self, path, threads):
        import torch
        torch.set_num_threads(threads)
        if self.torch is None:
            try:torch.set_num_interop_threads(1)
            except RuntimeError:pass
        self.torch=torch
        path=Path(path).resolve()
        if self.model is not None and self.path==path:return
        if not path.is_file():raise FileNotFoundError('Выберите существующий файл модели Silero .pt.')
        # Avoid native fopen on Windows Cyrillic paths.
        model=torch.package.PackageImporter(io.BytesIO(path.read_bytes())).load_pickle('tts_models','model')
        model.to(torch.device('cpu'))
        self.model=model;self.path=path
    def synth(self,text,voice,rate):
        with self.torch.inference_mode():
            a=self.model.apply_tts(text=text,speaker=voice,sample_rate=rate)
            a=a.detach().cpu().flatten()
            if a.numel()==0:raise ValueError('Модель вернула пустой звук.')
            return (a.clamp(-1,1)*32767).to(self.torch.int16).numpy().astype('<i2',copy=False).tobytes()
    def export(self,text,output,model,voice='baya',rate=24000,threads=4,speed=1.,pause=.3,cancel=None,progress=lambda *a:None):
        parts=chunks(text)
        if not parts:raise ValueError('Введите текст.')
        output=Path(output).resolve()
        if output.suffix.lower() not in ('.wav','.mp3'):raise ValueError('Выберите WAV или MP3.')
        if not .75<=speed<=1.35:raise ValueError('Неверная скорость.')
        if rate not in (24000,48000):raise ValueError('Неверная частота.')
        def check():
            if cancel and cancel.is_set():raise Cancelled()
        check();progress(0,len(parts),0,'Загрузка модели…');self.load(model,threads);check()
        output.parent.mkdir(parents=True,exist_ok=True)
        start=time.monotonic();seconds=0
        with tempfile.TemporaryDirectory(prefix='.baya_',dir=output.parent) as tmp:
            raw=Path(tmp)/'speech.wav'
            with wave.open(str(raw),'wb') as w:
                w.setnchannels(1);w.setsampwidth(2);w.setframerate(rate)
                for i,(piece,paragraph) in enumerate(parts):
                    check();pcm=self.synth(piece,voice,rate);check()
                    w.writeframesraw(pcm);seconds+=len(pcm)/2/rate
                    if i+1<len(parts):
                        silence=int(rate*(pause if paragraph else .12));w.writeframesraw(b'\0'*(silence*2));seconds+=silence/rate
                    progress(i+1,len(parts),seconds,f'Фрагмент {i+1}/{len(parts)} · {seconds/max(.01,time.monotonic()-start):.1f}× реального времени')
            check()
            if output.suffix.lower()=='.mp3' or abs(speed-1)>0.001:
                progress(len(parts),len(parts),seconds,'Формирование аудиофайла…')
                target=Path(tmp)/('result'+output.suffix.lower())
                cmd=[ffmpeg_path(),'-hide_banner','-loglevel','error','-y','-i',str(raw)]
                if abs(speed-1)>0.001:cmd+=['-af',f'atempo={speed:.3f}']
                cmd+= ['-c:a','libmp3lame','-b:a','128k'] if output.suffix.lower()=='.mp3' else ['-c:a','pcm_s16le']
                cmd+=[str(target)]
                flags=getattr(subprocess,'CREATE_NO_WINDOW',0)
                with tempfile.TemporaryFile() as err:
                    p=subprocess.Popen(cmd,stdout=subprocess.DEVNULL,stderr=err,creationflags=flags)
                    try:
                        while p.poll() is None:check();time.sleep(.1)
                        if p.returncode:err.seek(0);raise RuntimeError(err.read().decode('utf-8','replace')[-1500:])
                    finally:
                        if p.poll() is None:p.kill();p.wait()
            else:target=raw
            check();os.replace(target,output)
        return output,seconds/speed
