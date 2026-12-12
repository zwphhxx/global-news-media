"""Copy only files from the production release, checking every byte before commit."""
import concurrent.futures
import hashlib
import json
import os
from pathlib import Path
import re
import time
from urllib.request import urlopen

SOURCE = "https://zwphhxx.github.io/global-news-digest/"
SITE = "https://zwphhxx.github.io/global-news-media/"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def download(url, expected=None):
    for attempt in range(5):
        try:
            with urlopen(url + "?sync=" + str(int(time.time())), timeout=25) as response:
                data = response.read(25_000_001)
            if len(data) > 25_000_000 or (expected and sha(data) != expected):
                raise ValueError("Unexpected bytes for " + url)
            return data
        except (OSError, ValueError):
            if attempt == 4:
                raise
            time.sleep(2 ** attempt)


def sync():
    release = json.loads(download(SOURCE + "reader-release.json"))
    index = download(SOURCE + "media-index.json", release["sha256"]["media-index.json"])
    files = json.loads(index)
    if not files or not isinstance(files, dict):
        raise ValueError("Missing published files")
    for key, digest in files.items():
        if not re.fullmatch(r"media/(?:[0-9a-f]{64}\.(?:png|webp|jpe?g)|thumbs/[0-9a-f]{64}-(?:320|480)\.webp)", key):
            raise ValueError("Invalid media path")
        if not re.fullmatch("[a-f0-9]{64}", digest):
            raise ValueError("Invalid digest")
    Path("media/thumbs").mkdir(parents=True, exist_ok=True)

    def copy(key):
        target = Path(key)
        if target.is_file() and sha(target.read_bytes()) == files[key]:
            return 0
        target.write_bytes(download(SOURCE + key, files[key]))
        return 1

    with concurrent.futures.ThreadPoolExecutor(8) as pool:
        changed = sum(pool.map(copy, files))
    Path("media-index.json").write_bytes(index)
    print(f"{len(files)} verified, {changed} updated from {release['commit']}")


def verify():
    index = Path("media-index.json").read_bytes()
    download(SITE + "media-index.json", sha(index))
    files = json.loads(index)
    keys = list(files)
    if os.getenv("CHECK_ALL") != "true":
        keys = list(dict.fromkeys([keys[0], keys[-1], keys[len(keys)//2]]))
    with concurrent.futures.ThreadPoolExecutor(6) as pool:
        for _ in pool.map(lambda key: download(SITE + key, files[key]), keys):
            pass
    print(f"Verified {len(keys)} public images")


if __name__ == "__main__":
    import sys
    verify() if "--verify" in sys.argv else sync()
