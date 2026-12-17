"""Local accounts. Sessions live only in this server process."""
import hashlib
import secrets
import sqlite3
import threading
import time
from typing import Literal
from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import JSONResponse, RedirectResponse
from pydantic import BaseModel, Field, SecretStr
from ai import profiles

router = APIRouter()
sessions = {}
lock = threading.RLock()
failures = []
PUBLIC = {"/login.html","/login.js","/style.css","/ops.css","/auth/status","/auth/login","/auth/setup"}
READ = {"/","/index.html","/app.js","/style.css","/health","/auth/logout","/auth/status",
        "/ops.js","/ops.html","/ops.css","/map","/map/image","/alerts","/archive/clips","/detect"}


def init():
    with profiles.connection() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS accounts(
            id INTEGER PRIMARY KEY AUTOINCREMENT,name TEXT UNIQUE COLLATE NOCASE,
            salt BLOB, digest BLOB, role TEXT)""")


def session(request):
    with lock:
        item = sessions.get(request.cookies.get("bro_session"))
        return item[1] if item and item[0]>time.time() else None


def allowed(role,path,method):
    if role=="admin":
        return True
    if path in READ and (method in ("GET","HEAD") or path in ("/auth/logout","/detect")):
        return True
    if path.startswith("/archive/video/") and method=="GET":
        return True
    return role=="operator" and (
        path in ("/live.html","/live.js","/live.css","/live","/archive/jobs","/archive/status",
                 "/onvif/profiles","/onvif/move","/alerts/ack") or
        path.startswith(("/live/","/archive/jobs/")) or (path=="/profiles" and method=="GET"))


async def gate(request,call_next):
    path = request.url.path
    user = session(request)
    if request.method not in ("GET","HEAD") and request.headers.get("x-brovms")!="1":
        return JSONResponse({"detail":"Запрос отклонён"},403)
    if path not in PUBLIC:
        if not user:
            if path=="/" or path.endswith(".html"):
                return RedirectResponse("/login.html")
            return JSONResponse({"detail":"Войдите в систему"},401)
        if not allowed(user["role"],path,request.method):
            return JSONResponse({"detail":"Недостаточно прав"},403)
    request.state.user = user
    resp = await call_next(request)
    resp.headers["Cache-Control"]="no-store"
    resp.headers["X-Frame-Options"]="DENY"
    resp.headers["X-Content-Type-Options"]="nosniff"
    return resp


class Credentials(BaseModel):
    name: str = Field(min_length=1,max_length=48,pattern=r"^[\p{L}\p{N}_.-]+$")
    password: SecretStr = Field(min_length=10,max_length=128)


class Account(Credentials):
    role: Literal["admin","operator","viewer"]


def derive(password,salt):
    return hashlib.pbkdf2_hmac("sha256",password.get_secret_value().encode(),salt,600000)


def issue(resp,user):
    token = secrets.token_urlsafe(32)
    now = time.time()
    with lock:
        for key,(expiry,_) in list(sessions.items()):
            if expiry<=now:
                sessions.pop(key)
        sessions[token]=(now+28800,user)
    resp.set_cookie("bro_session",token,max_age=28800,httponly=True,samesite="strict")
    return user


def create(data,role,first=False):
    salt = secrets.token_bytes(16)
    digest = derive(data.password,salt)
    with profiles.connection() as db:
        db.execute("BEGIN IMMEDIATE")
        if first and db.execute("SELECT 1 FROM accounts").fetchone():
            raise HTTPException(409,"Администратор уже создан")
        try:
            uid=db.execute("INSERT INTO accounts(name,salt,digest,role) VALUES(?,?,?,?)",
                           (data.name,salt,digest,role)).lastrowid
        except sqlite3.IntegrityError:
            raise HTTPException(409,"Это имя занято")
    return dict(id=uid,name=data.name,role=role)


@router.get("/auth/status")
def status(request:Request):
    with profiles.connection() as db:
        return dict(user=request.state.user,setup=not db.execute("SELECT 1 FROM accounts").fetchone())


@router.post("/auth/setup")
def setup(data:Credentials, response:Response):
    return issue(response,create(data,"admin",True))


@router.post("/auth/login")
def login(data:Credentials,response:Response):
    with lock:
        now = time.monotonic()
        failures[:] = [v for v in failures if now-v<60]
        if len(failures)>=10:
            raise HTTPException(429,"Повторите через минуту")
        failures.append(now)
    with profiles.connection() as db:
        row = db.execute("SELECT * FROM accounts WHERE name=?",(data.name,)).fetchone()
    digest = derive(data.password,row["salt"] if row else bytes(16))
    if not row or not secrets.compare_digest(row["digest"],digest):
        raise HTTPException(401,"Неверный логин или пароль")
    with lock,profiles.connection() as db:
        if not db.execute("SELECT 1 FROM accounts WHERE id=? AND digest=? AND role=?",(row["id"],row["digest"],row["role"])).fetchone():
            raise HTTPException(401)
        if now in failures:
            failures.remove(now)
        return issue(response,{k:row[k] for k in ("id","name","role")})


@router.post("/auth/logout")
def logout(request:Request,response:Response):
    with lock:
        sessions.pop(request.cookies.get("bro_session"),None)
    response.delete_cookie("bro_session")
    return {"ok":True}


@router.get("/users")
def users():
    with profiles.connection() as db:
        return [dict(r) for r in db.execute("SELECT id,name,role FROM accounts ORDER BY name")]


@router.post("/users")
def add(data:Account):
    return create(data,data.role)


@router.delete("/users/{uid}")
def remove(uid:int,request:Request):
    if uid==request.state.user["id"]:
        raise HTTPException(409,"Нельзя удалить свою учётную запись")
    with lock:
        with profiles.connection() as db:
            db.execute("DELETE FROM accounts WHERE id=?",(uid,))
        for token,(_,user) in list(sessions.items()):
            if user["id"]==uid:
                sessions.pop(token)
    return {"ok":True}

class Update(BaseModel):
    role: Literal["admin","operator","viewer"]
    password: SecretStr | None = Field(default=None,min_length=10,max_length=128)


@router.put("/users/{uid}")
def update(uid:int,data:Update,request:Request):
    if uid==request.state.user["id"] and data.role!="admin":
        raise HTTPException(409,"Нельзя понизить свою роль")
    salt=secrets.token_bytes(16)
    digest=derive(data.password,salt) if data.password else None
    with lock:
        with profiles.connection() as db:
            if not db.execute("UPDATE accounts SET role=? WHERE id=?",(data.role,uid)).rowcount:
                raise HTTPException(404,"Пользователь не найден")
            if digest:
                db.execute("UPDATE accounts SET digest=?,salt=? WHERE id=?",(digest,salt,uid))
        for token,(_,user) in list(sessions.items()):
            if user["id"]==uid:
                sessions.pop(token)
    return {"ok":True}
