from copy import deepcopy
import hashlib
import json
import sqlite3
import unittest
from unittest.mock import patch

from app import events


_DEMO_SIGNING_BYTES = bytes(range(32))


def _config():
    return {
        "fields": [
            {
                "key": "shift_preference",
                "label": "班次选项",
                "model_visible": True,
                "required": False,
                "level": "normal",
                "retention_days": 7,
                "deny_model": False,
            }
        ],
        "nodes": [
            {"key": "start", "label": "开始", "enabled": True},
            {"key": "end_minor", "label": "流程结束", "enabled": True},
        ],
        "policies": [{"city": "云川", "version": "v1", "content": "仅用于哈希校验的合成短句"}],
        "stations": [{"id": "unused-fictional-site"}],
        "accounts": [{"role": "unused-fictional-role"}],
    }


class OutboxTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        events.create_schema(self.db)
        events.create_schema(self.db)
        self.db.commit()

    def _body(self, version=1):
        return (
            self.db.execute("SELECT body FROM config_notification_outbox WHERE version = ?", (version,))
            .fetchone()[0]
            .encode()
        )

    def test_enqueue_and_rollback_share_the_configuration_transaction(self):
        self.db.execute("CREATE TABLE published_versions (version INTEGER PRIMARY KEY)")
        self.db.execute("INSERT INTO published_versions VALUES (1)")
        events.enqueue(self.db, 1, _config())
        self.assertEqual(len(events.recent(self.db)), 1)
        self.db.rollback()
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM published_versions").fetchone()[0], 0)
        self.assertEqual(events.recent(self.db), [])

    def test_projection_and_status_do_not_expose_content_or_accounts(self):
        config = _config()
        config["fields"][0]["extra"] = "OMIT_FIELD_EXTRA"
        config["nodes"][0]["extra"] = "OMIT_NODE_EXTRA"
        identifier = events.enqueue(self.db, 1, config)
        raw = self._body()
        event = json.loads(raw)
        self.assertEqual(event["event_id"], identifier)
        self.assertEqual(event["type"], "config.published")
        self.assertEqual(set(event["payload"]), {"fields", "nodes", "policies"})
        self.assertEqual(
            set(event["payload"]["fields"][0]),
            {"key", "label", "model_visible", "required", "level", "retention_days", "deny_model"},
        )
        self.assertEqual(set(event["payload"]["nodes"][0]), {"key", "label", "enabled"})
        self.assertEqual(
            event["payload"]["policies"][0],
            {
                "city": "云川",
                "version": "v1",
                "content_sha256": hashlib.sha256(config["policies"][0]["content"].encode()).hexdigest(),
            },
        )
        self.assertNotIn(config["policies"][0]["content"].encode(), raw)
        self.assertNotIn(b"OMIT", raw)
        counts = events.dispatch(self.db, _DEMO_SIGNING_BYTES)
        self.assertEqual(counts, {"attempted": 1, "sent": 1, "retried": 0, "failed": 0, "duplicates": 0})
        summary = events.recent(self.db)[0]
        self.assertEqual(
            set(summary),
            {
                "event_id",
                "version",
                "status",
                "attempts",
                "created_at",
                "next_attempt_at",
                "last_attempt_at",
                "sent_at",
                "error_code",
            },
        )
        self.assertEqual(summary["status"], "sent")
        self.assertEqual(summary["attempts"], 1)
        self.assertIsNone(summary["error_code"])

    def test_duplicate_enqueue_and_conflicting_version(self):
        config = _config()
        identifier = events.enqueue(self.db, 1, config)
        self.assertEqual(events.enqueue(self.db, 1, deepcopy(config)), identifier)
        config["fields"][0]["label"] = "调整班次"
        with self.assertRaisesRegex(ValueError, "different payload"):
            events.enqueue(self.db, 1, config)
        self.assertEqual(len(events.recent(self.db)), 1)

    def test_receiver_verifies_signature_and_deduplicates_authenticated_receipts(self):
        identifier = events.enqueue(self.db, 1, _config())
        body = self._body()
        signature = events._sign(_DEMO_SIGNING_BYTES, body)
        with self.assertRaisesRegex(events._Rejected, "invalid_signature"):
            events._receive(self.db, _DEMO_SIGNING_BYTES, body + b" ", signature, 1000)
        with self.assertRaisesRegex(events._Rejected, "invalid_signature"):
            events._receive(self.db, _DEMO_SIGNING_BYTES, body, "sha256=" + "0" * 64, 1000)
        self.assertFalse(events._receive(self.db, _DEMO_SIGNING_BYTES, body, signature, 1000))
        self.assertTrue(events._receive(self.db, _DEMO_SIGNING_BYTES, body, signature, 2000))
        edited = json.loads(body)
        edited["payload"]["nodes"][0]["label"] = "调整节点"
        conflict = events._wire(edited)
        with self.assertRaisesRegex(events._Rejected, "receipt_conflict"):
            events._receive(
                self.db, _DEMO_SIGNING_BYTES, conflict, events._sign(_DEMO_SIGNING_BYTES, conflict), 3000
            )
        self.assertEqual(events.dispatch(self.db, _DEMO_SIGNING_BYTES)["duplicates"], 1)
        self.assertEqual(
            self.db.execute("SELECT event_id, received_ms FROM config_notification_receipts").fetchall(),
            [(identifier, 1000)],
        )

    def test_policy_checks_are_rejections_with_no_receipt(self):
        missing = _config()
        missing["nodes"][1]["enabled"] = False
        restricted = _config()
        restricted["fields"][0]["level"] = "restricted"
        contradiction = _config()
        contradiction["fields"][0]["deny_model"] = True
        for version, config in enumerate((missing, restricted, contradiction), start=1):
            events.enqueue(self.db, version, config)
        result = events.dispatch(self.db, _DEMO_SIGNING_BYTES)
        self.assertEqual((result["attempted"], result["failed"], result["retried"]), (3, 3, 0))
        self.assertEqual(
            [row["error_code"] for row in events.recent(self.db)],
            ["restricted_field_visible", "restricted_field_visible", "age_gate_missing"],
        )
        self.assertEqual(
            self.db.execute("SELECT COUNT(*) FROM config_notification_receipts").fetchone()[0], 0
        )

    def test_transient_failure_retries_and_rolls_back_partial_receiver_work(self):
        with patch.object(events, "_now_ms", return_value=100_000):
            events.enqueue(self.db, 1, _config())
        real_receiver = events._receive

        def temporary_failure(*args):
            real_receiver(*args)
            raise TimeoutError("fixture-only transport failure")

        with patch.object(events, "_receive", side_effect=temporary_failure):
            with patch.object(events, "_now_ms", return_value=100_000):
                self.assertEqual(events.dispatch(self.db, _DEMO_SIGNING_BYTES)["retried"], 1)
        self.assertEqual(
            self.db.execute("SELECT COUNT(*) FROM config_notification_receipts").fetchone()[0], 0
        )
        self.assertEqual(events.recent(self.db)[0]["error_code"], "receiver_unavailable")
        self.assertNotIn("fixture-only", json.dumps(events.recent(self.db)))
        with patch.object(events, "_now_ms", return_value=104_999):
            self.assertEqual(events.dispatch(self.db, _DEMO_SIGNING_BYTES)["attempted"], 0)
        with patch.object(events, "_now_ms", return_value=105_000):
            self.assertEqual(events.dispatch(self.db, _DEMO_SIGNING_BYTES)["sent"], 1)
            self.assertEqual(events.dispatch(self.db, _DEMO_SIGNING_BYTES)["attempted"], 0)
        self.assertEqual(events.recent(self.db)[0]["attempts"], 2)

    def test_retries_have_a_terminal_limit(self):
        with patch.object(events, "_now_ms", return_value=100_000):
            events.enqueue(self.db, 1, _config())
        with patch.object(events, "_receive", side_effect=OSError("fixture-only")):
            for now in (100_000, 105_000, 120_000):
                with patch.object(events, "_now_ms", return_value=now):
                    self.assertEqual(events.dispatch(self.db, _DEMO_SIGNING_BYTES)["retried"], 1)
            with patch.object(events, "_now_ms", return_value=165_000):
                self.assertEqual(events.dispatch(self.db, _DEMO_SIGNING_BYTES)["failed"], 1)
            with patch.object(events, "_now_ms", return_value=999_999):
                self.assertEqual(events.dispatch(self.db, _DEMO_SIGNING_BYTES)["attempted"], 0)
        summary = events.recent(self.db)[0]
        self.assertEqual(summary["attempts"], events.MAX_ATTEMPTS)
        self.assertEqual(summary["status"], "failed")
        self.assertIsNone(summary["next_attempt_at"])

    def test_dispatch_leaves_receipt_and_delivery_state_in_the_callers_transaction(self):
        events.enqueue(self.db, 1, _config())
        self.db.commit()
        self.assertEqual(events.dispatch(self.db, _DEMO_SIGNING_BYTES)["sent"], 1)
        self.db.rollback()
        self.assertEqual(events.recent(self.db)[0]["status"], "pending")
        self.assertEqual(
            self.db.execute("SELECT COUNT(*) FROM config_notification_receipts").fetchone()[0], 0
        )

    def test_format_paramstyle_and_list_rows(self):
        class FormatCursor:
            def __init__(self, cursor):
                self.cursor = cursor

            def __getattr__(self, name):
                return getattr(self.cursor, name)

            def execute(self, sql, params=()):
                if "?" in sql:
                    raise AssertionError("format placeholders were not substituted")
                return self.cursor.execute(sql.replace("%s", "?"), params)

            def fetchone(self):
                row = self.cursor.fetchone()
                return list(row) if row is not None else None

        class FormatConnection:
            def __init__(self, conn):
                self.conn = conn

            def cursor(self):
                return FormatCursor(self.conn.cursor())

        conn = FormatConnection(self.db)
        events.create_schema(conn)
        events.enqueue(conn, 1, _config())
        self.assertEqual(events.dispatch(conn, _DEMO_SIGNING_BYTES)["sent"], 1)
        self.assertEqual(events.recent(conn)[0]["status"], "sent")


if __name__ == "__main__":
    unittest.main()
