"""Deterministic synthetic recruitment events and aggregate-only analytics."""

from collections import Counter, defaultdict
from contextlib import closing
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone
from itertools import islice
from pathlib import Path
import random
import re
import sqlite3


START_DATE = date(2026, 11, 1)
END_DATE = date(2026, 11, 30)
LOCAL_TIME = timezone(timedelta(hours=8))
DEFAULT_CAPACITY = 18
CHANNELS = ("招聘平台", "短视频", "公众号", "内部推荐")
STATIONS = [
    {"id": "yc-bw", "name": "北湾站", "city": "云川", "open_quota": 96, "lat": 31.27, "lng": 121.42},
    {"id": "yc-qg", "name": "栖光站", "city": "云川", "open_quota": 130, "lat": 31.18, "lng": 121.61},
    {"id": "qy-qg", "name": "晴港站", "city": "青屿", "open_quota": 150, "lat": 30.29, "lng": 120.10},
    {"id": "qy-lx", "name": "岚汐站", "city": "青屿", "open_quota": 116, "lat": 30.18, "lng": 120.27},
    {"id": "jl-xd", "name": "星渡站", "city": "霁岭", "open_quota": 140, "lat": 29.60, "lng": 106.45},
    {"id": "jl-sh", "name": "松环站", "city": "霁岭", "open_quota": 85, "lat": 29.49, "lng": 106.61},
]
_KNOWLEDGE = ("岗位要求", "面试安排", "工作时段", "薪资说明", "入职材料", "站点路线", "试用期安排")
_FUNNEL = (
    ("进线", "lead"),
    ("AI接待", "ai_greeted"),
    ("报名完整", "registration_completed"),
    ("已预约", "appointment_booked"),
    ("已到面", "appointment_attended"),
    ("入职", "hired"),
)
_METRIC_KEYS = (
    "leads",
    "ai_rate",
    "completion_rate",
    "first_avg_ms",
    "first_p95_ms",
    "attendance_rate",
    "handoff_rate",
    "hires",
)
_FILTER_COLUMNS = {"channel": "channel", "city": "city", "station": "station"}
_DATE_FILTERS = {"start": ">=", "end": "<="}
_VERIFY_FILE = Path(__file__).parent.parent / "sql" / "verify.sql"
_VERIFY_HEADER = "-- BEGIN VERIFICATION QUERY\n"
_SQL_BIND = re.compile(r":'(channel|city|station|start|end)'")
_HOUR_MS = 3_600_000

_SCHEMA = (
    """
    CREATE TABLE IF NOT EXISTS analytics_events (
        event_id BIGINT PRIMARY KEY,
        conversation_id BIGINT NOT NULL,
        event_type TEXT NOT NULL CHECK (event_type IN (
            'lead', 'ai_greeted', 'registration_completed', 'appointment_booked',
            'appointment_attended', 'handoff', 'hired', 'conversation_closed',
            'quality_sampled', 'quality_violation', 'knowledge_gap'
        )),
        occurred_ms BIGINT NOT NULL CHECK (occurred_ms >= 0),
        lead_day TEXT NOT NULL CHECK (length(lead_day) = 10),
        channel TEXT NOT NULL,
        city TEXT NOT NULL,
        station TEXT NOT NULL,
        detail TEXT CHECK (
            (event_type = 'knowledge_gap' AND detail IS NOT NULL AND detail IN (
                '岗位要求', '面试安排', '工作时段', '薪资说明', '入职材料', '站点路线', '试用期安排'
            )) OR (event_type <> 'knowledge_gap' AND detail IS NULL)
        )
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS analytics_events_day_dims_idx
    ON analytics_events (lead_day, channel, city, station, conversation_id)
    """,
    """
    CREATE INDEX IF NOT EXISTS analytics_events_conversation_idx
    ON analytics_events (conversation_id, event_type)
    """,
)


def _placeholder(conn) -> str:
    return "?" if isinstance(conn, sqlite3.Connection) else "%s"


