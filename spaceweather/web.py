"""The dashboard page and a small JSON API, served on this machine only."""
import json
import re
import time
from datetime import datetime, timezone
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import nasa, store
from .metrics import CHARTS, METRICS, RANGES, SCALES, SCALE_WORDS, kp_meaning

STATIC = Path(__file__).resolve().parent / "static"
STATIC_FILES = {"/charts.js": "text/javascript", "/style.css": "text/css"}

PAGE = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>Space weather</title>
<meta name="viewport" content="width=device-width"><link rel="stylesheet" href="/style.css">
</head><body>
<h1>Space weather</h1>
<p id="offline" class="bad" hidden>Can't reach the dashboard server. The values below are old.</p>
<div id="live-top" data-live><p class="dim">Updated {now}. Refreshes every minute. All times UTC.</p>
{top}</div>
<h2>Graphs</h2>
<div class="ranges" role="group" aria-label="Time range">{ranges}</div>
<div id="charts" class="loading"></div>
<div id="live-bottom" data-live>{bottom}</div>
<p class="dim">Data: NOAA Space Weather Prediction Center; Dst from WDC Kyoto via NOAA;
eruptions from NASA DONKI.</p>
<script type="application/json" id="chart-config">{config}</script>
<script src="/charts.js"></script>
</body></html>"""


def age_minutes(ts):
    then = datetime.strptime(ts, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    return (datetime.now(timezone.utc) - then).total_seconds() / 60


def ago(ts):
    m = max(0, age_minutes(ts))
    if m < 60:
        return "{:.0f} min ago".format(m)
    return "{:.0f} h ago".format(m / 60) if m < 48 * 60 else "{:.0f} days ago".format(m / 1440)


def short(ts):
    return ts[:16].replace("T", " ")


def tidy_times(text):
    return re.sub(r"(\d{4}-\d\d-\d\d)T(\d\d:\d\d):\d\dZ", r"\1 \2", text)


def table(headers, rows):
    """Cells must already be HTML-safe."""
    head = "".join("<th>{}</th>".format(h) for h in headers)
    body = "".join("<tr>{}</tr>".format("".join(r)) for r in rows)
    return '<div class="wrap"><table><tr>{}</tr>{}</table></div>'.format(head, body)


def td(text, cls=""):
    return '<td class="{}">{}</td>'.format(cls, escape(str(text)))


def scales_section(db):
    rows = []
    for metric, (letter, label) in SCALES.items():
        r = store.latest(db, metric)
        if r:
            level = int(r["value"])
            stale = age_minutes(r["ts"]) > 60
            rows.append([td(label), td("{}{} ({})".format(letter, level, SCALE_WORDS[level]), "v"),
                         td(ago(r["ts"]) + (" (stale)" if stale else ""), "bad" if stale else "dim")])
    return "<h2>Right now on NOAA's 0-5 scales</h2>" + table(["Type", "Level", "Updated"], rows)


def metrics_section(db):
    rows = []
    for metric, (label, fmt, meaning, max_age) in METRICS.items():
        r = store.latest(db, metric)
        if not r:
            rows.append([td(label), td("no data", "dim"), td(""), td(""), td("")])
            continue
        day = [h["value"] for h in store.history(db, metric, 24)]
        span = "{} to {}".format(fmt(min(day)), fmt(max(day))) if len(day) > 1 else ""
        stale = age_minutes(r["ts"]) > max_age
        rows.append([td(label), td(fmt(r["value"]), "v"), td(meaning(r["value"])), td(span),
                     td(ago(r["ts"]) + (" (stale)" if stale else ""), "bad" if stale else "dim")])
    return "<h2>Current readings</h2>" + table(
        ["Metric", "Latest", "Meaning", "Last 24 h range", "Measured"], rows)


def forecast_section(db):
    peaks = {}
    for r in db.execute("SELECT ts, value FROM readings WHERE metric = 'kp_forecast' "
                        "AND ts >= ? ORDER BY ts", (store.hours_ago(3),)):
        day = r["ts"][:10]
        peaks[day] = max(peaks.get(day, 0), r["value"])
    rows = [[td(d), td("{:.2f}".format(v), "v"), td(kp_meaning(v))] for d, v in peaks.items()]
    return "<h2>Geomagnetic forecast</h2>" + table(["Day", "Highest Kp", "Meaning"], rows)


def flares_section(db):
    rows = [[td(short(e["ts"])), td(e["title"], "v"),
             td(tidy_times(e["body"]))]
            for e in store.recent_events(db, "flare", 10)]
    return "<h2>Recent solar flares</h2>" + table(["Began", "Peak class", "Timing"], rows)


def alerts_section(db):
    items = "".join(
        "<details><summary>{} · {}</summary><pre>{}</pre></details>".format(
            escape(short(e["ts"])), escape(e["title"]), escape(e["body"]))
        for e in store.recent_events(db, "alert", 10))
    return "<h2>Latest NOAA alerts</h2>" + (items or "<p>None collected.</p>")


def status_section(db):
    rows = [[td(s["feed"]), td(ago(s["last_success"]) if s["last_success"] else "never"),
             td(s["error"] or "OK", "bad" if s["error"] else "dim")] for s in store.statuses(db)]
    return "<h2>Data feeds</h2>" + table(["Feed", "Last collected", "Status"], rows)


def cme_section(db):
    rows = [[td(short(e["ts"])), td(e["title"], "v"), td(tidy_times(e["body"]))]
            for e in store.recent_events(db, "cme", 10)]
    return ("<h2>Recent eruptions from the Sun (CMEs)</h2>" +
            (table(["Began", "Speed", "Earth outlook"], rows) if rows else "<p>None collected.</p>"))


def nasa_section(db):
    head = "<h2>NASA API usage</h2>"
    last = store.last_rate_limit(db)
    if not nasa.api_key():
        return head + "<p>No key set. Add NASA_API_KEY to the .env file.</p>"
    calls = [("Last hour", 1), ("Last 24 hours", 24), ("Last 7 days", 168), ("Last 30 days", 720)]
    rows = [[td(name), td("{:,}".format(store.calls_since(db, h)), "v")] for name, h in calls]
    quota = "<p>NASA hasn't reported a limit yet.</p>"
    if last and last["rate_limit"]:
        used = last["rate_limit"] - last["remaining"]
        percent = 100 * used / last["rate_limit"]
        quota = ("<p{}><strong>{:,} of {:,}</strong> requests used ({:.1f}%){}, "
                 "as reported by NASA {}.</p><div class=\"meter\"><div style=\"width:{:.1f}%\">"
                 "</div></div>").format(
            ' class="bad"' if percent >= 80 else "", used, last["rate_limit"], percent,
            ": close to the limit" if percent >= 80 else "", ago(last["ts"]), percent)
    return head + quota + table(["Calls made by this app", "Count"], rows) + (
        '<p class="dim">NASA\'s number covers everything using your key. '
        "This app calls at most once every {} minutes.</p>".format(nasa.MINUTES_BETWEEN_CALLS))


def render(db):
    def join(*sections):
        return "\n".join(f(db) for f in sections)
    ranges = "".join(
        '<button data-hours="{}" aria-pressed="{}">{}</button>'.format(
            h, "true" if h == 24 else "false", name) for h, name in RANGES.items())
    return PAGE.format(
        now=short(store.stamp()), ranges=ranges, config=json.dumps(CHARTS),
        top=join(scales_section, metrics_section),
        bottom=join(forecast_section, cme_section, flares_section, alerts_section,
                    nasa_section, status_section))


def chart_data(db, hours):
    """Every graph's points, condensed to a few hundred per line."""
    bucket = max(60, hours * 3600 // 480 // 60 * 60)
    end = int(time.time())
    return {
        "start": end - hours * 3600, "end": end, "bucket": bucket,
        "series": {s["metric"]: store.bucketed(db, s["metric"], hours, bucket, c.get("agg", "avg"))
                   for c in CHARTS for s in c["series"]},
    }


def make_server(port, db_path=None):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            url = urlparse(self.path)
            query = parse_qs(url.query)
            if url.path in STATIC_FILES:
                return self.reply(200, STATIC_FILES[url.path],
                                  (STATIC / url.path[1:]).read_text(encoding="utf-8"))
            with store.connect(db_path) as db:
                if url.path == "/":
                    return self.reply(200, "text/html", render(db))
                if url.path == "/api/latest":
                    return self.json({m: dict(r) for m in METRICS
                                      for r in [store.latest(db, m)] if r})
                if url.path == "/api/charts":
                    hours = query.get("hours", ["24"])[0]
                    if hours not in map(str, RANGES):
                        return self.json({"error": "hours must be one of", "options": list(RANGES)}, 400)
                    return self.json(chart_data(db, int(hours)))
                if url.path == "/api/history":
                    metric = query.get("metric", [""])[0]
                    try:
                        hours = min(max(float(query.get("hours", ["24"])[0]), 0), 24 * 366)
                    except ValueError:
                        return self.json({"error": "hours must be a number"}, 400)
                    if metric not in METRICS:
                        return self.json({"error": "unknown metric", "metrics": list(METRICS)}, 400)
                    return self.json([dict(r) for r in store.history(db, metric, hours)])
            self.json({"error": "not found"}, 404)

        def json(self, data, code=200):
            self.reply(code, "application/json", json.dumps(data))

        def reply(self, code, kind, text):
            body = text.encode()
            self.send_response(code)
            self.send_header("Content-Type", kind + "; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)
