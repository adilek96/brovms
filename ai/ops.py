"""Plan, incident log and local ONVIF WS-Discovery."""
from ipaddress import IPv4Address
import socket
import sqlite3
import time
from urllib.parse import urlsplit, unquote
import uuid
from xml.etree import ElementTree as ET

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field
from ai import live, profiles, storage

router = APIRouter()


def init():
    with profiles.connection() as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS floor(id INTEGER PRIMARY KEY,image BLOB);
        CREATE TABLE IF NOT EXISTS pins(profile INTEGER PRIMARY KEY,x REAL,y REAL);
        CREATE TABLE IF NOT EXISTS alarms(id INTEGER PRIMARY KEY AUTOINCREMENT,
          camera TEXT,title TEXT,kind TEXT,stamp REAL,ack TEXT);
        CREATE INDEX IF NOT EXISTS alarm_key ON alarms(camera,kind,stamp);
        """)


def emit(camera,title,kind,stamp):
    try:
        with storage.linked() as (db,schema):
            db.execute(f"""INSERT INTO {schema}.alarms(camera,title,kind,stamp)
                SELECT ?,?,?,? WHERE NOT EXISTS
                (SELECT 1 FROM {schema}.alarms WHERE camera=? AND kind=? AND stamp BETWEEN ? AND ?)""",
                (camera,title,kind,stamp,camera,kind,stamp-60,stamp+60))

    except sqlite3.Error:
        return False
    return True


@router.get("/alerts")
def alerts():
    with storage.linked() as (db,schema):
        return [dict(r) for r in db.execute(f"SELECT * FROM {schema}.alarms ORDER BY id DESC LIMIT 100")]


class Ack(BaseModel):
    id:int


@router.post("/alerts/ack")
def acknowledge(data:Ack, request:Request):
    with storage.linked() as (db,schema):
        db.execute(f"UPDATE {schema}.alarms SET ack=? WHERE id=? AND ack IS NULL",(request.state.user["name"],data.id))
    return {"ok":True}


@router.get("/map")
def plan():
    with profiles.connection() as db:
        items=db.execute("""SELECT p.id,p.title,s.x,s.y FROM profiles p LEFT JOIN pins s
                          ON s.profile=p.id ORDER BY p.title""")
        return dict(image=bool(db.execute("SELECT 1 FROM floor").fetchone()),items=[dict(r) for r in items])


@router.get("/map/image")
def image():
    with profiles.connection() as db:
        row=db.execute("SELECT image FROM floor").fetchone()
        if not row:
            raise HTTPException(404)
        return Response(row[0],media_type="image/png")


@router.put("/map/image")
async def upload(request:Request):
    buf=bytearray()
    async for block in request.stream():
        if len(buf)+len(block)>6000000:
            raise HTTPException(413,"Размер плана превышает 6 МБ")
        buf.extend(block)
    if not buf.startswith(b"\x89PNG\r\n\x1a\n") or buf[12:16]!=b'IHDR' or not all(
            0<int.from_bytes(buf[i:i+4],"big")<=4096 for i in (16,20)):
        raise HTTPException(400,"Используйте PNG до 4096 × 4096")
    with profiles.connection() as db:
        db.execute("INSERT OR REPLACE INTO floor VALUES(1,?)",(buf,))
    return {"ok":True}


class Pin(BaseModel):
    id:int
    x:float=Field(ge=0,le=1)
    y:float=Field(ge=0,le=1)


@router.put("/map")
def place(pin:Pin):
    with profiles.connection() as db:
        if not db.execute("SELECT 1 FROM profiles WHERE id=?",(pin.id,)).fetchone():
            raise HTTPException(404,"Камера удалена")
        db.execute("INSERT OR REPLACE INTO pins VALUES(?,?,?)",(pin.id,pin.x,pin.y))
    return {"ok":True}


@router.delete("/map/{key}")
def unpin(key:int):
    with profiles.connection() as db:
        db.execute("DELETE FROM pins WHERE profile=?",(key,))
    return {"ok":True}


def parse(data,source,mid):
    if not any(IPv4Address(source) in net for net in live.networks) or b'<!DOCTYPE' in data.upper():
        return []
    root=ET.fromstring(data)
    if root.findtext(".//{*}RelatesTo")!=mid:
        return []
    result=[]
    for match in root.findall(".//{*}ProbeMatch"):
        scopes=(match.findtext("{*}Scopes") or "").split()
        title=next((unquote(v.split("/name/",1)[1]) for v in scopes if "/name/" in v),"Камера ONVIF")
        for address in (match.findtext("{*}XAddrs") or "").split():
            uri=urlsplit(address)
            if uri.scheme=="http" and uri.hostname==source:
                result.append(dict(host=source,port=uri.port or 80,title=title[:50]))
                break
    return result


@router.post("/discover")
def discover():
    mid="uuid:"+str(uuid.uuid4())
    probe=f"""<s:Envelope xmlns:s="http://www.w3.org/2003/05/soap-envelope"
    xmlns:a="http://schemas.xmlsoap.org/ws/2004/08/addressing" xmlns:d="http://schemas.xmlsoap.org/ws/2005/04/discovery"
    xmlns:n="http://www.onvif.org/ver10/network/wsdl"><s:Header>
    <a:MessageID>{mid}</a:MessageID><a:To>urn:schemas-xmlsoap-org:ws:2005:04:discovery</a:To>
    <a:Action>http://schemas.xmlsoap.org/ws/2005/04/discovery/Probe</a:Action></s:Header>
    <s:Body><d:Probe><d:Types>n:NetworkVideoTransmitter</d:Types></d:Probe></s:Body></s:Envelope>"""
    devices={}
    try:
        with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as sock:
            sock.setsockopt(socket.IPPROTO_IP,socket.IP_MULTICAST_TTL,1)
            sock.sendto(probe.encode(),("239.255.255.250",3702))
            end=time.monotonic()+3
            while time.monotonic()<end:
                sock.settimeout(max(.01,end-time.monotonic()))
                try:
                    packet,addr=sock.recvfrom(65535)
                    for item in parse(packet,addr[0],mid):
                        devices[item["host"]]=item
                except TimeoutError:
                    break
                except (ET.ParseError,ValueError,LookupError):
                    continue
    except OSError:
        raise HTTPException(503,"Нет доступа к локальной сети")
    return list(devices.values())
