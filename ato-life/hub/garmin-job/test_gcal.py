"""Tests for the calendar line's pure parts. Made-up data only.

python -m unittest test_gcal.py
"""
import unittest
from datetime import date

import gcal

TODAY = date(2026, 12, 8)


def run(km, label="", mins=40):
    return {"type": "run", "run": {"km": km, "mins": mins, "label": label}, "source": "garmin", "items": []}


class Titles(unittest.TestCase):
    def test_hub_wording(self):
        self.assertEqual(gcal.session_title(run(7, "easy")), "7km easy")
        self.assertEqual(gcal.session_title(run(6.8)), "6.8km")
        self.assertEqual(gcal.session_title({"type": "sp", "sp": {"session": "A", "mins": 35, "note": ""}}), "S&P A · 35 min")
        self.assertEqual(gcal.session_title({"type": "sp", "sp": {"session": "B", "mins": 50, "note": "hips"}}), "S&P B · 50 min · hips")

    def test_nothing_for_rest_or_unplanned(self):
        for day in (None, {"type": "rest"}, {"type": None}, {"type": "run", "run": None}):
            self.assertIsNone(gcal.session_title(day))


class Wanted(unittest.TestCase):
    def test_window_only(self):
        data = {"days": {"2026-12-07": run(5), "2026-12-08": run(9.4, "long"), "2026-12-09": {"type": "rest"},
                         "2026-12-21": run(10), "2026-12-22": run(12)}}
        self.assertEqual(gcal.wanted_events(data, TODAY, 14), {"2026-12-08": "9.4km long", "2026-12-21": "10km"})


class Changes(unittest.TestCase):
    def test_create_update_delete(self):
        wanted = {"2026-12-09": "6.8km", "2026-12-11": "7km", "2026-12-13": "S&P A · 35 min"}
        existing = [{"id": "a", "date": "2026-12-09", "summary": "6.8km"},       # unchanged
                    {"id": "b", "date": "2026-12-11", "summary": "6km"},         # changed
                    {"id": "c", "date": "2026-12-12", "summary": "5km"}]         # no longer planned
        create, update, delete = gcal.plan_changes(wanted, existing)
        self.assertEqual(create, [("2026-12-13", "S&P A · 35 min")])
        self.assertEqual(update, [("b", "2026-12-11", "7km")])
        self.assertEqual(delete, ["c"])

    def test_duplicates_removed(self):
        create, update, delete = gcal.plan_changes({"2026-12-09": "6.8km"},
                                                   [{"id": "x", "date": "2026-12-09", "summary": "6.8km"},
                                                    {"id": "y", "date": "2026-12-09", "summary": "6.8km"}])
        self.assertEqual((create, update, delete), ([], [], ["y"]))

    def test_in_sync_does_nothing(self):
        self.assertEqual(gcal.plan_changes({"2026-12-09": "6.8km"}, [{"id": "a", "date": "2026-12-09", "summary": "6.8km"}]),
                         ([], [], []))

    def test_event_is_all_day_free_and_tagged(self):
        b = gcal.event_body("2026-12-31", "7km easy")
        self.assertEqual((b["start"], b["end"]), ({"date": "2026-12-31"}, {"date": "2027-01-01"}))
        self.assertEqual(b["transparency"], "transparent")
        self.assertEqual(b["extendedProperties"]["private"][gcal.TAG], "1")


class Signing(unittest.TestCase):
    def test_jwt_signs_with_a_made_up_key(self):
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric import rsa
        pem = rsa.generate_private_key(public_exponent=65537, key_size=2048).private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()
        sent = {}
        real = gcal._http
        gcal._http = lambda m, u, b=None, h=None: (sent.update(body=b) or (200, {"access_token": "t"}))
        try:
            self.assertEqual(gcal.access_token("x@y.iam.gserviceaccount.com", pem), "t")
        finally:
            gcal._http = real
        self.assertIn(b"assertion=", sent["body"])
        self.assertLess(len(pem.encode()), 2560)        # fits in a Windows credential


if __name__ == "__main__":
    unittest.main()
