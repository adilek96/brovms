import os,subprocess,sys,tempfile,time,urllib.request,json,queue,threading
from pathlib import Path
root=Path(sys.argv[1]).resolve()
with tempfile.TemporaryDirectory() as d:
    env=dict(os.environ,LOCALAPPDATA=d)
    proc=subprocess.Popen([str(root/'runtime/python.exe'),'-B','server.py'],cwd=root,stdin=subprocess.PIPE,stdout=subprocess.PIPE,env=env)
    try:
        q=queue.Queue()
        threading.Thread(target=lambda:q.put(proc.stdout.readline()),daemon=True).start()
        assert q.get(timeout=60).strip()==b"READY"
        status=json.load(urllib.request.urlopen('http://127.0.0.1:8787/auth/status',timeout=4))
        assert status['setup'] and not status['user']
        print('Standalone server ready')
    finally:
        if proc.poll() is None:
            proc.stdin.write(b'stop\n')
            proc.stdin.flush()
        print('exit',proc.wait(30))
        log=Path(d)/'broVMS/server.log'
        if log.exists():print(log.read_text(encoding='utf8')[-900:])
        assert proc.returncode==0
