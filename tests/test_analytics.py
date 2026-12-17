from copy import deepcopy
from datetime import date, datetime, time
import sqlite3
import unittest

from app.analytics import (
    CHANNELS,
    DEFAULT_CAPACITY,
    END_DATE,
    LOCAL_TIME,
    STATIONS,
    START_DATE,
    create_schema,
    dashboard,
    seed,
    verify,
)


def _timestamp(day, hour=0, minute=0):
    return int(datetime.combine(day, time(hour, minute), LOCAL_TIME).timestamp()) * 1000


class SyntheticAnalyticsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = sqlite3.connect(":memory:")
        create_schema(cls.db)
        cls.seed_count = seed(cls.db)

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def test_seed_events_exist_in_configured_range_without_person_records(self):
        self.assertGreaterEqual(self.seed_count, 12000)
        count, earliest, latest, first_ms, last_ms = self.db.execute(
            "SELECT COUNT(*), MIN(lead_day), MAX(lead_day), MIN(occurred_ms), MAX(occurred_ms) FROM analytics_events"
        ).fetchone()
        self.assertEqual(count, self.seed_count)
        self.assertEqual((earliest, latest), (START_DATE.isoformat(), END_DATE.isoformat()))
        self.assertGreaterEqual(first_ms, _timestamp(START_DATE))
        self.assertLess(last_ms, _timestamp(date(2026, 12, 1)))
        have_columns = {item[1] for item in self.db.execute("PRAGMA table_info(analytics_events)")}
        self.assertEqual(
            have_columns,
            {
                "event_id",
                "conversation_id",
                "event_type",
                "occurred_ms",
                "lead_day",
                "channel",
                "city",
                "station",
                "detail",
            },
        )

    def test_dashboard_contract_and_module_totals(self):
        data = dashboard(self.db, {})
        self.assertEqual(
            set(data),
            {"kpi", "funnel", "channels", "stations", "concurrency", "quality", "options", "event_count"},
        )
        self.assertEqual(data["event_count"], self.seed_count)
        self.assertEqual(data["kpi"], verify(self.db, {}))
        self.assertEqual(data["funnel"][0]["value"], data["kpi"]["leads"])
        self.assertEqual(data["funnel"][-1]["value"], data["kpi"]["hires"])
        self.assertEqual(sum(item["leads"] for item in data["channels"]), data["kpi"]["leads"])
        self.assertEqual(
            sum(item["booked"] for item in data["stations"]),
            sum(item["booked"] for item in data["channels"]),
        )
        self.assertTrue(any(item["gap"] > 0 for item in data["stations"]))
        self.assertTrue(any(item["gap"] == 0 for item in data["stations"]))
        self.assertEqual(len(data["concurrency"]), 720)
        self.assertTrue(all(item["capacity"] == DEFAULT_CAPACITY for item in data["concurrency"]))
        self.assertTrue(any(item["active"] > DEFAULT_CAPACITY for item in data["concurrency"]))
        self.assertGreater(data["quality"]["sampled"], data["quality"]["violations"])
        self.assertLessEqual(len(data["quality"]["gaps"]), 5)
        self.assertEqual(
            data["quality"]["gaps"],
            sorted(data["quality"]["gaps"], key=lambda item: (-item["count"], item["name"])),
        )

    def test_multiple_filters_reconcile_and_control_each_module(self):
        choices = (
            {"channel": CHANNELS[1]},
            {"city": STATIONS[0]["city"]},
            {"station": STATIONS[0]["name"]},
            {"start": "2026-11-09", "end": "2026-11-09"},
            {"start": "2026-11-29"},
            {"end": "2026-11-02"},
            {
                "channel": CHANNELS[0],
                "city": STATIONS[2]["city"],
                "station": STATIONS[2]["name"],
                "start": "2026-11-12",
                "end": "2026-11-21",
            },
        )
        for filters in choices:
            with self.subTest(filters=filters):
                data = dashboard(self.db, filters)
                self.assertEqual(data["kpi"], verify(self.db, filters))
                self.assertGreater(data["event_count"], 0)
                self.assertLess(data["event_count"], self.seed_count)
                self.assertLessEqual(data["quality"]["sampled"], data["kpi"]["leads"])
                if "channel" in filters:
                    self.assertEqual([row["name"] for row in data["channels"]], [filters["channel"]])
                    self.assertEqual(data["channels"][0]["leads"], data["kpi"]["leads"])
                if "city" in filters:
                    self.assertTrue(all(row["city"] == filters["city"] for row in data["stations"]))
                if "station" in filters:
                    self.assertEqual([row["name"] for row in data["stations"]], [filters["station"]])
                if "start" in filters:
                    self.assertTrue(data["concurrency"][0]["time"].startswith(filters["start"]))
                if "end" in filters:
                    self.assertTrue(data["concurrency"][-1]["time"].startswith(filters["end"]))

    def test_empty_and_conflicting_slices(self):
        choices = (
            {"channel": "' OR '1' = '1"},
            {"city": STATIONS[0]["city"], "station": STATIONS[2]["name"]},
            {"start": "2026-12-01", "end": "9999-12-31"},
        )
        for filters in choices:
            with self.subTest(filters=filters):
                data = dashboard(self.db, filters)
                self.assertEqual(data["event_count"], 0)
                self.assertTrue(all(value == 0 for value in data["kpi"].values()))
                self.assertEqual(data["kpi"], verify(self.db, filters))
                self.assertEqual(data["quality"], {"sampled": 0, "violations": 0, "gaps": []})
                self.assertTrue(all(item["active"] == 0 for item in data["concurrency"]))

    def test_bad_dates_filters_and_design_configuration(self):
        for filters in (
            {"start": "20261106"},
            {"start": "2026-11-31"},
            {"start": "2026-11-02", "end": "2026-11-01"},
            {"city": ["example"]},
            {"location": STATIONS[0]["name"]},
        ):
            for query in (dashboard, verify):
                with self.subTest(filters=filters, query=query.__name__), self.assertRaises(ValueError):
                    query(self.db, filters)
        self.assertEqual(verify(self.db, {"channel": "", "city": None}), verify(self.db, {}))
        with self.assertRaises(ValueError):
            dashboard(self.db, {}, capacity=True)
        with self.assertRaises(ValueError):
            dashboard(self.db, {}, stations=[{"id": STATIONS[0]["id"], "open_quota": -1}])

    def test_station_quota_and_capacity_overrides_bind_only_to_design_values(self):
        station = deepcopy(STATIONS[0])
        station["open_quota"] = 999
        filters = {"station": station["name"], "start": "2026-11-01", "end": "2026-11-02"}
        original = dashboard(self.db, filters)
        override = dashboard(self.db, filters, stations=[station], capacity=21)
        self.assertEqual(override["kpi"], original["kpi"])
        self.assertEqual(override["stations"][0]["booked"], original["stations"][0]["booked"])
        self.assertEqual(override["stations"][0]["quota"], 999)
        self.assertEqual(override["stations"][0]["gap"], 999 - original["stations"][0]["booked"])
        self.assertEqual(
            [row["active"] for row in override["concurrency"]],
            [row["active"] for row in original["concurrency"]],
        )
        self.assertTrue(all(row["capacity"] == 21 for row in override["concurrency"]))

    def test_added_station_is_selectable_and_deleted_station_retains_history(self):
        existing, *others = deepcopy(STATIONS)
        new_station = {
            "id": "yl-ty",
            "name": "途榆站",
            "city": "远澜",
            "open_quota": 17,
            "lat": 29.58,
            "lng": 106.54,
        }
        settings = [*others, new_station]
        before = dashboard(self.db, {})
        after = dashboard(self.db, {}, stations=settings)
        self.assertEqual(after["kpi"], before["kpi"])
        stations = {row["name"]: row for row in after["stations"]}
        historic = next(row for row in before["stations"] if row["name"] == existing["name"])
        self.assertGreater(historic["booked"], 0)
        self.assertEqual(stations[existing["name"]], {**historic, "quota": 0, "gap": 0})
        self.assertEqual(
            stations[new_station["name"]],
            {
                "name": new_station["name"],
                "city": new_station["city"],
                "quota": 17,
                "booked": 0,
                "gap": 17,
            },
        )
        self.assertIn(new_station["city"], after["options"]["cities"])
        self.assertIn(new_station["name"], after["options"]["stations"])
        self.assertIn(existing["name"], after["options"]["stations"])
        only_new = dashboard(self.db, {"station": new_station["name"]}, stations=settings)
        self.assertEqual(only_new["event_count"], 0)
        self.assertEqual(only_new["stations"], [stations[new_station["name"]]])
        only_historic = dashboard(self.db, {"station": existing["name"]}, stations=settings)
        self.assertEqual(only_historic["stations"], [stations[existing["name"]]])
        self.assertEqual(only_historic["kpi"], verify(self.db, {"station": existing["name"]}))

    def test_same_station_name_across_cities_does_not_share_appointments(self):
        existing = STATIONS[0]
        aliases = deepcopy(STATIONS)
        aliases.append({**existing, "id": "unused-example-alias", "city": "远澜"})
        data = dashboard(self.db, {"station": existing["name"]}, stations=aliases)
        by_city = {row["city"]: row for row in data["stations"]}
        self.assertGreater(by_city[existing["city"]]["booked"], 0)
        self.assertEqual(by_city["远澜"]["booked"], 0)


