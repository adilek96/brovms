"""Optional local CPU models. Only one thread at a time uses an OpenCV face model."""
from pathlib import Path
from threading import RLock
import cv2
import numpy as np
import onnxruntime as ort

root=Path(__file__).parent
lock=RLock()
yunet=sface=plate=ocr=None


def faces(image,features=False):
    global yunet,sface
    with lock:
        h,w=image.shape[:2]
        if yunet is None:
            yunet=cv2.FaceDetectorYN.create(str(root/'yunet.onnx'),'',(w,h),.77,.3,300)
        yunet.setInputSize((w,h))
        rows=yunet.detect(image)[1]
        if rows is None:
            return []
        result=[]
        for row in rows[:20]:
            x,y,width,height=map(int,row[:4])
            feature=None
            if features and min(width,height)>=48:
                if sface is None:
                    sface=cv2.FaceRecognizerSF.create(str(root/'sface.onnx'),'')
                vector=sface.feature(sface.alignCrop(image,row)).reshape(-1)
                feature=vector/max(1e-9,np.linalg.norm(vector))
            result.append(([max(0,x),max(0,y),min(w,x+width),min(h,y+height)],float(row[-1]),feature))
        return result


def recognize(vector,gallery):
    if vector is None:
        return None
    scores=sorted(((float(vector@template),name) for name,template in gallery),reverse=True)
    if scores and scores[0][0]>=.50 and (len(scores)==1 or scores[0][0]-scores[1][0]>.06):
        return scores[0][1]
    return None


def load(name):
    opts=ort.SessionOptions()
    opts.intra_op_num_threads=2
    return ort.InferenceSession(str(root/name),opts,providers=['CPUExecutionProvider'])


def read(crop):
    global ocr
    with lock:
        if ocr is None:
            ocr=load('ocr.onnx')
    pixels=cv2.resize(crop,(128,64))[:,:,::-1].copy()
    raw=ocr.run(['plate'],{'input':pixels[None]})[0][0]
    letters='0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ_'
    text=''.join(letters[i] for i in raw.argmax(1)).replace('_','')
    return text if len(text)>=4 and raw.max(1).mean()>=.7 else None


def plates(image):
    global plate
    with lock:
        if plate is None:
            plate=load('plate.onnx')
    h,w=image.shape[:2]
    ratio=416/max(w,h)
    rw,rh=max(1,round(w*ratio)),max(1,round(h*ratio))
    x,y=(416-rw)//2,(416-rh)//2
    padded=np.full((416,416,3),114,np.uint8)
    padded[y:y+rh,x:x+rw]=cv2.resize(image,(rw,rh))
    tensor=cv2.dnn.blobFromImage(padded,1/255,swapRB=True)
    rows=plate.run(None,{'images':tensor})[0]
    for _,a,b,c,d,_,score in rows[:15]:
        if score<.4:
            continue
        l,t=max(0,int((a-x)/ratio)),max(0,int((b-y)/ratio))
        r,bot=min(w,int((c-x)/ratio)),min(h,int((d-y)/ratio))
        if r-l>=32 and bot-t>=10:
            yield [l,t,r,bot],float(score),read(image[t:bot,l:r])
