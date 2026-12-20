import sqlite3
import unittest
import ota_card as app


def row(key, campaign="21151", n=5, state="ACTIVE"):
    return dict(id=key, monitor_id="mid", state=state, start_time=101,
                agg_alert_content={"bucket_keys":[campaign],"bucket":{"vehicles":{"value":n}}})


class PollTest(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.execute("CREATE TABLE deliveries(id TEXT PRIMARY KEY, status TEXT)")
        self.out = []

    def run_rows(self, rows, send=None):
        app.poll(self.db, lambda i: dict(alerts=rows[i:i+1], totalAlerts=len(rows)),
                 send or self.out.append, 100, "mid", "unknown-key")

    def test_pages_and_completed(self):
        self.run_rows([row("a","21152",7,"COMPLETED"),row("b")])
        self.assertEqual(self.out,[app.card("21152",7,"unknown-key"),app.card("21151",5,"unknown-key")])

    def test_repeat(self):
        self.run_rows([row("a"),row("a",state="COMPLETED"),row("b")])
        self.assertEqual(len(self.out),2)

    def test_scope(self):
        self.run_rows([row("a",n=4),row("b",""),dict(row("c"),start_time=99),
                       dict(row("d"),monitor_id="other"),row("e",state="ERROR")])
        self.assertFalse(self.out)

    def test_timeout(self):
        def fail(payload):
            raise TimeoutError
        self.run_rows([row("a")],fail)
        self.run_rows([row("a")])
        self.assertFalse(self.out)
        self.assertEqual(self.db.execute("SELECT status FROM deliveries").fetchone(),("pending",))

    def test_all_types(self):
        for kind, (reason, action) in app.TYPES.items():
            event = dict(row(kind, "45", 12), monitor_id=kind)
            app.poll(self.db, lambda _: dict(alerts=[event], totalAlerts=1),
                     self.out.append, 100, kind, kind)
            fields = self.out[-1]["embeds"][0]["fields"]
            self.assertEqual([f["value"] for f in fields[3:]], ["12대", reason, action])
        self.assertEqual(len(self.out), 6)
