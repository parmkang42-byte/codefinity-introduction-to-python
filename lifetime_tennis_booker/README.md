# Life Time tennis court bot

Tell it a day and an approximate time. It books a court the moment Life Time
opens that day for booking (9:00 AM, 8 days ahead). It tries a **120-minute** court
first, then a **90-minute** one, within your time range. Everything is done
from your phone.

## Using it from your phone

Everything goes through one form, **🎾 Tennis**. Open it with your
home-screen shortcut (`.../actions/workflows/court-add.yml`), or in GitHub go
to **Actions → 🎾 Tennis**, tap **Run workflow**, pick what you want, fill in
the boxes it needs, and tap the green button. The answer arrives as a phone
notification in about 20 seconds.

| What would you like to do? | fill in | what happens |
|---|---|---|
| **My bookings** | – | Lists your upcoming Life Time reservations, numbered, straight from your account (including ones you made in the app). |
| **Book a court** | day, time, (courts), (flex) | `10/31` books once; `Saturday` repeats every week. If that day is already open (under 8 days away) it books right away; otherwise it books at 9:00 AM, 8 days before. |
| **Cancel a booking** | day (and time if you have two that day) | Cancels that reservation. `10/31`, `Saturday` (the next one) or its number from **My bookings** all work. Leave the day blank to just see the list. |
| **My weekly requests** | – | Shows your repeating requests and when each one next books. |
| **Stop a weekly request** | day | `Saturday` stops the Saturday request (`all` stops every one). Bookings already made are kept. |
| **What's free? (never books)** | a date, time | Shows what it *would* book right now. |

Typing rules: a date can be `10/31`, `Oct 31` or `10/31/2026` (no year = the
next one). A time can be `8`, `8:00 AM`, `7p`, `4:30pm` or `18:30`; a number on
its own is the 24-hour clock (`8` = 8 AM, `18` = 6 PM). Add `+` (or "or later") for that time or later only: `9+` means start
at 9:00 at the earliest, up to the flex later (9:00–10:30 with flex 90). **Courts** `4,5` limits
it to the ball-machine courts; blank means any court. **Flex** is how many
minutes earlier or later are OK (default 90).

**Cancelling:** Life Time marks court reservations as not editable online and
shows "Call to cancel" on its website, even inside the free-cancel window (up
to 24 hours before). The bot tries the same cancel the website's button would
use; if Life Time refuses, the notification says so and gives the club's phone
number. More than 24 hours before is required either way.

You can also just tell Claude ("what do I have booked?", "cancel Sunday's
court") in the chat where this bot was built, and it will run the form for you.

**Tennis court bot (automatic + advanced)** is the hourly booker. You don't
need to run it yourself.

The result appears in the run's log, and as a push notification if you set up
ntfy (below).

## How the booking works

Life Time opens a whole day's courts at once, at 9:00 AM, 8 days before.
Every Saturday court opens the Friday before at 9:00 AM. For a request like
"Saturday around 8:00 AM, ±90 min":

1. The bot logs in a couple of minutes early and, at exactly **9:00:00
   Friday**, takes the best court that is free between 6:30 and 9:30 AM.
   Longer beats shorter (120 minutes before 90), and closer to 8:00 beats
   farther.
2. If nothing fits, it keeps retrying for 5 minutes in case courts show up a
   little late.
3. It books at most one court per request per week.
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
