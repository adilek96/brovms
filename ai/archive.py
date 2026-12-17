"""Local, single-server recorder. Only indexed clips are eligible for expiry."""
import tempfile
from pathlib import Path
import shutil
import sqlite3
import threading
import time
import uuid

import av
import json
import win32crypt
import pywintypes
from fastapi import APIRouter, Request, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from ai import live, profiles, storage

router = APIRouter(prefix="/archive")
jobs = {}
guard = threading.RLock()
halt = threading.Event()
failed = {}
SECONDS = 60
RESERVE = 1024**3
warning = ""


def init():
    storage.init()
    with profiles.connection() as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS storage (id INTEGER PRIMARY KEY, folder TEXT, days INTEGER);
        CREATE TABLE IF NOT EXISTS clips (
            id TEXT PRIMARY KEY, camera TEXT, title TEXT, started REAL, duration REAL,
            folder TEXT, bytes INTEGER);
        CREATE TABLE IF NOT EXISTS autorun(camera TEXT PRIMARY KEY,title TEXT,secret BLOB);
        CREATE TABLE IF NOT EXISTS clip_rules(clip TEXT PRIMARY KEY, rules TEXT);
        CREATE TABLE IF NOT EXISTS analysis(clip TEXT PRIMARY KEY,result TEXT);
        CREATE INDEX IF NOT EXISTS clip_time ON clips(started);
        """)
        default=Path.home() / "Videos"
        if not default.is_dir():
            default=profiles.database.parent
        db.execute("INSERT OR IGNORE INTO storage VALUES(1,?,0)", (str(default),))


def settings():
    with profiles.connection() as db:
        return dict(db.execute("SELECT folder,days FROM storage WHERE id=1").fetchone(),reserve=storage.options(db)["reserve"])


def directory(folder):
    base = Path(folder)
    if not base.is_absolute() or base.drive.upper() not in {
        chr(i) + ":" for i in range(65, 91)
    } or ".." in base.parts or not base.is_dir():
        raise ValueError()
    dest = base / "broVMS-Archive"
    dest.mkdir(exist_ok=True)
    if dest.resolve().parent != base.resolve():
        raise ValueError()
    return dest


class Storage(BaseModel):
    folder: str
    days: int = Field(ge=0, le=3650)


@router.put("/settings")
def configure(data: Storage, request: Request):
    profiles.check(request)
    with guard:
        try:
            dest = directory(data.folder)
            with tempfile.NamedTemporaryFile(dir=dest):
                pass
        except (ValueError, OSError):
            raise HTTPException(400, "Выберите существующую локальную папку с правом записи")
        with profiles.connection() as db:
            db.execute("UPDATE storage SET folder=?,days=? WHERE id=1", (data.folder, data.days))
    return settings()


def clip_path(row):
    return Path(row["folder"]) / (uuid.UUID(row["id"]).hex + ".mp4")


def expire():
    global warning
    with guard:
        days = settings()["days"]
        warning = ""
        if not days:
            return
        with profiles.connection() as db:
            rows = db.execute("SELECT * FROM clips WHERE started+duration<?",
                              (time.time()-days*86400,)).fetchall()
            for row in rows:
                path = clip_path(row)
                try:
                    if not path.parent.is_dir() or path.parent.resolve() != path.parent:
                        warning = "Папка архива недоступна"
                        continue
                    if path.is_symlink() or (path.exists() and path.stat().st_size != row["bytes"]):
                        warning = "Изменённый файл пропущен при очистке"
                        continue
                    path.unlink(missing_ok=True)
                    db.execute("DELETE FROM clip_rules WHERE clip=?",(row["id"],))
                    db.execute("DELETE FROM analysis WHERE clip=?", (row["id"],))
                    db.execute("DELETE FROM clips WHERE id=?", (row["id"],))
                except OSError:
                    warning = "Некоторые записи заняты или недоступны"


def maintenance():
    global warning
    while not halt.is_set():
        try:
            expire()
            storage.expire()
        except (sqlite3.Error, OSError):
            warning = "Ошибка очистки архива"
        halt.wait(300)


def source(url):
    return av.open(url, options={"rtsp_transport":"tcp"}, timeout=(5,5))


def store(job, path, started, rules=None):
    from ai import policy
    rules=rules or policy.policies.get(job["camera"],policy.OFF)
    with av.open(str(path)) as saved:
        duration = saved.duration / av.time_base if saved.duration else 0
    if duration <= 0:
        raise ValueError()
    with profiles.connection() as db:
        db.execute("INSERT INTO clips VALUES(?,?,?,?,?,?,?)",
                   (path.stem,job["camera"],job["title"],started,duration,str(path.parent),path.stat().st_size))
        db.execute("INSERT INTO clip_rules VALUES(?,?)",(path.stem,rules.model_dump_json()))
        db.execute("INSERT INTO analysis(clip) VALUES(?)",(path.stem,))


def copy_stream(job, container):
    from ai import policy
    stream = container.streams.video[0]
    codec = stream.codec_context.name
    if codec not in ("h264","hevc"):
        raise TypeError("codec")
    out = None
    check = 0
    try:
        for packet in container.demux(stream):
            if job["stop"].is_set():
                return
            if packet.dts is None and not stream.codec_context.has_b_frames:
                packet.dts = packet.pts
            if packet.pts is None:
                packet.pts = packet.dts
            if packet.dts is None or packet.pts is None:
                continue
            if out is None and not packet.is_keyframe:
                continue
            if out is not None and packet.is_keyframe and float((packet.dts-origin)*packet.time_base)>=SECONDS:
                out.close()
                out = None
                store(job,path,started,rules)
            if out is None:
                cfg=settings()
                folder = directory(cfg["folder"]).resolve()
                if shutil.disk_usage(folder).free < cfg["reserve"]*RESERVE:
                    raise OSError()
                path = folder / (uuid.uuid4().hex+".mp4")
                started = time.time()
                rules=policy.policies.get(job["camera"],policy.OFF)
                origin = packet.dts
                out = av.open(str(path),"w")
                target = out.add_stream_from_template(stream)
                if codec == "hevc":
                    target.codec_context.codec_tag = "hvc1"
                job["status"] = "Запись · "+codec.upper()+" · исходный поток"
            if time.monotonic()>=check:
                check = time.monotonic()+5
                if shutil.disk_usage(folder).free < cfg["reserve"]*RESERVE:
                    raise OSError()
            packet.dts -= origin
            packet.pts -= origin
            packet.stream = target
            out.mux(packet)
    finally:
        if out is not None:
            out.close()
            store(job,path,started,rules)


def record(job,url):
    try:
        while not job["stop"].is_set():
            try:
                with source(url) as container:
                    copy_stream(job,container)
                job["status"]="Повтор подключения"
            except TypeError:
                job["status"]="Необходим H.264 или H.265"
            except (OSError,ValueError,RuntimeError,IndexError,sqlite3.Error,av.error.FFmpegError):
                job["status"]="Проверьте RTSP и диск · повтор через 5 с"
            job["stop"].wait(5)
    finally:
        with guard:
            jobs.pop(job["camera"],None)


def launch(camera,title,url,auto):
    job = dict(camera=camera,title=title,auto=auto,stop=threading.Event(),status="Ожидание сигнала")
    jobs[camera] = job
    job["thread"] = threading.Thread(target=record,args=(job,url),daemon=True)
    job["thread"].start()


def resume():
    with profiles.connection() as db:
        rows = db.execute("SELECT * FROM autorun").fetchall()
    with guard:
        for row in rows:
            try:
                url = win32crypt.CryptUnprotectData(row["secret"],None,None,None,1)[1].decode()
                if not url.startswith("rtsp://"):
                    raise ValueError()
            except (pywintypes.error,ValueError):
                failed[row["camera"]] = row["title"]
                continue
            launch(row["camera"],row["title"],url,True)


class Start(BaseModel):
    stream: str
    title: str = Field(min_length=1,max_length=50)
    auto: bool = False


@router.post("/jobs")
def start(data: Start, request: Request):
    profiles.check(request)
    with guard, live.lock:
        state = live.streams.get(data.stream)
        if not state or state["stop"].is_set():
            raise HTTPException(404, "Подключите камеру заново")
        camera = state["camera"]
        if camera in jobs:
            raise HTTPException(409, "Камера уже записывается")
        if len(jobs)>=16:
            raise HTTPException(409,"Лимит записей")
        url = state["url"]
        with profiles.connection() as db:
            if data.auto:
                secret = win32crypt.CryptProtectData(url.encode(),"broVMS",None,None,None,1)
                db.execute("INSERT OR REPLACE INTO autorun VALUES(?,?,?)",(camera,data.title,secret))
            else:
                db.execute("DELETE FROM autorun WHERE camera=?",(camera,))
        failed.pop(camera,None)
        launch(camera,data.title,url,data.auto)
    return {"camera":camera}


@router.delete("/jobs/{camera}")
def stop(camera: str, request: Request):
    profiles.check(request)
    with guard:
        with profiles.connection() as db:
            db.execute("DELETE FROM autorun WHERE camera=?",(camera,))
        failed.pop(camera,None)
        if camera in jobs:
            jobs[camera]["stop"].set()
    return {"ok":True}


@router.get("/status")
def status(request: Request):
    profiles.check(request)
    config = settings()
    try:
        free = shutil.disk_usage(config["folder"]).free
    except OSError:
        free = None
    with guard:
        return dict(**config,free=free,warning=warning,jobs=[
            dict(auto=j["auto"],camera=j["camera"],title=j["title"],status="Завершение…" if j["stop"].is_set() else j["status"])
            for j in jobs.values()]+[dict(auto=True,camera=k,title=v,status="Ошибка расшифровки")
                                     for k,v in failed.items()])


@router.get("/clips")
def clips(request: Request, start: float, end: float):
    profiles.check(request)
    if not 0 < end-start <= 26*3600:
        raise HTTPException(400)
    try:
        with storage.linked() as (db,schema):
            return list_clips(db,schema,start,end)
    except sqlite3.Error:
        with profiles.connection() as db:
            return list_clips(db,None,start,end)


def list_clips(db,schema,start,end):
    events="NULL" if not schema else f"(SELECT result FROM {schema}.analysis WHERE clip=clips.id)"
    return [dict(row,events=json.loads(row["events"]) if row["events"] else [])
                for row in db.execute(f"""SELECT id,camera,title,started,duration,bytes,
                EXISTS(SELECT 1 FROM analysis WHERE clip=clips.id AND result IS NULL) AS pending,
                {events} AS events
            FROM clips WHERE started+duration>? AND started<? ORDER BY started""",
            (start,end))]


@router.get("/video/{key}")
def video(key: uuid.UUID):
    with profiles.connection() as db:
        row = db.execute("SELECT * FROM clips WHERE id=?", (key.hex,)).fetchone()
    if not row or not clip_path(row).is_file():
        raise HTTPException(404)
    return FileResponse(clip_path(row),media_type="video/mp4",headers={"Cache-Control":"private, no-store"})