class IndependentAnalyticsFixtures(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        create_schema(self.db)
        create_schema(self.db)
        self.event_id = 0
        self.day = date(2026, 11, 7)
        self.site = STATIONS[0]

    def add(self, conversation, kind, timestamp, channel=CHANNELS[0], detail=None):
        self.event_id += 1
        self.db.execute(
            "INSERT INTO analytics_events VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                self.event_id,
                conversation,
                kind,
                timestamp,
                self.day.isoformat(),
                channel,
                self.site["city"],
                self.site["name"],
                detail,
            ),
        )

    def test_denominators_and_rounding_are_independently_known(self):
        start = _timestamp(self.day)
        for index in range(32):
            self.add(index, "lead", start)
        for kind, offset in (
            ("lead", 10),
            ("ai_greeted", 50),
            ("ai_greeted", 60),
            ("handoff", 100),
            ("registration_completed", 101),
            ("appointment_booked", 102),
            ("appointment_attended", 103),
            ("hired", 104),
        ):
            self.add(0, kind, start + offset)
        self.add(1, "appointment_attended", start + 103)
        self.add(2, "handoff", start + 105)
        self.add(999, "hired", start + 101)
        expected = {
            "leads": 32,
            "ai_rate": 3.13,
            "completion_rate": 3.13,
            "first_avg_ms": 50.0,
            "first_p95_ms": 50,
            "attendance_rate": 100.0,
            "handoff_rate": 100.0,
            "hires": 1,
        }
        filters = {"start": self.day.isoformat(), "end": self.day.isoformat()}
        self.assertEqual(dashboard(self.db, filters)["kpi"], expected)
        self.assertEqual(verify(self.db, filters), expected)

    def test_nearest_rank_can_differ_from_max(self):
        start = _timestamp(self.day)
        for index in range(1, 21):
            self.add(index, "lead", start)
            self.add(index, "ai_greeted", start + 100 * index)
        kpi = verify(self.db, {})
        self.assertEqual((kpi["first_p95_ms"], kpi["first_avg_ms"]), (1900, 1050.0))
        self.assertEqual(kpi, dashboard(self.db, {})["kpi"])

    def test_concurrency_peaks_use_half_open_intervals_and_dimensional_filter(self):
        starts = ((1, 10, 20, CHANNELS[0]), (2, 20, 30, CHANNELS[0]), (3, 15, 25, CHANNELS[1]))
        for identifier, opening, closing, channel in starts:
            self.add(identifier, "lead", _timestamp(self.day, 12, opening), channel)
            self.add(identifier, "conversation_closed", _timestamp(self.day, 12, closing), channel)
        filters = {"start": self.day.isoformat(), "end": self.day.isoformat()}
        full = dashboard(self.db, filters)["concurrency"]
        filtered = dashboard(self.db, {**filters, "channel": CHANNELS[0]})["concurrency"]
        self.assertEqual(full[12]["active"], 2)
        self.assertEqual(filtered[12]["active"], 1)
        self.assertEqual(full[11]["active"], 0)
        self.assertEqual(full[13]["active"], 0)

    def test_quality_counts_distinct_sampled_conversations_and_known_gaps(self):
        start = _timestamp(self.day)
        for identifier in (1, 2, 3):
            self.add(identifier, "lead", start)
        for kind, detail in (
            ("quality_sampled", None),
            ("quality_sampled", None),
            ("quality_violation", None),
            ("quality_violation", None),
            ("knowledge_gap", "面试安排"),
            ("knowledge_gap", "面试安排"),
        ):
            self.add(1, kind, start, detail=detail)
        with self.assertRaises(sqlite3.IntegrityError):
            self.add(1, "knowledge_gap", start, detail="unrecognized detail")
        self.add(2, "quality_sampled", start)
        self.add(2, "knowledge_gap", start, detail="面试安排")
        self.add(3, "knowledge_gap", start, detail="入职材料")
        self.assertEqual(
            dashboard(self.db, {})["quality"],
            {
                "sampled": 2,
                "violations": 1,
                "gaps": [{"name": "面试安排", "count": 2}],
            },
        )

    def test_reseed_replaces_records_deterministically(self):
        count = seed(self.db, 40)
        initial = dashboard(self.db, {})
        self.assertEqual(seed(self.db, 40), count)
        self.assertEqual(dashboard(self.db, {}), initial)
        self.assertEqual(seed(self.db, 0), 0)
        self.assertEqual(dashboard(self.db, {})["event_count"], 0)

    def test_format_style_adapter_uses_bound_values(self):
        statements = []

        class FormatCursor:
            def __init__(self, cursor):
                self.cursor = cursor

            def __getattr__(self, name):
                return getattr(self.cursor, name)

            def execute(self, statement, params=()):
                statements.append((statement, params))
                return self.cursor.execute(statement.replace("%s", "?"), params)

        class FormatConnection:
            def __init__(self, connection):
                self.connection = connection

            def __getattr__(self, name):
                return getattr(self.connection, name)

            def cursor(self):
                return FormatCursor(self.connection.cursor())

        conn = FormatConnection(self.db)
        self.assertGreaterEqual(seed(conn, 25), 25)
        filters = {"channel": CHANNELS[0], "start": "2026-11-01", "end": "2026-11-18"}
        self.assertEqual(dashboard(conn, filters)["kpi"], verify(conn, filters))
        verify_statement, params = statements[-1]
        self.assertEqual(verify_statement.count("%s"), 5)
        self.assertEqual(params, (CHANNELS[0], "", "", "2026-11-01", "2026-11-18"))


if __name__ == "__main__":
    unittest.main()
