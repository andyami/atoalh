# ato hub — build spec

Andy's personal day / week dashboard. Replaces the E&N tool, the exercise planner and the separate morning brief. Lives at `ato-life/hub/index.html` on GitHub Pages (public repo, so **no personal data in code** — everything personal is stored on the device in phase 1 and behind a private key in phase 2).

## Style

- Single-file HTML, no framework, matches the atoalh dashboard: near-black `#0c0e0d`, cards `#141714`, gold `#C59100`, amber `#f0b429`, blue `#4a9eff`, green `#3ddc84`, teal `#2dd4b0`, lilac `#b39dff`.
- Fonts: Syne 800 for page titles, DM Mono for text, Space Grotesk 600 (tabular) for numbers.
- **Copy is all lower case.** Small labels may be ALL CAPS. Acronyms stay upper (S&P, HBCD, RPE, HRV). Never sentence case or Title Case.
- Runs are written as distance + type with no space and no word "run": `7km easy`, `11km long`.
- Day types have tinted cards: run = gold, S&P = blue, rest = lilac (low-opacity background + border).
- Phone first (iPhone home-screen web app), works on desktop.

## Screens

1. **today** — greeting, then three columns on desktop (1200px+; 768px+ puts fuel and life side by side under each other), and the same cards in the same order, one column, on the phone:
   - **exercise**: today's session card (open session / move or swap) with the run window weather folded in, tomorrow (gets the run window instead when today has no run left), this week strip with the goal race countdown (`settings.race {name, date}`, set in settings), coming up (next 2 weeks from the hub's plan, with the coach's RTR name, and the last 5 done from Garmin), readiness.
   - **fuel**: fuel left today (kcal + protein / carbs / fat), meals for the day with ticks, fuel tomorrow (targets, coach note, HBCD chips).
   - **life**: calendar for the next 7 days, reminders, health to-dos.
   On desktop a "your trends" section follows with Garmin stats and charts.
