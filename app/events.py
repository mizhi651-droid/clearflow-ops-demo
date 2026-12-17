"""Transactional configuration notifications delivered only to the local demo receiver."""

from contextlib import closing
from datetime import datetime, timezone
import hashlib
import hmac
import json
import re
import sqlite3
import time
import unicodedata


MAX_ATTEMPTS = 4
_RETRY_DELAYS_MS = (5_000, 15_000, 45_000)
_EVENT_TYPE = "config.published"
_MAX_VERSION = 2**63 - 1
_MAX_BODY = 128 * 1024
_RECENT_LIMIT = 50
_IDENTIFIER = re.compile(r"[A-Za-z][A-Za-z0-9_-]{0,63}\Z")
_SIGNATURE = re.compile(r"sha256=[0-9a-f]{64}\Z")
_DIGEST = re.compile(r"[0-9a-f]{64}\Z")
_PRIVATE_LABEL = re.compile(
    r"[\w.+-]+@[\w.-]+\.[\w-]+|(?:https?|file)://|(?<!\d)\d{10,19}(?!\d)", re.IGNORECASE
)
_RESTRICTED_FIELD = re.compile(
    r"phone|mobile|telephone|email|idcard|nationalid|passport|birth|contact|religion|medical|health|"
    r"address|realname|fullname|password|token|identitynumber|"
    r"手机|电话|联系方式|邮箱|身份证|证件号|护照|年龄|出生|住址|家庭地址|姓名|真实姓名|健康|病历|密码|令牌",
    re.IGNORECASE,
)
_RESTRICTED_LEVELS = {"l3", "restricted", "private", "sensitive", "high", "敏感", "高敏"}
_ERRORS = {
    "invalid_signature",
    "invalid_payload",
    "age_gate_missing",
    "restricted_field_visible",
    "receipt_conflict",
    "receiver_unavailable",
}

_SCHEMA = (
    """
    CREATE TABLE IF NOT EXISTS config_notification_outbox (
        event_id TEXT PRIMARY KEY,
        version BIGINT NOT NULL UNIQUE,
        body TEXT NOT NULL,
        status TEXT NOT NULL CHECK (status IN ('pending', 'retry', 'sent', 'failed')),
        attempts INTEGER NOT NULL CHECK (attempts >= 0),
        created_ms BIGINT NOT NULL,
        next_attempt_ms BIGINT,
        last_attempt_ms BIGINT,
        sent_ms BIGINT,
        error_code TEXT
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS config_notification_due_idx
    ON config_notification_outbox (status, next_attempt_ms, version)
    """,
    """
    CREATE TABLE IF NOT EXISTS config_notification_receipts (
        event_id TEXT PRIMARY KEY,
        payload_sha256 TEXT NOT NULL,
        received_ms BIGINT NOT NULL
    )
    """,
)


class _Rejected(Exception):
    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


def _now_ms() -> int:
    return time.time_ns() // 1_000_000


def _statement(conn, sql: str) -> str:
    return sql if isinstance(conn, sqlite3.Connection) else sql.replace("?", "%s")


def create_schema(conn) -> None:
    """Create the outbox and local receipt tables in the caller's transaction."""
    with closing(conn.cursor()) as cursor:
        for statement in _SCHEMA:
            cursor.execute(statement)


def _valid_version(version: int) -> bool:
    return type(version) is int and 0 <= version <= _MAX_VERSION


def _event_id(version: int) -> str:
    return f"config-published-{version}"


def _text(value, limit: int) -> str:
    if (
        type(value) is not str
        or not value.strip()
        or len(value) > limit
        or any(unicodedata.category(char) in {"Cc", "Cf", "Cs"} for char in value)
        or _PRIVATE_LABEL.search(unicodedata.normalize("NFKC", value))
    ):
        raise ValueError("notification metadata must be bounded text without identifiers or links")
    return value


def _item_list(source: dict, name: str, limit: int) -> list[dict]:
    value = source.get(name)
    if type(value) is not list or len(value) > limit or any(type(item) is not dict for item in value):
        raise ValueError(f"invalid notification {name} array")
    return value


def _labeled(items: list[dict]) -> list[dict]:
    seen = set()
    result = []
    for item in items:
        key = item.get("key")
        if type(key) is not str or not _IDENTIFIER.fullmatch(key) or key in seen:
            raise ValueError("invalid or duplicate notification item key")
        seen.add(key)
        result.append({"key": key, "label": _text(item.get("label"), 100)})
    return result


def _fields(config: dict) -> list[dict]:
    items = _item_list(config, "fields", 128)
    result = _labeled(items)
    toggles = ("model_visible", "required", "deny_model")
    for item, output in zip(items, result):
        if any(type(item.get(flag)) is not bool for flag in toggles):
            raise ValueError("field flags must be Booleans")
        days = item.get("retention_days")
        if type(days) is not int or not 0 <= days <= _MAX_VERSION:
            raise ValueError("field retention must be a nonnegative integer")
        output.update({flag: item[flag] for flag in toggles})
        output["level"] = _text(item.get("level"), 32)
        output["retention_days"] = days
    return result


