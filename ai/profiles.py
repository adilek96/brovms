from contextlib import contextmanager, closing
import os
from pathlib import Path
import sqlite3

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import Field

from ai.live import Camera

router = APIRouter(prefix="/profiles")
database = Path(os.getenv("LOCALAPPDATA") or Path.home()) / "broVMS" / "profiles.sqlite3"


class Profile(Camera):
    title: str = Field(min_length=1, max_length=50)


@contextmanager
def connection():
    database.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(database)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("""CREATE TABLE IF NOT EXISTS profiles (
            id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL,
            host TEXT NOT NULL, port INTEGER NOT NULL, path TEXT NOT NULL,
            login TEXT NOT NULL, UNIQUE(host, port, path, login))""")
        yield db


def check(request):
    if request.headers.get("x-brovms") != "1":
        raise HTTPException(403)


@router.get("")
def profiles(request: Request, response: Response):
    check(request)
    response.headers["Cache-Control"] = "no-store"
    with connection() as db:
        return [dict(row) for row in db.execute("SELECT * FROM profiles ORDER BY title, id")]


@router.post("")
def save(profile: Profile, request: Request):
    check(request)
    profile.url()
    title = profile.title.strip()
    if not title or profile.password.get_secret_value() or "?" in profile.path:
        raise HTTPException(400)
    with connection() as db:
        db.execute("""INSERT INTO profiles(title,host,port,path,login) VALUES(?,?,?,?,?)
            ON CONFLICT(host,port,path,login) DO UPDATE SET title=excluded.title""",
            (title, str(profile.host), profile.port, profile.path, profile.login))
    return Response(status_code=204)


@router.delete("/{key}")
def forget(key: int, request: Request):
    check(request)
    with connection() as db:
        db.execute("DELETE FROM profiles WHERE id=?", (key,))
    return Response(status_code=204)
