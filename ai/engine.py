"""Per-camera detection and short-lived centroid tracking in normalized coordinates."""
import math
import cv2
import numpy as np
from ai import vision,recognition,policy


def inside(poly,p):
    return not poly or cv2.pointPolygonTest(np.array(poly,np.float32),p,False)>=0


def side(line,p):
    (x,y),(u,v)=line
    return ((u-x)*(p[1]-y)-(v-y)*(p[0]-x))/math.hypot(u-x,v-y)


def crossing(line,a,b):
    d,e=side(line,a),side(line,b)
    if d*e>=0:
        return 0
    f=d/(d-e)
    point=np.array(a)+f*np.subtract(b,a)
    delta=np.subtract(line[1],line[0])
    if 0<=np.dot(point-line[0],delta)<=np.dot(delta,delta):
        return 1 if d>0 else -1
    return 0


class Engine:
    def __init__(self,rules):
        self.r=rules
        self.previous=None
        self.tracks=[]
        self.active=False
        self.heat=np.zeros((18,32),np.float32)

    def track(self,kind,p,now,available,patch):
        possible=[(math.dist(t["p"],p),i) for i,t in enumerate(available) if t["kind"]==kind]
        distance,i=min(possible,default=(1,0))
        if distance<.24:
            obj=available.pop(i)
        else:
            obj=dict(kind=kind,p=p,origin=p,moved=now,entered=now,seen=now,cross=-100,patch=None)
        if math.dist(obj["p"],p)>.02 or (patch is not None and obj["patch"] is not None and
                                         np.mean(cv2.absdiff(patch,obj["patch"])>30)>.13):
            obj["moved"]=now
        obj.update(p=p,seen=now,patch=patch)
        return obj

    def run(self,frame,now):
        r=self.r
        boxes,events,totals=[],[],[0,0,0,0]
        if not r.enabled(now):
            if self.active:
                self.__init__(r)
            return boxes,events,totals
        self.active=True
        h,w=frame.shape[:2]
        def point(box):
            x,y,x2,y2=box
            return (x+x2)/(2*w),(y+y2)/(2*h)
        def allowed(p):
            return inside(r.zone,p) and not (r.exclude and inside(r.exclude,p))
        if r.motion or r.blocked or r.blur:
            gray=cv2.cvtColor(cv2.resize(frame,(160,90)),cv2.COLOR_BGR2GRAY)
            if r.blocked and gray.std()<8:
                events.append("Низкий контраст камеры")
            if r.blur and cv2.Laplacian(gray,cv2.CV_32F).var()<32:
                events.append("Возможная расфокусировка")
            if r.motion and self.previous is not None:
                mask=np.zeros_like(gray)
                if r.zone:
                    cv2.fillPoly(mask,[np.int32(np.array(r.zone)*[160,90])],1)
                else:
                    mask[:]=1
                if r.exclude:
                    cv2.fillPoly(mask,[np.int32(np.array(r.exclude)*[160,90])],0)
                if np.count_nonzero((cv2.absdiff(self.previous,gray)>28)&(mask>0))>.035*max(1,mask.sum()):
                    events.append("Движение")
            self.previous=gray
        available=[t for t in self.tracks if 0<=now-t["seen"]<=2]
        current=[]
        n=waiting=0
        for item in vision.detect(frame,r.threshold,r.objects) if r.needs_objects() else []:
            label=item["label"]
            p=point(item["box"])
            if not allowed(p):
                continue
            person=label=="Человек"
            car=label in ("Автомобиль","Грузовик","Автобус")
            if not person and not car:
                if r.objects and (not r.types or label in r.types):
                    boxes.append(item)
                    events.append(label)
                continue
            enabled=(r.people or r.countPeople or r.activity or r.intrusion or r.dwell or r.crowd or r.density or r.queue or r.wrong) if person else (r.vehicles or r.countCars or r.parking or r.wrong)
            if not enabled:
                continue
            n+=int(person)
            if person and r.density:
                self.heat[min(17,int(p[1]*18)),min(31,int(p[0]*32))]+=1
            kind="Человек" if person else "Автомобиль"
            boxes.append(dict(item,label=kind))
            if (r.people if person else r.vehicles):
                events.append(kind)
            patch=None
            if person and r.activity:
                x,y,u,v=item["box"]
                patch=cv2.cvtColor(cv2.resize(frame[y:v,x:u],(24,40)),cv2.COLOR_BGR2GRAY)
            t=self.track(kind,p,now,available,patch)
            current.append(t)
            if car and r.parking and now-t["moved"]>=r.seconds:
                events.append("Длительная остановка")
            count_enabled=r.countPeople if person else r.countCars
            if count_enabled or r.wrong:
                if abs(side(r.line,p))>.012:
                    direction=crossing(r.line,t["origin"],p)
                    t["origin"]=p
                    if direction and now-t["cross"]>1:
                        t["cross"]=now
                        if count_enabled:
                            totals[(0 if person else 2)+int(direction<0)]+=1
                            events.append(kind+(" · вход" if direction>0 else " · выход"))
                        if r.wrong and direction<0:
                            events.append("Против направления · "+kind)
            if person:
                waiting+=int(now-t["entered"]>=r.seconds)
                if r.intrusion and t["entered"]==now:
                    events.append("Человек в зоне")
                if r.dwell and now-t["entered"]>=r.seconds:
                    events.append("Долгое присутствие")
                if r.activity:
                    text=("Мало движения" if now-t["moved"]>=r.seconds else
                          "Движение в зоне" if t["moved"]>t["entered"] else "Наблюдение")
                    boxes[-1]["detail"]=text
                    if text=="Мало движения":
                        events.append(text)
        self.tracks=current+available
        if r.queue and waiting>=r.group:
            events.append("Возможная очередь")
        if r.crowd and n>=r.group:
            events.append("Скопление людей")
        if r.activity and not n:
            events.append("Зона пуста")
        if r.faces or r.recognize:
            for box,score,feature in recognition.faces(frame,r.recognize):
                if not allowed(point(box)):
                    continue
                name=recognition.recognize(feature,policy.gallery) if r.recognize else None
                if r.faces:
                    events.append("Лицо")
                if r.recognize:
                    events.append("Совпадение лица" if name else "Нет совпадения")
                boxes.append(dict(label="Лицо",box=box,score=score,
                                  detail=("Возможно: "+name if name else "Нет совпадения") if r.recognize else ""))
        if r.plates:
            for box,score,text in recognition.plates(frame):
                if allowed(point(box)):
                    boxes.append(dict(label="Номер",box=box,score=score,detail=text or "Не прочитан"))
                    events.append("Номер прочитан" if text else "Номер не прочитан")
        return boxes,list(dict.fromkeys(events)),totals
