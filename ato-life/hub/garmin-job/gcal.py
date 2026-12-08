"""Keeps the hub's planned sessions on a Google Calendar (the family home page's exercise line).

Uses a Google service account. Its key lives in Windows Credential Manager as the generic
credential "ato-hub-gcal": user name = service account email, comment = calendar id,
secret = the private key (PEM). Store it with store_calendar_key.py.

Only events this job made (private extended property atoHub=1) are ever changed or deleted.
"""
import base64
import json
import logging
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, timedelta

CRED_TARGET = "ato-hub-gcal"
SCOPE = "https://www.googleapis.com/auth/calendar.events"
TOKEN_URL = "https://oauth2.googleapis.com/token"
API = "https://www.googleapis.com/calendar/v3/calendars/"
TAG = "atoHub"

log = logging.getLogger("hub_garmin")


# ───────────────────────── what should be on the calendar (pure, tested) ─────────────────────────

def km_text(km):
    km = float(km or 0)
    return (f"{km:.1f}" if km % 1 else f"{km:.0f}") + "km"


def session_title(day):
    """Same wording as the hub: '7km easy', 'S&P A · 35 min'. None for rest / unplanned."""
    if not day:
        return None
    if day.get("type") == "run" and day.get("run"):
        r = day["run"]
        return (km_text(r.get("km")) + (" " + r["label"] if r.get("label") else "")).strip()
    if day.get("type") == "sp" and day.get("sp"):
        sp = day["sp"]
        t = "S&P " + str(sp.get("session") or "")
        if sp.get("mins"):
            t += f" · {sp['mins']} min"
        if sp.get("note"):
            t += " · " + sp["note"]
        return t.strip()
    return None


def wanted_events(data, today, days_ahead):
    """{"YYYY-MM-DD": title} for the window today .. today+days_ahead-1."""
    out = {}
    for i in range(days_ahead):
        d = (today + timedelta(days=i)).isoformat()
        t = session_title((data.get("days") or {}).get(d))
        if t:
            out[d] = t
    return out


def plan_changes(wanted, existing):
    """existing: [{"id", "date", "summary"}] of our own events in the window.
    Returns (create [(date, title)], update [(id, date, title)], delete [id])."""
    create, update, delete = [], [], []
    seen = set()
    for ev in sorted(existing, key=lambda e: e["id"]):
        d = ev["date"]
        if d in wanted and d not in seen:
            seen.add(d)
            if ev["summary"] != wanted[d]:
                update.append((ev["id"], d, wanted[d]))
        else:
            delete.append(ev["id"])            # no longer planned, or a duplicate
    for d, t in sorted(wanted.items()):
        if d not in seen:
            create.append((d, t))
    return create, update, delete


def event_body(d, title):
    nxt = (date.fromisoformat(d) + timedelta(days=1)).isoformat()
    return {"summary": title, "start": {"date": d}, "end": {"date": nxt},
            "transparency": "transparent", "description": "from ato hub",
            "extendedProperties": {"private": {TAG: "1"}}}


# ───────────────────────── Google ─────────────────────────

def _b64(b):
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def access_token(email, pem):
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import padding
    now = int(time.time())
    head = _b64(json.dumps({"alg": "RS256", "typ": "JWT"}).encode())
    claims = _b64(json.dumps({"iss": email, "scope": SCOPE, "aud": TOKEN_URL, "iat": now, "exp": now + 3600}).encode())
    key = serialization.load_pem_private_key(pem.encode(), password=None)
    sig = _b64(key.sign(f"{head}.{claims}".encode(), padding.PKCS1v15(), hashes.SHA256()))
    body = urllib.parse.urlencode({"grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
                                   "assertion": f"{head}.{claims}.{sig}"}).encode()
    status, res = _http("POST", TOKEN_URL, body, {"Content-Type": "application/x-www-form-urlencoded"})
    if status != 200:
        raise RuntimeError(f"google sign-in failed: {status} {res.get('error_description') or res.get('error', '')}")
    return res["access_token"]


