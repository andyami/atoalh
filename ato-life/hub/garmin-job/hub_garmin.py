"""ato hub — garmin job (runs on the mini PC).

Each run:
  1. refreshes the local garmin-givemydata database (last 2 days) and reads the
     Garmin calendar, using garmin-givemydata's saved sign-in (one browser session)
  2. GETs the hub data from the sync Worker
  3. changes only its own fields (see SPEC.md, "Sync"):
       days[date] planned runs   - only on days that are new, unplanned or source 'garmin'
       days[date].actual         - finished runs, last 7 days
       garmin                    - readiness for the last 7 nights + syncedAt, and
                                   garmin.planned: every planned run in the next 14 days
                                   (the hub's run picker and upcoming list)
  4. PUTs with baseRev; on 409 re-applies to the returned data and retries
  5. puts the hub's planned sessions (next 14 days) on the ATO | Health & Fitness
     Google Calendar for the family home page (gcal.py), if that key is set up

No personal data or keys live here. The Worker URL and sync key are read from
Windows Credential Manager (generic credential "ato-hub-garmin": user name =
Worker URL, password = sync key). See README.md.

Run with garmin-givemydata's Python:
  python hub_garmin.py --dry-run      show what would change, save nothing
  python hub_garmin.py                normal run (what Task Scheduler calls)
  python hub_garmin.py --no-garmin    skip the Garmin refresh, use the local db + cached calendar
"""

import argparse
import copy
import json
import logging
import logging.handlers
import os
import random
import re
import sqlite3
import string
import sys
import time
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))   # wincred / gcal, even with python -I

CRED_TARGET = "ato-hub-garmin"
DEVICE = "mini-pc"
DAYS_AHEAD = 14          # planned runs: today .. today+13
ACTUAL_DAYS = 7          # finished runs: today-6 .. today
NIGHTS = 28              # readiness history kept in the garmin block (desktop charts)
RUN_HISTORY_DAYS = 84    # runs kept in the garmin block: 12 weeks
REFRESH_DAYS = 2         # garmin-givemydata fetch window each run
MAX_TRIES = 3
RUN_TYPES = {"running", "treadmill_running", "trail_running", "track_running",
             "indoor_running", "street_running", "virtual_run", "ultra_run"}
PLANNED_ITEM_TYPES = {"workout", "fbtAdaptiveWorkout", "scheduledWorkout"}
LABELS = ["long", "easy", "recovery", "tempo", "threshold", "fartlek", "interval",
          "hmp", "hill", "progression", "strides", "race", "parkrun"]
# fuelling rules from the running coach (dec 2026): keep in step with fuelPlan() in ../index.html
HARD_RE = re.compile(r"(fartlek|tempo|threshold|interval|hmp|hm pace|race)", re.I)
RACE_RE = re.compile(r"\brace\b", re.I)
# coach's workout names: "RTR07 01 | 7km easy+strides | ~40 min"
TITLE_RE = re.compile(r"\|\s*([\d.]+)\s*km\s+([^|]+?)\s*(?:\|\s*~?\s*(\d+)\s*min)?\s*$", re.I)

HOME = Path.home()
DEFAULT_GMD_DIR = HOME / "garmin-givemydata"
DEFAULT_DATA_DIR = HOME / ".garmin-givemydata"
STATE_DIR = Path(os.environ.get("LOCALAPPDATA", HOME)) / "ato-hub-garmin"
CALENDAR_CACHE = STATE_DIR / "calendar.json"

log = logging.getLogger("hub_garmin")


# ───────────────────────── keys (Windows Credential Manager) ─────────────────────────

