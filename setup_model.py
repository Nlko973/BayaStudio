from pathlib import Path
from urllib.request import urlopen
import shutil, os
from engine import MODEL_NAME
p=Path(__file__).resolve().parent/'models'/MODEL_NAME
p.parent.mkdir(exist_ok=True)
if not p.exists():
    tmp=p.with_suffix('.download')
    print('Downloading public model:',MODEL_NAME,flush=True)
    try:
        with urlopen('https://models.silero.ai/models/tts/ru/'+MODEL_NAME,timeout=90) as r, tmp.open('wb') as f: shutil.copyfileobj(r,f)
        if tmp.stat().st_size<1_000_000: raise RuntimeError('Invalid model download')
        os.replace(tmp,p)
    finally: tmp.unlink(missing_ok=True)
print('Model ready:',p)
