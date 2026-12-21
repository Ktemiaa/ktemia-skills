#!/usr/bin/env python3
"""Minimal client for Ktemia hotel price monitoring. Standard library only.

    ktemia.py find QUERY [--country CC]
    ktemia.py price --hotel HOTEL_ID --checkin YYYY-MM-DD --checkout YYYY-MM-DD
    ktemia.py watch --hotel HOTEL_ID --checkin YYYY-MM-DD --checkout YYYY-MM-DD
                    [--target-price N] [--checks-per-day 1|2|4] [--email] [--digest weekly|monthly]
    ktemia.py list
    ktemia.py show MONITOR_ID
    ktemia.py history MONITOR_ID [--csv]
    ktemia.py check MONITOR_ID
    ktemia.py update MONITOR_ID [--target-price N | --clear-target] [--pause | --resume] ...
    ktemia.py stop MONITOR_ID [--yes]
    ktemia.py quota

Reads the API key from KTEMIA_API_KEY. Prints JSON (or CSV for history --csv).
Exits 1 on an API error.
Reference: https://www.ktemia.com/docs/api/
"""
import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request

# Fixed, not configurable: the API key is only ever sent to this host.
API = "https://api.ktemia.com"


class NoRedirect(urllib.request.HTTPRedirectHandler):
    """Never follow a redirect, so the X-API-Key header cannot be forwarded to another host."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise urllib.error.HTTPError(req.full_url, code, "Redirect refused (the API key is only sent to the API host)", headers, fp)


OPENER = urllib.request.build_opener(NoRedirect)
MONITOR_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def call(method, path, params=None, body=None, raw=False):
    key = os.environ.get("KTEMIA_API_KEY")
    if not key:
        sys.exit("KTEMIA_API_KEY is not set. Create a key: https://www.ktemia.com/docs/api/#authentication")
    url = API + path
    if params:
        query = {k: v for k, v in params.items() if v is not None}
        if query:
            url += "?" + urllib.parse.urlencode(query)
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={"X-API-Key": key})
    if data is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with OPENER.open(req, timeout=120) as res:
            return res.read().decode("utf-8") if raw else json.load(res)
    except urllib.error.HTTPError as err:
        try:
            error = json.load(err).get("error") or {}
        except (ValueError, AttributeError):
            error = {}
        print(json.dumps({"status": err.code, **error}, indent=2), file=sys.stderr)
        sys.exit(1)


def monitor_path(monitor_id, suffix=""):
    if not MONITOR_ID.match(monitor_id or ""):
        sys.exit("A monitor id looks like mon_2Xoiw0pb0tmP. Run `list` to see yours.")
    return "/hotels/monitors/" + monitor_id + suffix


def money(block):
    if not isinstance(block, dict):
        return None
    return block.get("formatted") or block.get("amount")


def summarize_find(page):
    """Only properties can be monitored, so a city row is shown as a city, without a hotelId."""
    rows = []
    for loc in page.get("locations", []):
        row = {"name": loc.get("name"), "type": loc.get("locationType")}
        if loc.get("hotelId"):
            row["hotelId"] = loc["hotelId"]
        rows.append(row)
    return {"locations": rows}


def summarize_price(data):
    prop = data.get("property") or {}
    rating = prop.get("rating") or {}
    options = []
    for option in data.get("options") or []:
        options.append({
            "seller": option.get("provider"),
            "price": money(option.get("price")),
            "total": money(option.get("totalPrice")),
        })
    return {
        "hotelId": data.get("hotelId"),
        "name": prop.get("name"),
        "city": (prop.get("location") or {}).get("city"),
        "stars": prop.get("stars"),
        "score": rating.get("score"),
        "stay": data.get("stay"),
        "available": data.get("available"),
        "price": money(data.get("price")),
        "total": money(data.get("totalPrice")),
        "seller": data.get("provider"),
        "options": options,
    }


def summarize_monitor(m):
    price = m.get("price") or {}
    return {
        "monitorId": m.get("monitorId"),
        "status": m.get("status"),
        "label": m.get("label"),
        "hotel": (m.get("hotel") or {}).get("name"),
        "hotelId": (m.get("hotel") or {}).get("hotelId"),
        "stay": m.get("stay"),
        "checksPerDay": (m.get("schedule") or {}).get("checksPerDay"),
        "targetPrice": m.get("targetPrice"),
        "report": m.get("report"),
        "currency": price.get("currency"),
        "current": price.get("current"),
        "first": price.get("first"),
        "change": price.get("change"),
        "lowest": price.get("lowest"),
        "lowestAt": price.get("lowestAt"),
        "highest": price.get("highest"),
        "bySeller": [{"seller": p.get("provider"), "price": p.get("price")} for p in price.get("byProvider") or []],
        "checks": m.get("checks"),
        "lastCheckedAt": m.get("lastCheckedAt"),
        "lastStatus": m.get("lastStatus"),
        "keptUntil": m.get("keptUntil"),
    }


def stay_body(args):
    body = {"hotelId": args.hotel, "checkin": args.checkin, "checkout": args.checkout}
    if args.adults is not None:
        body["adults"] = args.adults
    if args.rooms is not None:
        body["rooms"] = args.rooms
    if args.child_ages:
        body["childAges"] = [int(a) for a in args.child_ages.split(",") if a.strip()]
    if args.country:
        body["country"] = args.country
    return body


def add_stay(p):
    p.add_argument("--hotel", required=True, help="hotelId from `find` (a property, not a city)")
    p.add_argument("--checkin", required=True, help="YYYY-MM-DD")
    p.add_argument("--checkout", required=True, help="YYYY-MM-DD")
    p.add_argument("--adults", type=int)
    p.add_argument("--rooms", type=int)
    p.add_argument("--child-ages", help="comma-separated ages, for example 4,7")
    p.add_argument("--country", help="market country code such as GB; prices come back in that country's currency")


def add_watch_options(p):
    p.add_argument("--label", help="a name for the monitor, up to 80 characters")
    p.add_argument("--target-price", type=float, help="alert when the before-tax stay price reaches this or less")
    p.add_argument("--checks-per-day", type=int, choices=[1, 2, 4], help="Free and Pro 1, Growth 2, Business 4")
    p.add_argument("--email", action="store_true", help="send alerts and digests by email instead of the dashboard only")
    p.add_argument("--digest", choices=["none", "weekly", "monthly"], help="a weekly or monthly price summary")


def main():
    parser = argparse.ArgumentParser(description="Ktemia hotel price monitoring client")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("find", help="look up a hotel's hotelId by name")
    p.add_argument("query")
    p.add_argument("--country")

    p = sub.add_parser("price", help="price one hotel for one stay, now; nothing is saved")
    add_stay(p)
    p.add_argument("--raw", action="store_true", help="print the full response")

    p = sub.add_parser("watch", help="start following one hotel's price for one stay")
    add_stay(p)
    add_watch_options(p)

    sub.add_parser("list", help="every monitor on the account, with the plan's limits")

    for name, help_text in (
        ("show", "one monitor as it stands now"),
        ("check", "price a monitor now and record it (one request)"),
    ):
        p = sub.add_parser(name, help=help_text)
        p.add_argument("monitor_id")

    p = sub.add_parser("stop", help="stop following a hotel and delete its history (cannot be undone)")
    p.add_argument("monitor_id")
    p.add_argument(
        "--yes",
        action="store_true",
        help="confirm the deletion; only pass this after the user has said yes to deleting this monitor",
    )

    p = sub.add_parser("history", help="every recorded price, oldest first")
    p.add_argument("monitor_id")
    p.add_argument("--since", help="only checks at or after this ISO timestamp")
    p.add_argument("--until", help="only checks at or before this ISO timestamp")
    p.add_argument("--csv", action="store_true", help="print CSV instead of JSON")

    p = sub.add_parser("update", help="change the target, schedule, alerts or status; the stay is fixed")
    p.add_argument("monitor_id")
    add_watch_options(p)
    p.add_argument("--clear-target", action="store_true", help="remove the target price")
    p.add_argument("--dashboard-only", action="store_true", help="stop email alerts")
    state = p.add_mutually_exclusive_group()
    state.add_argument("--pause", action="store_true")
    state.add_argument("--resume", action="store_true")

    sub.add_parser("quota", help="plan, limits and requests left this month; costs no quota")

    args = parser.parse_args()
    cmd = args.command

    if cmd == "find":
        out = summarize_find(call("GET", "/hotels/locations", {"query": args.query, "country": args.country}))
    elif cmd == "quota":
        out = call("GET", "/key")
    elif cmd == "price":
        body = stay_body(args)
        params = dict(body)
        if "childAges" in params:
            params["childAges"] = ",".join(str(a) for a in params["childAges"])
        data = call("GET", "/hotels/price", params)
        out = data if args.raw else summarize_price(data)
    elif cmd == "watch":
        if args.digest in ("weekly", "monthly") and not args.email:
            print("Note: digests are sent by email. Without --email this monitor sends nothing.", file=sys.stderr)
        body = stay_body(args)
        body.update({k: v for k, v in {
            "label": args.label,
            "targetPrice": args.target_price,
            "checksPerDay": args.checks_per_day,
            "reportChannel": "email" if args.email else None,
            "reportCadence": args.digest,
        }.items() if v is not None})
        out = summarize_monitor(call("POST", "/hotels/monitors", body=body))
    elif cmd == "list":
        page = call("GET", "/hotels/monitors")
        out = {"limits": page.get("limits"), "monitors": [summarize_monitor(m) for m in page.get("monitors", [])]}
    elif cmd == "show":
        out = summarize_monitor(call("GET", monitor_path(args.monitor_id)))
    elif cmd == "check":
        out = summarize_monitor(call("POST", monitor_path(args.monitor_id, "/check")))
    elif cmd == "stop":
        if not args.yes:
            # Deleting removes the monitor and every recorded price, with no undo.
            # Without --yes, show what would go and exit without deleting.
            target = summarize_monitor(call("GET", monitor_path(args.monitor_id)))
            print(json.dumps({
                "deleted": False,
                "wouldDelete": target,
                "next": "Nothing was deleted. Ask the user to confirm, offer `history --csv` first, then run `stop "
                + args.monitor_id + " --yes`. Use `update --pause` to stop checks and keep the history.",
            }, indent=2, ensure_ascii=False))
            sys.exit(2)
        out = call("DELETE", monitor_path(args.monitor_id))
    elif cmd == "history":
        params = {"since": args.since, "until": args.until, "format": "csv" if args.csv else None}
        result = call("GET", monitor_path(args.monitor_id, "/history"), params, raw=args.csv)
        if args.csv:
            sys.stdout.write(result)
            return
        out = result
    else:  # update
        if args.target_price is not None and args.clear_target:
            sys.exit("Use either --target-price or --clear-target, not both.")
        if args.email and args.dashboard_only:
            sys.exit("Use either --email or --dashboard-only, not both.")
        body = {k: v for k, v in {
            "label": args.label,
            "targetPrice": args.target_price,
            "clearTargetPrice": True if args.clear_target else None,
            "checksPerDay": args.checks_per_day,
            "reportChannel": "email" if args.email else ("dashboard" if args.dashboard_only else None),
            "reportCadence": args.digest,
            "status": "paused" if args.pause else ("active" if args.resume else None),
        }.items() if v is not None}
        if not body:
            sys.exit("Nothing to change. See `update --help`.")
        out = summarize_monitor(call("PATCH", monitor_path(args.monitor_id), body=body))
    print(json.dumps(out, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
