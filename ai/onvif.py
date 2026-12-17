"""ONVIF Device, Media v1 and timed PTZ on a user-selected LAN camera."""
from base64 import b64encode
from datetime import datetime,timezone
import hashlib
from http.client import HTTPConnection, HTTPException as HTTPError
import secrets
from urllib.parse import urlsplit
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape

from fastapi import APIRouter, Request, HTTPException
from pydantic import BaseModel,Field
from ai import live,profiles

router = APIRouter(prefix="/onvif")
DEVICE = "http://www.onvif.org/ver10/device/wsdl"
MEDIA = "http://www.onvif.org/ver10/media/wsdl"
PTZ = "http://www.onvif.org/ver20/ptz/wsdl"
SEC = "http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-"
directions = {"left":(-.35,0),"right":(.35,0),"up":(0,.35),"down":(0,-.35)}


def security(camera):
    if not camera.login:
        return ""
    nonce = secrets.token_bytes(16)
    created = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    digest = hashlib.sha1(nonce+created.encode()+camera.password.get_secret_value().encode()).digest()
    return f"""<w:Security xmlns:w="{SEC}wssecurity-secext-1.0.xsd" xmlns:u="{SEC}wssecurity-utility-1.0.xsd">
    <w:UsernameToken><w:Username>{escape(camera.login)}</w:Username>
    <w:Password Type="{SEC}username-token-profile-1.0#PasswordDigest">{b64encode(digest).decode()}</w:Password>
    <w:Nonce EncodingType="{SEC}soap-message-security-1.0#Base64Binary">{b64encode(nonce).decode()}</w:Nonce>
    <u:Created>{created}</u:Created></w:UsernameToken></w:Security>"""


def call(camera,port,path,ns,method,body=""):
    xml = f"""<s:Envelope xmlns:s="http://www.w3.org/2003/05/soap-envelope" xmlns:t="http://www.onvif.org/ver10/schema" xmlns:m="{ns}">
    <s:Header>{security(camera)}</s:Header><s:Body><m:{method}>{body}</m:{method}></s:Body></s:Envelope>"""
    conn = HTTPConnection(str(camera.host),port,timeout=3)
    try:
        conn.request("POST",path,xml.encode(),{"Content-Type":f'application/soap+xml; charset=utf-8; action="{ns}/{method}"'})
        response = conn.getresponse()
        data = response.read(1024*1024+1)
        if response.status!=200 or len(data)>1024*1024 or b'<!DOCTYPE' in data.upper():
            raise ValueError()
        root = ET.fromstring(data)
        if root.find(".//{*}Fault") is not None:
            raise ValueError()
        return root
    except (HTTPError,OSError,ValueError,ET.ParseError,UnicodeError):
        raise HTTPException(502,"Проверьте порт ONVIF, права пользователя и время камеры") from None
    finally:
        conn.close()


def service(root,name):
    addr = root.findtext(f".//{{*}}{name}/{{*}}XAddr") or ""
    path = urlsplit(addr).path
    if not path.startswith("/") or path.startswith("//"):
        return None
    return path


class Config(BaseModel):
    stream: str
    port: int = Field(default=80,ge=1,le=65535)


def state_for(key):
    with live.lock:
        state = live.streams.get(key)
        if not state:
            raise HTTPException(404,"Сеанс завершён")
        return state


@router.post("/profiles")
def probe(data:Config, request:Request):
    profiles.check(request)
    state = state_for(data.stream)
    camera = state["device"]
    caps = call(camera,data.port,"/onvif/device_service",DEVICE,"GetCapabilities","<m:Category>All</m:Category>")
    media,ptz = service(caps,"Media"),service(caps,"PTZ")
    if not media:
        raise HTTPException(422,"Камера не сообщила адрес Media v1")
    resp = call(camera,data.port,media,MEDIA,"GetProfiles")
    items = [dict(token=node.attrib["token"],name=node.findtext("{*}Name") or node.attrib["token"],
                  ptz=bool(ptz and node.find("{*}PTZConfiguration") is not None))
             for node in resp.findall(".//{*}Profiles") if node.get("token")]
    state["control"] = (data.port,ptz,{item["token"] for item in items if item["ptz"]})
    return items


class Move(BaseModel):
    stream: str
    token: str
    action: str


@router.post("/move")
def move(data:Move,request:Request):
    profiles.check(request)
    state = state_for(data.stream)
    port,path,tokens = state.get("control",(0,None,set()))
    if data.token not in tokens:
        raise HTTPException(409,"Выберите профиль с поддержкой PTZ")
    prefix = f"<m:ProfileToken>{escape(data.token)}</m:ProfileToken>"
    if data.action=="stop":
        method = "Stop"
        body = "<m:PanTilt>true</m:PanTilt><m:Zoom>true</m:Zoom>"
    else:
        if data.action in directions:
            x,y = directions[data.action]
            speed = f'<t:PanTilt x="{x}" y="{y}"/>'
        elif data.action in ("in","out"):
            speed = '<t:Zoom x="0.3"/>' if data.action=="in" else '<t:Zoom x="-0.3"/>'
        else:
            raise HTTPException(422,"Неизвестная команда")
        method = "ContinuousMove"
        body = f"<m:Velocity>{speed}</m:Velocity><m:Timeout>PT0.5S</m:Timeout>"
    call(state["device"],port,path,PTZ,method,prefix+body)
    return {"ok":True}