def read_credential(target=CRED_TARGET):
    """Return (worker_url, token) from a generic Windows credential, or raise."""
    import wincred
    c = wincred.read(target)
    if c is None:
        raise RuntimeError(f'no "{target}" credential in Windows Credential Manager (see README.md)')
    raw = c["secret"]
    token = raw.decode("utf-16-le") if len(raw) % 2 == 0 else raw.decode("utf-8")   # cmdkey stores UTF-16
    url = c["user"].strip().rstrip("/")
    token = token.strip("\x00").strip()
    if "<" in url or ">" in url:
        raise RuntimeError(f'"{target}" credential still has the example URL: add it again with your real Worker URL')
    if not url.startswith("https://") or len(token) < 24:
        raise RuntimeError(f'"{target}" credential needs the Worker URL as user name and the sync key as password')
    return url, token


# ───────────────────────── Worker ─────────────────────────

class Hub:
    def __init__(self, url, token):
        self.url, self.token = url + "/data", token

    def _call(self, method, body=None):
        req = urllib.request.Request(self.url, method=method,
                                     data=None if body is None else json.dumps(body).encode(),
                                     headers={"Authorization": "Bearer " + self.token,
                                              "Content-Type": "application/json",
                                              "User-Agent": "ato-hub-garmin/1"})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.status, json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b"{}")

    def get(self):
        status, body = self._call("GET")
        if status != 200:
            raise RuntimeError(f"GET /data failed: {status} {body.get('error', '')}")
        return body

    def put(self, data, base_rev):
        return self._call("PUT", {"data": data, "baseRev": base_rev, "by": DEVICE})


# ───────────────────────── Garmin ─────────────────────────

def month_starts(first, last):
    out, d = [], date(first.year, first.month, 1)
    while d <= last:
        out.append(d)
        d = date(d.year + (d.month == 12), d.month % 12 + 1, 1)
    return out


def month_dates(m):
    nxt = date(m.year + (m.month == 12), m.month % 12 + 1, 1)
    return [(m + timedelta(days=i)).isoformat() for i in range((nxt - m).days)]


def refresh_garmin(gmd_dir, data_dir, today):
    """Sync the last few days into garmin.db and fetch the calendar months we need.

    Returns {"months": {"YYYY-MM": calendar json}, "workouts": {id: workout json}}.
    """
    os.environ["GARMIN_DATA_DIR"] = str(data_dir)
    os.chdir(data_dir)                         # the browser driver writes downloaded_files/ into the cwd
    sys.path.insert(0, str(gmd_dir))
    import garmin_givemydata as gmd           # noqa: E402  (needs GARMIN_DATA_DIR set first)
    from garmin_client import GarminClient     # noqa: E402

    gmd.load_env()
    client = GarminClient(email=os.environ.get("GARMIN_EMAIL", ""), password=os.environ.get("GARMIN_PASSWORD", ""),
                          profile_dir=gmd.PROFILE_DIR, headless=True, session_file=gmd.SESSION_FILE)
    cal = {"months": {}, "workouts": {}}
    try:
        if not client.login():
            raise RuntimeError("garmin sign-in failed: run garmin-givemydata --visible once to sign in again")
        conn = gmd.get_connection()
        gmd.init_db(conn)
        gmd.fetch_direct_to_db(client, conn, (today - timedelta(days=REFRESH_DAYS)).isoformat(), today.isoformat())
        gmd._log_sync(conn, "hub_garmin", 0)
        conn.close()

        for m in month_starts(today, today + timedelta(days=DAYS_AHEAD - 1)):
            got = client.api_fetch(f"/gc-api/calendar-service/year/{m.year}/month/{m.month - 1}")
            if got is None:
                log.warning("calendar %s: no answer from garmin", m.strftime("%Y-%m"))
                continue
            cal["months"][m.strftime("%Y-%m")] = got
            for it in got.get("calendarItems") or []:
                wid = it.get("workoutId")
                if wid and is_planned_run(it) and needs_workout_detail(it) and str(wid) not in cal["workouts"]:
                    cal["workouts"][str(wid)] = client.api_fetch(f"/gc-api/workout-service/workout/{wid}") or {}
    finally:
        client.close()
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    CALENDAR_CACHE.write_text(json.dumps({"fetchedAt": datetime.now(timezone.utc).isoformat(), **cal}))
    return cal


