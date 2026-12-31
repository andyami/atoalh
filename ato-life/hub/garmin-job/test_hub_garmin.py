"""Tests for the garmin job's pure parts. Made-up data only.

python -m unittest test_hub_garmin.py
"""
import unittest
from datetime import date

import hub_garmin as hg

TODAY = date(2026, 12, 8)


def hub(days=None, **extra):
    return {"version": 1, "settings": {"weightKg": 70}, "foods": [{"id": "x"}], "days": days or {}, **extra}


def db(actuals=None, nights=None, synced="2026-12-08T06:00:00+00:00"):
    return {"actuals": actuals or {}, "nights": nights or {}, "syncedAt": synced}


def autos(day):
    return {it["auto"]: it for it in day["items"] if it.get("auto")}


class PlannedRuns(unittest.TestCase):
    def cal(self, items):
        return {"months": {"2026-12": {"calendarItems": items}}, "workouts": {"7": {"estimatedDistanceInMeters": 8000}}}

    def test_reads_runs_and_skips_other_items(self):
        runs, covered = hg.planned_runs(self.cal([
            {"itemType": "workout", "sportTypeKey": "running", "date": "2026-12-09", "title": "Easy Run",
             "distance": 7000, "duration": 2400},
            {"itemType": "workout", "sportTypeKey": "strength_training", "date": "2026-12-10", "title": "S&P"},
            {"itemType": "activity", "sportTypeKey": "running", "date": "2026-12-07", "title": "done"},
        ]))
        self.assertEqual(runs, {"2026-12-09": {"km": 7.0, "mins": 40, "label": "easy"}})
        self.assertIn("2026-12-31", covered)
        self.assertNotIn("2027-01-01", covered)

    def test_uses_workout_detail_and_estimates_missing_time(self):
        runs, _ = hg.planned_runs(self.cal([
            {"itemType": "workout", "sportTypeKey": "running", "date": "2026-12-13", "title": "Sunday LONG", "workoutId": 7}]))
        self.assertEqual(runs["2026-12-13"], {"km": 8.0, "mins": 45, "label": "long"})

    def test_two_runs_one_day_keeps_longer(self):
        runs, _ = hg.planned_runs(self.cal([
            {"itemType": "workout", "sportTypeKey": "running", "date": "2026-12-09", "title": "a", "distance": 3000},
            {"itemType": "workout", "sportTypeKey": "running", "date": "2026-12-09", "title": "b", "distance": 9000}]))
        self.assertEqual(runs["2026-12-09"]["km"], 9.0)

    def test_month_rollover(self):
        self.assertEqual(hg.month_starts(date(2026, 12, 20), date(2027, 1, 2)), [date(2026, 12, 1), date(2027, 1, 1)])