def create_schema(conn) -> None:
    """Create the aggregate source table and its indexes on a DB-API connection."""
    try:
        with closing(conn.cursor()) as cursor:
            for statement in _SCHEMA:
                cursor.execute(statement)
        conn.commit()
    except Exception:
        conn.rollback()
        raise


def _at_midnight(day: date) -> int:
    return int(datetime.combine(day, time(), LOCAL_TIME).timestamp()) * 1000


@dataclass(frozen=True)
class Distribution:
    channels: tuple[int, ...] = (36, 29, 23, 12)
    stations: tuple[int, ...] = (26, 20, 21, 17, 11, 9)
    hours: tuple[int, ...] = ()
    first_day: int = 1
    last_day: int = 30

    def __post_init__(self):
        groups = [(self.channels, len(CHANNELS)), (self.stations, len(STATIONS))]
        if self.hours != ():
            groups.append((self.hours, 22))
        for weights, size in groups:
            if (type(weights) is not tuple or len(weights) != size or not any(weights)
                    or any(type(x) is not int or not 0 <= x <= 10000 for x in weights)):
                raise ValueError(f"expected {size} nonnegative weights up to 10000 with a positive sum")
        if (type(self.first_day) is not int or type(self.last_day) is not int
                or not 1 <= self.first_day <= self.last_day <= END_DATE.day):
            raise ValueError("invalid day range in synthetic month")


def _synthetic_events(count: int, distribution: Distribution):
    rng = random.Random(1805)
    days = distribution.last_day - distribution.first_day + 1
    horizon = _at_midnight(END_DATE + timedelta(days=1))
    event_id = 0
    conversation_id = 0
    while event_id < count:
        conversation_id += 1
        site = rng.choices(STATIONS, weights=distribution.stations, k=1)[0]
        channel_index = rng.choices(range(len(CHANNELS)), weights=distribution.channels, k=1)[0]
        channel = CHANNELS[channel_index]
        day = START_DATE + timedelta(days=distribution.first_day - 1 + rng.randrange(days))
        if distribution.hours:
            hour = rng.choices(range(22), weights=distribution.hours, k=1)[0]
            start_minute = hour * 60 + rng.randrange(60)
        else:
            start_minute = rng.choice((9 * 60, 9 * 60, 10 * 60, 14 * 60, 18 * 60)) + rng.randrange(120)
        lead_at = _at_midnight(day) + start_minute * 60_000 + rng.randrange(60_000)
        close_at = lead_at + rng.randrange(12, 101) * 60_000
        events = [("lead", lead_at, None), ("conversation_closed", close_at, None)]
        accepted = rng.random() < (0.94, 0.87, 0.91, 0.83)[channel_index]
        if accepted:
            response_ms = rng.randrange(950, 4400) if rng.random() < 0.89 else rng.randrange(5000, 14_500)
            events.append(("ai_greeted", lead_at + response_ms, None))
            if rng.random() < (0.19, 0.27, 0.16, 0.21)[channel_index]:
                events.append(("handoff", lead_at + 8 * 60_000, None))
            if rng.random() < (0.74, 0.67, 0.71, 0.81)[channel_index]:
                events.append(("registration_completed", lead_at + 10 * 60_000, None))
                if rng.random() < (0.71, 0.62, 0.68, 0.76)[channel_index]:
                    book_at = lead_at + 11 * 60_000
                    events.append(("appointment_booked", book_at, None))
                    attend_at = book_at + rng.randrange(1, 4) * 24 * _HOUR_MS
                    if rng.random() < (0.75, 0.61, 0.68, 0.83)[channel_index] and attend_at < horizon:
                        events.append(("appointment_attended", attend_at, None))
                        if rng.random() < 0.55:
                            hire_at = attend_at + rng.randrange(1, 4) * 24 * _HOUR_MS
                            if hire_at < horizon:
                                events.append(("hired", hire_at, None))
        if rng.random() < 0.25:
            sampled_at = close_at + 2 * _HOUR_MS
            events.append(("quality_sampled", sampled_at, None))
            if rng.random() < 0.14:
                events.append(("quality_violation", sampled_at, None))
            if rng.random() < (0.24, 0.30, 0.21, 0.17)[channel_index]:
                for detail in rng.sample(_KNOWLEDGE, k=rng.choice((1, 1, 1, 2))):
                    events.append(("knowledge_gap", sampled_at, detail))
        for kind, occurred_ms, detail in sorted(events, key=lambda event: event[1]):
            event_id += 1
            yield (
                event_id,
                conversation_id,
                kind,
                occurred_ms,
                day.isoformat(),
                channel,
                site["city"],
                site["name"],
                detail,
            )


