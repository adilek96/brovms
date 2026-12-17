import time
import threading
import hashlib
import secrets
from urllib.parse import quote
from ipaddress import IPv4Address, ip_network
from fastapi import APIRouter, Request, Response, HTTPException
from pydantic import BaseModel, Field, SecretStr
import cv2
import json
from ai import vision

router = APIRouter(prefix="/live")
streams = {}
lock = threading.Lock()
networks = [ip_network(n) for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")]


class Camera(BaseModel):
    host: IPv4Address
    port: int = Field(554, ge=1, le=65535)
    path: str = Field(pattern=r"^/[a-zA-Z0-9_./?=&%-]{1,256}$")
    login: str = Field("", max_length=128)
    title: str = Field("Камера",max_length=50)
    password: SecretStr = SecretStr("")

    def url(self):
        if not any(self.host in network for network in networks):
            raise HTTPException(400, "LAN IPv4 required")
        auth = ""
        if self.login:
            auth = quote(self.login, safe="") + ":" + quote(self.password.get_secret_value(), safe="") + "@"
        return f"rtsp://{auth}{self.host}:{self.port}{self.path}"


def connect(url):
    return cv2.VideoCapture(url, cv2.CAP_FFMPEG, [
        cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, 5000, cv2.CAP_PROP_READ_TIMEOUT_MSEC, 5000])


def worker(key, url, state):
    from ai.ops import emit
    from ai import policy,engine
    camera=state["camera"]
    rules=policy.OFF
    recent = {}
    had_signal = False
    try:
        while not state["stop"].is_set():
            with lock:
                if time.monotonic() - state["seen"] > 45:
                    streams.pop(key, None)
                    return
            cap = None
            try:
                cap = connect(url)
                last = analyzed = 0
                found = []
                analyzer=None
                while cap.isOpened() and not state["stop"].is_set() and time.monotonic()-state["seen"] < 45:
                    ok, frame = cap.read()
                    if not ok:
                        break
                    now = time.monotonic()
                    if now-last < .19:
                        continue
                    last = now
                    h,w = frame.shape[:2]
                    if w > 960:
                        frame = cv2.resize(frame, (960, max(1, int(h*960/w))))
                    if now-analyzed >= .5:
                        rules=policy.policies.get(camera,policy.OFF)
                        if analyzer is None or analyzer.r is not rules:
                            analyzer=engine.Engine(rules)
                            recent.clear()
                        epoch=time.time()
                        found,alarms,increments=analyzer.run(frame,epoch)
                        with policy.lock:
                            owner=policy.owners.get(camera)
                            primary=not owner or owner[0]==key or now-owner[1]>4
                            if primary:
                                policy.owners[camera]=(key,now)
                        if primary:
                            policy.add_counts(camera,epoch,"live",increments)
                            if rules.density:
                                policy.heat[camera]=analyzer.heat.tolist()
                            policy.status[camera]=(epoch,[o.get("detail") or o["label"] for o in found]+alarms)
                        analyzed = now
                        had_signal = True
                        for label in alarms if rules.notify and primary else []:
                            if now-recent.get(label,-100)>=60:
                                emit(state["camera"], state["device"].title, label, time.time())
                                recent[label]=now
                    details=[]
                    for obj in found:
                        x,y,x2,y2 = obj["box"]
                        color = (194,231,65) if obj["label"]=="Человек" else (67,174,255)
                        cv2.rectangle(frame,(x,y),(x2,y2),color,2)
                        tag=str(round(obj["score"]*100))+"%"
                        if obj.get("detail") and len(details)<8:
                            prefix="#"+str(len(details)+1)
                            details.append(prefix+" "+obj["detail"])
                            tag=prefix+" "+tag
                        cv2.putText(frame, tag,(x,max(16,y-5)),cv2.FONT_HERSHEY_SIMPLEX,.5,color,2)
                    ok, jpg = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 78])
                    if ok:
                        state["frame"] = (now, jpg.tobytes(), json.dumps([o["label"] for o in found[:45]]),json.dumps(details))
            except (cv2.error, OSError):
                pass
            finally:
                if cap is not None:
                    cap.release()
                state["frame"] = None
            if rules.signal and rules.notify and rules.enabled(time.time()) and had_signal and not state["stop"].is_set() and time.monotonic()-state["seen"] < 45:
                emit(state["camera"],state["device"].title,"Нет сигнала",time.time())
                had_signal = False
            state["stop"].wait(3)
    finally:
        with policy.lock:
            if policy.owners.get(camera,(None,))[0]==key:
                policy.owners.pop(camera,None)
        with lock:
            streams.pop(key, None)


@router.post("")
def start(camera: Camera, request: Request):
    if request.headers.get("x-brovms") != "1":
        raise HTTPException(403)
    url = camera.url()
    key = secrets.token_hex(16)
    identity = f"{camera.host}:{camera.port}{camera.path}"
    state = dict(device=camera,url=url, camera=hashlib.sha256(identity.encode()).hexdigest(), seen=time.monotonic(), stop=threading.Event(), frame=None)
    with lock:
        if len(streams) >= 16:
            raise HTTPException(409)
        streams[key] = state
    threading.Thread(target=worker, args=(key,url,state), daemon=True).start()
    return {"id": key}


@router.get("/{key}")
def frame(key: str):
    with lock:
        state = streams.get(key)
        if not state:
            raise HTTPException(404)
        state["seen"] = time.monotonic()
        data = state["frame"]
    if not data or time.monotonic()-data[0] > 4:
        return Response(status_code=204)
    return Response(data[1], media_type="image/jpeg", headers={"Cache-Control":"no-store","X-Objects":data[2],"X-Details":data[3]})


@router.delete("/{key}")
def stop(key: str):
    with lock:
        state = streams.pop(key,None)
        if state:
            state["stop"].set()
    return Response(status_code=204)
