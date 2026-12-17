import tempfile
import time
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch
from fastapi import HTTPException, Request, Response
from ai import profiles, ops, access


class Operations(TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        mock=patch.object(profiles,"database",Path(tmp.name)/"test.db")
        mock.start()
        self.addCleanup(mock.stop)
        access.init()
        ops.init()
        self.req=Request({"type":"http","headers":[]})
        self.req.state.user={"id":1,"name":"test","role":"admin"}

    def test_setup_and_permissions(self):
        data=access.Credentials(name="admin",password="test-only-password")
        access.create(data,"admin",True)
        with self.assertRaises(HTTPException):
            access.create(data,"admin",True)
        with self.assertRaises(HTTPException):
            access.remove(1,self.req)
        self.assertFalse(access.allowed("viewer","/map","PUT"))
        self.assertFalse(access.allowed("operator","/users","POST"))
        self.assertTrue(access.allowed("operator","/onvif/move","POST"))

    def test_discovery(self):
        xml=b"<r><RelatesTo>id</RelatesTo><ProbeMatch><XAddrs>http://192.168.1.9:8080/service</XAddrs></ProbeMatch></r>"
        self.assertEqual(ops.parse(xml,"192.168.1.9","id")[0]["port"],8080)
        self.assertFalse(ops.parse(xml,"192.168.1.8","id"))
        self.assertFalse(ops.parse(xml,"192.168.1.9","other"))

    def test_map(self):
        profiles.save(profiles.Profile(title="A",host="192.168.1.9",path="/s"),Request({"type":"http","headers":[(b"x-brovms",b"1")]}))
        ops.place(ops.Pin(id=1,x=.5,y=.2))
        self.assertEqual(ops.plan()["items"][0]["x"],.5)
        ops.unpin(1)
        self.assertIsNone(ops.plan()["items"][0]["x"])

    def test_alerts(self):
        for t in (0,1,50,62):
            ops.emit("cam","office","movement",t)
        self.assertEqual(len(ops.alerts()),2)
        ops.acknowledge(ops.Ack(id=2),self.req)
        self.assertEqual(ops.alerts()[0]["ack"],"test")
