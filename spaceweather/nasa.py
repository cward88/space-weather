"""NASA DONKI: coronal mass ejections (CMEs). Needs a free key, kept in .env."""
import json
import os
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

ENV_FILE = Path(__file__).resolve().parent.parent / ".env"
FEED = "NASA eruptions (CMEs)"
MINUTES_BETWEEN_CALLS = 30


def api_key():
    if os.environ.get("NASA_API_KEY"):
        return os.environ["NASA_API_KEY"]
    if ENV_FILE.exists():
        for line in ENV_FILE.read_text().splitlines():
            name, _, value = line.partition("=")
            if name.strip() == "NASA_API_KEY":
                return value.strip().strip("\"'") or None
    return None


def _count(headers, name):
    value = headers.get(name)
    return int(value) if value and value.isdigit() else None


def fetch_cmes(key, on_call, days=14):
    """on_call(status, limit, remaining) runs for every request, including failures."""
    start = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%d")
    # The key goes in a header so it can't leak through URLs in logs or errors.
    req = urllib.request.Request(
        "https://api.nasa.gov/DONKI/CME?startDate=" + start,
        headers={"X-Api-Key": key, "User-Agent": "space-weather-dashboard"},
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            status, headers, body = resp.status, resp.headers, resp.read()
    except urllib.error.HTTPError as exc:
        on_call(exc.code, _count(exc.headers, "X-RateLimit-Limit"),
                _count(exc.headers, "X-RateLimit-Remaining"))
        raise
    except OSError:
        on_call(None, None, None)
        raise
    on_call(status, _count(headers, "X-RateLimit-Limit"), _count(headers, "X-RateLimit-Remaining"))
    return json.loads(body) if body.strip() else []


def _utc(ts):
    """DONKI omits seconds: 2026-12-21T16:24Z."""
    return ts.rstrip("Z")[:16] + ":00Z"


def _earth_outlook(analysis):
    runs = analysis.get("enlilList") or []
    if not runs:
        return "No arrival model run"
    run = max(runs, key=lambda r: r.get("modelCompletionTime") or "")
    arrival = run.get("estimatedShockArrivalTime")
    if not arrival:
        return "Model shows no Earth arrival"
    kind = "glancing blow" if run.get("isEarthGB") else (
        "minor impact" if run.get("isEarthMinorImpact") else "impact")
    return "Model: {} at Earth around {}".format(kind, _utc(arrival))


def parse_cmes(data):
    events = []
    for cme in data:
        analyses = cme.get("cmeAnalyses") or []
        best = next((a for a in analyses if a.get("isMostAccurate")), None)
        speed = best.get("speed") if best else None
        title = "{:.0f} km/s".format(speed) if speed else "Speed not measured"
        body = _earth_outlook(best) if best else "Not analyzed yet"
        events.append(("cme", cme["activityID"], _utc(cme["startTime"]), title, body))
    return [], events