def _nodes(config: dict) -> list[dict]:
    items = _item_list(config, "nodes", 128)
    result = _labeled(items)
    for item, output in zip(items, result):
        if type(item.get("enabled")) is not bool:
            raise ValueError("node enabled flags must be Booleans")
        output["enabled"] = item["enabled"]
    return result


def _policies(config: dict, *, hashed: bool) -> list[dict]:
    items = _item_list(config, "policies", 64)
    result = []
    for item in items:
        city = _text(item.get("city"), 80)
        version = _text(item.get("version"), 64)
        if hashed:
            digest = item.get("content_sha256")
            if type(digest) is not str or not _DIGEST.fullmatch(digest):
                raise ValueError("policy hash must be SHA-256 hex")
        else:
            content = item.get("content")
            if type(content) is not str or len(content) > _MAX_BODY:
                raise ValueError("invalid policy content length")
            try:
                content_bytes = content.encode("utf-8")
            except UnicodeError:
                raise ValueError("invalid policy content encoding") from None
            if len(content_bytes) > _MAX_BODY:
                raise ValueError("invalid policy content length")
            digest = hashlib.sha256(content_bytes).hexdigest()
        result.append({"city": city, "version": version, "content_sha256": digest})
    return result


def _payload(config: dict, *, hashed: bool = False) -> dict:
    if type(config) is not dict:
        raise ValueError("configuration must be a dictionary")
    return {
        "fields": _fields(config),
        "nodes": _nodes(config),
        "policies": _policies(config, hashed=hashed),
    }


def _wire(value: dict) -> bytes:
    encoded = json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode("utf-8")
    if len(encoded) > _MAX_BODY:
        raise ValueError("notification exceeds its byte limit")
    return encoded


def enqueue(conn, version: int, config: dict) -> str:
    """Queue one effective-version event in the same transaction as publication."""
    if not _valid_version(version):
        raise ValueError("version must be a nonnegative integer")
    identifier = _event_id(version)
    body = _wire(
        {"event_id": identifier, "type": _EVENT_TYPE, "version": version, "payload": _payload(config)}
    ).decode("utf-8")
    now = _now_ms()
    with closing(conn.cursor()) as cursor:
        cursor.execute(
            _statement(
                conn,
                """
            INSERT INTO config_notification_outbox (event_id, version, body, status, attempts, created_ms, next_attempt_ms)
            VALUES (?, ?, ?, 'pending', 0, ?, ?)
            ON CONFLICT (event_id) DO NOTHING
        """,
            ),
            (identifier, version, body, now, now),
        )
        cursor.execute(
            _statement(conn, "SELECT body FROM config_notification_outbox WHERE event_id = ?"),
            (identifier,),
        )
        stored = cursor.fetchone()
        if stored is None or stored[0] != body:
            raise ValueError("notification version already has a different payload")
    return identifier


def _key(key: bytes) -> None:
    if type(key) is not bytes or not key:
        raise ValueError("notification signing key must be nonempty bytes")


def _sign(key: bytes, body: bytes) -> str:
    return "sha256=" + hmac.new(key, body, hashlib.sha256).hexdigest()


def _restricted(field: dict) -> bool:
    compact_key = re.sub(r"[^a-z0-9]", "", field["key"].casefold())
    return (
        field["level"].casefold() in _RESTRICTED_LEVELS
        or compact_key == "age"
        or _RESTRICTED_FIELD.search(compact_key) is not None
        or _RESTRICTED_FIELD.search(unicodedata.normalize("NFKC", field["label"])) is not None
    )


def _verified_envelope(key: bytes, body: bytes, signature: str) -> dict:
    if type(body) is not bytes or len(body) > _MAX_BODY:
        raise _Rejected("invalid_payload")
    if (
        type(signature) is not str
        or not _SIGNATURE.fullmatch(signature)
        or not hmac.compare_digest(_sign(key, body), signature)
    ):
        raise _Rejected("invalid_signature")
    try:
        value = json.loads(body)
        if type(value) is not dict or value.keys() != {"event_id", "type", "version", "payload"}:
            raise ValueError
        version = value["version"]
        if (
            not _valid_version(version)
            or value["type"] != _EVENT_TYPE
            or value["event_id"] != _event_id(version)
        ):
            raise ValueError
        if _wire(value) != body or _payload(value["payload"], hashed=True) != value["payload"]:
            raise ValueError
    except (TypeError, ValueError, RecursionError):
        raise _Rejected("invalid_payload") from None
    payload = value["payload"]
    if not any(node["key"] == "end_minor" and node["enabled"] for node in payload["nodes"]):
        raise _Rejected("age_gate_missing")
    for field in payload["fields"]:
        if (field["deny_model"] and field["model_visible"]) or (
            _restricted(field) and not field["deny_model"]
        ):
            raise _Rejected("restricted_field_visible")
    return value


