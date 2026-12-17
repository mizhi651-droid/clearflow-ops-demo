"""Replace only the local synthetic cohort. See --help for the weight order."""
import argparse
import os
from app.analytics import CHANNELS, STATIONS, Distribution, create_schema, seed
from app.main import session


def weights(raw):
    return tuple(int(x) for x in raw.split(","))


def hours(raw):
    # Restrict inbound hours so even long conversations end within the demo month.
    result = [0] * 22
    used = set()
    for pair in raw.split(","):
        h, w = map(int, pair.split(":"))
        if not 0 <= h <= 21 or h in used:
            raise ValueError("invalid or repeated hour")
        used.add(h)
        result[h] = w
    return tuple(result)


def parse(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--count", type=int, default=12000, help="event target, 10000 to 200000")
    parser.add_argument("--channels", type=weights, default=Distribution.channels, help=",".join(CHANNELS))
    parser.add_argument("--stations", type=weights, default=Distribution.stations,
                        help=",".join(s["name"] for s in STATIONS))
    parser.add_argument("--hours", type=hours, default=(), help="local hour:weight pairs, e.g. 9:1,18:3")
    parser.add_argument("--first-day", type=int, default=1)
    parser.add_argument("--last-day", type=int, default=30)
    args = vars(parser.parse_args(argv))
    n = args.pop("count")
    if not 10000 <= n <= 200000:
        parser.error("count must be between 10000 and 200000")
    try:
        return n, Distribution(**args)
    except ValueError as error:
        parser.error(str(error))


def main():
    count, profile = parse()
    with session() as conn:
        create_schema(conn)
        print("Synthetic events:", seed(conn, count, profile))
    if os.getenv("CACHE_HOST"):
        import redis
        with redis.Redis(host=os.environ["CACHE_HOST"], socket_timeout=3) as cache:
            for key in cache.scan_iter(match="dashboard:v1:*"):
                cache.delete(key)


if __name__ == "__main__":
    main()
