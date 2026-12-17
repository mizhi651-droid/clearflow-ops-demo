"""Read the running API and compare dashboard results against independent parameterized SQL."""

import os, json, platform
from urllib.parse import urlencode
from urllib.request import Request, build_opener, ProxyHandler
from app import analytics
from app.main import session


def main():
    if not os.getenv("DB_HOST"):
        raise RuntimeError("Run inside the Compose api service")
    http = build_opener(ProxyHandler({}))
    root = "http://127.0.0.1:8080/api/v1"
    request = Request(root + "/auth/demo", b'{"role":"viewer"}', {"Content-Type": "application/json"})
    with http.open(request, timeout=8) as r:
        token = json.load(r)["access_token"]
    with http.open(root + "/health", timeout=8) as response:
        state = json.load(response)
        assert state == {"status": "ok", "storage": "postgresql", "cache": "valkey", "data": "synthetic"}
    assert platform.python_version_tuple()[:2] == ("3", "12")
    with session() as con:
        cur = con.cursor()
        cur.execute("SHOW server_version")
        version = cur.fetchone()[0]
        cur.close()
        assert version.startswith("16.")
        print("Python", platform.python_version(), "PostgreSQL", version, "Valkey ready")
        filters = [
            {},
            {"city": "云川"},
            {"channel": "内部推荐"},
            {"station": "星渡站"},
            {"start": "2026-11-11", "end": "2026-11-21"},
            {
                "city": "青屿",
                "station": "晴港站",
                "channel": "短视频",
                "start": "2026-11-02",
                "end": "2026-11-22",
            },
        ]
        for i, f in enumerate(filters):
            req = Request(root + "/dashboard?" + urlencode(f), headers={"Authorization": "Bearer " + token})
            with http.open(req, timeout=15) as result:
                data = json.load(result)
            if not i:
                assert data["event_count"] >= 10000
                print("Events", data["event_count"])
                print(json.dumps(data["kpi"], sort_keys=True))
            assert data["kpi"] == analytics.verify(con, f), ("SQL mismatch", i)
        print("API equals SQL on all", len(filters), "slices")


if __name__ == "__main__":
    main()