def load_cached_calendar():
    try:
        return json.loads(CALENDAR_CACHE.read_text())
    except (OSError, ValueError):
        return {"months": {}, "workouts": {}}


def is_planned_run(it):
    sport = str(it.get("sportTypeKey") or it.get("activityTypeKey") or "").lower()
    return it.get("itemType") in PLANNED_ITEM_TYPES and ("run" in sport)


def needs_workout_detail(it):
    return not (first_num(it, "distance", "estimatedDistanceInMeters") and
                first_num(it, "duration", "estimatedDurationInSecs"))


def first_num(obj, *keys):
    for k in keys:
        v = (obj or {}).get(k)
        if isinstance(v, (int, float)) and v > 0:
            return float(v)
    return None


def parse_title(title):
    """(label, mins) from "RTR07 01 | 7km easy+strides | ~40 min"; (None, None) for other names."""
    m = TITLE_RE.search(title or "")
    if not m:
        return None, None
    return m.group(2).strip().lower(), (int(m.group(3)) if m.group(3) else None)


def label_from(title):
    label, _ = parse_title(title)
    if label:
        return label
    t = (title or "").lower()
    for word in LABELS:
        if word in t:
            return word
    return ""


def planned_list(cal):
    """Every planned run in the cached calendar, oldest first: [{d, km, mins, label, name}]."""
    out = []
    for key, month in (cal.get("months") or {}).items():
        for it in month.get("calendarItems") or []:
            if not is_planned_run(it) or not it.get("date"):
                continue
            if not it["date"].startswith(key):     # a month can include days of its neighbours: count each run once
                continue
            detail = (cal.get("workouts") or {}).get(str(it.get("workoutId"))) or {}
            metres = first_num(it, "distance", "estimatedDistanceInMeters") or first_num(detail, "estimatedDistanceInMeters")
            secs = first_num(it, "duration", "estimatedDurationInSecs") or first_num(detail, "estimatedDurationInSecs")
            if not metres and not secs:
                log.warning("planned run on %s (%s) has no distance or time, skipped", it["date"], it.get("title"))
                continue
            _, title_mins = parse_title(it.get("title"))
            if not secs and title_mins:
                secs = title_mins * 60
            km = round(metres / 1000, 1) if metres else round(secs / 60 / 5.6, 1)
            mins = round(secs / 60) if secs else round(km * 5.6)
            out.append({"d": it["date"], "km": km, "mins": mins, "label": label_from(it.get("title")),
                        "name": (it.get("title") or "").strip()})
    out.sort(key=lambda r: (r["d"], r["name"]))
    return out


def upcoming(planned, today):
    """Planned runs in the job's window (today .. today+DAYS_AHEAD-1), for the hub's run picker and list."""
    first, last = today.isoformat(), (today + timedelta(days=DAYS_AHEAD - 1)).isoformat()
    return [r for r in planned if first <= r["d"] <= last]


def planned_runs(cal):
    """{"YYYY-MM-DD": {km, mins, label}} plus the set of dates the calendar covers."""
    runs, covered = {}, set()
    for key in (cal.get("months") or {}):
        y, m = map(int, key.split("-"))
        covered.update(month_dates(date(y, m, 1)))
    for r in planned_list(cal):
        run = {"km": r["km"], "mins": r["mins"], "label": r["label"]}
        if r["d"] not in runs or run["km"] > runs[r["d"]]["km"]:   # two on one day: keep the longer
            runs[r["d"]] = run
    return runs, covered


# ───────────────────────── local database ─────────────────────────

