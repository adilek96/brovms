from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from fastapi import Request, Response, HTTPException
from ai import profiles as p


class Profiles(TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        db = patch.object(p, "database", Path(folder.name) / "test.db")
        db.start()
        self.addCleanup(db.stop)
        self.req = Request({"type":"http","headers":[(b"x-brovms",b"1")]})
        self.cam = p.Profile(title="Gate", host="192.168.1.9", path="/stream", login="admin")

    def test_reopen_rename_delete(self):
        p.save(self.cam, self.req)
        self.cam.title = "North"
        p.save(self.cam, self.req)
        row, = p.profiles(self.req, Response())
        self.assertEqual(row["title"], "North")
        self.assertNotIn("password", row)
        p.forget(row["id"], self.req)
        self.assertEqual(p.profiles(self.req, Response()), [])

    def test_reject(self):
        for change in [dict(password="secret"), dict(path="/stream?token=secret"), dict(host="8.8.8.8")]:
            with self.assertRaises(HTTPException):
                p.save(p.Profile(**(self.cam.model_dump() | change)), self.req)
        with self.assertRaises(HTTPException):
            p.profiles(Request({"type":"http","headers":[]}), Response())
        self.assertFalse(p.database.exists())
