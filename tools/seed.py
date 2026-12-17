"""Reset the demo dataset deterministically, retaining whole event groups."""

import argparse
from app.main import session
from app.analytics import create_schema, seed

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--count", type=int, default=12000)
    with session() as conn:
        create_schema(conn)
        print("Synthetic events:", seed(conn, parser.parse_args().count))