def _http(method, url, body=None, headers=None):
    req = urllib.request.Request(url, data=body, method=method, headers=dict(headers or {}, **{"User-Agent": "ato-hub-garmin/1"}))
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            raw = r.read()
            return r.status, json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        raw = e.read()
        try:
            return e.code, json.loads(raw) if raw else {}
        except ValueError:
            return e.code, {"error": raw[:200].decode(errors="replace")}


class Calendar:
    def __init__(self, cal_id, token):
        self.base = API + urllib.parse.quote(cal_id, safe="") + "/events"
        self.h = {"Authorization": "Bearer " + token, "Content-Type": "application/json"}

    def _call(self, method, path="", params=None, body=None, ok=(200,)):
        url = self.base + path + ("?" + urllib.parse.urlencode(params) if params else "")
        status, res = _http(method, url, None if body is None else json.dumps(body).encode(), self.h)
        if status not in ok:
            err = (res.get("error") or {})
            msg = err.get("message") if isinstance(err, dict) else err
            if status in (403, 404):
                msg = f"{msg} (is the calendar shared with the service account, with 'make changes to events'?)"
            raise RuntimeError(f"calendar {method} failed: {status} {msg}")
        return res

    def ours(self, first, last):
        items, page = [], None
        while True:
            params = {"privateExtendedProperty": f"{TAG}=1", "singleEvents": "true", "maxResults": 250,
                      "timeMin": f"{first.isoformat()}T00:00:00Z",
                      "timeMax": f"{(last + timedelta(days=1)).isoformat()}T00:00:00Z"}
            if page:
                params["pageToken"] = page
            res = self._call("GET", params=params)
            for ev in res.get("items") or []:
                d = (ev.get("start") or {}).get("date")
                if d and first.isoformat() <= d <= last.isoformat():
                    items.append({"id": ev["id"], "date": d, "summary": ev.get("summary", "")})
            page = res.get("nextPageToken")
            if not page:
                return items

    def create(self, d, title):
        self._call("POST", body=event_body(d, title))

    def update(self, ev_id, d, title):
        self._call("PUT", "/" + ev_id, body=event_body(d, title))

    def delete(self, ev_id):
        self._call("DELETE", "/" + ev_id, ok=(200, 204, 410))


def load_key():
    """(email, calendar_id, pem) or None when the calendar line isn't set up."""
    import wincred
    c = wincred.read(CRED_TARGET)
    if c is None:
        return None
    if not c["user"] or not c["comment"]:
        raise RuntimeError(f'"{CRED_TARGET}" credential is missing the service account email or calendar id: run store_calendar_key.py again')
    return c["user"], c["comment"], c["secret"].decode("utf-8")


def sync(data, today, days_ahead, dry_run=False):
    """Bring the calendar in line with the hub for today .. today+days_ahead-1."""
    key = load_key()
    if key is None:
        log.info("calendar: not set up (no %s credential), skipped", CRED_TARGET)
        return
    email, cal_id, pem = key
    cal = Calendar(cal_id, access_token(email, pem))
    last = today + timedelta(days=days_ahead - 1)
    create, update, delete = plan_changes(wanted_events(data, today, days_ahead), cal.ours(today, last))
    if not (create or update or delete):
        log.info("calendar: up to date")
        return
    for d, t in create:
        log.info("calendar: add %s %s", d, t)
    for _, d, t in update:
        log.info("calendar: change %s to %s", d, t)
    for ev_id in delete:
        log.info("calendar: remove event %s", ev_id)
    if dry_run:
        log.info("calendar: dry run, nothing changed")
        return
    for d, t in create:
        cal.create(d, t)
    for ev_id, d, t in update:
        cal.update(ev_id, d, t)
    for ev_id in delete:
        cal.delete(ev_id)
    log.info("calendar: %d added, %d changed, %d removed", len(create), len(update), len(delete))
