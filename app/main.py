"""Clearflow isolated demo. The identity issuer, upstream data and downstream inbox are local mocks."""

import asyncio
import csv
import io
import json
import os
import secrets
import sqlite3
import time
from contextlib import contextmanager, asynccontextmanager, suppress
from pathlib import Path
from typing import Literal

import jwt
import xlsxwriter
from fastapi import FastAPI, Request, Depends, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, FileResponse
from fastapi.security import HTTPBearer
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException
from . import analytics as metrics, domain as d, events

ROOT = Path(__file__).resolve().parent.parent
issuer = "clearflow-mock"
jwt_key = secrets.token_bytes(48)
notice_key = secrets.token_bytes(48)
http_bearer = HTTPBearer(auto_error=False)
roles = {"editor": "maker", "reviewer": "checker", "viewer": "observer"}


@contextmanager
def session():
    if os.getenv("DB_HOST"):
        import pg8000.dbapi

        con = pg8000.dbapi.connect(
            host=os.environ["DB_HOST"],
            user="clearflow",
            database="clearflow",
            password=Path(os.environ["DB_PASSWORD_FILE"]).read_text().strip(),
            timeout=15,
        )
    else:
        con = sqlite3.connect(os.environ.get("DEMO_DB", "demo.sqlite3"), timeout=10)
    try:
        yield con
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()


def setup():
    with session() as con:
        metrics.create_schema(con)
        d.setup(con)
        if d.sql(con, "SELECT count(*) FROM analytics_events")[0][0] == 0:
            metrics.seed(con)


def dispatch():
    with session() as con:
        d.lock(con)
        return events.dispatch(con, notice_key)


async def consume():
    while True:
        await asyncio.sleep(4)
        try:
            await asyncio.to_thread(dispatch)
        except Exception:
            import logging

            logging.getLogger("uvicorn.error").warning("Outbox temporarily unavailable, retry scheduled")


@asynccontextmanager
async def lifespan(app):
    setup()
    app.state.cache = None
    if os.getenv("CACHE_HOST"):
        import redis

        cache = redis.Redis(
            host=os.environ["CACHE_HOST"], socket_timeout=1, socket_connect_timeout=1, decode_responses=True
        )
        cache.ping()
        app.state.cache = cache
    task = asyncio.create_task(consume())
    try:
        yield
    finally:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task
        if app.state.cache:
            app.state.cache.close()


app = FastAPI(
    title="澄流运营台",
    version="1.0.0",
    lifespan=lifespan,
    docs_url=None,
    redoc_url=None,
    openapi_url="/api/v1/openapi.json",
)
app.mount("/static", StaticFiles(directory=ROOT / "static", check_dir=False), name="static")
P = "/api/v1"


def error(status, code, message):
    return JSONResponse({"code": code, "message": message}, status_code=status)


@app.exception_handler(d.Problem)
async def expected_error(request, e):
    return error(e.status, e.code, e.message)


@app.exception_handler(RequestValidationError)
async def invalid(request, e):
    return error(422, "invalid", "字段类型或约束不匹配，请核对配置和筛选值")


@app.exception_handler(HTTPException)
async def unavailable(request, e):
    return error(e.status_code, "unavailable", "请求路径或方法不可用")


@app.exception_handler(Exception)
async def failure(request, e):
    return error(500, "internal", "服务暂不可用")


@app.middleware("http")
async def headers(request, call_next):
    length = request.headers.get("content-length", "0")
    if not length.isdecimal() or len(length) > 10 or int(length) > 1048576:
        return error(413, "size", "请求超过大小限制")
    r = await call_next(request)
    r.headers["X-Content-Type-Options"] = "nosniff"
    r.headers["X-Frame-Options"] = "DENY"
    r.headers["Referrer-Policy"] = "no-referrer"
    r.headers["Content-Security-Policy"] = (
        "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; object-src 'none'; base-uri 'none'; frame-ancestors 'none'"
    )
    r.headers["Cache-Control"] = "no-store" if request.url.path.startswith(P) else "no-cache"
    return r