def read_db(data_dir, today):
    conn = sqlite3.connect(f"file:{Path(data_dir) / 'garmin.db'}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    since_runs = (today - timedelta(days=ACTUAL_DAYS - 1)).isoformat()
    since_history = (today - timedelta(days=RUN_HISTORY_DAYS - 1)).isoformat()
    since_nights = (today - timedelta(days=NIGHTS - 1)).isoformat()

    actuals, runs, vo2 = {}, [], None
    for r in conn.execute("SELECT activity_type, start_time_local, distance_meters, duration_seconds, average_hr, "
                          "aerobic_training_effect, vo2max_value FROM activity "
                          "WHERE substr(start_time_local, 1, 10) >= ? ORDER BY start_time_local", (since_history,)):
        if r["activity_type"] not in RUN_TYPES or not r["distance_meters"]:
            continue
        d = r["start_time_local"][:10]
        runs.append({k: v for k, v in {
            "d": d, "km": round(r["distance_meters"] / 1000, 2), "mins": round((r["duration_seconds"] or 0) / 60, 1),
            "hr": round(r["average_hr"]) if r["average_hr"] else None,
            "te": round(r["aerobic_training_effect"], 1) if r["aerobic_training_effect"] else None}.items() if v is not None})
        if r["vo2max_value"]:
            vo2 = round(r["vo2max_value"])
        if d >= since_runs:
            a = actuals.setdefault(d, {"m": 0.0, "s": 0.0})
            a["m"] += r["distance_meters"] or 0
            a["s"] += r["duration_seconds"] or 0
    actuals = {d: {"km": round(a["m"] / 1000, 1), "mins": round(a["s"] / 60)}
               for d, a in actuals.items() if a["m"] > 0}

    nights = {}
    def add(sql, fn):
        for r in conn.execute(sql, (since_nights,)):
            vals = {k: v for k, v in fn(r).items() if v is not None}
            if vals:
                nights.setdefault(r["calendar_date"], {}).update(vals)
    add("SELECT calendar_date, sleep_time_seconds, sleep_score_overall, resting_heart_rate FROM sleep WHERE calendar_date >= ?",
        lambda r: {"sleepH": round(r["sleep_time_seconds"] / 3600, 1) if r["sleep_time_seconds"] else None,
                   "sleepScore": r["sleep_score_overall"], "rhr": r["resting_heart_rate"]})
    add("SELECT calendar_date, at_wake FROM body_battery WHERE calendar_date >= ?",
        lambda r: {"bbWake": r["at_wake"]})
    add("SELECT calendar_date, last_night_avg, status FROM hrv WHERE calendar_date >= ?",
        lambda r: {"hrv": round(r["last_night_avg"]) if r["last_night_avg"] else None,
                   "hrvStatus": r["status"].lower() if r["status"] else None})
    add("SELECT calendar_date, score FROM training_readiness WHERE calendar_date >= ?",
        lambda r: {"readiness": round(r["score"]) if r["score"] is not None else None})

    synced = conn.execute("SELECT MAX(sync_date) FROM sync_log WHERE status = 'ok'").fetchone()[0]
    conn.close()
    return {"actuals": actuals, "nights": dict(sorted(nights.items())), "syncedAt": synced,
            "runs": runs, "vo2max": vo2}


# ───────────────────────── the change (pure, tested) ─────────────────────────

def uid(prefix):
    t = int(time.time() * 1000)
    digits = string.digits + string.ascii_lowercase
    s = ""
    while t:
        t, r = divmod(t, 36)
        s = digits[r] + s
    return prefix + s + "".join(random.choice(digits) for _ in range(4))


def fuel_plan(run):
    """Same rule as the hub's fuelPlan(): HBCD servings before/after, gels during."""
    m = run.get("mins") or 0
    label = run.get("label") or ""
    hard = bool(run["hard"]) if run.get("hard") is not None else bool(HARD_RE.search(label))
    if RACE_RE.search(label):
        return {"before": 1, "gels": 2 if m > 90 else 1 if m > 60 else 0, "after": 2, "after_optional": False}
    return {"before": 2 if m > 90 else 1 if (m >= 60 or hard) else 0,
            "gels": (m - 55) // 30 + 1 if m > 90 else 0,
            "after": 2 if m > 90 else 0, "after_optional": True}


def sync_hbcd(day):
    """Same rule as the hub's syncHbcd. Keeps ticked items; leaves the day alone when already right."""
    items = day.setdefault("items", [])
    keep = {it.get("auto"): it for it in items if it.get("auto")}
    plan = fuel_plan(day["run"]) if day.get("type") == "run" and day.get("run") else {"before": 0, "gels": 0, "after": 0}
    want = []
    for key, food, qty, optional in (("hbcd-before", "hbcd1", plan["before"], False),
                                     ("gel", "gelbeta", plan["gels"], False),
                                     ("hbcd-after", "hbcd1", plan["after"], plan.get("after_optional", False))):
        it = keep.get(key)
        if not qty:
            if it and it.get("eaten"):
                want.append(it)          # never throw away something already taken
            continue
        it = dict(it) if it else {"id": uid("i"), "slot": "snack", "eaten": False, "auto": key}
        it.update({"foodId": food, "qty": int(qty)})
        if optional:
            it["optional"] = True
        else:
            it.pop("optional", None)
        want.append(it)
    if [it for it in items if it.get("auto")] == want:
        return
    day["items"] = [it for it in items if not it.get("auto")] + want


def garmin_may_plan(day):
    """Hand-planned days are left alone; empty days (e.g. only breakfast added) are fair game."""
    return day is None or day.get("source") != "manual" or not day.get("type")


def apply_garmin(data, today, plans, covered, db):
    """Return (new data, [change notes]). Never edits anything outside the job's own fields."""
    out = copy.deepcopy(data)
    days = out.setdefault("days", {})
    notes = []

    def new_day():
        return {"type": None, "run": None, "sp": None, "source": "garmin", "items": []}

    # planned runs
    for i in range(DAYS_AHEAD):
        d = (today + timedelta(days=i)).isoformat()
        day, plan = days.get(d), plans.get(d)
        if not garmin_may_plan(day):
            continue
        if plan:
            if day and day.get("source") == "garmin" and day.get("type") == "run" and day.get("run") == plan:
                continue
            day = days.setdefault(d, new_day())
            day.update({"type": "run", "run": dict(plan), "sp": None, "source": "garmin"})
            sync_hbcd(day)
            notes.append(f"{d}: planned {plan['km']}km {plan['label']}".rstrip())
        elif day and day.get("source") == "garmin" and day.get("type") and d in covered:
            day.update({"type": None, "run": None, "sp": None})
            sync_hbcd(day)
            notes.append(f"{d}: garmin run removed from calendar, now unplanned")

    # finished runs
    for i in range(ACTUAL_DAYS):
        d = (today - timedelta(days=i)).isoformat()
        act, day = db["actuals"].get(d), days.get(d)
        if act:
            if day is None or not day.get("type"):
                day = days.setdefault(d, new_day())
                day.update({"type": "run", "run": {"km": act["km"], "mins": act["mins"], "label": ""},
                            "sp": None, "source": "garmin"})
                sync_hbcd(day)
                notes.append(f"{d}: unplanned run added")
            if day.get("actual") != act:
                day["actual"] = dict(act)
                notes.append(f"{d}: actual {act['km']}km in {act['mins']} min")
        elif day and "actual" in day:
            del day["actual"]
            notes.append(f"{d}: actual removed (no run in garmin)")

    # readiness
    block = {"syncedAt": db["syncedAt"], "nights": db["nights"]}
    if db.get("runs"):
        block["runs"] = db["runs"]
    if db.get("vo2max"):
        block["vo2max"] = db["vo2max"]
    if "planned" in db:
        block["planned"] = db["planned"]
    if out.get("garmin") != block:
        old = out.get("garmin") or {}
        if old.get("planned") != block.get("planned"):
            notes.append("upcoming runs list updated")
        if old.get("nights") != block["nights"]:
            notes.append("readiness updated")
        if old.get("runs") != block.get("runs") or old.get("vo2max") != block.get("vo2max"):
            notes.append("run history updated")
        if old.get("nights") == block["nights"] and old.get("runs") == block.get("runs") and old.get("vo2max") == block.get("vo2max") \
                and old.get("planned") == block.get("planned"):
            notes.append("garmin sync time updated")
        out["garmin"] = block
    return out, notes


# ───────────────────────── run ─────────────────────────

def setup_logging(verbose):
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(message)s", "%Y-%m-%d %H:%M:%S")
    fh = logging.handlers.RotatingFileHandler(STATE_DIR / "job.log", maxBytes=500_000, backupCount=2, encoding="utf-8")
    fh.setFormatter(fmt)
    log.addHandler(fh)
    if sys.stdout is not None:            # pythonw (Task Scheduler) has no console
        sh = logging.StreamHandler(sys.stdout)
        sh.setFormatter(fmt)
        log.addHandler(sh)
    log.setLevel(logging.DEBUG if verbose else logging.INFO)


def main(argv=None):
    p = argparse.ArgumentParser(description="ato hub garmin job")
    p.add_argument("--dry-run", action="store_true", help="show what would change, save nothing to the hub")
    p.add_argument("--no-garmin", action="store_true", help="skip the garmin refresh; use the local db and cached calendar")
    p.add_argument("--gmd-dir", default=str(DEFAULT_GMD_DIR), help="garmin-givemydata code folder")
    p.add_argument("--data-dir", default=str(DEFAULT_DATA_DIR), help="garmin-givemydata data folder")
    p.add_argument("--show-calendar", action="store_true", help="print the garmin calendar items found (for checking)")
    p.add_argument("--no-calendar", action="store_true", help="skip the google calendar line")
    p.add_argument("-v", "--verbose", action="store_true")
    args = p.parse_args(argv)
    setup_logging(args.verbose)

    today = date.today()
    try:
        url, token = read_credential()
        if args.no_garmin:
            cal = load_cached_calendar()
        else:
            cal = refresh_garmin(Path(args.gmd_dir), Path(args.data_dir), today)
        if args.show_calendar:
            for key, month in sorted((cal.get("months") or {}).items()):
                for it in month.get("calendarItems") or []:
                    log.info("calendar %s %-20s %-12s %s", it.get("date"), it.get("itemType"),
                             it.get("sportTypeKey") or it.get("activityTypeKey"), it.get("title"))
        plans, covered = planned_runs(cal)
        db = read_db(args.data_dir, today)
        db["planned"] = upcoming(planned_list(cal), today)

        final = save_to_hub(Hub(url, token), today, plans, covered, db, args.dry_run)
    except Exception as e:  # noqa: BLE001  log and fail the task
        log.error("failed: %s", e, exc_info=args.verbose)
        return 1

    # the family calendar line follows whatever the hub now says (hand-planned days included)
    if args.no_calendar:
        return 0
    try:
        import gcal
        gcal.sync(final, today, DAYS_AHEAD, dry_run=args.dry_run)
    except Exception as e:  # noqa: BLE001  the hub is saved; report the calendar separately
        log.error("calendar failed: %s", e, exc_info=args.verbose)
        return 1
    return 0


def save_to_hub(hub, today, plans, covered, db, dry_run):
    """Apply the job's changes with baseRev, retrying on 409. Returns the hub data as it now stands."""
    remote = hub.get()
    if remote.get("data") is None:
        raise RuntimeError("the hub has no synced data yet: turn on sync in the hub first")
    for attempt in range(1, MAX_TRIES + 1):
        new, notes = apply_garmin(remote["data"], today, plans, covered, db)
        if new == remote["data"]:
            log.info("no changes (rev %s)", remote.get("rev"))
            return new
        for n in notes:
            log.info("change: %s", n)
        if dry_run:
            log.info("dry run: nothing saved")
            return new
        status, body = hub.put(new, remote.get("rev", 0))
        if status == 200:
            log.info("saved rev %s", body.get("rev"))
            return new
        if status != 409:
            raise RuntimeError(f"PUT /data failed: {status} {body.get('error', '')}")
        log.info("someone saved first (rev %s), re-applying (try %d)", body.get("rev"), attempt)
        remote = body
    raise RuntimeError(f"gave up after {MAX_TRIES} clashes")


if __name__ == "__main__":
    sys.exit(main())