2. **week** — Mon–Sun cards with session, targets, HBCD chips and meals; tap a day to edit (type, distance, minutes, label, S&P session; for a run, pick from your plan: the upcoming Garmin runs in `garmin.planned`. Picking a run planned for another day moves it here and that day takes what this day had; both become `manual`, and the watch keeps Garmin's date); fill week defaults; weekends marked plan only.
3. **food** — pick a day; per slot (breakfast, dinner, tea, snack) choose foods and tick them eaten; quick add (name, section, kcal / P / C / F, just this once or save to my foods); manage my foods.
4. **settings** — weight, rest-day kcal, protein, fat, default breakfast, tracked days, health to-dos, backup export / import.

## Targets (maintain)

```
kcal    = restKcal + runKm × 0.95 × weightKg + spMinutes × 5
protein = 145 g (setting)
fat     = 65 g  (setting)
carbs   = (kcal − protein×4 − fat×9) / 4
```

- Defaults: restKcal 2,300, weight 72.8 kg (→ 69 kcal/km), protein 145, fat 65.
- Running kcal comes from distance × bodyweight, never Garmin's calorie figure (HR-based estimates are unreliable for Andy).
- Weight is a setting only. It is never charted or shown on the dashboard.
- S&P minutes: post-op weeks 1–2 ≈ 20, weeks 3–4 ≈ 30, weeks 5–6 ≈ 35, then full sessions A / B ≈ 50. Cardiac rehab counts the same way (S&P session `rehab`, 5 kcal/min, usually 60).

Running coach adjustments (dec 2026), applied on top of the formula:

| day | carbs | fat |
|---|---|---|
| long run day (planned run ≥ 90 min, not a race) | 6 g/kg, including run fuel | normal |
| day before a long run | formula + 1 g/kg | normal |
| the 2 days before a race of 15 km+ (carb load, low fibre) | 8 g/kg | 50 g |
| race day | formula | normal |

kcal is rebuilt from protein × 4 + fat × 9 + carbs × 4 on adjusted days. Deload weeks need no rule: carbs follow the lower mileage. Never cut calories in a build block.

## Weekly pattern

- Runs come from the Garmin calendar (phase 2) or are entered by hand (phase 1). Every day can be overridden in the tool.
- Runs roughly every other day, long run at the weekend.
- S&P: session A and session B once each per week, on non-run days. Other non-run days are rest.
- Tracking (food ticks) Mon–Fri only. Sat / Sun show targets and HBCD but are **plan only**.

## Food

- Slots: breakfast, dinner (midday), tea (evening), snack.
- Breakfast defaults: `meal 360 | semi-skimmed` (634 kcal · P46 C65 F21) and `meal 360 | almond milk` (512 · P34 C46 F20). The chosen default fills every tracked day.
- Tea: the 33 meal prep meals, using Andy's portion (`atoMacros` from `home/meal-prep-planner`). Keep these in sync if the meal prep planner changes.
- HBCD 1 = 25 g Bulk HBCD: 95 kcal, 24 g carbs.
- Quick add saves either to that day only, or to my foods (permanent).
- Elvanse note on breakfast: shake from 9:00 (food only delays the peak; nothing to enforce).

## Run fuel rule (auto-added to snacks on run days)

From the running coach, dec 2026. `fuelPlan()` in index.html and `fuel_plan()` in garmin-job/hub_garmin.py must stay identical.

- **Harder session** = label contains fartlek, tempo, threshold, interval, HMP / HM pace or race. Strides don't count (`easy+strides` is easy). The edit-day sheet can override it (`run.hard`).

| planned run | before (20–30 min out) | during | after |
|---|---|---|---|
| under 60 min, easy | nothing | water | nothing |
| 60–90 min, or any harder session | HBCD 25 g | water | normal carb + protein meal |
| over 90 min | HBCD 50 g | SiS Beta gel at 40–45 min, then every 30 (stop 10 min before the end) | HBCD 50 g, **optional**: only if the next meal is 1h+ away; not counted until ticked |
| race | HBCD 25 g, 20 min before; breakfast 2–2.5 g/kg carbs 3h before, low fat; sodium tab + 500 ml water | gels at ~40 and ~75 min, sodium tab at halfway | HBCD 50 g + 30 g protein, then a normal meal |

- SiS Beta Fuel gel: 158 kcal, 40 g carbs.
- No HBCD between 6:00 and 9:30 (Elvanse window). Before a run earlier than 9:30, a normal carb breakfast after the dose instead.
- 25–30 g protein within 60 min after any run of 60+ min, any harder session, S&P and rehab (counts toward the 145 g).
- S&P must never be the day before a long run or a harder session (or the same day). The hub warns when saving a clash and flags it on the week card. Rehab is exempt.
- Coach's workout names: `RTR07 01 | 7km easy | ~40 min`. Types: easy, long, recovery, fartlek, tempo, threshold, intervals, HMP, race; `+strides` on easy runs. The garmin job reads the label and the minutes from the name.

## Data model (storage key `atoHub_v1`)

```js
{
  version: 1,
  settings: { weightKg, restKcal, proteinG, fatG, kcalPerKmPerKg: 0.95, spKcalPerMin: 5,
              defaultBreakfast: foodId, trackedDays: [1,2,3,4,5], todos: [{id, text, done}] },
  foods: [{ id, name, slot: 'breakfast'|'dinner'|'tea'|'snack', kcal, p, c, f,
            source: 'seed'|'mealprep'|'custom', hidden? }],
  days: { 'YYYY-MM-DD': {
    type: 'run'|'sp'|'rest',
    run: { km, mins, label, name? },     // label e.g. 'easy', 'long', 'fartlek'; name = coach's workout name when picked from the plan
    sp:  { session: 'A'|'B', mins, note },
    source: 'manual'|'garmin',
    items: [{ id, foodId?, name?, slot, kcal?, p?, c?, f?, qty: 1, eaten: false, auto?: 'hbcd-before'|'hbcd-after' }],
    actual?: { km, mins }                // phase 3: from Garmin after the run
  } },
  garmin?: { syncedAt,                   // written only by the mini PC job (garmin-job/)
             nights: { 'YYYY-MM-DD': { sleepH, sleepScore, rhr, bbWake, hrv, hrvStatus, readiness } },  // last 28
             runs: [ { d, km, mins, hr, te } ],  // last 84 days
             planned: [ { d, km, mins, label, name } ],  // every planned Garmin run, next 14 days (picker + list)
             vo2max }
}
```

Each device keeps a local copy in localStorage (`atoHub_v1`) and works offline.

## Sync (built)

- `ato-life/hub/worker.js` — Cloudflare Worker, created in the dashboard. KV binding `HUB`, secret `HUB_TOKEN` (generated in the hub's settings, never in the repo). Only `https://andyami.github.io` may call it.
- API: `GET /data` → `{data, rev, updatedAt}`; `PUT /data` with `{data, baseRev, by}` → `200 {rev}` or `409 {data, rev}` when someone saved first. Header `Authorization: Bearer <HUB_TOKEN>`.
- The hub pushes 1.2 s after any change and when the app is hidden, pulls on open, on return to the app and every 60 s.
- Clashes use a three-way merge against the last synced copy (`atoHub_base`): per settings key, per day, per food id — whatever this device changed wins, everything else comes from the server.
- Device settings live in `atoHub_sync` (`url`, `token`, `device`) and `atoHub_meta` (`rev`, `dirty`).
- KV free plan: 1,000 writes and 100,000 reads a day — a busy day is well under 100 writes.
- **Anything else that writes (the mini PC Garmin job) must follow the same rule:** GET, change only its own fields (e.g. `days[date].run` when `source` is `garmin`, `days[date].actual`, a top-level `garmin` block for readiness), PUT with `baseRev`, and on 409 re-apply its change to the returned data and retry.

## Apple reminders (built, dec 2026)

Andy keeps Apple Reminders (lists: today & tomorrow, future, eventually, plus joint lists shared with Ami). Apple has no web API, so an iPhone Shortcut, **hub reminders**, pushes them.

- The Shortcut finds every open reminder and posts one line per reminder, `list || title || due` (due is ISO 8601 or empty), as JSON `{"text": …}` to `POST /reminders` on the sync Worker with the same sync key. It runs from personal automations (when Reminders is closed, plus a few times a day for Ami's changes to joint lists) and from the card's refresh button (`shortcuts://run-shortcut?name=hub%20reminders`, iPhone only).
- The Worker parses the lines and keeps `{lists: [{name, items: [{title, due}]}], count, updatedAt}` under its own KV key `reminders`, apart from the hub data, so it never clashes with the phone or the mini PC. `GET /reminders` returns it. Nothing lands in the public repo.
- The today screen shows a read-only **reminders** card under the session card (only on devices connected to sync). Lists always sort t&t (today & tomorrow, ATO gold `#A48300`), life (joint colour `#A79B8E`), future, someday, then any others. The t&t and life lists start open and the rest fold away (tap to toggle); items sort by due date, then undated. Due text: `overdue · …` red, today amber, later muted. The footer says when the Shortcut last ran and turns amber after 12 h. Ticking off happens in Reminders.
- Which lists show is `settings.remindersLists` (array of names, case-insensitive; missing = every list sent). The hub caches the last copy in `atoHub_rem` and refetches on open, on return to the app and every 5 min.

## Phases

1. **hub, manual** — done: everything above, days picked by hand, backup export / import.
2. **sync** — done for phone ↔ mini PC via the Worker. Mini PC garmin job done (`garmin-job/`, task "ato hub garmin"): planned runs, actuals and readiness, with readiness tiles and a stale-data warning on the today screen. Google Calendar line done (service account, events tagged by the job). Original brief: mini PC job (Windows Task Scheduler, hourly 06:00–22:00) using the saved Garmin sign-in: reads planned workouts from the Garmin calendar (writes them as days with `source: 'garmin'` unless the day was edited by hand, `source: 'manual'`), and finished activities, sleep, body battery and HRV → writes to the Worker. Nightly `garmin-givemydata` sync with a stale-data warning in the hub. Planned sessions also written to the `ATO | Health & Fitness` Google Calendar so the family home page keeps its exercise line.
3. **actuals** — done: after a run syncs, the day's targets switch to the actual distance; readiness tiles fill in; calendar on the today screen; weather for the run window. Calendar reads the family calendar proxy (next 7 days); weather is Open-Meteo hourly for the next run day, picking the hour with the lowest rain chance, then mild and calm. Desktop shows 12-week km, recent runs, HRV, resting HR, sleep, body battery and readiness, and this week's fuel. No layout or logic change on the phone beyond the calendar and run window cards.

## Housekeeping

- Done: `ato-life/exercise-planner`, `ato-life/exercise-nutrition-today` and `home/weekly-meal-planner` moved into `archive/` (none were linked from the menu).
- Done (dec 2026): retired the planner's `exercise-brief` worker and the MFP → Apple Health → Shortcut → `ato-nutrition` worker pipeline. Nothing live used them: the family brief (`index.html`) gets its exercise line from the Google Calendar proxy, and the menu links only the hub. The archived pages no longer call either worker. Andy deletes both workers in Cloudflare and the two iOS Shortcuts / automations by hand.