@app.get("/", include_in_schema=False)
def home():
    return FileResponse(ROOT / "web" / "index.html")


@app.get(P + "/health")
def health():
    with session() as con:
        d.sql(con, "SELECT 1")
    cache = app.state.cache
    if cache:
        cache.ping()
    return dict(
        status="ok",
        data="synthetic",
        storage="postgresql" if os.getenv("DB_HOST") else "sqlite",
        cache="valkey" if cache else "off",
    )


def member(login):
    with session() as con:
        accounts = d.read_version(con)["config"]["accounts"]
        account = next((x for x in accounts if x["id"] == login and x["enabled"]), None)
    if not account:
        raise d.Problem(403, "disabled", "演示账号已停用")
    return account


@app.post(P + "/auth/demo")
def demo(data: d.Demo):
    """本地演示身份。真实接入应移除此路由，使用独立员工身份服务。"""
    actor = roles[data.role]
    if member(actor)["role"] != data.role:
        raise d.Problem(403, "role", "角色已变更")
    now = int(time.time())
    token = jwt.encode(
        dict(sub=actor, role=data.role, iss=issuer, aud="ops", iat=now, exp=now + 3600),
        jwt_key,
        algorithm="HS256",
    )
    return dict(access_token=token, role=data.role, actor=actor)


def auth(creds=Depends(http_bearer)):
    try:
        if not creds:
            raise jwt.InvalidTokenError()
        data = jwt.decode(
            creds.credentials,
            jwt_key,
            algorithms=["HS256"],
            issuer=issuer,
            audience="ops",
            options={"require": ["iat", "exp", "sub", "role"]},
        )
        if member(data["sub"])["role"] != data["role"]:
            raise jwt.InvalidTokenError()
        return data["sub"], data["role"]
    except jwt.InvalidTokenError:
        raise d.Problem(401, "auth", "请重新选择演示身份") from None


def filtered(
    request: Request, channel: str = "", city: str = "", station: str = "", start: str = "", end: str = ""
):
    args = dict(channel=channel, city=city, station=station, start=start, end=end)
    allowed = set(args)
    if request.url.path == P + "/export":
        allowed.add("format")
    if set(request.query_params) - allowed or len(request.query_params.multi_items()) != len(
        request.query_params
    ):
        raise d.Problem(400, "filter", "不支持此筛选项")
    try:
        f = metrics._validated(args)
        places = list(metrics.STATIONS)
        if "station" in f or "city" in f:
            with session() as con:
                places += d.read_version(con)["config"]["stations"]
        for k, values in [
            ("channel", metrics.CHANNELS),
            ("station", [x["name"] for x in places]),
            ("city", [x["city"] for x in places]),
        ]:
            if k in f and f[k] not in values:
                raise ValueError()
        return f
    except ValueError:
        raise d.Problem(400, "filter", "筛选范围无效") from None


def report(con, filters):
    active = d.read_version(con)
    cache = app.state.cache
    key = "dashboard:v1:" + str(active["id"]) + ":" + d.serialize(filters)
    if cache:
        with suppress(Exception):
            hit = cache.get(key)
            if hit:
                return json.loads(hit)
    cfg = active["config"]
    output = metrics.dashboard(con, filters, cfg["stations"], cfg["capacity"])
    if cache:
        with suppress(Exception):
            cache.setex(key, 30, d.serialize(output))
    return output


@app.get(P + "/dashboard")
def dashboard(user=Depends(auth), filters=Depends(filtered)):
    """只返回合成事件的聚合指标与固定筛选维度。"""
    with session() as con:
        return report(con, filters)


@app.get(P + "/config")
def settings(user=Depends(auth)):
    with session() as con:
        return d.view(con)


