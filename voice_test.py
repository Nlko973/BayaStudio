"""Registry and engine contract tests: fake models and local mocked VOICEVOX."""
import io, json, tempfile, time, wave, types, sys
from pathlib import Path
from fastapi.testclient import TestClient
import app as a, voices as v
from media import silent_wav

def main():
    with tempfile.TemporaryDirectory() as t:
        t=Path(t);v.MODELS=t/'models';v.REGISTRY=v.MODELS/'voices.json';a.DATA=t/'workspace';a.DATA.mkdir();a.MODEL=v.MODELS/'v5_4_ru.pt'
        c=TestClient(a.app,headers={'X-Baya-Token':a.TOKEN})
        def req(method,path,**kwargs):
            r=c.request(method,path,**kwargs);assert r.status_code==200,(path,r.text);return r.json()
        base={'name':'English sample','language':'en','backend':'silero','speaker':'en_0','trusted':'yes'}
        files={'model':('fake.pt',b'fake')}
        assert c.post('/api/voices/import',data=base|{'trusted':''},files=files).status_code==400
        assert c.post('/api/voices/import',data=base|{'speaker':''},files=files).status_code==400
        row=req('POST','/api/voices/import',data=base,files=files);assert v.get(row['id'])['speaker']=='en_0'
        piper=req('POST','/api/voices/import',data=base|{'backend':'piper','speaker':'1','name':'Piper UA','language':'uk'},files={'model':('fake.onnx',b'fake'),'config':('fake.onnx.json',json.dumps({'audio':{'sample_rate':22050},'num_speakers':2}))})
        assert v.get(piper['id'])['speaker']==1
        def wav_bytes():
            b=io.BytesIO()
            with wave.open(b,'wb') as w:w.setparams((1,2,22050,0,'NONE','not compressed'));w.writeframes(b'\0\0'*2205)
            return b.getvalue()
        def local(endpoint,*args,**kwargs):
            return {'version':b'"0.test"','speakers':json.dumps([{'name':'テスト','styles':[{'name':'ノーマル','id':7,'type':'talk'}]}]).encode(),'audio_query':b'{}','synthesis':wav_bytes()}[endpoint]
        v.local_call=local
        assert req('GET','/api/voices/voicevox')[0]['speaker']==7
        vv=req('POST','/api/voices/voicevox',json={'speaker':7});assert v.get(vv['id'])['language']=='ja'
        assert len(req('GET','/api/voices'))==7
        # All imported voices dispatch to the correct backend, speaker and sample language.
        calls=[]
        def fake(text,path,**kw):calls.append((text,kw));silent_wav(path,kw['rate'],.1);return path,.1
        a.ENGINE.export=fake
        proj=req('POST','/api/text',json={})
        for voice in (row,piper,vv):
            jid=req('POST','/api/job/'+proj['id'],json={'mode':'preview','options':{'voice':voice['id']}})['id']
            for i in range(100):
                j=req('GET','/api/job/'+jid)
                if j['state']!='running':break
                time.sleep(.05)
            assert j['state']=='done',j
            text,kw=calls[-1];assert text==v.SAMPLES[voice['language']];assert kw['voice']==voice['speaker'];assert kw['model']['backend']==voice['backend']
        eng=v.MultiEngine();eng.load({'backend':'voicevox'},4);assert len(eng.synth('こんにちは',7,24000))==4800
        class FakePiper:
            @classmethod
            def load(cls,*args,**kwargs):return cls()
            def synthesize_wav(self,text,w,syn_config):
                assert syn_config.speaker_id==1;w.setparams((1,2,22050,0,'NONE','not compressed'));w.writeframes(b'\0\0'*2205)
        sys.modules['piper']=types.SimpleNamespace(PiperVoice=FakePiper,SynthesisConfig=lambda **kw:types.SimpleNamespace(**kw))
        eng.load({'backend':'piper','path':v.MODELS/piper['model'],'config_path':v.MODELS/piper['config']},4);assert len(eng.synth('Тест',1,24000))==4800
        req('POST','/api/voices/'+row['id']+'/remove',json={});assert len(req('GET','/api/voices'))==6
        assert (v.MODELS/row['model']).exists();assert c.post('/api/voices/baya/remove',json={}).status_code==400
        print('VOICE IMPORT, REGISTRY, LANGUAGE SAMPLES, MOCK PIPER AND VOICEVOX, RESAMPLING: PASS')
if __name__=='__main__':main()
