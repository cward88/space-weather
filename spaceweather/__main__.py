"""python3 -m spaceweather [serve|collect]"""
import argparse
import threading
import time

from .collector import collect
from .store import stamp
from .web import make_server


def collect_and_report():
    results = collect()
    failed = {name: err for name, err in results.items() if err}
    print("{} collected {}/{} feeds".format(
        stamp(), len(results) - len(failed), len(results)), flush=True)
    for name, err in failed.items():
        print("  {}: {}".format(name, err), flush=True)
    return not failed


def collect_forever(minutes):
    while True:
        try:
            collect_and_report()
        except Exception as exc:  # e.g. disk full; keep trying
            print("collection failed: {}".format(exc), flush=True)
        time.sleep(minutes * 60)


def main():
    parser = argparse.ArgumentParser(prog="spaceweather")
    parser.add_argument("command", nargs="?", default="serve", choices=["serve", "collect"],
                        help="serve: dashboard plus regular collection (default); collect: once")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--every", type=float, default=5, help="minutes between collections")
    args = parser.parse_args()
    if args.every < 1:
        parser.error("--every must be at least 1 minute")
    if args.command == "collect":
        raise SystemExit(0 if collect_and_report() else 1)
    server = make_server(args.port)
    threading.Thread(target=collect_forever, args=(args.every,), daemon=True).start()
    print("Dashboard: http://localhost:{}  (Ctrl+C to stop)".format(args.port), flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
