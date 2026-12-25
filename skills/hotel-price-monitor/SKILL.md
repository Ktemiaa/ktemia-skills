---
name: hotel-price-monitor
description: Track one hotel's price for one stay over time with the Ktemia API. Price a hotel now, start a monitor that re-checks it on a schedule, set a target price for an alert, read the price history or export it as CSV, and pause or stop it. Use when the user asks to watch, track, or monitor a hotel price, wants an alert when a stay gets cheaper, or asks how a hotel's price has moved. Asks for missing details instead of guessing.
version: 1.1.0
allowed-tools: Bash(python3 scripts/ktemia.py:*)
metadata:
  openclaw:
    emoji: "📉"
    homepage: https://www.ktemia.com/docs/api/hotels/monitors/create/
    requires:
      env: [KTEMIA_API_KEY]
      anyBins: [python3, python]
    primaryEnv: KTEMIA_API_KEY
    envVars:
      - name: KTEMIA_API_KEY
        required: true
        description: Ktemia API key from https://app.ktemia.com (Free plan includes 100 requests a month and one monitor).
---

# Hotel price monitoring with the Ktemia API

A monitor is **one hotel and one stay**, re-priced on a schedule so the price has a history. Ktemia records the cheapest bookable option at each check, across every booking site it compares, and can email the user when the price reaches a target. It does not book: the traveller books on the seller's site.

For searching a whole city, use a city hotel search (the `hotel-search` skill in this plugin, if it is installed). This skill starts from one known property.

API reference: https://www.ktemia.com/docs/api/hotels/monitors/create/ · Setup guide: https://www.ktemia.com/blog/hotel-price-drop-alerts/

## Before you call anything

