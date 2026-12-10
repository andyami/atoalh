# ato hub · garmin job

Runs on the mini PC every hour 06:00–22:00. Uses garmin-givemydata's saved sign-in to
refresh the last 2 days of Garmin data and read the Garmin calendar, then writes to the
hub sync Worker following the rules in [`../SPEC.md`](../SPEC.md) ("Sync").

What it writes, and nothing else:

- **planned runs**, today + 13 days, as `source: 'garmin'` days with the HBCD snacks.
  Days you planned by hand (`source: 'manual'` with a type) are never touched. Empty days
  (only food on them) can be filled. To cancel a garmin run, set the day to rest in the hub;
  moving or swapping a day also marks both days manual.
  A garmin day whose workout is removed from the calendar goes back to unplanned.
- **`days[date].actual`** `{km, mins}` from finished runs, last 7 days. A run on an unplanned
  day adds a garmin run day; on a rest or S&P day only `actual` is set.
- **`garmin`** `{syncedAt, nights: {date: {sleepH, sleepScore, bbWake, hrv, hrvStatus, readiness}}}`, last 7 nights.
  Also `garmin.planned`: every planned run in the next 14 days `{d, km, mins, label, name}`,
  even on days planned by hand, for the hub's "from your plan" picker and runs list.

Then it puts the hub's planned sessions for the next 14 days on the **ATO | Health & Fitness**
Google Calendar (the family home page's exercise line): one all-day, free event per run or S&P
day, titled like the hub (`7km easy`, `S&P A · 35 min`). Rest days get nothing. Only events the
job made (tagged `atoHub=1`) are ever changed or removed, and past days are left alone.

## keys

Nothing is stored in the repo. The job reads one generic credential from Windows
Credential Manager, `ato-hub-garmin`: user name = Worker URL, password = the hub sync key.
Add it yourself (it asks for the key without showing it):

```powershell
cmdkey /generic:ato-hub-garmin /user:https://<your-worker>.workers.dev /pass
```

Garmin needs no new key: it reuses garmin-givemydata's saved session.

### google calendar (service account)

1. In [Google Cloud console](https://console.cloud.google.com/): create a project (or use one),
   enable the **Google Calendar API**, then IAM & Admin → Service accounts → create one
   (no roles needed) → Keys → Add key → JSON. A `.json` file downloads.
2. In Google Calendar: settings for **ATO | Health & Fitness** → Share with specific people →
   add the service account's email (`…@….iam.gserviceaccount.com`) with **Make changes to events**.
   Copy the **Calendar ID** from "Integrate calendar" on the same page.
3. Store the key (only the account email is printed), then delete the `.json` file:

```powershell
python store_calendar_key.py "$HOME\Downloads\<key>.json" --calendar "<calendar id>"
python store_calendar_key.py --check
```

Without the `ato-hub-gcal` credential the job just skips the calendar.

## use

Run with garmin-givemydata's Python (`~\garmin-givemydata\venv\Scripts\python.exe`):

```powershell
python hub_garmin.py --dry-run --show-calendar   # check, save nothing
python hub_garmin.py                             # normal run
python hub_garmin.py --no-garmin                 # skip garmin, use local db + cached calendar
python hub_garmin.py --no-calendar               # skip the google calendar line
python -m unittest test_hub_garmin.py test_gcal.py   # tests
.\install-task.ps1                               # schedule it (-Uninstall to remove)
```

Log: `%LOCALAPPDATA%\ato-hub-garmin\job.log`. Calendar cache: `%LOCALAPPDATA%\ato-hub-garmin\calendar.json`.

If the log says garmin sign-in failed, run `garmin-givemydata --visible` once and sign in.