@app.post(P + "/config/drafts", status_code=201)
def draft(data: d.Draft, user=Depends(auth)):
    if user[1] != "editor":
        raise d.Problem(403, "role", "仅起草员可提交草稿")
    with session() as con:
        d.lock(con)
        return d.create(con, user[0], data.base_version, data.config.model_dump(), data.note)


@app.post(P + "/config/{version}/review")
def review(version: int, data: d.Decision, user=Depends(auth)):
    with session() as con:
        return d.transition(con, *user, version, "review", data.approve)


@app.post(P + "/config/{version}/publish")
def publish(version: int, user=Depends(auth)):
    with session() as con:
        result = d.transition(con, *user, version, "publish")
    with suppress(Exception):
        dispatch()
    return result


@app.post(P + "/config/{version}/rollback", status_code=201)
def rollback(version: int, user=Depends(auth)):
    with session() as con:
        return d.transition(con, *user, version, "rollback")


@app.get(P + "/config/agent")
def for_agent(user=Depends(auth)):
    with session() as con:
        item = d.read_version(con)
        return dict(version=item["id"], **d.model_export(item["config"]))


@app.get(P + "/notifications")
def notifications(user=Depends(auth)):
    with session() as con:
        return {"items": events.recent(con)}


def export_rows(result, mark):
    yield ["澄流 · 合成汇总", mark]
    for key, value in result["kpi"].items():
        yield [key, value]
    for label in ("funnel", "channels", "stations", "concurrency"):
        items = result[label]
        if items:
            yield [label]
            yield list(items[0])
            for r in items:
                yield list(r.values())
    q = result["quality"]
    yield ["质检抽检", q["sampled"], "违规", q["violations"]]
    for row in q["gaps"]:
        yield [row["name"], row["count"]]


def render(fmt, rows, mark):
    if fmt == "csv":
        stream = io.StringIO(newline="")
        writer = csv.writer(stream)
        for row in rows:
            writer.writerow(
                [
                    "'" + x if isinstance(x, str) and x.lstrip().startswith(("=", "+", "-", "@")) else x
                    for x in row
                ]
            )
        return stream.getvalue().encode("utf-8-sig"), "text/csv"
    output = io.BytesIO()
    with xlsxwriter.Workbook(
        output, {"in_memory": True, "strings_to_formulas": False, "strings_to_urls": False}
    ) as book:
        sheet = book.add_worksheet("合成汇总")
        sheet.set_column(0, 6, 22)
        sheet.set_column(1, 1, 48)
        sheet.freeze_panes(1, 0)
        sheet.set_header("&C" + mark)
        sheet.set_footer("&L" + mark + "&R&P / &N")
        sheet.repeat_rows(0)
        head = book.add_format({"bold": True, "bg_color": "#134E4A", "font_color": "#FFFFFF"})
        for i, row in enumerate(rows):
            sheet.write_row(i, 0, row, head if not i or len(row) == 1 else None)
    return output.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


@app.get(P + "/export")
def export(format: Literal["csv", "xlsx"], user=Depends(auth), filters=Depends(filtered)):
    uid = secrets.token_hex(8)
    mark = "SYNTHETIC / " + user[0] + " / " + uid
    with session() as con:
        body, mime = render(format, export_rows(report(con, filters), mark), mark)
        d.sql(
            con,
            "INSERT INTO downloads VALUES (?,?,?,?,?,?)",
            uid,
            user[0],
            format,
            mark,
            d.stamp(),
            d.serialize(filters),
        )
    return Response(
        body,
        media_type=mime,
        headers={"Content-Disposition": f'attachment; filename="clearflow-{uid}.{format}"'},
    )


@app.get(P + "/exports")
def downloads(user=Depends(auth)):
    with session() as con:
        rows = d.sql(
            con,
            "SELECT id,actor,format,watermark,created_at FROM downloads ORDER BY created_at DESC,id DESC LIMIT 100",
        )
    return {"items": [dict(zip(("id", "actor", "format", "watermark", "created_at"), row)) for row in rows]}