class Apply(unittest.TestCase):
    PLAN = {"2026-12-09": {"km": 7.0, "mins": 40, "label": "easy"},
            "2026-12-13": {"km": 16.0, "mins": 90, "label": "long"}}
    COVERED = set(hg.month_dates(date(2026, 12, 1)))

    def run_apply(self, data, plans=None, d=None):
        return hg.apply_garmin(data, TODAY, self.PLAN if plans is None else plans, self.COVERED, d or db())

    def test_writes_new_days_with_hbcd(self):
        out, notes = self.run_apply(hub())
        d9, d13 = out["days"]["2026-12-09"], out["days"]["2026-12-13"]
        self.assertEqual((d9["type"], d9["source"], d9["run"]["km"]), ("run", "garmin", 7.0))
        self.assertEqual(autos(d9), {})                             # 40 min easy: no HBCD
        self.assertEqual(autos(d13)["hbcd-before"]["qty"], 1)      # 90 min: 25g before, nothing after
        self.assertNotIn("hbcd-after", autos(d13))
        self.assertEqual(len(notes), 3)                            # 2 plans + readiness

    def test_never_touches_hand_planned_days(self):
        manual = {"type": "sp", "run": None, "sp": {"session": "A", "mins": 50}, "source": "manual", "items": []}
        out, _ = self.run_apply(hub({"2026-12-09": manual}))
        self.assertEqual(out["days"]["2026-12-09"], manual)

    def test_fills_manual_day_that_only_has_food(self):
        bf = {"id": "i1", "foodId": "bf360ss", "slot": "breakfast", "qty": 1, "eaten": True}
        out, _ = self.run_apply(hub({"2026-12-09": {"type": None, "run": None, "sp": None, "source": "manual", "items": [bf]}}))
        day = out["days"]["2026-12-09"]
        self.assertEqual((day["type"], day["source"]), ("run", "garmin"))
        self.assertIn(bf, day["items"])

    def test_second_run_changes_nothing(self):
        first, _ = self.run_apply(hub())
        again, notes = self.run_apply(first)
        self.assertEqual(again, first)
        self.assertEqual(notes, [])

    def test_keeps_ticked_hbcd_when_run_gets_longer(self):
        plan = dict(self.PLAN, **{"2026-12-09": {"km": 12.0, "mins": 70, "label": "easy"}})
        first, _ = self.run_apply(hub(), plan)
        autos(first["days"]["2026-12-09"])["hbcd-before"]["eaten"] = True
        longer = dict(self.PLAN, **{"2026-12-09": {"km": 17.0, "mins": 100, "label": "long"}})
        out, _ = self.run_apply(first, longer)
        b = autos(out["days"]["2026-12-09"])["hbcd-before"]
        self.assertEqual((b["qty"], b["eaten"]), (2, True))

    def test_keeps_ticked_hbcd_when_run_gets_shorter(self):
        plan = dict(self.PLAN, **{"2026-12-09": {"km": 12.0, "mins": 70, "label": "easy"}})
        first, _ = self.run_apply(hub(), plan)
        autos(first["days"]["2026-12-09"])["hbcd-before"]["eaten"] = True
        out, _ = self.run_apply(first)                                 # back to 40 min easy
        self.assertTrue(autos(out["days"]["2026-12-09"])["hbcd-before"]["eaten"])

    def test_removed_from_calendar_becomes_unplanned(self):
        first, _ = self.run_apply(hub())
        out, notes = self.run_apply(first, {"2026-12-13": self.PLAN["2026-12-13"]})
        day = out["days"]["2026-12-09"]
        self.assertEqual((day["type"], day["run"], autos(day)), (None, None, {}))
        self.assertTrue(any("removed" in n for n in notes))

    def test_not_removed_when_month_not_fetched(self):
        first, _ = self.run_apply(hub())
        out, _ = hg.apply_garmin(first, TODAY, {}, set(), db())
        self.assertEqual(out["days"]["2026-12-09"]["type"], "run")

    def test_actuals(self):
        planned = {"type": "run", "run": {"km": 7, "mins": 40, "label": "easy"}, "source": "manual", "items": []}
        out, _ = self.run_apply(hub({"2026-12-07": planned}), {},
                                db(actuals={"2026-12-07": {"km": 7.4, "mins": 41}, "2026-12-05": {"km": 5.0, "mins": 30}}))
        self.assertEqual(out["days"]["2026-12-07"]["actual"], {"km": 7.4, "mins": 41})
        self.assertEqual(out["days"]["2026-12-07"]["source"], "manual")
        self.assertEqual(out["days"]["2026-12-05"]["run"]["km"], 5.0)         # unplanned run added
        self.assertEqual(out["days"]["2026-12-05"]["source"], "garmin")

    def test_actual_on_rest_day_keeps_rest(self):
        rest = {"type": "rest", "run": None, "sp": None, "source": "manual", "items": []}
        out, _ = self.run_apply(hub({"2026-12-07": rest}), {}, db(actuals={"2026-12-07": {"km": 3.0, "mins": 18}}))
        self.assertEqual(out["days"]["2026-12-07"]["type"], "rest")
        self.assertEqual(out["days"]["2026-12-07"]["actual"]["km"], 3.0)

    def test_leaves_settings_foods_and_other_days_alone(self):
        data = hub({"2026-11-01": {"type": "rest", "source": "manual", "items": []}})
        out, _ = self.run_apply(data, d=db(nights={"2026-12-08": {"hrv": 40}}))
        self.assertEqual(out["settings"], data["settings"])
        self.assertEqual(out["foods"], data["foods"])
        self.assertEqual(out["days"]["2026-11-01"], data["days"]["2026-11-01"])
        self.assertEqual(out["garmin"]["nights"], {"2026-12-08": {"hrv": 40}})
        self.assertNotIn("garmin", data)                                     # input not mutated


class History(unittest.TestCase):
    def test_runs_and_vo2_saved_once(self):
        d = dict(db(nights={"2026-12-08": {"hrv": 40, "rhr": 50}}), runs=[{"d": "2026-12-07", "km": 9.4, "mins": 52, "hr": 150}], vo2max=50)
        out, notes = hg.apply_garmin(hub(), TODAY, {}, set(), d)
        self.assertEqual(out["garmin"]["runs"][0]["km"], 9.4)
        self.assertEqual(out["garmin"]["vo2max"], 50)
        self.assertIn("run history updated", notes)
        again, notes2 = hg.apply_garmin(out, TODAY, {}, set(), d)
        self.assertEqual((again, notes2), (out, []))



