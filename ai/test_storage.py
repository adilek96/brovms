from pathlib import Path
import sqlite3
from contextlib import closing
import tempfile
import time
from unittest import TestCase
from unittest.mock import patch
from fastapi import HTTPException,Request
from ai import archive,ops,profiles,policy,storage


class StorageTests(TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root=Path(d.name)
        self.video=self.root/"video"
        self.metrics=self.root/"Аналитика"
        self.video.mkdir()
        self.metrics.mkdir()
        mock=patch.object(profiles,'database',self.root/'settings'/'test.db')
        mock.start()
        self.addCleanup(mock.stop)
        archive.init()
        ops.init()
        policy.init()
        self.req=Request({"type":"http","headers":[(b"x-brovms",b"1")]})
        self.cfg=storage.Settings(folder=str(self.video),days=0,analytics=str(self.metrics),keep_days=0,reserve=1)
        self.start=time.time()-86400*7
        with profiles.connection() as db:
            db.execute("INSERT INTO clips VALUES('a','key','Gate',?,60,?,99)",(self.start,str(self.video)))
            db.execute("""INSERT INTO analysis VALUES('a','[[1,"motion"]]')""")
        ops.emit('key','Gate','motion',self.start)
        policy.add_counts('key',self.start,'live',[4,1,0,0])

    def clips(self):
        return archive.clips(self.req,self.start-1,self.start+120)

    def test_move(self):
        path=Path(storage.configure(self.cfg)["file"])
        self.assertTrue(path.is_file())
        self.assertEqual(self.clips()[0]["events"],[[1,'motion']])
        self.assertEqual(len(ops.alerts()),1)
        ops.emit('key','Gate','vehicle',time.time())
        self.assertEqual(len(ops.alerts()),2)
        self.assertEqual(policy.stats('key',time.strftime('%Y-%m-%d',time.localtime(self.start)))['totals']['live'],[4,1,0,0])
        self.cfg.analytics=str(self.video)
        path2=Path(storage.configure(self.cfg)['file'])
        self.assertNotEqual(path,path2)
        self.assertTrue(path.is_file())
        self.assertEqual(len(ops.alerts()),2)
        with closing(sqlite3.connect(path2)) as db:
            self.assertFalse(db.execute("SELECT 1 FROM sqlite_master WHERE name='profiles'").fetchone())
        self.cfg.keep_days=1
        storage.configure(self.cfg)
        storage.expire()
        self.assertEqual(len(ops.alerts()),1)
        self.assertEqual(self.clips()[0]["events"],[])
        self.assertEqual(self.clips()[0]["bytes"],99)

    def test_unavailable(self):
        path=Path(storage.configure(self.cfg)['file'])
        path.rename(path.with_suffix(".off"))
        self.assertFalse(storage.details()['available'])
        self.assertEqual(self.clips()[0]["events"],[])
        self.assertFalse(ops.emit('key','Gate','vehicle',time.time()))
        self.assertFalse(path.exists())

    def test_invalid(self):
        old=archive.settings()
        self.cfg.analytics=str(self.root/'missing')
        with self.assertRaises(HTTPException):
            storage.configure(self.cfg)
        self.assertEqual(archive.settings(),old)
        self.assertIn(self.video,list(map(Path,storage.folders(str(self.root))['items'])))

