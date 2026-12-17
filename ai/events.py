"""Analyse completed clips under the settings captured at segment start."""
import json
import sqlite3
import cv2
from ai import profiles,ops,policy,engine,storage


def detector():
    return {}


def scan(path,rules,started,analyzer):
    if not any((rules.needs_objects(),rules.motion,rules.blocked,rules.blur,rules.faces,rules.recognize,rules.plates)):
        return [],[0]*4
    cap=cv2.VideoCapture(str(path))
    try:
        if not cap.isOpened():
            raise OSError()
        fps=cap.get(cv2.CAP_PROP_FPS) or 25
        last={}
        events=[]
        totals=[0]*4
        i=0
        step=max(1,round(fps/(2 if rules.countPeople or rules.countCars else 1)))
        while cap.grab():
            i+=1
            if (i-1)%step:
                continue
            ok,frame=cap.retrieve()
            if not ok:
                break
            offset=(i-1)/fps
            h,w=frame.shape[:2]
            if w>1280:
                frame=cv2.resize(frame,(1280,max(1,int(h*1280/w))))
            _,labels,increments=analyzer.run(frame,started+offset)
            totals=[a+b for a,b in zip(totals,increments)]
            for label in labels:
                if offset-last.get(label,-10)>=10 or label.endswith((" · вход"," · выход")):
                    events.append([round(offset,2),label])
                    last[label]=offset
        if not i:
            raise OSError()
        return events,totals
    finally:
        cap.release()


def process(row,path,cache):
    key=row["camera"]
    start=row["started"]
    with profiles.connection() as db:
        snapshot=db.execute("SELECT rules FROM clip_rules WHERE clip=?",(row["id"],)).fetchone()
    rules=policy.Rules.model_validate_json(snapshot[0]) if snapshot else policy.OFF
    previous,analyzer=cache.get(key,(0,None))
    if not analyzer or analyzer.r!=rules or abs(previous-start)>2:
        analyzer=engine.Engine(rules)
    try:
        items,totals=scan(path,rules,start,analyzer)
        cache[key]=(start+row["duration"],analyzer)
    except (OSError,cv2.error,ValueError,RuntimeError):
        items,totals=None,[0]*4
        cache.pop(key,None)
    with storage.linked() as (db,schema):
        result=json.dumps(items)
        if not db.execute("UPDATE main.analysis SET result=? WHERE clip=? AND result IS NULL",
                          (result if schema=="main" else "[]",row["id"])).rowcount:
            return
        if schema!="main":
            db.execute("INSERT INTO metrics.analysis VALUES(?,?)",(row["id"],result))
    policy.add_counts(key,start,"archive",totals)
    if rules.notify:
        for offset,kind in items or []:
            ops.emit(key,row["title"],kind,start+offset)


def worker(halt,clip_path,cache):
    while not halt.is_set():
        try:
            with profiles.connection() as db:
                row=db.execute("""SELECT c.* FROM analysis a JOIN clips c ON c.id=a.clip
                    WHERE a.result IS NULL ORDER BY c.started LIMIT 1""").fetchone()
            if row:
                process(row,clip_path(row),cache)
                continue
        except (sqlite3.Error,OSError):
            pass
        halt.wait(1)
