# Life Time tennis court auto-booker

Books a **Saturday 8:00 AM** tennis court the moment Life Time opens the
reservation window (**8 days ahead**, i.e. the Friday of the week before), and
pushes a notification to your Android phone.

## Why it runs in the cloud, not on the phone

- **Android can't host this reliably.** Doze mode and app-standby delay
  background jobs by minutes, and a court that opens at 08:00:00 can be gone by
  08:00:05. Playwright (the browser-automation library) also can't run inside
  Termux.
- **Tapping through the app with Tasker/AutoInput is fragile.** Screen
  coordinates and element IDs change whenever Life Time updates the app.
- **GitHub Actions** gives a free Linux machine on a schedule. It drives
  `my.lifetime.life`, the same booking system the app uses, in a headless
  Chrome. Your phone only receives the result.

## How the timing works

GitHub cron is UTC-only and doesn't know about daylight saving. 08:00 Pacific
is 15:00 UTC in summer and 16:00 UTC in winter. So the workflow fires at both
13:50 and 14:50 UTC every Friday, and `schedule.py` lets only the run whose lead
time is between 15 and 100 minutes act (`test_schedule.py` checks both seasons
and the week DST changes). That run:

1. starts about 70 min early, which absorbs GitHub's usual 5–30 min schedule lag,
2. logs in 3 min before the window opens,
3. sleeps until exactly 08:00:00 (runner clocks are NTP-synced),
4. reloads the booking page until the 8:00 AM slot appears (up to 3 min),
   clicks it, and clicks through the confirmation screens,
5. sends you a notification with the result.

## Setup (≈10 min, all doable from your phone's browser)

1. **Get your booking URL.** On my.lifetime.life, go to your club → Court
   Reservations. Pick Tennis, your duration, and any date, then copy the URL
   from the address bar. The script replaces its `date=` value with the target
   Saturday.
2. **Add repo secrets** (GitHub → Settings → Secrets and variables → Actions →
   *Secrets*):
   - `LT_USERNAME`: your Life Time login email or member number
   - `LT_PASSWORD`
   - `LT_BOOKING_URL`: the URL from step 1
   - `NTFY_TOPIC` (optional, recommended): a long random name, e.g.
     `tennis-7f3k9q2x`. Install the **ntfy** app from the Play Store and
     subscribe to the same topic to get push notifications.
3. **Optional repo variables** (same page → *Variables*). Defaults in brackets:
   - `LT_TIMEZONE` [`America/Los_Angeles`]
   - `LT_TARGET_TIME` [`8:00 AM`], written exactly as the site shows it
   - `LT_OPEN_TIME` [`08:00`], the local time the window opens
   - `LT_TARGET_WEEKDAY` [`saturday`]
   - `LT_DAYS_AHEAD` [`8`]
   - `LT_PREFERRED_COURTS`, e.g. `Court 3, Court 4`
   - `LT_UPLOAD_SCREENSHOTS`: set to `true` only while debugging. **This repo is
     public**, and screenshots can show your name.
4. **Do a dry run.** Actions tab → *Life Time tennis booking* → *Run workflow*
   (also works in the GitHub Android app). Leave `dry_run` and `now` ticked. The
   run logs in, picks the slot, and stops before the final confirm button. If
   it stalls, turn on screenshots and check the log: the wording patterns at
   the top of `booker.py` may need a tweak for your club.

## If your club's window opens at a different time

For the cron times, take one hour before the open time in **both** UTC offsets,
then subtract 10 minutes. Examples:

- Window opens at **midnight Pacific**: `50 5,6 * * 5`
- Window opens at **08:00 Eastern**: `50 10,11 * * 5`

Also set `LT_OPEN_TIME`, and `LT_TIMEZONE` if you're not on Pacific time.

## Caveats

- This was built without access to Life Time's site, so the page wording and
  login-form selectors are best guesses. Test with the dry run.
- Automated booking may conflict with Life Time's terms of use. Use it for
  your own account only.
- GitHub pauses scheduled workflows in public repos after 60 days with no
  commits. It emails you first; re-enable it from the Actions tab.
- Run tests locally: `pip install -r requirements.txt && pytest -q`.
