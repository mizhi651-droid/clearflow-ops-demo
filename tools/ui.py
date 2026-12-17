"""Get only pinned UMD distributions and notices with integrity verification. No npm scripts."""

import base64, tarfile, hashlib, io, json, shutil, urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
dest = ROOT / "static"


def fetch(item):
    if not item["url"].startswith("https://registry.npmjs.org/"):
        raise ValueError("unexpected mirror")
    with urllib.request.urlopen(item["url"], timeout=90) as fh:
        raw = fh.read(30000000)
    if item["integrity"] != "sha512-" + base64.b64encode(hashlib.sha512(raw).digest()).decode():
        raise ValueError("invalid UI asset")
    with tarfile.open(fileobj=io.BytesIO(raw)) as tar:
        for path, suffix in [("package/" + item["path"], ""), (item["license"], ".LICENSE")]:
            name = item["filename"] + suffix
            if Path(name).name != name:
                raise ValueError("invalid destination")
            (dest / name).write_bytes(tar.extractfile(path).read())


if __name__ == "__main__":
    dest.mkdir(exist_ok=True)
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(fetch, json.loads((ROOT / "web" / "ui-lock.json").read_text())))
    for name in ["styles.css", "app.js"]:
        if (ROOT / "web" / name).exists():
            shutil.copyfile(ROOT / "web" / name, dest / name)
