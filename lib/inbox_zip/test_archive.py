# projects/auth_portal_project/auth_portal_app/lib/inbox_zip/test_archive.py
# 一時Inboxだけを使って原本・検索情報の復元、容量超過時の保護を検証する。
import json
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
from types import SimpleNamespace
from common_lib.inbox.inbox_ops import ingest, send
from pathlib import Path
from zipfile import ZipFile

from common_lib.inbox.inbox_db.items_db import ensure_items_db, insert_item
from .archive import ArchiveError, MANIFEST, backup, restore


class ArchiveTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)/"inbox"
        self.db = self.root/"_meta/inbox_items.db"
        ensure_items_db(self.db)
        self.zip = self.root.parent/"backup.zip"
        self.paths = []
        for i in range(2):
            item = f"00000000-0000-4000-9000-{i:012d}"
            rel = f"text/files/2026/12/17/{item}__同名.txt"
            path = self.root/rel
            path.parent.mkdir(parents=True,exist_ok=True)
            path.write_bytes(bytes([i])*25000)
            self.paths.append(path)
            insert_item(self.db,dict(item_id=item,kind="text",original_name="同名.txt",stored_rel=rel,
                        size_bytes=25000,added_at="2026-12-17T10:20:30+09:00",tags_json='["重要"]',note="メモ"))
        backup(self.root,self.db,"test",self.zip,lambda _:None)

    def apply(self,owner="test"):
        return restore(self.root,self.db,owner,self.zip,lambda _:None)

    def clear(self):
        for path in self.paths:
            path.unlink()
        with sqlite3.connect(self.db) as db:
            db.execute("DELETE FROM inbox_items")

    def test_merge(self):
        self.paths[0].write_bytes(b"changed")
        self.paths[1].unlink()
        with sqlite3.connect(self.db) as db:
            db.execute("UPDATE inbox_items SET note='現在のメモ'")
        self.assertEqual(self.apply()["count"],1)
        self.assertEqual(self.apply()["skipped"],2)
        self.assertEqual(self.paths[0].read_bytes(),b"changed")
        self.assertEqual(self.paths[1].read_bytes(),bytes([1])*25000)
        with sqlite3.connect(self.db) as db:
            self.assertEqual(db.execute("SELECT DISTINCT note FROM inbox_items").fetchall(),[("現在のメモ",)])
            db.execute("DELETE FROM inbox_items")
        self.assertEqual(self.apply(),dict(count=1,skipped=0,conflicts=1))
        with sqlite3.connect(self.db) as db:
            self.assertEqual(db.execute("SELECT note,tags_json FROM inbox_items").fetchone(),("メモ",'["重要"]'))

    def test_limits(self):
        self.clear()
        with self.assertRaises(ArchiveError):
            self.apply("other")
        with patch("lib.inbox_zip.archive.shutil.disk_usage", return_value=SimpleNamespace(free=0)), self.assertRaises(ArchiveError):
            self.apply()
        self.assertFalse(any(p.exists() for p in self.paths))

    def test_emergency_restore(self):
        self.clear()
        existing = self.root/"existing"
        with existing.open("wb") as f:
            f.truncate(5*1024**3)
        self.assertEqual(self.apply()["count"], 2)
        self.assertEqual(self.apply()["count"], 0)
        base = self.root.parent
        def save(user):
            return ingest.ingest_to_inbox(projects_root=base, req=ingest.IngestRequest(
                user_sub=user, filename="new.txt", data=b"x"))
        with patch.object(ingest, "resolve_inbox_root", return_value=base):
            with self.assertRaises(ingest.QuotaExceeded):
                save("inbox")
            item = save("sender")
            with self.assertRaises(send.QuotaExceeded):
                send.send_item_copy(projects_root=base, inbox_root=base, from_user="sender",
                                    to_user="inbox", item_id=item.item_id)
            existing.unlink()
            save("inbox")

    def tamper(self, change):
        new = self.zip.with_name("altered.zip")
        with ZipFile(self.zip) as source, ZipFile(new,"w") as dest:
            meta=json.loads(source.read(MANIFEST))
            change(meta)
            for name in source.namelist():
                dest.writestr(name,json.dumps(meta) if name==MANIFEST else source.read(name))
        self.zip=new

    def test_rollback(self):
        self.clear()
        self.tamper(lambda m:m["sha256"].update({m["items"][1]["stored_rel"]:"0"*64}))
        with self.assertRaises(ArchiveError):
            self.apply()
        self.assertFalse(any(p.exists() for p in self.paths))
        with sqlite3.connect(self.db) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM inbox_items").fetchone()[0],0)

    def test_unsafe_path(self):
        self.clear()
        self.tamper(lambda m:m["items"][0].update(stored_rel="../escape"))
        with self.assertRaises(ArchiveError):
            self.apply()
        self.assertFalse((self.root.parent/"escape").exists())
