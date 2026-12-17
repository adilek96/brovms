import unittest
from unittest.mock import patch
import time
import numpy as np
import cv2
from ai import live


class Capture:
    def isOpened(self):
        return True

    def read(self):
        time.sleep(.02)
        return True, np.zeros((360,640,3), np.uint8)

    def release(self):
        pass


class TestCamera(unittest.TestCase):
    def test_lan(self):
        with self.assertRaises(live.HTTPException):
            live.Camera(host='127.0.0.1',path='/test').url()
        camera=live.Camera(host='192.168.1.64',path='/test',login='test',password='a@b')
        self.assertEqual(camera.url(),'rtsp://test:a%40b@192.168.1.64:554/test')

    def test_reconnect(self):
        with patch.object(live,'connect',side_effect=[OSError(),Capture()]):
            request=type('Request',(),{'headers':{'x-brovms':'1'}})()
            key=live.start(live.Camera(host='10.0.0.1',path='/test'),request)['id']
            try:
                for _ in range(50):
                    r=live.frame(key)
                    if r.status_code==200:
                        break
                    time.sleep(.1)
                self.assertEqual(r.status_code,200)
                self.assertEqual(cv2.imdecode(np.frombuffer(r.body,np.uint8),1).shape,(360,640,3))
            finally:
                live.stop(key)
            self.assertNotIn(key,live.streams)
