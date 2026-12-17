"""Camera policy, encrypted comparison gallery and per-day directional totals."""
import hashlib
import threading
import time
from typing import Annotated, Literal
import cv2
import numpy as np
import win32crypt
from fastapi import APIRouter,HTTPException,Request,Response
from pydantic import BaseModel,Field,ConfigDict,model_validator
from ai import live,profiles,recognition,vision,storage
import sqlite3

router=APIRouter(prefix="/analytics")
lock=threading.RLock()
policies={}
gallery=[]
status={}
owners={}
heat={}
counter_names=("people_in","people_out","cars_in","cars_out")
Coord=Annotated[float,Field(ge=0,le=1)]
Point=tuple[Coord,Coord]
Clock=Annotated[str,Field(pattern=r"^(?:[01]\d|2[0-3]):[0-5]\d$")]


class Rules(BaseModel):
    model_config=ConfigDict(extra="forbid")
    people:bool=False
    vehicles:bool=False
    countPeople:bool=False
    countCars:bool=False
    objects:bool=False
    faces:bool=False
    recognize:bool=False
    plates:bool=False
    activity:bool=False
    motion:bool=False
    signal:bool=False
    intrusion:bool=False
    dwell:bool=False
    crowd:bool=False
    blocked:bool=False
    blur:bool=False
    parking:bool=False
    wrong:bool=False
    density:bool=False
    queue:bool=False
    types:list[str]=Field(default_factory=list,max_length=80)
    notify:bool=True
    threshold:float=Field(.35,ge=.15,le=.95)
    seconds:int=Field(30,ge=3,le=3600)
    group:int=Field(4,ge=2,le=100)
    start:Clock="00:00"
    end:Clock="00:00"
    line:tuple[Point,Point]=((.5,.1),(.5,.9))
    zone:list[Point]=Field(default_factory=list,max_length=32)
    exclude:list[Point]=Field(default_factory=list,max_length=32)

    @model_validator(mode="after")
    def geometry(self):
        if any(label not in vision.classes for label in self.types):
            raise ValueError("unknown class")
        if np.linalg.norm(np.subtract(*self.line))<.05:
            raise ValueError("short line")
        for shape in (self.zone,self.exclude):
            if shape and (len(shape)<3 or cv2.contourArea(np.array(shape,np.float32))<.001):
                raise ValueError("invalid polygon")
        return self

    def enabled(self,epoch):
        at=time.strftime("%H:%M",time.localtime(epoch))
        return self.start<=at<self.end if self.start<self.end else at>=self.start or at<self.end

    def needs_objects(self):
        return any((self.people,self.vehicles,self.countPeople,self.countCars,self.objects,self.activity,
                    self.intrusion,self.dwell,self.crowd,self.parking,self.wrong,self.density,self.queue))


OFF=Rules()