class CoachRules(unittest.TestCase):
    def plan(self, mins, label, **kw):
        return hg.fuel_plan(dict({"km": 10, "mins": mins, "label": label}, **kw))

    def test_short_easy_needs_nothing(self):
        self.assertEqual(self.plan(40, "easy"), {"before": 0, "gels": 0, "after": 0, "after_optional": True})
        self.assertEqual(self.plan(45, "easy+strides")["before"], 0)          # strides don't count as harder

    def test_harder_or_60_to_90(self):
        self.assertEqual(self.plan(40, "fartlek")["before"], 1)
        self.assertEqual(self.plan(40, "hmp")["before"], 1)
        self.assertEqual(self.plan(60, "easy")["before"], 1)
        self.assertEqual(self.plan(90, "long"), {"before": 1, "gels": 0, "after": 0, "after_optional": True})
        self.assertEqual(self.plan(40, "easy", hard=True)["before"], 1)       # set by hand in the hub
        self.assertEqual(self.plan(40, "tempo", hard=False)["before"], 0)

    def test_over_90(self):
        self.assertEqual(self.plan(100, "long"), {"before": 2, "gels": 2, "after": 2, "after_optional": True})
        self.assertEqual(self.plan(120, "long")["gels"], 3)                   # 45, 75, 105

    def test_race(self):
        self.assertEqual(self.plan(110, "race"), {"before": 1, "gels": 2, "after": 2, "after_optional": False})

    def test_coach_titles(self):
        self.assertEqual(hg.parse_title("RTR07 01 | 7km easy+strides | ~40 min"), ("easy+strides", 40))
        self.assertEqual(hg.parse_title("HM01 03 | 16km long | ~95 min"), ("long", 95))
        self.assertEqual(hg.parse_title("RTR08 02 | 9.4km HMP"), ("hmp", None))
        self.assertEqual(hg.parse_title("Easy Run"), (None, None))
        self.assertEqual(hg.label_from("Recovery jog"), "recovery")

    def test_title_minutes_used_when_garmin_has_no_time(self):
        cal = {"months": {"2026-12": {"calendarItems": [
            {"itemType": "workout", "sportTypeKey": "running", "date": "2026-12-09",
             "title": "RTR09 01 | 7km easy | ~42 min", "distance": 7000}]}}, "workouts": {}}
        runs, _ = hg.planned_runs(cal)
        self.assertEqual(runs["2026-12-09"], {"km": 7.0, "mins": 42, "label": "easy"})


class PlannedList(unittest.TestCase):
    CAL = {"months": {"2026-12": {"calendarItems": [
        {"itemType": "workout", "sportTypeKey": "running", "date": "2026-12-12",
         "title": "RTR09 02 | 14km long | ~85 min", "distance": 14000},
        {"itemType": "workout", "sportTypeKey": "running", "date": "2026-12-09",
         "title": "RTR09 01 | 7km easy | ~42 min", "distance": 7000},
        {"itemType": "workout", "sportTypeKey": "running", "date": "2026-12-09", "title": "shakeout", "distance": 3000},
        {"itemType": "workout", "sportTypeKey": "running", "date": "2026-12-01", "title": "old", "distance": 5000},
        {"itemType": "workout", "sportTypeKey": "running", "date": "2026-12-30", "title": "far off", "distance": 5000},
        {"itemType": "workout", "sportTypeKey": "strength_training", "date": "2026-12-10", "title": "S&P"}]}}, "workouts": {}}

    def test_lists_every_run_with_its_name_in_the_window(self):
        got = hg.upcoming(hg.planned_list(self.CAL), TODAY)
        self.assertEqual([(r["d"], r["name"]) for r in got],
                         [("2026-12-09", "RTR09 01 | 7km easy | ~42 min"), ("2026-12-09", "shakeout"),
                          ("2026-12-12", "RTR09 02 | 14km long | ~85 min")])
        self.assertEqual(got[0], {"d": "2026-12-09", "km": 7.0, "mins": 42, "label": "easy",
                                  "name": "RTR09 01 | 7km easy | ~42 min"})

    def test_run_in_two_overlapping_months_is_listed_once(self):
        def run(d, title):
            return {"itemType": "workout", "sportTypeKey": "running", "date": d, "title": title, "distance": 6000}
        dec, jan, later = run("2026-12-31", "a"), run("2027-01-02", "b"), run("2027-01-08", "c")
        cal = {"months": {"2026-12": {"calendarItems": [dec, jan]},
                          "2027-01": {"calendarItems": [dec, jan, later]}}, "workouts": {}}
        self.assertEqual([(r["d"], r["name"]) for r in hg.planned_list(cal)],
                         [("2026-12-31", "a"), ("2027-01-02", "b"), ("2027-01-08", "c")])

    def test_written_to_the_garmin_block_only_when_given(self):
        d = db()
        out, _ = hg.apply_garmin(hub(), TODAY, {}, set(), d)
        self.assertNotIn("planned", out["garmin"])
        d["planned"] = hg.upcoming(hg.planned_list(self.CAL), TODAY)
        out, notes = hg.apply_garmin(out, TODAY, {}, set(), d)
        self.assertEqual(len(out["garmin"]["planned"]), 3)
        self.assertIn("upcoming runs list updated", notes)
        self.assertNotIn("garmin sync time updated", notes)


if __name__ == "__main__":
    unittest.main()