def seed(conn, count: int = 12000, distribution: Distribution = Distribution()) -> int:
    """Replace the synthetic data with at least count events, preserving whole conversations."""
    if type(count) is not int or count < 0:
        raise ValueError("count must be a nonnegative integer")
    placeholder = _placeholder(conn)
    row_sql = "(" + ", ".join([placeholder] * 9) + ")"
    insert = (
        "INSERT INTO analytics_events "
        "(event_id, conversation_id, event_type, occurred_ms, lead_day, channel, city, station, detail) VALUES "
    )
    try:
        with closing(conn.cursor()) as cursor:
            cursor.execute("DELETE FROM analytics_events")
            rows = _synthetic_events(count, distribution)
            inserted = 0
            while batch := list(islice(rows, 100)):
                sql = insert + ", ".join([row_sql] * len(batch))
                cursor.execute(sql, tuple(value for row in batch for value in row))
                inserted += len(batch)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return inserted


def _validated(filters: dict) -> dict:
    if type(filters) is not dict:
        raise ValueError("filters must be a dictionary")
    if any(
        type(name) is not str or name not in _FILTER_COLUMNS and name not in _DATE_FILTERS
        for name in filters
    ):
        raise ValueError("unknown filter")
    result = {}
    for name, value in filters.items():
        if value is None:
            continue
        if type(value) is not str or len(value) > 128:
            raise ValueError("filter values must be strings")
        if not value:
            continue
        if name in _DATE_FILTERS:
            try:
                if date.fromisoformat(value).isoformat() != value:
                    raise ValueError
            except ValueError:
                raise ValueError("dates must use YYYY-MM-DD") from None
        result[name] = value
    if "start" in result and "end" in result and result["start"] > result["end"]:
        raise ValueError("start must be on or before end")
    return result


@dataclass(slots=True)
class _Conversation:
    channel: str
    city: str
    station: str
    at: dict[str, int] = field(default_factory=dict)
    gaps: set[str] = field(default_factory=set)


def _conversations(conn, filters: dict) -> tuple[list[_Conversation], int]:
    marker = _placeholder(conn)
    clauses, params = [], []
    for key, value in filters.items():
        if key in _FILTER_COLUMNS:
            clause = f"{_FILTER_COLUMNS[key]} = {marker}"
        else:
            clause = f"lead_day {_DATE_FILTERS[key]} {marker}"
        clauses.append(clause)
        params.append(value)
    sql = "SELECT conversation_id, event_type, occurred_ms, channel, city, station, detail FROM analytics_events"
    if clauses:
        sql += " WHERE " + " AND ".join(clauses)
    grouped = {}
    event_count = 0
    with closing(conn.cursor()) as cursor:
        cursor.execute(sql, tuple(params))
        while batch := cursor.fetchmany(500):
            for identifier, kind, occurred_ms, channel, city, station, detail in batch:
                event_count += 1
                conversation = grouped.get(identifier)
                if conversation is None:
                    conversation = grouped[identifier] = _Conversation(channel, city, station)
                conversation.at[kind] = min(occurred_ms, conversation.at.get(kind, occurred_ms))
                if kind == "knowledge_gap" and detail in _KNOWLEDGE:
                    conversation.gaps.add(detail)
    return [item for item in grouped.values() if "lead" in item.at], event_count