def init():
    with lock,profiles.connection() as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS rules(camera TEXT PRIMARY KEY, data TEXT);
        CREATE TABLE IF NOT EXISTS gallery(id INTEGER PRIMARY KEY AUTOINCREMENT,name TEXT UNIQUE,feature BLOB);
        CREATE TABLE IF NOT EXISTS counts(camera TEXT,day TEXT,source TEXT,people_in INTEGER,people_out INTEGER,
        cars_in INTEGER,cars_out INTEGER,PRIMARY KEY(camera,day,source));
        """)
        policies.clear()
        for row in db.execute("SELECT * FROM rules"):
            policies[row["camera"]]=Rules.model_validate_json(row["data"])
        reload_gallery(db)


def reload_gallery(db):
    global gallery
    vectors=[]
    for row in db.execute("SELECT * FROM gallery"):
        try:
            raw=win32crypt.CryptUnprotectData(row["feature"],None,None,None,1)[1]
            vectors.append((row["name"],np.frombuffer(raw,dtype=np.float32)))
        except Exception:
            continue
    gallery=vectors


def cameras():
    with profiles.connection() as db:
        items={}
        for row in db.execute("SELECT * FROM profiles ORDER BY title"):
            identity=f"{row['host']}:{row['port']}{row['path']}"
            key=hashlib.sha256(identity.encode()).hexdigest()
            items[key]=dict(key=key,title=row["title"],host=row["host"],online=False)
    with live.lock:
        for state in live.streams.values():
            key=state["camera"]
            items[key]=dict(key=key,title=state["device"].title,host=str(state["device"].host),online=bool(state["frame"]))
    return items


@router.get("")
def listing():
    return [dict(item,rules=policies.get(key,OFF)) for key,item in cameras().items()]


@router.put("/rules/{key}")
def save(key:str,data:Rules):
    if key not in cameras():
        raise HTTPException(404,"Сохраните или подключите камеру")
    with lock:
        with profiles.connection() as db:
            db.execute("INSERT OR REPLACE INTO rules VALUES(?,?)",(key,data.model_dump_json()))
        policies[key]=data
        status.pop(key,None)
        heat.pop(key,None)
    return data


def add_counts(key,stamp,source,increments):
    if not any(increments):
        return
    day=time.strftime("%Y-%m-%d",time.localtime(stamp))
    try:
        with storage.linked() as (db,schema):
            db.execute(f"""INSERT INTO {schema}.counts VALUES(?,?,?,?,?,?,?) ON CONFLICT(camera,day,source)
          DO UPDATE SET people_in=people_in+excluded.people_in,people_out=people_out+excluded.people_out,
          cars_in=cars_in+excluded.cars_in,cars_out=cars_out+excluded.cars_out""",(key,day,source,*increments))
    except sqlite3.Error:
        return False


@router.get("/stats/{key}")
def stats(key:str,day:str):
    with storage.linked() as (db,schema):
        totals={row["source"]:[row[c] for c in counter_names] for row in db.execute(
            f"SELECT * FROM {schema}.counts WHERE camera=? AND day=?",(key,day))}
    stamp,labels=status.get(key,(0,[]))
    return dict(totals=totals,heat=heat.get(key,[]),labels=labels if time.time()-stamp<5 else [])


@router.get("/preview/{key}")
def preview(key:str):
    with live.lock:
        for s in live.streams.values():
            if s["camera"]==key and s["frame"] and time.monotonic()-s["frame"][0]<5:
                return Response(s["frame"][1],media_type="image/jpeg")
    return Response(status_code=204)


@router.get("/types")
def categories():
    return [label for i,label in enumerate(vision.classes) if i not in (0,2,5,7)]


@router.get("/faces")
def enrolled():
    with profiles.connection() as db:
        return [dict(r) for r in db.execute("SELECT id,name FROM gallery ORDER BY name")]


@router.post("/faces")
async def enroll(request:Request):
    name=request.headers.get("x-person","")
    from urllib.parse import unquote
    name=unquote(name).strip()
    if not name or len(name)>48 or not name.isprintable():
        raise HTTPException(400,"Проверьте имя")
    data=await request.body()
    if len(data)>4000000 or not data:
        raise HTTPException(400,"Выберите портрет до 4 МБ")
    frame=cv2.imdecode(np.frombuffer(data,np.uint8),cv2.IMREAD_COLOR)
    if frame is None or max(frame.shape)>2048:
        raise HTTPException(422,"Нужен портрет до 2048 пикселей")
    found=recognition.faces(frame,True)
    if len(found)!=1 or found[0][2] is None:
        raise HTTPException(422,"На портрете должно быть одно хорошо видимое лицо")
    vector=found[0][2]
    secret=win32crypt.CryptProtectData(vector.tobytes(),"broVMS",None,None,None,1)
    with lock,profiles.connection() as db:
        if db.execute("SELECT 1 FROM gallery WHERE name=?",(name,)).fetchone():
            raise HTTPException(409,"Такое имя уже есть")
        if recognition.recognize(vector,gallery):
            raise HTTPException(409,"Похожий образец уже есть в галерее")
        db.execute("INSERT INTO gallery(name,feature) VALUES(?,?)",(name,secret))
        reload_gallery(db)
    return {"ok":True}


@router.delete("/faces/{uid}")
def forget(uid:int):
    with lock,profiles.connection() as db:
        db.execute("DELETE FROM gallery WHERE id=?",(uid,))
        reload_gallery(db)
    return {"ok":True}
