"""Local integration tests with generated silent WAV; no external calls or model needed."""
import tempfile, time, io, zipfile, shutil
from pathlib import Path
from fastapi.testclient import TestClient
from pptx import Presentation
from PIL import Image
import app as a
from media import silent_wav

def main():
    with tempfile.TemporaryDirectory() as t:
        t=Path(t);a.DATA=t/'workspace';a.DATA.mkdir();a.MODEL=t/'model.pt';a.MODEL.write_bytes(b'fake')
        def fake(text,path,**kw):silent_wav(path,kw['rate'],.8);return path,.8
        a.ENGINE.export=fake
        c=TestClient(a.app,headers={'X-Baya-Token':a.TOKEN})
        def req(method,path,**kwargs):
            r=c.request(method,path,**kwargs);assert r.status_code==200,(path,r.text);return r.json()
        assert c.get('/').status_code==200
        assert TestClient(a.app).post('/api/text',json={}).status_code==403
        def start(p,mode,**opts):
            jid=req('POST',f'/api/job/{p["id"]}',json={'mode':mode,'options':opts})['id']
            for i in range(1200):
                j=req('GET','/api/job/'+jid)
                if j['state']!='running':break
                time.sleep(.1)
            assert j['state']=='done',j
            r=c.get(f'/api/result/{p["id"]}/{jid}') if mode!='render' else None
            if r is not None:assert r.status_code==200
            return j,r
        p=req('POST','/api/text',json={});p['items'][0]['text']='Привет!'
        req('POST','/api/project/'+p['id'],json=p);j,r=start(p,'audio',format='mp3');assert len(r.content)>1000;print('MP3 OK',flush=True)
        imgs=[]
        for i,col in enumerate(('purple','blue')):
            b=io.BytesIO();Image.new('RGB',(640,360),col).save(b,'PNG');imgs.append(('files',(f'{i+1}.png',b.getvalue(),'image/png')))
        p=req('POST','/api/import',data={'kind':'images'},files=imgs);p['items'][0]['text']='Тест';p['items'][1]['text']='Слайд два';req('POST','/api/project/'+p['id'],json=p)
        j,r=start(p,'video',tail=0);assert b'ftyp' in r.content[:32];print('PNG → MP4 OK',flush=True)
        prs=Presentation();slide=prs.slides.add_slide(prs.slide_layouts[1]);slide.shapes.title.text='Тест';slide.notes_slide.notes_text_frame.text='Текст заметки';slide=prs.slides.add_slide(prs.slide_layouts[0]);slide.shapes.title.text='Второй';buf=io.BytesIO();prs.save(buf)
        p=req('POST','/api/import',data={'kind':'pptx'},files=[('files',('sample.pptx',buf.getvalue(),'application/vnd.openxmlformats-officedocument.presentationml.presentation'))]);assert p['items'][0]['text']=='Текст заметки';j,r=start(p,'pptx',advance=True);z=zipfile.ZipFile(io.BytesIO(r.content));xml=z.read('ppt/slides/slide1.xml');assert b'a:audioFile' in xml and b'p:audio' in xml and b'advTm' in xml;assert any(x.endswith('.mp3') for x in z.namelist());Presentation(io.BytesIO(r.content));print('PPTX audio XML OK',flush=True)
        if a.find_lo():
            start(p,'render');j,r=start(p,'video',tail=0);assert b'ftyp' in r.content[:32];print('PPTX → MP4 OK',flush=True)
        print('ALL PASSED',flush=True)
if __name__=='__main__':main()
