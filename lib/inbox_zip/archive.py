# projects/auth_portal_project/auth_portal_app/lib/inbox_zip/archive.py
# ログイン本人の原本と検索情報をZIP64に保存し、通常の容量枠を超えても欠けた実体・登録を復元する。
from __future__ import annotations

import hashlib
import json
import shutil
import zipfile
import re
import sqlite3
from contextlib import closing, nullcontext
from datetime import datetime
from pathlib import Path
from zipfile import ZIP_STORED, ZipFile


FORMAT = "pais-inbox-1"
MANIFEST = "inbox.json"
MAX_INDEX = 64 * 1024**2
BLOCK = 1024**2
COLUMNS = ("item_id", "kind", "stored_rel", "original_name", "added_at", "size_bytes",
           "note", "tags_json", "thumb_rel", "thumb_status", "thumb_error",
           "origin_user", "origin_item_id", "origin_type")
KINDS = {"pdf", "word", "excel", "ppt", "image", "text", "other"}


class ArchiveError(ValueError):
    pass


def require(ok, message="この画面から保存したInboxのZIPを選択してください。"):
    if not ok:
        raise ArchiveError(message)


def target(root, relative):
    path = root / relative
    require(path.resolve() == path, "リンクを経由する保存先は使用できません。")
    return path


def validate(row):
    require(isinstance(row, dict) and set(row) == set(COLUMNS))
    ident, kind = row["item_id"], row["kind"]
    require(isinstance(ident, str) and re.fullmatch(r"[a-fA-F0-9-]{32,36}", ident))
    require(kind in KINDS and type(row["size_bytes"]) is int and row["size_bytes"] >= 0)
    require(all(isinstance(row[c], str) or row[c] is None for c in COLUMNS if c != "size_bytes"))
    name = row["original_name"]
    require(name and not any(c in name for c in "/\\\0") and name not in (".", ".."))
    require(re.fullmatch(rf"{kind}/files/\d{{4}}/\d{{2}}/\d{{2}}/{ident}__[^/\\\x00]+", row["stored_rel"]))
    if row["thumb_rel"]:
        require(row["thumb_rel"] == f"{kind}/thumbs/{ident}.webp")
    datetime.fromisoformat(row["added_at"])
    tags = json.loads(row["tags_json"] or "[]")
    require(isinstance(tags, list) and all(isinstance(t, str) for t in tags))


def copy_hash(src, dst=None):
    h = hashlib.sha256()
    while block := src.read(BLOCK):
        h.update(block)
        if dst is not None:
            dst.write(block)
    return h.hexdigest()


def backup(root, db, owner, output, progress):
    root = Path(root).resolve()
    with closing(sqlite3.connect(db)) as con:
        con.row_factory = sqlite3.Row
        rows = [dict(r) for r in con.execute("SELECT "+",".join(COLUMNS)+" FROM inbox_items ORDER BY item_id")]
    require(rows, "保存するファイルがありません。")
    index = {"format": FORMAT, "owner": owner, "items": [], "sha256": {}}
    missing = 0
    with ZipFile(output, "x", compression=ZIP_STORED, allowZip64=True) as z:
        for i, row in enumerate(rows, 1):
            validate(row)
            path = target(root, row["stored_rel"])
            if not path.is_file():
                missing += 1
                continue
            require(path.stat().st_size == row["size_bytes"], "原本サイズが登録と一致しません。")
            if row["thumb_rel"] and not target(root, row["thumb_rel"]).is_file():
                row.update(thumb_rel="", thumb_status="none", thumb_error="")
            for rel in filter(None, (row["stored_rel"], row["thumb_rel"])):
                src = target(root, rel)
                size = src.stat().st_size
                with src.open("rb") as f, z.open(rel, "w", force_zip64=True) as dest:
                    index["sha256"][rel] = copy_hash(f, dest)
                require(z.getinfo(rel).file_size == size, "処理中に原本が変わりました。再実行してください。")
            index["items"].append(row)
            progress(f"ZIP作成中　{i} / {len(rows)} 件")
        require(index["items"], "登録された原本が見つかりません。")
        data = json.dumps(index, ensure_ascii=False, separators=(",", ":")).encode()
        require(len(data) <= MAX_INDEX, "ファイルの管理情報が64MBを超えています。")
        z.writestr(MANIFEST, data)
    check_directory(output)
    return dict(count=len(index["items"]), missing=missing)


