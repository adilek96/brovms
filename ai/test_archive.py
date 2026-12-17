import tempfile
import time
import uuid
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

import av
import cv2
from ai import events,policy
import numpy as np
from fastapi import Request
from ai import archive as a, live, profiles


class Capture:
    def isOpened(self):
        return True

    def read(self):
        time.sleep(.03)
        return True, np.full((180,320,3), int(time.monotonic()*90)%255, np.uint8)

    def release(self):
        pass


class Recorder(TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for obj,name,value in [(profiles,"database",self.root/"db"),(a,"SECONDS",1),
                               (live,"connect",lambda url: Capture())]:
            p = patch.object(obj,name,value)
            p.start()
            self.addCleanup(p.stop)
        self.input = self.root/"camera.mp4"
        self.generate(25)
        src = patch.object(a,"source",lambda url: av.open(str(self.input)))
        src.start()
        self.addCleanup(src.stop)
        self.req = Request({"type":"http","headers":[(b"x-brovms",b"1")]})
        a.init()
        a.configure(a.Storage(folder=str(self.root),days=0),self.req)

    def generate(self,fps,codec="libx264"):
        with av.open(str(self.input),"w") as out:
            stream = out.add_stream(codec,rate=fps)
            stream.width,stream.height = 320,180
            stream.pix_fmt="yuv420p"
            stream.options={"g":str(fps),"sc_threshold":"0","bf":"0"}
            if codec=="libx265":
                stream.options={"x265-params":"log-level=error:keyint=25:bframes=0:pools=1"}
            for i in range(3*fps):
                frame = av.VideoFrame.from_ndarray(np.full((180,320,3), (i//fps)*90,np.uint8), format="bgr24")
                for packet in stream.encode(frame):
                    out.mux(packet)
            for packet in stream.encode():
                out.mux(packet)

    def test_auto(self):
        self.generate(30)
        stream = live.start(live.Camera(host="192.168.1.9",path="/live",login="a",password="test-secret"),self.req)["id"]
        key = a.start(a.Start(stream=stream,title="Office",auto=True),self.req)["camera"]
        live.stop(stream)
        job = a.jobs[key]
        job["stop"].set()
        job["thread"].join(5)
        with profiles.connection() as db:
            self.assertNotIn(b"test-secret",db.execute("SELECT secret FROM autorun").fetchone()[0])
        a.resume()
        job = a.jobs[key]
        try:
            for _ in range(50):
                if job["status"]=="Повтор подключения":
                    break
                time.sleep(.1)
            self.assertTrue(job["auto"])
            with profiles.connection() as db:
                row = db.execute("SELECT * FROM clips ORDER BY started DESC LIMIT 1").fetchone()
            with av.open(str(a.clip_path(row))) as f:
                self.assertEqual(f.streams.video[0].average_rate,30)
        finally:
            a.stop(key,self.req)
            job["thread"].join(5)
        with profiles.connection() as db:
            self.assertFalse(db.execute("SELECT * FROM autorun").fetchall())

    def test_hevc(self):
        import threading
        self.generate(25,"libx265")
        job = dict(camera="test",title="HEVC",stop=threading.Event())
        with av.open(str(self.input)) as container:
            a.copy_stream(job,container)
        with profiles.connection() as db:
            row = db.execute("SELECT * FROM clips LIMIT 1").fetchone()
        with av.open(str(a.clip_path(row))) as f:
            self.assertEqual(f.streams.video[0].codec_context.name,"hevc")
            self.assertEqual(next(f.decode(video=0)).width,320)

    def test_events(self):
        path = self.root/(uuid.uuid4().hex+".mp4")
        self.input.rename(path)
        start = time.time()
        a.store(dict(camera="test",title="Cam"),path,start,policy.Rules(motion=True))
        row, = a.clips(self.req,start-1,start+5)
        self.assertTrue(row["pending"])
        events.process(row,path,events.detector())
        row, = a.clips(self.req,start-1,start+5)
        self.assertFalse(row["pending"])
        result = row["events"]
        self.assertIn([1.0,"Движение"],result)

    def test_record_and_expire(self):
        start = time.time()
        stream = live.start(live.Camera(host="192.168.1.9",path="/live"),self.req)["id"]
        key = a.start(a.Start(stream=stream,title="Office"),self.req)["camera"]
        job = a.jobs[key]
        live.stop(stream)
        try:
            for _ in range(80):
                time.sleep(.1)
                if len(a.clips(self.req,start,time.time()))>=3:
                    break
        finally:
            a.stop(key,self.req)
            job["thread"].join(10)
        rows = a.clips(self.req,start,time.time())
        self.assertGreaterEqual(len(rows),2,job["status"])
        path = a.video(uuid.UUID(rows[0]["id"])).path
        with av.open(str(path)) as f, av.open(str(self.input)) as orig:
            self.assertEqual(f.streams.video[0].average_rate,25)
            payload = [bytes(pkt) for pkt in f.demux(video=0) if pkt.size]
            self.assertEqual(len(payload),25)
            self.assertEqual(payload,[bytes(pkt) for pkt in orig.demux(video=0) if pkt.size][:25])
        cap = cv2.VideoCapture(str(path))
        try:
            self.assertTrue(cap.read()[0])
        finally:
            cap.release()
        other = path.parent/"private.mp4"
        other.write_bytes(b"keep")
        with profiles.connection() as db:
            db.execute("UPDATE clips SET started=1 WHERE id=?",(rows[0]["id"],))
        a.expire()
        self.assertTrue(path.exists())
        a.configure(a.Storage(folder=str(self.root),days=1),self.req)
        a.expire()
        self.assertFalse(path.exists())
        self.assertTrue(other.exists())
        self.assertTrue(a.video(uuid.UUID(rows[1]["id"])).path.exists())
