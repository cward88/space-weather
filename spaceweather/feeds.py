"""Download and parse NOAA SWPC feeds (free, no API key).

Each parser takes decoded JSON and returns (readings, events):
  reading = (metric, ts, value, source)
  event   = (kind, id, ts, title, body)
Timestamps are always UTC, formatted like 2026-12-21T20:00:00Z.
To add a data source, write a parser and add it to FEEDS.
"""
import gzip
import json
import re
import urllib.request

BASE = "https://services.swpc.noaa.gov/"


def fetch(path, timeout=30):
    req = urllib.request.Request(
        BASE + path,
        headers={"User-Agent": "space-weather-dashboard", "Accept-Encoding": "gzip"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        body = resp.read()
        if resp.headers.get("Content-Encoding") == "gzip":
            body = gzip.decompress(body)
    return json.loads(body)


def utc(ts):
    """Normalize the several timestamp styles NOAA uses (all are UTC)."""
    return ts.replace(" ", "T").rstrip("Z").split(".")[0] + "Z"


def _readings(rows, fields, source=None):
    """fields maps metric name -> key in the row; missing values are skipped."""
    return [
        (metric, utc(r["time_tag"]), float(r[key]), source or str(r.get("source", "")))
        for r in rows
        for metric, key in fields.items()
        if r.get(key) is not None
    ]


def parse_wind(data):
    # Several spacecraft report here; "active" marks the one NOAA is using.
    rows = [r for r in data if r["active"]]
    return _readings(rows, {"wind_speed": "proton_speed", "wind_density": "proton_density"}), []


def parse_mag(data):
    rows = [r for r in data if r["active"]]
    return _readings(rows, {"bt": "bt", "bz": "bz_gsm"}), []


def parse_kp(data):
    return _readings(data, {"kp": "Kp"}, "NOAA"), []


def parse_kp_forecast(data):
    # Rows are "observed", then "estimated" (the current day), then "predicted".
    rows = [r for r in data if r["observed"] != "observed"]
    return _readings(rows, {"kp_forecast": "kp"}, "NOAA"), []


def parse_dst(data):
    return _readings(data, {"dst": "dst"}, "Kyoto"), []


def parse_xray(data):
    rows = [r for r in data if r["energy"] == "0.1-0.8nm"]
    return _readings(rows, {"xray": "flux"}, "GOES"), []


def parse_protons(data):
    rows = [r for r in data if r["energy"] == ">=10 MeV"]
    return _readings(rows, {"protons": "flux"}, "GOES"), []


def parse_f107(data):
    # The local-noon measurement is the standard daily value.
    rows = [r for r in data if r["reporting_schedule"] == "Noon"]
    return _readings(rows, {"f107": "flux"}, "Penticton"), []


def parse_scales(data):
    now = data["0"]
    ts = utc(now["DateStamp"] + "T" + now["TimeStamp"])
    return [
        ("scale_" + s.lower(), ts, float(now[s]["Scale"]), "NOAA")
        for s in "RSG"
        if now[s]["Scale"] is not None
    ], []


def parse_flares(data):
    events = []
    for f in data:
        begin = utc(f["begin_time"])
        peak = utc(f["max_time"]) if f.get("max_time") else "unknown"
        end = utc(f["end_time"]) if f.get("end_time") else "ongoing"
        title = "{} flare".format(f.get("max_class") or "Unclassified")
        events.append(("flare", begin, begin, title, "Peak {}, end {}".format(peak, end)))
    return [], events


def parse_alerts(data):
    events = []
    for a in data:
        msg = a["message"].replace("\r\n", "\n").strip()
        ts = utc(a["issue_datetime"])
        code = re.search(r"Message Code: *(\S+)", msg)
        serial = re.search(r"^Serial Number: *(\d+)", msg, re.M)
        ident = "{}-{}".format(code[1], serial[1]) if code and serial else a["product_id"] + ts
        headline = re.search(r"^[A-Z ]*(?:ALERT|WARNING|WATCH|SUMMARY):.*$", msg, re.M)
        events.append(("alert", ident, ts, headline[0].strip() if headline else ident, msg))
    return [], events


FEEDS = {
    "Solar wind plasma": ("json/rtsw/rtsw_wind_1m.json", parse_wind),
    "Solar wind magnetic field": ("json/rtsw/rtsw_mag_1m.json", parse_mag),
    "Kp index": ("products/noaa-planetary-k-index.json", parse_kp),
    "Kp forecast": ("products/noaa-planetary-k-index-forecast.json", parse_kp_forecast),
    "Dst index": ("products/kyoto-dst.json", parse_dst),
    "X-ray flux": ("json/goes/primary/xrays-1-day.json", parse_xray),
    "Proton flux": ("json/goes/primary/integral-protons-1-day.json", parse_protons),
    "F10.7 radio flux": ("json/f107_cm_flux.json", parse_f107),
    "NOAA scales": ("products/noaa-scales.json", parse_scales),
    "Solar flares": ("json/goes/primary/xray-flares-7-day.json", parse_flares),
    "Alerts": ("products/alerts.json", parse_alerts),
}
