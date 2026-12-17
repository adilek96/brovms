import time
from unittest import TestCase
from unittest.mock import patch
from xml.etree import ElementTree as ET
from fastapi import Request, HTTPException
from ai import live,onvif,vision
import numpy as np


class Controls(TestCase):
    def setUp(self):
        self.req = Request({"type":"http","headers":[(b"x-brovms",b"1")]})
        self.cam = live.Camera(host="192.168.1.100",path="/live",login="a&b",password="private-password")
        live.streams["mock"]={"device":self.cam}
        self.addCleanup(live.streams.pop,"mock",None)

    def test_envelope(self):
        with patch.object(onvif,"HTTPConnection") as conn:
            response=conn.return_value.getresponse.return_value
            response.status=200
            response.read.return_value=b"<Envelope/>"
            onvif.call(self.cam,80,"/device",onvif.DEVICE,"GetCapabilities")
            data=conn.return_value.request.call_args.args[2]
            self.assertNotIn(b"private-password",data)
            self.assertEqual(ET.fromstring(data).findtext(".//{*}Username"),"a&b")

    def test_controls(self):
        responses=["<r><Media><XAddr>http://other/media</XAddr></Media><PTZ><XAddr>http://other/ptz</XAddr></PTZ></r>",
                   '<r><Profiles token="a"><Name>stream</Name><PTZConfiguration/></Profiles></r>',"<r/>","<r/>","<r/>"]
        with patch.object(onvif,"call",side_effect=[ET.fromstring(x) for x in responses]) as send:
            items=onvif.probe(onvif.Config(stream="mock"),self.req)
            self.assertTrue(items[0]["ptz"])
            for act in ("left","in","stop"):
                onvif.move(onvif.Move(stream="mock",token="a",action=act),self.req)
                args=send.call_args.args
                self.assertEqual(args[2],"/ptz")
                self.assertEqual(args[4],"Stop" if act=="stop" else "ContinuousMove")
                if act!="stop":
                    self.assertIn("PT0.5S",args[5])
            with self.assertRaises(HTTPException):
                onvif.move(onvif.Move(stream="mock",token="x",action="up"),self.req)

    def test_model(self):
        self.assertIsNotNone(vision.session)
        self.assertEqual(vision.detect(np.zeros((180,320,3),np.uint8)),[])
