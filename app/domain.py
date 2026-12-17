"""Versioned operational settings. Database transactions serialize decisions across worker processes."""

import json
import re
import sqlite3
from datetime import datetime, timezone
from contextlib import closing
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator

from . import analytics, events

ROLES = {"maker": "editor", "checker": "reviewer", "observer": "viewer"}
Role = Literal["editor", "reviewer", "viewer"]


class Problem(Exception):
    def __init__(self, status, code, message):
        self.status, self.code, self.message = status, code, message


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)


class Key(Strict):
    key: str = Field(pattern=r"^[a-zA-Z][a-zA-Z0-9_-]{0,48}$")
    label: str = Field(min_length=1, max_length=60)


class Collection(Key):
    required: bool
    level: Literal["L1", "L2", "L3"]
    model_visible: bool
    retention_days: int = Field(ge=1, le=3650)


class Node(Key):
    enabled: bool


class Policy(Strict):
    city: str = Field(min_length=1, max_length=32)
    version: str = Field(min_length=1, max_length=32)
    content: str = Field(min_length=1, max_length=24000)


class Station(Strict):
    id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,48}$")
    name: str = Field(min_length=1, max_length=64)
    city: str = Field(min_length=1, max_length=32)
    open_quota: int = Field(ge=0, le=1000000)
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)


class Account(Strict):
    id: str = Field(pattern=r"^[a-zA-Z][a-zA-Z0-9_-]{0,40}$")
    role: Role
    enabled: bool


class Config(Strict):
    fields: list[Collection] = Field(min_length=1, max_length=60)
    nodes: list[Node] = Field(min_length=1, max_length=60)
    policies: list[Policy] = Field(max_length=35)
    stations: list[Station] = Field(min_length=1, max_length=80)
    accounts: list[Account] = Field(min_length=2, max_length=80)
    capacity: int = Field(ge=1, le=1000000)

    @model_validator(mode="after")
    def rules(self):
        for keys in (
            [i.key for i in self.fields],
            [i.key for i in self.nodes],
            [(i.city, i.version) for i in self.policies],
            [i.id for i in self.stations],
            [i.name for i in self.stations],
            [i.id for i in self.accounts],
        ):
            if len(keys) != len(set(keys)):
                raise ValueError("duplicate identifier")
        if not any(i.key == "end_minor" and i.enabled for i in self.nodes):
            raise ValueError("mandatory stop")
        enabled = {i.id: i.role for i in self.accounts if i.enabled}
        if enabled.get("maker") != "editor" or enabled.get("checker") != "reviewer":
            raise ValueError("fixed review roles")
        if any(i.level == "L3" and i.model_visible for i in self.fields):
            raise ValueError("L3 restricted")
        if any(i.model_visible and events._restricted(i.model_dump()) for i in self.fields):
            raise ValueError("restricted field")
        for item in self.stations:
            for name in (item.name, item.city):
                if not re.fullmatch(
                    r"[A-Za-z\u3400-\u9fff][A-Za-z0-9\u3400-\u9fff ·_-]{0,31}", name
                ) or re.search(r"\d{6,}|姓名|电话|联系|手机|地址|证件|个人", name):
                    raise ValueError("use only short, synthetic place names")
        if re.search(r"\d{10,}|[\w.+-]+@[\w-]+\.|https?://", serialize(self.model_dump()), re.I):
            raise ValueError("synthetic only")
        events._payload(model_export(self.model_dump()), hashed=False)
        if any(
            re.search(r"phone|email|birth|identity|手机|证件|身份证|姓名|生日", i.key + i.label, re.I)
            and i.model_visible
            for i in self.fields
        ):
            raise ValueError("restricted")
        return self


class Draft(Strict):
    base_version: int = Field(gt=0)
    config: Config
    note: str = Field(default="", max_length=300)


class Decision(Strict):
    approve: bool


class Demo(Strict):
    role: Role


def initial():
    return Config(
        fields=[
            Collection(
                key=k,
                label=l,
                required=i < 4,
                model_visible=i in (1, 2, 3),
                level="L2" if i in (0, 4) else "L1",
                retention_days=30,
            )
            for i, (k, l) in enumerate(
                [
                    ("age_band", "年龄区间"),
                    ("area", "意向区域"),
                    ("job_type", "岗位偏好"),
                    ("vehicle", "车辆情况"),
                    ("start_time", "到岗时段"),
                    ("experience", "相关经验"),
                    ("cert_status", "资质状态"),
                ]
            )
        ],
        nodes=[
            Node(key=k, label=l, enabled=True)
            for k, l in [
                ("consent", "授权确认"),
                ("age_gate", "年龄检查"),
                ("end_minor", "未成年终止"),
                ("collect", "意向收集"),
                ("booking", "预约站点"),
            ]
        ],
        policies=[
            Policy(
                city=c,
                version="v1",
                content="示例政策：以所选站点公布的面试时段为准，未成年人终止报名流程。",
            )
            for c in ("云川", "青屿", "霁岭")
        ],
        stations=analytics.STATIONS,
        capacity=analytics.DEFAULT_CAPACITY,
        accounts=[Account(id=a, role=r, enabled=True) for a, r in ROLES.items()],
    ).model_dump()


def serialize(data):
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"), sort_keys=True, allow_nan=False)


def stamp():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def sql(db, statement, *args):
    with closing(db.cursor()) as cur:
        if not isinstance(db, sqlite3.Connection):
            statement = statement.replace("?", "%s")
        cur.execute(statement, args)
        return cur.fetchall() if cur.description else []


