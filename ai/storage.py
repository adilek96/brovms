"""Move derived data without moving accounts, passwords, camera settings or the clip index."""
from contextlib import contextmanager
from pathlib import Path
import os
import ctypes
import sqlite3
import shutil
import tempfile
import threading
import time
import uuid

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from ai import profiles

router = APIRouter(prefix="/storage")
lock = threading.RLock()


def init():
    with profiles.connection() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS archive_options (
            id INTEGER PRIMARY KEY, metrics TEXT, keep_days INTEGER, reserve INTEGER)""")
        db.execute("INSERT OR IGNORE INTO archive_options VALUES(1,'',0,1)")


def options(db):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='archive_options'").fetchone():
        return dict(metrics='',keep_days=0,reserve=1)
    return dict(db.execute("SELECT metrics,keep_days,reserve FROM archive_options WHERE id=1").fetchone())


def attach(db,path,name):
    if not Path(path).is_file():
        raise sqlite3.OperationalError("Analytics disk unavailable")
    db.execute(f"ATTACH DATABASE ? AS {name}",(str(path),))
    if not db.execute(f"SELECT 1 FROM {name}.sqlite_master WHERE name='analysis'").fetchone():
        raise sqlite3.OperationalError("Missing analytics schema")


@contextmanager
def linked():
    with lock,profiles.connection() as db:
        path=options(db)["metrics"]
        if path:
            attach(db,path,"metrics")
        yield db, "metrics" if path else "main"


def local(value):
    path=Path(value)
    if not path.is_absolute() or len(path.drive)!=2 or ".." in path.parts:
        raise ValueError()
    if ctypes.windll.kernel32.GetDriveTypeW(str(path.anchor)) not in (2,3):
        raise ValueError()
    if not path.is_dir():
        raise ValueError()
    real=path.resolve()
    if len(real.drive)!=2 or ctypes.windll.kernel32.GetDriveTypeW(str(real.anchor)) not in (2,3):
        raise ValueError()
    return real


def target(value,child):
    root=local(value)
    dest=root/child
    dest.mkdir(exist_ok=True)
    if dest.resolve()!=dest:
        raise ValueError()
    with tempfile.NamedTemporaryFile(dir=dest):
        pass
    return dest


def space(path):
    try:
        usage=shutil.disk_usage(path)
        return dict(total=usage.total,free=usage.free)
    except OSError:
        return None


@router.get("/folders")
def folders(path:str=""):
    if not path:
        letters=[chr(i)+":\\" for i in range(65,91)]
        return dict(parent=None,items=[v for v in letters if ctypes.windll.kernel32.GetDriveTypeW(v) in (2,3)])
    try:
        base=local(path)
        children=[]
        with os.scandir(base) as entries:
            for e in entries:
                try:
                    if e.is_dir(follow_symlinks=False) and not e.stat(follow_symlinks=False).st_file_attributes & 0x406:
                        children.append(e.path)
                except OSError:
                    continue
        return dict(parent=str(base.parent) if base!=base.parent else "",items=sorted(children,key=str.lower))
    except (ValueError,OSError):
        raise HTTPException(400,"Не удалось открыть папку. Выберите другой локальный диск.")


@router.get("")
def details():
    with profiles.connection() as db:
        cfg=options(db)
        video=dict(db.execute("SELECT folder,days FROM storage WHERE id=1").fetchone())
    file=Path(cfg["metrics"]) if cfg["metrics"] else profiles.database
    return dict(**video,**cfg,analytics=str(file.parent.parent if cfg["metrics"] else file.parent),
                file=str(file),available=file.is_file(),videoSpace=space(video["folder"]),
                dataSpace=space(file.parent),size=file.stat().st_size if file.is_file() else 0)


class Settings(BaseModel):
    folder:str
    days:int=Field(ge=0,le=3650)
    analytics:str
    keep_days:int=Field(ge=0,le=3650)
    reserve:int=Field(ge=1,le=4096)


def copy_metrics(db,src,folder):
    dest=folder/("analytics-"+uuid.uuid4().hex+".sqlite3")
    db.execute("ATTACH DATABASE ? AS dest",(str(dest),))
    db.execute("CREATE TABLE dest.analysis(clip TEXT PRIMARY KEY,result TEXT)")
    db.execute("CREATE TABLE dest.alarms(id INTEGER PRIMARY KEY AUTOINCREMENT,camera TEXT,title TEXT,kind TEXT,stamp REAL,ack TEXT)")
    db.execute("CREATE INDEX dest.alarm_key ON alarms(camera,kind,stamp)")
    db.execute("""CREATE TABLE dest.counts(camera TEXT,day TEXT,source TEXT,people_in INTEGER,people_out INTEGER,
        cars_in INTEGER,cars_out INTEGER,PRIMARY KEY(camera,day,source))""")
    for table in ("alarms","counts","analysis"):
        condition=" WHERE result IS NOT NULL" if table=="analysis" else ""
        db.execute(f"INSERT INTO dest.{table} SELECT * FROM {src}.{table}"+condition)
    if db.execute("PRAGMA dest.quick_check").fetchone()[0]!="ok":
        raise sqlite3.DatabaseError("copy failed")
    return str(dest)


@router.put("")
def configure(data:Settings):
    from ai import archive
    try:
        with archive.guard,lock,profiles.connection() as db:
            video=target(data.folder,"broVMS-Archive")
            if shutil.disk_usage(video).free<data.reserve*1024**3:
                raise HTTPException(400,"Свободного места меньше выбранного резерва")
            cfg=options(db)
            old=cfg["metrics"]
            source=Path(old).parent.parent if old else profiles.database.parent
            root=local(data.analytics)
            new=old
            if old:
                attach(db,old,"metrics")
            db.execute("BEGIN IMMEDIATE")
            if source.resolve()!=root:
                folder=target(str(root),"broVMS-Analytics")
                new=copy_metrics(db,"metrics" if old else "main",folder)
            db.execute("UPDATE storage SET folder=?,days=? WHERE id=1",(str(video.parent),data.days))
            db.execute("UPDATE archive_options SET metrics=?,keep_days=?,reserve=? WHERE id=1",
                       (new,data.keep_days,data.reserve))
    except (OSError,ValueError,sqlite3.Error):
        raise HTTPException(400,"Не удалось сохранить. Проверьте обе папки, доступ к прежней базе и свободное место.") from None
    return details()


def expire():
    with linked() as (db,schema):
        keep=options(db)["keep_days"]
        if keep:
            until=time.time()-keep*86400
            db.execute(f"DELETE FROM {schema}.alarms WHERE stamp<?",(until,))
            db.execute(f"DELETE FROM {schema}.counts WHERE day<?",(time.strftime("%Y-%m-%d",time.localtime(until)),))
            db.execute(f"DELETE FROM {schema}.analysis WHERE result IS NOT NULL AND clip IN (SELECT id FROM main.clips WHERE started+duration<?)",(until,))
        if schema!="main":
            db.execute("DELETE FROM metrics.analysis WHERE NOT EXISTS(SELECT 1 FROM main.clips WHERE id=metrics.analysis.clip)")
