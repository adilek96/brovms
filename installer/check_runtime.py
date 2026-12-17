import json,tempfile,os,subprocess,sys
from pathlib import Path
app=Path(sys.argv[1]).resolve()
source="""
from ai import recognition as r,vision
import cv2, numpy as np,win32crypt,av
a=np.zeros((320,480,3),np.uint8)
assert not r.faces(a)
r.sface=cv2.FaceRecognizerSF.create(str(r.root/'sface.onnx'),'')
assert not list(r.plates(a))
r.read(a)
assert not vision.detect(a)
data=win32crypt.CryptProtectData(b'test','smoke',None,None,None,1)
assert win32crypt.CryptUnprotectData(data,None,None,None,1)[1]==b'test'
assert av.codec.Codec('h264','r')
print('Models, codec, DPAPI OK')
"""
subprocess.run([str(app/'runtime/python.exe'),'-B','-c',source],cwd=app,check=True,timeout=60)