def setup(db):
    sql(
        db,
        "CREATE TABLE IF NOT EXISTS versions(id INTEGER PRIMARY KEY, base_version INTEGER NOT NULL, status TEXT NOT NULL, author TEXT NOT NULL, reviewer TEXT, note TEXT NOT NULL, created_at TEXT NOT NULL, payload TEXT NOT NULL, changes TEXT NOT NULL)",
    )
    sql(
        db,
        "CREATE TABLE IF NOT EXISTS downloads(id TEXT PRIMARY KEY, actor TEXT, format TEXT, watermark TEXT, created_at TEXT, filters TEXT)",
    )
    if not sql(db, "SELECT id FROM versions LIMIT 1"):
        sql(
            db,
            "INSERT INTO versions VALUES (1,0,'published','system',NULL,?,?,?,?)",
            "合成基线",
            stamp(),
            serialize(initial()),
            "[]",
        )
    events.create_schema(db)
    db.commit()


def lock(db):
    if isinstance(db, sqlite3.Connection):
        sql(db, "BEGIN IMMEDIATE")
    else:
        sql(db, "SELECT id FROM versions WHERE id=1 FOR UPDATE")


def read_version(db, ident=None):
    query = "SELECT id,base_version,status,author,reviewer,note,created_at,payload,changes FROM versions "
    rows = (
        sql(db, query + "WHERE id=?", ident)
        if ident is not None
        else sql(db, query + "WHERE status='published' ORDER BY id DESC LIMIT 1")
    )
    if not rows:
        raise Problem(404, "missing", "未找到配置版本")
    i, b, s, a, r, n, t, c, d = rows[0]
    return dict(
        id=i,
        base_version=b,
        status=s,
        author=a,
        reviewer=r,
        note=n,
        created_at=t,
        config=json.loads(c),
        changes=json.loads(d),
    )


def view(db):
    current = read_version(db)
    return dict(
        version=current["id"],
        config=current["config"],
        history=[
            read_version(db, r[0]) for r in sql(db, "SELECT id FROM versions ORDER BY id DESC LIMIT 50")
        ],
    )


def diff(a, b):
    changed = []
    if a["capacity"] != b["capacity"]:
        changed.append(f"设计容量 {a['capacity']} → {b['capacity']}")
    for key, label in (
        ("fields", "采集字段"),
        ("nodes", "流程节点"),
        ("policies", "知识库"),
        ("stations", "站点"),
        ("accounts", "账号"),
    ):

        def records(config):
            return {
                str(row.get("id") or row.get("key") or row.get("city") + "/" + row["version"]): row
                for row in config[key]
            }

        old, new = records(a), records(b)
        if list(old) != list(new) and set(old) == set(new):
            changed.append(label + "顺序调整")
        for ident in sorted(set(old) | set(new)):
            if ident not in old or ident not in new:
                changed.append(f"{label} {ident} " + ("新增" if ident in new else "删除"))
            else:
                for col, x in old[ident].items():
                    y = new[ident][col]
                    if x != y:
                        values = f"{x} → {y}" if col != "content" else "正文变更"
                        changed.append(f"{label} {ident} · {col} {values}")
    return changed


def model_export(config):
    return dict(
        fields=[dict(x, deny_model=not x["model_visible"]) for x in config["fields"]],
        nodes=config["nodes"],
        policies=config["policies"],
    )


def create(db, actor, base, config, note):
    current = read_version(db)
    if base != current["id"]:
        raise Problem(409, "stale", "基线已变动，请刷新后再提交")
    changes = diff(current["config"], config)
    if not changes:
        raise Problem(409, "unchanged", "请先修改配置")
    ident = sql(db, "SELECT MAX(id) FROM versions")[0][0] + 1
    sql(
        db,
        "INSERT INTO versions VALUES (?,?, 'draft', ?,NULL,?,?,?,?)",
        ident,
        base,
        actor,
        note,
        stamp(),
        serialize(config),
        serialize(changes),
    )
    return {"id": ident, "status": "draft", "changes": changes}


def transition(db, actor, role, ident, action, approve=True):
    lock(db)
    item = read_version(db, ident)
    active = read_version(db)["id"]
    if action == "rollback":
        if role != "editor":
            raise Problem(403, "role", "仅起草员可发起回滚")
        if item["status"] != "published" or active == ident:
            raise Problem(409, "state", "仅能回滚已发布历史版本")
        return create(db, actor, active, item["config"], f"回滚至 v{ident}")
    if active != item["base_version"]:
        raise Problem(409, "stale", "基线已变动，请重新起草")
    if action == "review":
        if role != "reviewer" or item["author"] == actor:
            raise Problem(403, "review", "须由另一位复核员审核")
        if item["status"] != "draft":
            raise Problem(409, "state", "该版本不在待复核状态")
        status = "reviewed" if approve else "rejected"
        sql(db, "UPDATE versions SET reviewer=?,status=? WHERE id=?", actor, status, ident)
    else:
        if role not in ("reviewer", "editor"):
            raise Problem(403, "role", "没有发布权限")
        if item["status"] != "reviewed" or not item["reviewer"] or item["reviewer"] == item["author"]:
            raise Problem(409, "unapproved", "需要独立复核通过")
        status = "published"
        sql(db, "UPDATE versions SET status=? WHERE id=?", status, ident)
        events.enqueue(db, ident, model_export(item["config"]))
    return {"id": ident, "status": status}
