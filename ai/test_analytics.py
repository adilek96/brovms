"""Tests use temporary storage, synthetic frames and mocked object positions."""
import tempfile
import time
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

import cv2
import numpy as np
from pydantic import ValidationError
from ai import engine,policy,profiles,vision,recognition

F=np.zeros((200,400,3),np.uint8)


def item(x,label="Человек",y=.5):
    a,b=round(x*400),round(y*200)
    return dict(label=label,score=.95,box=[a-12,b-20,a+12,b+20])


class Tracking(TestCase):
    def test_disabled(self):
        with patch.object(vision,"detect",side_effect=AssertionError):
            self.assertEqual(engine.Engine(policy.OFF).run(F,1),([],[],[0]*4))

    def test_direction_and_repeated_frames(self):
        e=engine.Engine(policy.Rules(countPeople=True,countCars=True,wrong=True))
        total=np.zeros(4)
        with patch.object(vision,"detect") as detect:
            for t,x in enumerate([.35,.45,.505,.55,.65,.65,.55,.44,.38]):
                detect.return_value=[item(x),item(1-x,"Автомобиль",.7)]
                boxes,labels,inc=e.run(F,t)
                total+=inc
            self.assertEqual(total.tolist(),[1,1,1,1])
            self.assertEqual(len(boxes),2)

    def test_wrong_direction(self):
        e=engine.Engine(policy.Rules(wrong=True))
        with patch.object(vision,"detect",side_effect=[[item(.56)],[item(.4)]]):
            e.run(F,0)
            _,events,inc=e.run(F,1)
            self.assertEqual(inc,[0]*4)
            self.assertIn("Против направления · Человек",events)

    def test_zone_and_classes(self):
        e=engine.Engine(policy.Rules(objects=True,types=["Собака"],exclude=[(.1,.1),(.4,.1),(.4,.9),(.1,.9)]))
        with patch.object(vision,"detect",return_value=[item(.22,"Собака"),item(.6,"Собака"),item(.7,"Стул"),item(.8)]):
            boxes,events,_=e.run(F,0)
            self.assertEqual(len(boxes),1)
            self.assertEqual(events,["Собака"])

    def test_activity(self):
        e=engine.Engine(policy.Rules(activity=True,seconds=3))
        with patch.object(vision,"detect",return_value=[item(.44)]) as d:
            for t in range(4):
                boxes,events,_=e.run(F,t)
            self.assertIn("Мало движения",events)
            d.return_value=[item(.51)]
            self.assertEqual(e.run(F,4)[0][0]["detail"],"Движение в зоне")
            d.return_value=[]
            self.assertIn("Зона пуста",e.run(F,5)[1])

    def test_time_and_geometry(self):
        rules=policy.Rules(start="22:00",end="06:00")
        with patch('time.strftime',side_effect=["23:01","04:11","07:30"]):
            self.assertTrue(rules.enabled(0))
            self.assertTrue(rules.enabled(0))
            self.assertFalse(rules.enabled(0))
        with self.assertRaises(ValidationError):
            policy.Rules(zone=[(.1,.1),(.1,.1),(.1,.1)])

    def test_plate(self):
        img=np.full((96,420,3),255,np.uint8)
        cv2.rectangle(img,(1,1),(418,94),(20,20,20),4)
        cv2.putText(img,"77 AB 123",(9,74),0,2.25,(0,0,0),5)
        frame=np.full((400,700,3),95,np.uint8)
        frame[210:306,155:575]=img
        result=list(recognition.plates(frame))
        self.assertEqual(result[0][-1],"77AB123")

    def test_face_rejection(self):
        a,b=np.eye(2,dtype=np.float32)
        self.assertIsNone(recognition.recognize(a,[("b",b)]))
        self.assertIsNone(recognition.recognize(a,[("a",a),("dup",a)]))
        self.assertEqual(recognition.recognize(a,[("a",a),("b",b)]),"a")

    def test_camera_policy_isolation(self):
        with tempfile.TemporaryDirectory() as d,patch.object(profiles,"database",Path(d)/"db"),patch.object(policy,"policies",{}):
            policy.init()
            with profiles.connection() as db:
                for path in ("/1","/2"):
                    db.execute("INSERT INTO profiles(title,host,port,path,login) VALUES('test','192.168.1.8',554,?,'')",(path,))
            a,b=policy.cameras()
            policy.save(a,policy.Rules(countCars=True))
            policy.init()
            self.assertTrue(policy.policies[a].countCars)
            self.assertNotIn(b,policy.policies)
            policy.add_counts(a,time.time(),"live",[0,0,2,1])
            policy.add_counts(a,time.time(),"live",[0,0,1,0])
            self.assertEqual(policy.stats(a,time.strftime("%Y-%m-%d"))["totals"]["live"],[0,0,3,1])
            self.assertEqual(policy.stats(b,time.strftime("%Y-%m-%d"))["totals"],{})