1. You need `KTEMIA_API_KEY` in the environment. If it is missing, tell the user to create a key (https://www.ktemia.com/docs/api/#authentication) and export it. Never print the key or put it in code you write for a browser.
2. You need **a hotel, a check-in date, and a check-out date**. Adults default to 2 and rooms to 1.
3. **Do not guess.** If the hotel or either date is missing or vague, ask. A monitor costs requests every day it runs, so a monitor on a guessed stay wastes the user's quota for weeks.
4. Dates are `YYYY-MM-DD`, check-in is today or later, and the stay is 1 to 30 nights. The stay of a monitor cannot be changed later: a different stay is a new monitor.

## What it costs

Every call is one request against the monthly quota, including `list`, `show`, and `history`. Creating a monitor prices the stay once, straight away. After that, **each scheduled check is one request**.

| Plan     | Monitors at once | Checks a day | Monthly requests |
| -------- | ---------------- | ------------ | ---------------- |
| Free     | 1                | 1            | 100              |
| Pro      | 20               | 1            | 20,000           |
| Growth   | 120              | 2            | 100,000          |
| Business | 1,000            | 4            | 500,000          |

One monitor at one check a day is about 30 requests a month. Before creating several monitors on a small plan, say what they will cost. A monitor ends at check-in: the next scheduled check sets `status: finished` instead of pricing, at no cost, and it stops counting against the plan's monitor limit. It can still read `active` for a few hours after check-in. Checking a finished monitor by hand spends a request and normally fails, so read its history instead.

`python3 scripts/ktemia.py quota` shows the plan and the requests left. It is the one call that costs nothing.

## Workflow

Use the bundled script `scripts/ktemia.py` in this skill's directory. It needs only Python 3, no packages. Every command prints JSON.

### 1. Find the hotel's id

```bash
python3 scripts/ktemia.py find "Pod Times Square"
# -> {"locations": [{"name": "Pod Times Square, New York, United States", "type": "hotel", "hotelId": "2961389"}]}
```

Use the `hotelId` of the row for that property. Hotels, resorts, guesthouses, hostels, apartments and other bookable properties all have one; a city, neighbourhood, landmark or Google place row has no `hotelId` and cannot be monitored. If several hotels match, **ask which one**. If the user only has a city, use the `hotel-search` skill first and come back with the hotel they pick.

### 2. Price it now (optional)

```bash
python3 scripts/ktemia.py price --hotel 2961389 --checkin 2027-03-12 --checkout 2027-03-14
```

One request, nothing saved. Returns the cheapest option, every seller's `price` (before taxes) and `total` (with taxes), and `available: false` when nothing is bookable for that stay. Use it to show the user today's price before they decide on a target.

### 3. Start the monitor

```bash
python3 scripts/ktemia.py watch --hotel 2961389 --checkin 2027-03-12 --checkout 2027-03-14 --target-price 350 --label "NYC spring weekend"
python3 scripts/ktemia.py watch --hotel 2961389 --checkin 2027-03-12 --checkout 2027-03-14 --target-price 350 --email --digest weekly
```

Options: `--adults`, `--rooms`, `--child-ages 4,7`, `--country GB` (the market; prices come back in its currency, and a monitor keeps one market for life), `--checks-per-day 1|2|4` (capped by plan), `--target-price N`, `--email` (alerts and digests by email; without it nothing is emailed and the monitor is read in the dashboard or here), `--digest weekly|monthly` (sent by email, so it needs `--email`). When the user asks for a digest or an alert "by email", always pass `--email`.

The answer is the monitor with its first check already in it: `current`, `lowest`, `highest`, and `bySeller`. Tell the user the `monitorId`, today's price, and when they will hear from it.

**The target is compared with the before-tax stay price** (`current`), not the total with taxes. When the user gives a budget "with tax", say so and suggest a target from the gap between `price` and `total` on step 2. An alert is sent once when a check reaches the target, not every day it stays below.

### 4. Read it back

```bash
python3 scripts/ktemia.py list                      # every monitor, plus limits.monitors / monitorsUsed
python3 scripts/ktemia.py show mon_2Xoiw0pb0tmP     # one monitor now
python3 scripts/ktemia.py history mon_2Xoiw0pb0tmP  # every check, oldest first
python3 scripts/ktemia.py history mon_2Xoiw0pb0tmP --csv > prices.csv
```

Each history row has `checkedAt`, `status`, `price` (before tax), `totalPrice`, `currency`, `provider` (the cheapest seller at that check), `optionCount`, and `usualPrice`. A failed check is still a row, with `status: failed`, `price: null`, and an `errorCode` (for example `QUOTA_EXCEEDED` when the month's requests ran out), so a gap in the series is visible rather than missing. Treat it as a break, not a zero. Summarise movement in words ("down $18 since it started, lowest on 3 February at Priceline"). Do not invent a trend from one or two checks.

`--since` and `--until` take ISO timestamps to read part of the series.

### 5. Change or stop it

```bash
python3 scripts/ktemia.py check  mon_2Xoiw0pb0tmP                       # price now, outside the schedule (one request)
python3 scripts/ktemia.py update mon_2Xoiw0pb0tmP --target-price 320
python3 scripts/ktemia.py update mon_2Xoiw0pb0tmP --clear-target
python3 scripts/ktemia.py update mon_2Xoiw0pb0tmP --pause                # stops checks and their cost
python3 scripts/ktemia.py update mon_2Xoiw0pb0tmP --resume
python3 scripts/ktemia.py update mon_2Xoiw0pb0tmP --dashboard-only --digest none
python3 scripts/ktemia.py stop   mon_2Xoiw0pb0tmP                        # shows what would be deleted; deletes nothing
python3 scripts/ktemia.py stop   mon_2Xoiw0pb0tmP --yes                  # deletes the monitor and its history
```

`stop` cannot be undone. Without `--yes` the script deletes nothing: it prints the monitor that would go and exits with status 2. Show that to the user, offer `history --csv` first if they may want the data, and add `--yes` only after they confirm deleting that monitor. If they only want the checks to stop, use `update --pause`, which keeps the history. History is kept until 30 days after check-in (`keptUntil`), then removed.

### Booking

A monitor records prices, not booking links. When the user wants to book, run a fresh city search for the same stay (the `hotel-search` skill in this plugin, if it is installed, or https://www.ktemia.com/docs/api/hotels/search/) and give them the seller's link from that search.

## Errors

The script prints the API error and exits non-zero. Common codes:

- `MISSING_FIELD` / `INVALID_REQUEST`: fix the field named in `param`.
- `INVALID_HOTEL_ID` (400) / `PROPERTY_NOT_FOUND` (404): the id is not a property. Look it up again with `find`.
- `DATE_IN_PAST`, `STAY_TOO_LONG`: ask for other dates.
- `MONITOR_LIMIT_REACHED` (403): the plan's monitor limit is reached. Offer to stop one (`list` shows which are active) or point to https://www.ktemia.com/pricing/.
- `CHECKS_TOO_OFTEN` (403): more checks a day than the plan allows. Use the plan's number.
- `MONITOR_NOT_FOUND` (404): no monitor with that id on this account. Run `list`.
- `QUOTA_EXCEEDED` (429): the month's requests are gone, and scheduled checks stop too. Tell the user and do not retry. `quota` shows when it resets.
- `RATE_LIMIT_EXCEEDED` (429): too fast. Wait for `Retry-After` and continue.
- `SEARCH_FAILED` (502): pricing failed this time. `check` records it as a failed check. Retry once later.
- `MISSING_API_KEY` / `INVALID_API_KEY` (401): the key is missing or wrong.

Full list: https://www.ktemia.com/docs/api/#errors

## Without Python

```bash
curl "https://api.ktemia.com/hotels/price?hotelId=2961389&checkin=2027-03-12&checkout=2027-03-14" -H "X-API-Key: $KTEMIA_API_KEY"

curl https://api.ktemia.com/hotels/monitors \
  -H "X-API-Key: $KTEMIA_API_KEY" -H "Content-Type: application/json" \
  -d '{"hotelId": "2961389", "checkin": "2027-03-12", "checkout": "2027-03-14", "targetPrice": 350}'

curl https://api.ktemia.com/hotels/monitors -H "X-API-Key: $KTEMIA_API_KEY"
curl "https://api.ktemia.com/hotels/monitors/$ID/history?format=csv" -H "X-API-Key: $KTEMIA_API_KEY"
curl -X PATCH https://api.ktemia.com/hotels/monitors/$ID -H "X-API-Key: $KTEMIA_API_KEY" \
  -H "Content-Type: application/json" -d '{"status": "paused"}'
```

Deleting a monitor is `DELETE /hotels/monitors/{id}`. It removes the monitor and its history with no undo, so it is left out here: use `stop --yes` above, after the user confirms.

## Also in the dashboard and MCP

Monitors belong to the account, not to one key. A monitor made here shows up in the dashboard at https://app.ktemia.com/hotel-monitors with its price chart, and in the Ktemia MCP server (`ktemia_watch_hotel_price`, `ktemia_get_hotel_price_history`, and the others), and the other way round.

## Security

- The API key is read from `KTEMIA_API_KEY` and sent only as the `X-API-Key` header, over HTTPS, to `https://api.ktemia.com`.
- `scripts/ktemia.py` only talks to `https://api.ktemia.com`, which is fixed in the code and cannot be changed by configuration, and it never follows redirects, so the key cannot reach another host.
- The script uses the Python standard library only. It reads no files and writes nothing to disk; `history --csv` prints to standard output.
