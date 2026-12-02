#!/usr/bin/env python3
"""Copy the result lines of the cloud GPU work server (dfprp's salad/dispatch, a Cloudflare Worker + D1) into
archive/Cloud in this folder, where tools/build.py reads them:

  <archive>/Cloud/dfprp-work/results.json.txt          every result line the server has received, in the order
                                                        it received them (duplicates included; build.py counts a
                                                        line it has seen before once)
  <archive>/Cloud/dfprp-work/results.json.txt.lastid   the server's id of the last line copied

Each run asks only for the lines after .lastid, so every line is copied once; the server keeps them all as
well. The lines are what the GPU (dfprp) and CPU (Prime95) slots sent: Prime95's JSON result format, plus
"user" ("NAME - computer"), "gpu_uuid" or the CPU's name.

The server's address and admin token are read from DFPRP_WORK_URL / DFPRP_ADMIN_TOKEN, or else from a file of
KEY=value lines (default: dfprp-salad-secrets.txt in your home folder, keys DISPATCH_URL and ADMIN_TOKEN).
Never commit it. Without them the script says so and does nothing (exit 0), so tools/auto_update.py can run it
on any PC.

Usage:
  python tools/pull_cloud.py                  # copy the new lines
  python tools/pull_cloud.py --archive DIR    # into DIR/Cloud instead of archive/Cloud

Only the Python standard library is used.
"""

import argparse
import os
import sys
import time
import urllib.error
import urllib.request

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FOLDER = ("Cloud", "dfprp-work")
SECRETS = os.path.join(os.path.expanduser("~"), "dfprp-salad-secrets.txt")
PAGE = 5000            # the server sends at most this many lines per request


def settings(path):
    url, token = os.environ.get("DFPRP_WORK_URL", ""), os.environ.get("DFPRP_ADMIN_TOKEN", "")
    if (not url or not token) and os.path.exists(path):
        with open(path, encoding="utf-8-sig") as f:
            kv = dict(line.strip().split("=", 1) for line in f if "=" in line)
        url = url or kv.get("DISPATCH_URL", "").strip()
        token = token or kv.get("ADMIN_TOKEN", "").strip()
    return url.rstrip("/"), token


def get(url, token, since):
    req = urllib.request.Request(f"{url}/admin/results?since={since}")
    req.add_header("authorization", "Bearer " + token)
    req.add_header("user-agent", "2n-25-site/pull_cloud")
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                return r.read(), r.headers.get("x-last-id")
        except urllib.error.HTTPError as e:
            if e.code in (401, 403):
                raise SystemExit(f"the work server refused the admin token ({e.code})")
            if e.code < 500 and e.code != 429:
                raise SystemExit(f"the work server answered {e.code}")
            err = e
        except (urllib.error.URLError, OSError) as e:
            err = e
        time.sleep(5 * (attempt + 1))
    raise SystemExit(f"the work server cannot be reached: {err}")


def main():
    ap = argparse.ArgumentParser(description="Copy the cloud work server's result lines into archive/Cloud.")
    ap.add_argument("--archive", default=os.path.join(REPO, "archive"))
    ap.add_argument("--secrets", default=SECRETS, help="file with DISPATCH_URL= and ADMIN_TOKEN= lines")
    args = ap.parse_args()
    url, token = settings(args.secrets)
    if not url or not token:
        print("cloud results: no work server configured (nothing done)")
        return
    folder = os.path.join(args.archive, *FOLDER)
    os.makedirs(folder, exist_ok=True)
    out = os.path.join(folder, "results.json.txt")
    mark = out + ".lastid"
    since = 0
    if os.path.exists(mark):
        with open(mark, encoding="utf-8") as f:
            since = int(f.read().strip() or 0)
    total = 0
    while True:
        body, last = get(url, token, since)
        if not body:
            break
        if not body.endswith(b"\n"):
            body += b"\n"
        lines = body.count(b"\n")
        if not last or not last.isdigit() or int(last) <= since:
            raise SystemExit(f"the work server sent {lines} line(s) without a usable X-Last-Id ({last!r}); nothing saved")
        # the lines first, then the mark: a run stopped in between copies those lines again next time, and
        # build.py counts a line it has already seen once
        with open(out, "ab") as f:
            f.write(body)
            f.flush()
            os.fsync(f.fileno())
        tmp = mark + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(last)
        os.replace(tmp, mark)
        since = int(last)
        total += lines
        if lines < PAGE:
            break
    print(f"cloud results: {total} new line(s)" + (f", last id {since}" if total else ""))


if __name__ == "__main__":
    try:
        main()
    except SystemExit as e:
        if isinstance(e.code, str):
            print("cloud results: " + e.code, file=sys.stderr)
            sys.exit(1)
        raise
