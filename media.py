"""Local document conversion, audio embedding and video assembly."""
import os, re, shutil, subprocess, time, wave
from pathlib import Path
from xml.etree import ElementTree as ET
from engine import ffmpeg_path, Cancelled
from PIL import Image, ImageOps
from pptx import Presentation
from pptx.util import Inches
from pptx.oxml.ns import qn

def run(cmd,cancel=None,timeout=None):
    import tempfile
    with tempfile.TemporaryFile() as err:
        p=subprocess.Popen([str(x) for x in cmd],stdout=subprocess.DEVNULL,stderr=err,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        start=time.monotonic()
        try:
            while p.poll() is None:
                if cancel and cancel.is_set(): raise Cancelled()
                if timeout and time.monotonic()-start>timeout: raise RuntimeError('Превышено время конвертации.')
                time.sleep(.1)
            if p.returncode:
                err.seek(0);raise RuntimeError('Ошибка конвертации: '+err.read().decode('utf-8','replace')[-2500:])
        finally:
            if p.poll() is None:p.kill();p.wait()

def find_lo():
    for name in ('soffice','libreoffice'):
        p=shutil.which(name)
        if p:return p
    for base in (os.environ.get('ProgramFiles'),os.environ.get('ProgramFiles(x86)')):
        if base:
            for name in ('soffice.com','soffice.exe'):
                p=Path(base)/'LibreOffice'/'program'/name
                if p.is_file():return str(p)
    return None

def pptx_text(src):
    prs=Presentation(src);items=[]
    for i,slide in enumerate(prs.slides,1):
        notes=slide.notes_slide.notes_text_frame.text.strip() if slide.has_notes_slide and slide.notes_slide.notes_text_frame else ''
        text='\n'.join(s.text.strip() for s in slide.shapes if s.has_text_frame and s.text.strip())
        title=slide.shapes.title.text.strip() if slide.shapes.title and slide.shapes.title.has_text_frame else ''
        items.append({'id':str(i),'title':title or f'Слайд {i}','text':notes or text,'source':'notes' if notes else 'slide','image':None})
    return items

def render_pptx(src,folder,cancel=None):
    import fitz
    lo=find_lo()
    if not lo:raise RuntimeError('Для преобразования PPTX в изображения установите LibreOffice. Экспорт озвученного PPTX работает и без него.')
    folder=Path(folder);folder.mkdir(exist_ok=True,parents=True)
    pdf=folder/(Path(src).stem+'.pdf');pdf.unlink(missing_ok=True)
    run([lo,'-env:UserInstallation='+ (folder/'lo_profile').resolve().as_uri(),'--headless','--convert-to','pdf','--outdir',folder,src],cancel,300)
    if not pdf.exists():raise RuntimeError('LibreOffice не создал PDF.')
    images=[]
    with fitz.open(pdf) as doc:
        for i,page in enumerate(doc,1):
            if cancel and cancel.is_set():raise Cancelled()
            out=folder/f'{i:04}.png';scale=min(1920/page.rect.width,1080/page.rect.height)
            page.get_pixmap(matrix=fitz.Matrix(scale,scale),alpha=False).save(str(out));images.append(out)
    pdf.unlink(missing_ok=True)
    return images

def normalize_image(src,dst,size):
    with Image.open(src) as im:
        im=ImageOps.exif_transpose(im).convert('RGBA');scale=min(size[0]/im.width,size[1]/im.height);im=im.resize((max(1,round(im.width*scale)),max(1,round(im.height*scale))),Image.Resampling.LANCZOS)
        canvas=Image.new('RGB',size,'#15111d');canvas.paste(im,((size[0]-im.width)//2,(size[1]-im.height)//2),im);canvas.save(dst)

def duration(wav):
    with wave.open(str(wav),'rb') as f:return f.getnframes()/f.getframerate()

def silent_wav(path,rate,seconds):
    with wave.open(str(path),'wb') as w:
        w.setnchannels(1);w.setsampwidth(2);w.setframerate(rate);w.writeframes(b'\0'*int(rate*seconds)*2)

def embed_audio(src,output,audios,autoplay=True,advance=False):
    from pptx.opc.constants import RELATIONSHIP_TYPE as RT
    from pptx.oxml.xmlchemy import OxmlElement
    prs=Presentation(src)
    if len(prs.slides)!=len(audios):raise ValueError('Число аудиофайлов не совпадает с числом слайдов.')
    for slide,(mp3,seconds) in zip(prs.slides,audios):
        side=Inches(.33);left=prs.slide_width-side-Inches(.12);top=prs.slide_height-side-Inches(.12)
        shape=slide.shapes.add_movie(str(mp3),left,top,side,side,mime_type='audio/mpeg')
        el=shape._element
        vf=el.xpath('.//a:videoFile')[0];vf.tag=qn('a:audioFile');vf.set('contentType','audio/mpeg')
        rid=vf.get(qn('r:link'));part=slide.part.related_part(rid)
        vf.set(qn('r:link'),slide.part.relate_to(part,RT.AUDIO))
        # Remove the obsolete video relationship only if it is no longer referenced.
        slide.part.drop_rel(rid)
        for v in slide._element.xpath('.//p:timing//p:video'):
            targets=v.xpath('.//p:spTgt')
            if not any(t.get('spid')==str(shape.shape_id) for t in targets):continue
            v.tag=qn('p:audio');v.set('isNarration','1')
            for cond in v.xpath('.//p:stCondLst/p:cond'):
                if autoplay:cond.set('delay','0')
        if advance:
            root=slide._element;tr=root.find(qn('p:transition'))
            if tr is None:
                tr=OxmlElement('p:transition');root.insert_element_before(tr,'p:timing','p:extLst')
            tr.set('advTm',str(round(seconds*1000)));tr.set('advClick','1')
    prs.save(output)

def assemble_video(images,audios,out,work,size=(1280,720),preset='ultrafast',cancel=None,progress=lambda *a:None):
    work=Path(work);work.mkdir(exist_ok=True,parents=True);segments=[]
    for i,(img,audio) in enumerate(zip(images,audios)):
        if cancel and cancel.is_set():raise Cancelled()
        progress(i,len(images),f'Кодирование слайда {i+1}/{len(images)}')
        png=work/f'frame{i:04}.png';normalize_image(img,png,size)
        seg=work/f'seg{i:04}.mp4';d=duration(audio)
        run([ffmpeg_path(),'-hide_banner','-loglevel','error','-y','-loop','1','-framerate','25','-i',png,'-i',audio,'-t',f'{d:.6f}','-c:v','libx264','-preset',preset,'-crf','20','-pix_fmt','yuv420p','-threads','4','-c:a','aac','-b:a','128k','-ar','48000','-ac','1','-video_track_timescale','12800',seg],cancel)
        segments.append(seg)
    listing=work/'concat.txt';listing.write_text(''.join(f"file '{p.name}'\n" for p in segments),encoding='utf-8')
    progress(len(images),len(images),'Объединение видео и глав…')
    meta=work/'chapters.txt';start=0;lines=[';FFMETADATA1']
    for i,audio in enumerate(audios,1):
        end=start+round(duration(audio)*1000);lines+=['[CHAPTER]','TIMEBASE=1/1000',f'START={start}',f'END={end}',f'title=Slide {i}'];start=end
    meta.write_text('\n'.join(lines)+'\n',encoding='utf-8')
    run([ffmpeg_path(),'-hide_banner','-loglevel','error','-y','-f','concat','-safe','0','-i',listing,'-f','ffmetadata','-i',meta,'-map','0:v','-map','0:a','-map_metadata','1','-map_chapters','1','-c','copy','-movflags','+faststart',out],cancel)
