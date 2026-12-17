"""A real loopback HTTP server against a clean synthetic database for each test module."""

from contextlib import ExitStack
from copy import deepcopy
import csv, io, json, os, socket, tempfile, threading, time, unittest
from pathlib import Path
from unittest.mock import patch
from urllib.request import Request, build_opener, ProxyHandler
from urllib.error import HTTPError
from zipfile import ZipFile
import uvicorn
from app.main import app, session
from app.analytics import verify


class Contract(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        stack = ExitStack()
        cls.addClassCleanup(stack.close)
        temp = stack.enter_context(tempfile.TemporaryDirectory())
        stack.enter_context(
            patch.dict(os.environ, dict(DB_HOST="", CACHE_HOST="", DEMO_DB=str(Path(temp) / "unit.db")))
        )
        sock = stack.enter_context(socket.socket())
        sock.bind(("127.0.0.1", 0))
        cls.root = f"http://127.0.0.1:{sock.getsockname()[1]}/api/v1"
        cls.http = build_opener(ProxyHandler({}))
        srv = uvicorn.Server(uvicorn.Config(app, access_log=False, log_level="error", lifespan="on"))
        runner = threading.Thread(target=srv.run, kwargs={"sockets": [sock]}, daemon=True)
        runner.start()

        def stop():
            srv.should_exit = True
            runner.join(5)

        stack.callback(stop)
        for _ in range(200):
            if srv.started:
                break
            time.sleep(0.05)
        if not srv.started:
            raise RuntimeError("test server did not start")
        cls.tokens = {}
        for role in ("viewer", "editor", "reviewer"):
            req = Request(
                cls.root + "/auth/demo",
                json.dumps(dict(role=role)).encode(),
                {"Content-Type": "application/json"},
            )
            with cls.http.open(req, timeout=8) as res:
                cls.tokens[role] = json.load(res)["access_token"]

    def req(self, path, role="viewer", data=None, expected=200, blob=False):
        headers = {"Content-Type": "application/json"}
        if role:
            headers["Authorization"] = "Bearer " + self.tokens.get(role, "invalid")
        req = Request(self.root + path, json.dumps(data).encode() if data is not None else None, headers)
        try:
            res = self.http.open(req, timeout=12)
        except HTTPError as e:
            res = e
        with res:
            self.assertEqual(res.status, expected, path)
            raw = res.read()
            if blob:
                return raw
            body = json.loads(raw)
            if expected >= 400:
                self.assertEqual(set(body), {"code", "message"})
            return body

    def test_aggregate_allowlist(self):
        from urllib.parse import urlencode

        for query in (
            "?include=name",
            "?phone=123",
            "?fields=name_token",
            "?start=unknown",
            "?channel=a&channel=b",
            "?station=test",
            "?city=x",
            "?raw=yes",
            "?orderBy=id",
            "?end=1900-01-01&start=2026-11-30",
        ):
            self.req("/dashboard" + query, expected=400)

        def scan(obj):
            if isinstance(obj, dict):
                for k, x in obj.items():
                    self.assertNotIn(
                        k.lower(),
                        {
                            "id",
                            "phone",
                            "name_token",
                            "phone_token",
                            "email",
                            "actor",
                            "candidate",
                            "candidate_id",
                            "conversation_id",
                            "birth_ym",
                            "area_text",
                            "session_id",
                            "address",
                        },
                    )
                    if k == "name":
                        self.assertIn(x, allowed)
                    scan(x)
            if isinstance(obj, list):
                for x in obj:
                    scan(x)

        from app import analytics

        allowed = (
            set(analytics.CHANNELS)
            | {x["name"] for x in analytics.STATIONS}
            | set(analytics._KNOWLEDGE)
            | {x[0] for x in analytics._FUNNEL}
        )
        for filters in (
            {},
            {
                "city": "云川",
                "station": "北湾站",
                "start": "2026-11-02",
                "end": "2026-11-18",
                "channel": "招聘平台",
            },
            {"channel": "短视频"},
        ):
            body = self.req("/dashboard?" + urlencode(filters))
            scan(body)
            with session() as con:
                self.assertEqual(body["kpi"], verify(con, filters))
            if not filters:
                self.assertGreaterEqual(body["event_count"], 10000)

    def test_auth_and_spec(self):
        self.req("/dashboard", None, expected=401)
        self.req("/dashboard", "bad", expected=401)
        self.req("/auth/demo", None, {"role": "admin"}, 422)
        spec = self.req("/openapi.json", None)
        for p in ("dashboard", "notifications", "config/agent", "config/drafts", "exports", "export"):
            self.assertIn("/api/v1/" + p, spec["paths"])

    def test_publication_requires_two_actors_and_rollback(self):
        start = self.req("/config")
        base = start["version"]
        cfg = deepcopy(start["config"])
        cfg["capacity"] += 1
        cfg["fields"][1]["model_visible"] = False
        payload = {"base_version": base, "note": "synthetic scenario", "config": cfg}
        self.req("/config/drafts", "viewer", payload, 403)
        bad = deepcopy(payload)
        bad["config"]["nodes"] = [n for n in cfg["nodes"] if n["key"] != "end_minor"]
        self.req("/config/drafts", "editor", bad, 422)
        new = self.req("/config/drafts", "editor", payload, 201)
        stale = self.req("/config/drafts", "editor", payload, 201)
        self.assertIn("capacity", json.dumps(cfg))
        self.assertTrue(new["changes"])
        path = "/config/" + str(new["id"])
        self.req(path + "/publish", "editor", {}, 409)
        self.req(path + "/review", "editor", {"approve": True}, 403)
        self.req(path + "/review", "reviewer", {"approve": True})
        self.req(path + "/publish", "editor", {})
        self.req("/config/" + str(stale["id"]) + "/review", "reviewer", {"approve": True}, 409)
        self.assertEqual(self.req("/config")["version"], new["id"])
        agent = self.req("/config/agent")
        self.assertTrue(agent["fields"][1]["deny_model"])
        self.assertNotIn("accounts", agent)
        self.assertTrue(self.req("/notifications")["items"])
        rb = self.req(f"/config/{base}/rollback", "editor", {}, 201)
        path = "/config/" + str(rb["id"])
        self.req(path + "/publish", "editor", {}, 409)
        self.req(path + "/review", "reviewer", {"approve": True})
        self.req(path + "/publish", "reviewer", {})
        self.assertEqual(self.req("/config")["config"], start["config"])

    def test_reject(self):
        c = self.req("/config")
        c["config"]["capacity"] += 2
        item = self.req(
            "/config/drafts", "editor", dict(base_version=c["version"], config=c["config"]), 201
        )
        path = "/config/" + str(item["id"])
        self.req(path + "/review", "reviewer", {"approve": False})
        self.req(path + "/publish", "editor", {}, 409)

    def test_export_watermarks(self):
        for fmt in ("csv", "xlsx"):
            raw = self.req("/export?format=" + fmt, blob=True)
            rec = next(r for r in self.req("/exports")["items"] if r["format"] == fmt)
            self.assertEqual(rec["actor"], "observer")
            if fmt == "xlsx":
                with ZipFile(io.BytesIO(raw)) as z:
                    self.assertIsNone(z.testzip())
                    self.assertIn(rec["watermark"].encode(), z.read("xl/worksheets/sheet1.xml"))
            else:
                self.assertIn(rec["watermark"], next(csv.reader(io.StringIO(raw.decode("utf-8-sig")))))
