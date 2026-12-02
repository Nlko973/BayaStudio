import socket, threading, webbrowser, uvicorn
from app import app
s=socket.socket();s.bind(('127.0.0.1',0));port=s.getsockname()[1];s.close()
url=f'http://127.0.0.1:{port}/';print('Baya Studio:',url,flush=True)
threading.Timer(1.5,lambda:webbrowser.open(url)).start()
uvicorn.run(app,host='127.0.0.1',port=port,log_level='warning')
