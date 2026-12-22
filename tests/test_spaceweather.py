import tempfile
import unittest
from pathlib import Path
from unittest import mock

from spaceweather import collector, feeds, nasa, store, web
from spaceweather.metrics import flare_class, kp_meaning


class ParserTests(unittest.TestCase):
    def test_wind_uses_only_active_spacecraft_and_skips_gaps(self):
        row = {"time_tag": "2026-12-22T01:42:00", "active": True, "source": "SOLAR1",
               "proton_speed": 327.4, "proton_density": None}
        readings, _ = feeds.parse_wind([row, dict(row, active=False, source="ACE")])
        self.assertEqual(readings, [("wind_speed", "2026-12-22T01:42:00Z", 327.4, "SOLAR1")])

    def test_forecast_includes_estimated_rows(self):
        rows = [{"time_tag": "2026-12-22T0%d:00:00" % h, "kp": 2.0, "observed": o}
                for h, o in ((0, "observed"), (3, "estimated"), (6, "predicted"))]
        self.assertEqual(len(feeds.parse_kp_forecast(rows)[0]), 2)

    def test_timestamps_are_normalized(self):
        for ts in ("2026-12-20 23:57:14.543", "2026-12-20T23:57:14", "2026-12-20T23:57:14Z"):
            self.assertEqual(feeds.utc(ts), "2026-12-20T23:57:14Z")

    def test_alert_headline_and_id(self):
        _, events = feeds.parse_alerts([{
            "product_id": "K04W", "issue_datetime": "2026-12-20 23:56:10.083",
            "message": "Space Weather Message Code: WARK04\r\nSerial Number: 5467\r\n\r\n"
                       "CANCEL WARNING: Geomagnetic K-index of 4 expected \nCancel Serial Number: 5466"}])
        self.assertEqual(events[0][1], "WARK04-5467")
        self.assertEqual(events[0][3], "CANCEL WARNING: Geomagnetic K-index of 4 expected")


class MeaningTests(unittest.TestCase):
    def test_flare_class(self):
        self.assertEqual(flare_class(2.5e-5), "M2.5")
        self.assertEqual(flare_class(1.2e-3), "X12.0")

    def test_kp_storm_boundaries(self):
        for kp, expected in ((4.33, "Active"), (4.67, "G1"), (8.67, "G4"), (9, "G5")):
            self.assertTrue(kp_meaning(kp).startswith(expected), kp)


class DatabaseTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "test.db"

    def test_revised_value_replaces_old_one(self):
        with store.connect(self.path) as db:
            for value in (2.0, 3.0):
                store.save(db, [("kp", "2026-12-21T00:00:00Z", value, "NOAA")], [])
            self.assertEqual([r["value"] for r in db.execute("SELECT value FROM readings")], [3.0])

    def test_one_bad_feed_does_not_block_others(self):
        def fetch(path):
            if "kyoto" in path:
                return [{"time_tag": "2026-12-21T00:00:00", "dst": -5}]
            raise OSError("offline")
        with mock.patch.object(feeds, "fetch", fetch), mock.patch.object(nasa, "api_key", lambda: None):
            results = collector.collect(self.path)
        self.assertIsNone(results["Dst index"])
        self.assertIn("offline", results["Kp index"])
        with store.connect(self.path) as db:
            self.assertEqual(store.latest(db, "dst")["value"], -5)

    def test_page_renders_empty_and_escapes_feed_text(self):
        with store.connect(self.path) as db:
            web.render(db)
            store.save(db, [], [("alert", "1", "2026-12-21T00:00:00Z", "<script>", "x")])
            self.assertNotIn("<script>", web.render(db))

    def test_nasa_calls_are_counted_and_throttled(self):
        def fetch_cmes(key, on_call):
            on_call(200, 1000, 900)
            return []
        with mock.patch.object(feeds, "FEEDS", {}), mock.patch.object(nasa, "api_key", lambda: "k"), \
                mock.patch.object(nasa, "fetch_cmes", fetch_cmes):
            self.assertEqual(collector.collect(self.path), {nasa.FEED: None})
            self.assertEqual(collector.collect(self.path), {})
            with store.connect(self.path) as db:
                self.assertEqual(store.calls_since(db, 1), 1)
                self.assertIn("100 of 1,000", web.nasa_section(db))

    def test_bucketed_peaks_keep_spikes(self):
        now = store.stamp()
        with store.connect(self.path) as db:
            store.save(db, [("xray", now[:17] + s, v, "GOES") for s, v in (("00Z", 1.0), ("01Z", 9.0))], [])
            self.assertEqual([p[1] for p in store.bucketed(db, "xray", 1, 60, "max")], [9.0])
            self.assertEqual([p[1] for p in store.bucketed(db, "xray", 1, 60)], [5.0])


class CmeTests(unittest.TestCase):
    def test_uses_newest_model_run(self):
        runs = [{"modelCompletionTime": "2026-12-21T19:45Z", "estimatedShockArrivalTime": "2026-12-25T12:00Z", "isEarthGB": True},
                {"modelCompletionTime": "2026-12-20T19:45Z", "estimatedShockArrivalTime": None}]
        cme = {"activityID": "a", "startTime": "2026-12-21T16:24Z",
               "cmeAnalyses": [{"isMostAccurate": True, "speed": 385.0, "enlilList": runs}]}
        _, events = nasa.parse_cmes([cme, dict(cme, activityID="b", cmeAnalyses=None)])
        self.assertEqual(events[0][3:], ("385 km/s", "Model: glancing blow at Earth around 2026-12-25T12:00:00Z"))
        self.assertEqual(events[1][4], "Not analyzed yet")


if __name__ == "__main__":
    unittest.main()
