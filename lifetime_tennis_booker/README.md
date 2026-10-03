# Life Time tennis court bot

Tell it a day and an approximate time. It books a court the moment Life Time
opens that court for booking, 8 days and 1 hour ahead. It tries a **120-minute** court
first, then a **90-minute** one, within your time range. Everything is done
from your phone.

## Using it from your phone

In the GitHub app or on github.com, open this repo → **Actions**, pick one of
these, and tap **Run workflow**:

| workflow | fill in | what happens |
|---|---|---|
| **🎾 Court: add request** | day, time, flex, courts | Saves a request. The day can be a weekday (`Saturday`), which repeats every week, or a date (`10/10`, `Oct 10`, `10/10/2026`), which is booked once. A date without a year means the next time it comes around. The time can be `8`, `8:00 AM`, `7pm`, `7p`, `18:30` or `1830`. Without am/pm it's the 24-hour clock (`8` = 8 AM, `18` = 6 PM). Flex is how many minutes earlier or later are OK. Courts is optional: `4,5` books only Court 4 or 5 (the ball-machine courts); blank means any court. If that date is already open for booking (less than 8 days away), it books the best free court right away instead of saving the request. |
| **🎾 Court: list requests** | – | Shows your requests with their ids, and when each one will next be tried. |
| **🎾 Court: remove request** | id | Deletes a request. Enter `all` to clear the list. |
| **🎾 Court: test (what would it book?)** | a date, time, flex | Searches right now and reports what it *would* book. It never books. |

**Tennis court bot (automatic + advanced)** is the hourly booker. You don't
need to run it yourself.

The result appears in the run's log, and as a push notification if you set up
ntfy (below).

## How the booking works

Life Time opens each court slot 8 days and 1 hour before it starts. A
Saturday 8:00 AM court opens the Friday before at 7:00 AM. For a request
like "Saturday around 8:00 AM, ±90 min":

1. At exactly **7:00:00 Friday** (when the 8:00 AM court opens), the bot
   takes the best court that is already open. Longer beats shorter (120
   minutes before 90), and closer to 8:00 beats farther. Earlier times such
   as 7:30, 7:00 and 6:30 opened before then and count as already open.
2. If none of those fits, it stays on and checks 8:30, 9:00 and 9:30 as each
   one opens (at 7:30, 8:00 and 8:30 Friday).
3. It never books a court before your preferred time has opened, because
   that could block your preferred time.
4. When it's done, it tells you what it booked or that it found nothing.

**If Life Time asks for a CAPTCHA:** the bot never tries to solve or skip it.
Its first booking step already holds the court for a few minutes, so it keeps
that hold and sends an **urgent** push notification ("Tennis court HELD -
confirm now"). Open the Life Time app right away and finish the booking. The
bot wins the race at 8:00:00, and you do the human check. This needs
`NTFY_TOPIC` (below). Without it, the notice only appears in the run log.
If the app doesn't show the held court, the hold expires by itself after a few
minutes and the court frees up again.

An hourly check (at :50 past each hour) looks for requests whose courts open
within the next hour, waits for the exact second, and books. Runs with nothing
to do take about 15 seconds.

## One-time setup

- **Secrets** (Settings → Secrets and variables → Actions → *Secrets*):
  - `LT_USERNAME`, `LT_PASSWORD`
  - `LT_BOOKING_URL`: your court-booking link (sport and club), e.g.
    `https://my.lifetime.life/clubs/nv/green-valley/resource-booking.html?sport=Tennis%3A++Indoor+Court&clubId=239&...`
  - `NTFY_TOPIC` (optional, but needed for the CAPTCHA hold above): a long
    random name. Install the **ntfy** app and subscribe to the same name to get
    push notifications.
- **Variables** (same page → *Variables*):
  - `LT_TIMEZONE` (default `America/Los_Angeles`)
  - `LT_BOOK`: leave unset while testing, and the bot only reports what it
    *would* book. Set it to `true` to book for real.
  - `LT_MAX_LISTED_PRICE`: Life Time lists a price on every court (e.g. $52
    for 2 hours) even when your membership includes courts. The bot refuses
    any court listed above this amount. The default is `0`, which means it
    never books. Set it to `52` if your membership covers courts.
- **Privacy:** consider making the repo private (Settings → General). The
  request list and run logs show when you play.

## Files

- `bot.py`: the bot (add/list/remove/try/check)
- `plan.py`: timing and slot-choice rules (`test_plan.py` covers them)
- `ltapi.py`: Life Time booking API client (login, court search, booking)
- `requests.json`: your saved requests
- `booker.py`: older browser-based version, kept for diagnostic runs
