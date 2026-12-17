import sqlite3
import unittest
from contextlib import closing
from datetime import datetime
from app.analytics import LOCAL_TIME, Distribution, create_schema, dashboard, seed, verify
from generate_events import hours, parse


class CustomCohort(unittest.TestCase):
    def test_single_site_evening(self):
        n, dist = parse("--count 10000 --channels 0,1,0,0 --stations 0,0,1,0,0,0 "
                        "--first-day 10 --last-day 10 --hours 18:1".split())
        with closing(sqlite3.connect(":memory:")) as conn:
            create_schema(conn)
            self.assertGreaterEqual(seed(conn, n, dist), n)
            dimensions = conn.execute("SELECT DISTINCT channel, station, lead_day FROM analytics_events")
            self.assertEqual(dimensions.fetchall(), [("短视频", "晴港站", "2026-11-10")])
            leads = conn.execute("SELECT occurred_ms FROM analytics_events WHERE event_type='lead'")
            self.assertEqual({datetime.fromtimestamp(t / 1000, LOCAL_TIME).hour for t, in leads}, {18})
            result = dashboard(conn, {})
            self.assertEqual(result["kpi"], verify(conn, {}))
            self.assertGreater(result["kpi"]["leads"], 0)
            self.assertEqual(dashboard(conn, {"city": "云川"})["event_count"], 0)

    def test_reject_invalid_distributions(self):
        for bad in (dict(hours=(0,) * 22), dict(channels=(1, -1, 1, 1)), dict(stations=(1,)),
                    dict(first_day=21, last_day=3), dict(first_day=0), dict(last_day=31)):
            with self.assertRaises(ValueError):
                Distribution(**bad)
        for s in ("9:1,9:3", "22:1", "-1:1", "10"):
            with self.assertRaises(ValueError):
                hours(s)
