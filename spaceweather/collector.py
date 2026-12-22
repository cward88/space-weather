"""Pull every feed into the database. One failing feed never blocks the others."""
from . import feeds, nasa, store

MAY_BE_EMPTY = ("Solar flares", "Alerts", nasa.FEED)


def _run(db_path, name, load):
    """load() returns (readings, events). Returns an error message or None."""
    error = None
    try:
        readings, events = load()
        if not readings and not events and name not in MAY_BE_EMPTY:
            raise ValueError("feed returned no usable data")
        with store.connect(db_path) as db:
            store.save(db, readings, events)
    except Exception as exc:  # network trouble, or the format changed
        error = "{}: {}".format(type(exc).__name__, exc)
    with store.connect(db_path) as db:
        store.record_status(db, name, error)
    return error


def _nasa_due(db_path):
    with store.connect(db_path) as db:
        # One minute of slack so a 5-minute schedule doesn't slip to 35.
        return store.calls_since(db, (nasa.MINUTES_BETWEEN_CALLS - 1) / 60) == 0


def collect(db_path=None):
    """Returns {feed name: error message, or None on success}."""
    results = {
        name: _run(db_path, name, lambda: parse(feeds.fetch(path)))
        for name, (path, parse) in feeds.FEEDS.items()
    }
    key = nasa.api_key()
    if key and _nasa_due(db_path):
        def on_call(status, limit, remaining):
            with store.connect(db_path) as db:
                store.record_call(db, status, limit, remaining)
        results[nasa.FEED] = _run(
            db_path, nasa.FEED, lambda: nasa.parse_cmes(nasa.fetch_cmes(key, on_call)))
    return results
