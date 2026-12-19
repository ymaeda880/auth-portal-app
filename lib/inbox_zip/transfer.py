# projects/auth_portal_project/auth_portal_app/lib/inbox_zip/transfer.py
# Portalと同じ認証・ポートで通常の格納枠とは別に、緊急復元用ZIPを分割受信・逐次送信する。
import asyncio
import re
import secrets
import shutil
import tempfile
import time
from datetime import datetime
from pathlib import Path
from zipfile import BadZipFile

import streamlit as st
import streamlit.components.v1 as components
from streamlit.runtime import get_instance
from streamlit.runtime.scriptrunner import get_script_run_ctx
from tornado.web import HTTPError, RequestHandler

from common_lib.auth.auth_helpers import COOKIE_NAME, verify_jwt
from .archive import ArchiveError, BLOCK, backup, restore

PANEL = components.declare_component("inbox_archive", path=str(Path(__file__).with_name("ui")))
CHUNK = 4 * BLOCK
TTL = 1800


class Job:
    def __init__(self, owner, size):
        self.owner = owner
        self.size = size
        self.file = tempfile.TemporaryFile()
        self.offset = 0
        self.id = secrets.token_urlsafe(32)
        self.phase = "upload" if size else "busy"
        self.message = "ZIPを準備しています"
        self.result = {}
        self.updated = time.monotonic()

    def progress(self, message):
        self.message = message

    async def run(self, args):
        self.phase = "busy"
        try:
            self.message = "ZIPを照合しています" if self.size else "ZIPを作成しています"
            self.file.seek(0)
            operation = restore if self.size else backup
            root, db, owner = args
            self.result = await asyncio.to_thread(operation, root, db, owner, self.file, self.progress)
            self.phase = "restored" if self.size else "ready"
            if not self.size:
                self.file.flush()
        except ArchiveError as exc:
            self.phase, self.message = "error", str(exc)
        except (KeyError, TypeError, ValueError, BadZipFile, EOFError):
            self.phase, self.message = "error", "ZIPが破損しているか、対応していない形式です。"
        except Exception:
            self.phase, self.message = "error", "処理できませんでした。サーバーの空き容量と原本を確認してください。"
        finally:
            self.updated = time.monotonic()
            if self.phase != "ready":
                self.file.close()