def plan(z, root, con, owner):
    infos = z.infolist()
    require(len(infos) == len(z.NameToInfo) and MANIFEST in z.NameToInfo)
    require(all(i.compress_type == ZIP_STORED and i.file_size == i.compress_size
                and not i.flag_bits & 1 for i in infos))
    require(z.getinfo(MANIFEST).file_size <= MAX_INDEX)
    meta = json.loads(z.read(MANIFEST))
    require(meta["format"] == FORMAT)
    require(meta["owner"] == owner, "別のユーザーのバックアップは復元できません。")
    hashes, entries = meta["sha256"], meta["items"]
    require(isinstance(entries, list) and entries and isinstance(hashes, dict))
    ids, members, todo = set(), set(), []
    skipped = conflicts = needed = 0
    current = dict(con.execute("SELECT item_id,stored_rel FROM inbox_items"))
    for row in entries:
        validate(row)
        ident, rel = row["item_id"], row["stored_rel"]
        require(ident not in ids)
        ids.add(ident)
        files = [r for r in (rel, row["thumb_rel"]) if r]
        for r in files:
            require(r not in members and r in z.NameToInfo and re.fullmatch("[0-9a-f]{64}", hashes[r]))
            members.add(r)
        require(z.getinfo(rel).file_size == row["size_bytes"])
        dest = target(root, rel)
        if ident in current:
            if current[ident] != rel:
                conflicts += 1
                continue
            if dest.exists():
                skipped += 1
                continue
        elif dest.exists():
            # 原本だけ残っている場合は一致を確認して検索情報だけを追加する。
            if not dest.is_file() or dest.stat().st_size != row["size_bytes"]:
                conflicts += 1
                continue
            with dest.open("rb") as f:
                if copy_hash(f) != hashes[rel]:
                    conflicts += 1
                    continue
        missing = [r for r in files if not target(root, r).exists()]
        needed += sum(z.getinfo(r).file_size for r in missing)
        todo.append((row, ident not in current, missing))
    require(members == set(hashes) == set(z.NameToInfo) - {MANIFEST})
    # 緊急復元では、新規格納の上限ではなく、原本の保存先にある実際の空き容量を確認。
    require(needed <= shutil.disk_usage(root).free, "復元先のディスクの空き容量が不足しています。")
    return todo, hashes, skipped, conflicts


def check_directory(archive):
    # ZipFileが中央ディレクトリ全体をメモリに展開する前に、ZIP64も含めて上限を確認。
    stream = nullcontext(archive) if hasattr(archive, "seek") else Path(archive).open("rb")
    with stream as f:
        end = zipfile._EndRecData(f)
        require(end and end[zipfile._ECD_SIZE] <= MAX_INDEX
                and end[zipfile._ECD_ENTRIES_TOTAL] <= 400_001,
                "ZIPの索引を確認できません。この画面から保存したZIPを使用してください。")


def restore(root, db, owner, archive, progress):
    root = Path(root).resolve()
    check_directory(archive)
    created = []
    with ZipFile(archive) as z, closing(sqlite3.connect(db, timeout=15)) as con:
        con.execute("BEGIN IMMEDIATE")
        try:
            todo, hashes, skipped, conflicts = plan(z, root, con, owner)
            for i, (row, insert, files) in enumerate(todo, 1):
                progress(f"復元中　{i} / {len(todo)} 件")
                for rel in files:
                    dest = target(root, rel)
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    with z.open(rel) as src, dest.open("xb") as out:
                        created.append(dest)
                        require(copy_hash(src, out) == hashes[rel], "ZIP内の原本の照合に失敗しました。")
                if insert:
                    con.execute("INSERT INTO inbox_items ("+",".join(COLUMNS)+") VALUES ("+
                                ",".join("?" for _ in COLUMNS)+")", [row[c] for c in COLUMNS])
            con.commit()
        except BaseException:
            con.rollback()
            for dest in reversed(created):
                dest.unlink(missing_ok=True)
            raise
    return dict(count=len(todo), skipped=skipped, conflicts=conflicts)