def _two_places(numerator: int, denominator: int) -> float:
    if not denominator:
        return 0.0
    return ((200 * numerator + denominator) // (2 * denominator)) / 100.0


def _metrics(conversations: list[_Conversation]) -> dict:
    leads = len(conversations)
    tallies = Counter()
    latencies = []
    for item in conversations:
        at = item.at
        tallies["completed"] += "registration_completed" in at
        tallies["hired"] += "hired" in at
        if "appointment_booked" in at:
            tallies["booked"] += 1
            tallies["attended"] += "appointment_attended" in at
        if "ai_greeted" in at:
            tallies["ai"] += 1
            tallies["handoff"] += "handoff" in at
            if at["ai_greeted"] >= at["lead"]:
                latencies.append(at["ai_greeted"] - at["lead"])
    latencies.sort()
    responses = len(latencies)
    return {
        "leads": leads,
        "ai_rate": _two_places(100 * tallies["ai"], leads),
        "completion_rate": _two_places(100 * tallies["completed"], leads),
        "first_avg_ms": _two_places(sum(latencies), responses),
        "first_p95_ms": latencies[(95 * responses + 99) // 100 - 1] if responses else 0,
        "attendance_rate": _two_places(100 * tallies["attended"], tallies["booked"]),
        "handoff_rate": _two_places(100 * tallies["handoff"], tallies["ai"]),
        "hires": tallies["hired"],
    }


def _channels(conversations: list[_Conversation], filters: dict) -> list[dict]:
    counts = defaultdict(Counter)
    for item in conversations:
        row = counts[item.channel]
        row["leads"] += 1
        row["completed"] += "registration_completed" in item.at
        row["booked"] += "appointment_booked" in item.at
        row["attended"] += "appointment_attended" in item.at and "appointment_booked" in item.at
        row["hires"] += "hired" in item.at
    metrics = ("leads", "completed", "booked", "attended", "hires")
    return [
        {"name": name, **{key: counts[name][key] for key in metrics}}
        for name in CHANNELS
        if "channel" not in filters or name == filters["channel"]
    ]


def _station_quotas(stations) -> dict[tuple[str, str], int]:
    stations = STATIONS if stations is None else stations
    if type(stations) is not list:
        raise ValueError("stations must be a list")
    identifiers = set()
    quotas = {}
    for station in stations:
        if type(station) is not dict:
            raise ValueError("station configuration must use dictionaries")
        identifier, city, name = (station.get(key) for key in ("id", "city", "name"))
        if any(
            type(value) is not str or not value.strip() or len(value) > 128
            for value in (identifier, city, name)
        ):
            raise ValueError("stations require a nonempty id, city and name")
        quota = station.get("open_quota")
        key = (city, name)
        if type(quota) is not int or quota < 0 or identifier in identifiers or key in quotas:
            raise ValueError(
                "station quotas require nonnegative integers and unique ids and city/name pairs"
            )
        identifiers.add(identifier)
        quotas[key] = quota
    return quotas


def _station_rows(conversations: list[_Conversation], filters: dict, quotas: dict) -> list[dict]:
    booked = Counter((item.city, item.station) for item in conversations if "appointment_booked" in item.at)
    historic = {(item.city, item.station) for item in conversations}
    displayed = [*quotas, *sorted(historic.difference(quotas))]
    result = []
    for city, name in displayed:
        if ("city" in filters and city != filters["city"]) or (
            "station" in filters and name != filters["station"]
        ):
            continue
        key = (city, name)
        quota = quotas.get(key, 0)
        result.append(
            {
                "name": name,
                "city": city,
                "quota": quota,
                "booked": booked[key],
                "gap": max(0, quota - booked[key]),
            }
        )
    return result


def _options(conn, quotas: dict) -> dict:
    with closing(conn.cursor()) as cursor:
        cursor.execute(
            "SELECT DISTINCT city, station FROM analytics_events WHERE event_type = 'lead' ORDER BY city, station"
        )
        historic = cursor.fetchall()
    city_names = [*quotas, *historic]
    return {
        "channels": list(CHANNELS),
        "cities": list(dict.fromkeys(city for city, _ in city_names)),
        "stations": list(dict.fromkeys(name for _, name in city_names)),
        "start": START_DATE.isoformat(),
        "end": END_DATE.isoformat(),
    }


def _concurrency(conversations: list[_Conversation], filters: dict, capacity: int) -> list[dict]:
    start = max(START_DATE, date.fromisoformat(filters["start"])) if "start" in filters else START_DATE
    end = min(END_DATE, date.fromisoformat(filters["end"])) if "end" in filters else END_DATE
    if start > end:
        return []
    changes = Counter()
    for item in conversations:
        opened = item.at["lead"]
        closed = item.at.get("conversation_closed")
        if closed is not None and closed > opened:
            changes[opened] += 1
            changes[closed] -= 1
    ordered = sorted(changes.items())
    index, active = 0, 0
    result = []
    for hour in range(_at_midnight(start), _at_midnight(end + timedelta(days=1)), _HOUR_MS):
        while index < len(ordered) and ordered[index][0] <= hour:
            active += ordered[index][1]
            index += 1
        peak = active
        while index < len(ordered) and ordered[index][0] < hour + _HOUR_MS:
            active += ordered[index][1]
            peak = max(peak, active)
            index += 1
        stamp = datetime.fromtimestamp(hour // 1000, LOCAL_TIME).isoformat(timespec="minutes")
        result.append({"time": stamp, "active": peak, "capacity": capacity})
    return result


def _quality(conversations: list[_Conversation]) -> dict:
    sampled = violations = 0
    gaps = Counter()
    for item in conversations:
        if "quality_sampled" in item.at:
            sampled += 1
            violations += "quality_violation" in item.at
            gaps.update(item.gaps)
    top = sorted(gaps.items(), key=lambda entry: (-entry[1], entry[0]))[:5]
    return {
        "sampled": sampled,
        "violations": violations,
        "gaps": [{"name": name, "count": count} for name, count in top],
    }


def dashboard(conn, filters: dict, stations=None, capacity=None) -> dict:
    """Return aggregate-only analytics for the same channel, city, site and lead-date cohort."""
    filters = _validated(filters)
    if capacity is None:
        capacity = DEFAULT_CAPACITY
    if type(capacity) is not int or capacity < 0:
        raise ValueError("capacity must be a nonnegative integer")
    quotas = _station_quotas(stations)
    conversations, event_count = _conversations(conn, filters)
    return {
        "kpi": _metrics(conversations),
        "funnel": [
            {"name": label, "value": sum(kind in item.at for item in conversations)}
            for label, kind in _FUNNEL
        ],
        "channels": _channels(conversations, filters),
        "stations": _station_rows(conversations, filters, quotas),
        "concurrency": _concurrency(conversations, filters, capacity),
        "quality": _quality(conversations),
        "options": _options(conn, quotas),
        "event_count": event_count,
    }


def verify(conn, filters: dict) -> dict:
    """Run the standalone SQL check with the same filters bound as parameters."""
    filters = _validated(filters)
    _, divider, sql = _VERIFY_FILE.read_text(encoding="utf-8").partition(_VERIFY_HEADER)
    if not divider:
        raise RuntimeError("verification SQL query marker is missing")
    params = tuple(filters.get(name, "") for name in _SQL_BIND.findall(sql))
    sql = _SQL_BIND.sub(_placeholder(conn), sql)
    with closing(conn.cursor()) as cursor:
        cursor.execute(sql, params)
        row = cursor.fetchone()
    count_keys = {"leads", "first_p95_ms", "hires"}
    return {key: int(value) if key in count_keys else float(value) for key, value in zip(_METRIC_KEYS, row)}