class Transfer(RequestHandler):
    def initialize(self, registry):
        self.registry = registry

    def set_default_headers(self):
        self.set_header("Cache-Control", "private, no-store")
        self.set_header("X-Content-Type-Options", "nosniff")
        self.set_header("Referrer-Policy", "no-referrer")

    def check_xsrf_cookie(self):
        # 専用のセッション乱数をPOSTヘッダーで照合する。フォーム・他オリジンからは送れない。
        if not self.request.headers.get("X-Inbox-Session"):
            raise HTTPError(403)

    def prepare(self):
        payload = verify_jwt(self.get_cookie(COOKIE_NAME))
        if not payload or not payload.get("sub"):
            raise HTTPError(403)
        self.owner = str(payload["sub"]).strip()
        if self.request.method == "POST":
            entry = self.registry.sessions.get(self.request.headers.get("X-Inbox-Session"))
            if not entry or entry[1][2] != self.owner or not self.registry.active(entry[0]):
                raise HTTPError(403)
            self.args = entry[1]

    def lookup(self, key):
        job = self.registry.jobs.get(key)
        if not job or job.owner != self.owner:
            raise HTTPError(404)
        job.updated = time.monotonic()
        return job

    async def post(self, action):
        jobs = self.registry.jobs
        if action in ("backup", "upload"):
            size = int(self.get_argument("size","0"))
            if action == "upload" and size <= 0:
                raise HTTPError(400)
            for old in list(jobs.values()):
                if old.owner == self.owner:
                    if old.phase in ("busy","sending","writing"):
                        raise HTTPError(409)
                    self.registry.drop(old)
            if action == "upload" and size > shutil.disk_usage(tempfile.gettempdir()).free:
                raise HTTPError(507)
            job = Job(self.owner, size if action=="upload" else 0)
            jobs[job.id] = job
            if not job.size:
                job.task = asyncio.create_task(job.run(self.args))
            self.write(dict(id=job.id))
            return
        job = self.lookup(self.get_argument("id"))
        if action == "chunk":
            body = self.request.body
            if len(body)>CHUNK:
                raise HTTPError(413)
            if (job.phase!="upload" or int(self.get_argument("offset"))!=job.offset
                    or not body or job.offset+len(body)>job.size):
                raise HTTPError(409)
            job.phase = "writing"
            try:
                await asyncio.to_thread(job.file.write, body)
                job.offset += len(body)
            except Exception:
                self.registry.drop(job)
                raise
            job.phase = "upload"
        elif action == "restore":
            if job.phase!="upload" or job.offset!=job.size:
                raise HTTPError(409)
            job.phase = "busy"
            job.task = asyncio.create_task(job.run(self.args))
        elif action == "cancel" and job.phase == "upload":
            self.registry.drop(job)
        elif action != "status":
            raise HTTPError(400)
        self.write(dict(phase=job.phase, message=job.message, offset=job.offset, **job.result))

    async def get(self, action):
        if action!="download":
            raise HTTPError(404)
        job = self.lookup(self.get_argument("id"))
        if job.phase!="ready":
            raise HTTPError(409)
        job.phase = "sending"
        try:
            name = datetime.now().strftime("Inbox_%Y%m%d_%H%M%S.zip")
            self.set_header("Content-Type","application/zip")
            self.set_header("Content-Disposition",f'attachment; filename="{name}"')
            self.set_header("Content-Length",str(job.file.seek(0,2)))
            job.file.seek(0)
            while block := await asyncio.to_thread(job.file.read, BLOCK):
                self.write(block)
                await self.flush()
        finally:
            self.registry.drop(job)


class Registry:
    def __init__(self, active):
        self.active = active
        self.sessions = {}
        self.jobs = {}
        self.sweep()

    def drop(self, job):
        self.jobs.pop(job.id, None)
        job.file.close()

    def sweep(self):
        for job in list(self.jobs.values()):
            if job.phase not in ("busy","sending","writing") and time.monotonic()-job.updated>TTL:
                self.drop(job)
        for key,(sid,_) in list(self.sessions.items()):
            if not self.active(sid):
                self.sessions.pop(key, None)
        asyncio.get_running_loop().call_later(60, self.sweep)


def render_sidebar(root, db, owner, quota):
    # Streamlit 1.53 の既存Tornadoアプリに接続。別ポートやアップロード上限の変更は不要。
    runtime = get_instance()
    sid = get_script_run_ctx().session_id
    client = runtime.get_client(sid)
    base = "/" + st.get_option("server.baseUrlPath").strip("/")
    endpoint = base.rstrip("/") + "/_inbox_zip_v2/"
    token = st.session_state.setdefault("_inbox_zip_key", secrets.token_urlsafe(32))
    args = (root, db, owner)

    async def attach():
        app = client.application
        if not hasattr(app, "_inbox_zip_v2"):
            registry = Registry(runtime.is_active_session)
            app.add_handlers(".*", [(re.escape(endpoint)+r"([a-z]+)", Transfer, dict(registry=registry))])
            app._inbox_zip_v2 = registry
        app._inbox_zip_v2.sessions[token] = (sid, args)

    with st.sidebar.expander("📦 インボックス全体の保存・復元"):
        try:
            asyncio.run_coroutine_threadsafe(attach(), runtime._get_async_objs().eventloop).result(timeout=5)
        except Exception:
            st.error("ZIP転送を開始できません。サーバーの接続を確認してください。")
            return
        event = PANEL(endpoint=endpoint, token=token, quota=quota, chunk=CHUNK,
                      key="inbox_archive_"+owner, default=None)
        if event and event.get("id") != st.session_state.get("_inbox_zip_done"):
            st.session_state["_inbox_zip_done"] = event["id"]
            st.session_state["inbox21_page_index"] = 0
            st.rerun()
