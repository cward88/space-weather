# Space weather dashboard

Collects free NOAA space weather data into a local SQLite database and shows it
on a web page, with graphs. Needs only Python 3.9+; no packages.

Optional: to include NASA eruption (CME) data, copy `.env.example` to `.env` and
add a free NASA key. `.env` is ignored by git; never commit it.

    python3 -m spaceweather            # dashboard at http://localhost:8000, collects every 5 min
    python3 -m spaceweather collect    # collect once and exit
    python3 -m unittest                # run tests

Data is only collected while it is running. NOAA's feeds cover the last 1 to 40
days depending on the metric, so solar wind, X-ray and proton data will have
gaps if it is off for more than a day.

## Layout

- `spaceweather/feeds.py`: downloads and parses each NOAA feed; add sources here
- `spaceweather/nasa.py`: NASA eruption data, at most one call every 30 minutes
- `spaceweather/store.py`: SQLite storage (`data/spaceweather.db`, or set `SPACEWEATHER_DB`)
- `spaceweather/metrics.py`: labels, units, what values mean, and the graph list
- `spaceweather/collector.py`: runs all feeds
- `spaceweather/static/`: styles and the graph drawing script
- `spaceweather/web.py`: the page, plus `/api/latest` and `/api/history?metric=kp&hours=72`

The "Meaning" wording for Kp, X-rays and protons follows NOAA's storm scales.
For the other metrics it uses rule-of-thumb thresholds.
