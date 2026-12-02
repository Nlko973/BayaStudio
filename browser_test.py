"""Optional browser smoke test with real Chromium and fake registered model."""
import tempfile, threading, time, socket, shutil
from pathlib import Path
import uvicorn
from playwright.sync_api import sync_playwright
import app as a, voices as v
from media import silent_wav

def main():
    with tempfile.TemporaryDirectory() as t:
        t=Path(t);a.DATA=t/'workspace';a.DATA.mkdir();v.MODELS=t/'models';v.MODELS.mkdir();v.REGISTRY=v.MODELS/'voices.json';a.MODEL=v.MODELS/'v5_4_ru.pt';a.MODEL.write_bytes(b'fake')
        def fake(text,path,**kw):silent_wav(path,kw['rate'],.1);return path,.1
        a.ENGINE.export=fake
        s=socket.socket();s.bind(('127.0.0.1',0));port=s.getsockname()[1];s.close()
        server=uvicorn.Server(uvicorn.Config(a.app,host='127.0.0.1',port=port,log_level='error'));thr=threading.Thread(target=server.run,daemon=True);thr.start()
        try:
            for i in range(100):
                if server.started:break
                time.sleep(.05)
            with sync_playwright() as p:
                path=shutil.which('chromium') or shutil.which('google-chrome');b=p.chromium.launch(executable_path=path,args=['--no-sandbox','--disable-dev-shm-usage']);page=b.new_page(viewport={'width':1450,'height':1000});errors=[];page.on('pageerror',lambda e:errors.append(str(e)));page.goto(f'http://127.0.0.1:{port}/');page.wait_for_selector('#editbody:not(.hidden)');assert page.input_value('#voice')=='baya'
                page.click('#openHelp');assert page.locator('#helpDialog').is_visible();assert page.locator('#helpDialog a').count()>=10;page.click('#helpDialog [data-close] >> nth=0');page.click('#manageVoices');assert page.locator('#voiceDialog').is_visible();page.fill('input[name=name]','English test');page.select_option('#voiceForm select[name=language]','en');page.fill('#speakerInput','en_0');page.set_input_files('#modelInput',{'name':'fake.pt','mimeType':'application/octet-stream','buffer':b'fake'});page.check('input[name=trusted]');page.click('#importVoice');page.wait_for_function("document.querySelector('#voiceImportStatus').textContent.includes('добавлена')");page.locator('.voice-row').filter(has_text='English test').get_by_text('Выбрать',exact=True).click();assert page.input_value('#language')=='en';page.click('#listen');page.wait_for_selector('#sampleAudio:not(.hidden)');page.fill('#script','Test synthesis');page.click('#generate');page.wait_for_selector('#result:not(.hidden)');assert page.locator('#download').get_attribute('href').endswith('?download=true');assert not errors,errors;print('BROWSER OK: help, custom voice import, selection, sample, audio export');b.close()
        finally:server.should_exit=True;thr.join(timeout=3)
if __name__=='__main__':main()