def _receive(conn, key: bytes, body: bytes, signature: str, now: int) -> bool:
    """Return True for a verified duplicate and persist no payload in the mock receipt."""
    value = _verified_envelope(key, body, signature)
    identifier = value["event_id"]
    digest = hashlib.sha256(body).hexdigest()
    with closing(conn.cursor()) as cursor:
        cursor.execute(
            _statement(
                conn,
                """
            INSERT INTO config_notification_receipts (event_id, payload_sha256, received_ms)
            VALUES (?, ?, ?) ON CONFLICT (event_id) DO NOTHING
        """,
            ),
            (identifier, digest, now),
        )
        if cursor.rowcount == 1:
            return False
        cursor.execute(
            _statement(conn, "SELECT payload_sha256 FROM config_notification_receipts WHERE event_id = ?"),
            (identifier,),
        )
        stored = cursor.fetchone()
        if stored is None or stored[0] != digest:
            raise _Rejected("receipt_conflict")
    return True


def _deliver(conn, cursor, key: bytes, body: str, now: int) -> tuple[bool, str | None]:
    cursor.execute("SAVEPOINT config_notification_delivery")
    duplicate, error = False, None
    try:
        data = body.encode("utf-8")
        duplicate = _receive(conn, key, data, _sign(key, data), now)
    except _Rejected as exc:
        cursor.execute("ROLLBACK TO SAVEPOINT config_notification_delivery")
        error = exc.code
    except OSError:
        cursor.execute("ROLLBACK TO SAVEPOINT config_notification_delivery")
        error = "receiver_unavailable"
    except Exception:
        cursor.execute("ROLLBACK TO SAVEPOINT config_notification_delivery")
        raise
    finally:
        cursor.execute("RELEASE SAVEPOINT config_notification_delivery")
    return duplicate, error


def dispatch(conn, key: bytes) -> dict:
    """Attempt all due events once and leave transaction completion to the caller."""
    _key(key)
    now = _now_ms()
    counts = {"attempted": 0, "sent": 0, "retried": 0, "failed": 0, "duplicates": 0}
    with closing(conn.cursor()) as cursor:
        cursor.execute(
            _statement(
                conn,
                """
            SELECT event_id, body, attempts FROM config_notification_outbox
            WHERE status IN ('pending', 'retry') AND next_attempt_ms <= ?
            ORDER BY version
        """,
            ),
            (now,),
        )
        for identifier, body, attempts in cursor.fetchall():
            cursor.execute(
                _statement(
                    conn,
                    """
                UPDATE config_notification_outbox SET attempts = attempts + 1, last_attempt_ms = ?
                WHERE event_id = ? AND attempts = ? AND status IN ('pending', 'retry') AND next_attempt_ms <= ?
            """,
                ),
                (now, identifier, attempts, now),
            )
            if cursor.rowcount != 1:
                continue
            counts["attempted"] += 1
            duplicate, error = _deliver(conn, cursor, key, body, now)
            next_attempt = sent_at = None
            if error is None:
                status = "sent"
                sent_at = now
                counts["sent"] += 1
                counts["duplicates"] += int(duplicate)
            elif error == "receiver_unavailable" and attempts + 1 < MAX_ATTEMPTS:
                status = "retry"
                next_attempt = now + _RETRY_DELAYS_MS[attempts]
                counts["retried"] += 1
            else:
                status = "failed"
                counts["failed"] += 1
            cursor.execute(
                _statement(
                    conn,
                    """
                UPDATE config_notification_outbox
                SET status = ?, next_attempt_ms = ?, sent_ms = ?, error_code = ?
                WHERE event_id = ?
            """,
                ),
                (status, next_attempt, sent_at, error, identifier),
            )
    return counts


def _date(milliseconds: int | None) -> str | None:
    if milliseconds is None:
        return None
    return datetime.fromtimestamp(milliseconds / 1_000, timezone.utc).isoformat(timespec="milliseconds")


def recent(conn) -> list[dict]:
    """Return bounded status metadata with no payload, digest, signature or key."""
    with closing(conn.cursor()) as cursor:
        cursor.execute(
            _statement(
                conn,
                """
            SELECT version, status, attempts, created_ms, next_attempt_ms, last_attempt_ms, sent_ms, error_code
            FROM config_notification_outbox ORDER BY version DESC LIMIT ?
        """,
            ),
            (_RECENT_LIMIT,),
        )
        rows = cursor.fetchall()
    return [
        {
            "event_id": _event_id(version),
            "version": version,
            "status": status,
            "attempts": attempts,
            "created_at": _date(created),
            "next_attempt_at": _date(next_attempt),
            "last_attempt_at": _date(last_attempt),
            "sent_at": _date(sent),
            "error_code": error if error in _ERRORS else None,
        }
        for version, status, attempts, created, next_attempt, last_attempt, sent, error in rows
    ]
