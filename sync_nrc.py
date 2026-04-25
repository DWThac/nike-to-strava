#!/usr/bin/env python3
"""
Nike Run Club → Strava sync.

Pulls your runs from Nike's private JSON API, converts each one to a GPX
file in memory, and uploads to Strava.

Usage:
    python3 sync_nrc.py                    # sync everything new
    python3 sync_nrc.py --dry-run          # list activities without uploading
    python3 sync_nrc.py --limit 3          # process at most N (for testing)
    python3 sync_nrc.py --since 2023-01-01 # only activities on/after this date
"""

import argparse
import os
import sqlite3
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

import requests
from dotenv import load_dotenv
from tqdm import tqdm

load_dotenv(Path(__file__).parent / ".env")

DB_FILE = Path(__file__).parent / "synced.db"

NIKE_API = "https://api.nike.com/sport/v3"


# ---------------------------------------------------------------------------
# DB
# ---------------------------------------------------------------------------

def init_db():
    conn = sqlite3.connect(DB_FILE)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS synced (
            nike_activity_id TEXT PRIMARY KEY,
            strava_activity_id TEXT,
            synced_at TEXT
        )
    """)
    conn.commit()
    return conn


def is_synced(conn, aid):
    return conn.execute("SELECT 1 FROM synced WHERE nike_activity_id=?", (str(aid),)).fetchone() is not None


def mark_synced(conn, aid, sid):
    conn.execute("INSERT OR REPLACE INTO synced VALUES (?, ?, ?)",
                 (str(aid), str(sid), datetime.now(timezone.utc).isoformat()))
    conn.commit()


# ---------------------------------------------------------------------------
# Nike
# ---------------------------------------------------------------------------

def nike_headers():
    token = os.environ.get("NIKE_BEARER_TOKEN")
    if not token:
        raise SystemExit("NIKE_BEARER_TOKEN not set. Run: python3 setup_nike.py")
    return {"Authorization": f"Bearer {token}"}


def nike_list_activities(since_epoch_ms: int = 0) -> list:
    """
    Page through all Nike activities, newest first via before_id pagination.
    Stops when activities go before since_epoch_ms (if set).
    """
    activities = []
    cursor = "*"  # asterisk = latest
    while True:
        url = f"{NIKE_API}/me/activities/before_id/{cursor}?limit=30"
        r = requests.get(url, headers=nike_headers())
        if r.status_code == 401:
            raise SystemExit("Nike token expired. Re-run setup_nike.py with a fresh token.")
        r.raise_for_status()
        data = r.json()
        page = data.get("activities", [])
        if not page:
            break
        # Filter to runs only & by date if requested
        for a in page:
            atype = (a.get("type") or "").lower()
            if atype and atype != "run":
                continue
            if since_epoch_ms and a.get("start_epoch_ms", 0) < since_epoch_ms:
                continue
            activities.append(a)

        # If we've reached older than since_epoch_ms in this page, stop
        if since_epoch_ms and any(a.get("start_epoch_ms", 0) < since_epoch_ms for a in page):
            break

        # paging.before_id is the cursor for the next page (older activities)
        next_cursor = (data.get("paging") or {}).get("before_id")
        if not next_cursor or next_cursor == cursor:
            break
        cursor = next_cursor
    return activities


def nike_get_activity_detail(activity_id: str) -> dict:
    url = f"{NIKE_API}/me/activity/{activity_id}?metrics=ALL"
    r = requests.get(url, headers=nike_headers())
    if r.status_code == 401:
        raise SystemExit("Nike token expired mid-sync. Re-run setup_nike.py with a fresh token.")
    r.raise_for_status()
    return r.json()


# ---------------------------------------------------------------------------
# GPX builder
# ---------------------------------------------------------------------------

def _series(detail: dict, metric_type: str) -> list:
    """Return the list of {start_epoch_ms, end_epoch_ms, value} for a metric type."""
    for m in detail.get("metrics", []):
        if m.get("type") == metric_type:
            return m.get("values", [])
    return []


def build_gpx(detail: dict) -> bytes:
    """Convert a Nike activity detail JSON into a GPX byte string."""
    lats = _series(detail, "latitude")
    lons = _series(detail, "longitude")
    if not lats or not lons:
        raise ValueError("No GPS data in this activity (probably an indoor/treadmill run)")

    # Build a timestamp -> lat/lon map; lat & lon series are sample-aligned per epoch
    points_by_ts = {}
    for entry in lats:
        ts = entry.get("start_epoch_ms")
        points_by_ts.setdefault(ts, {})["lat"] = entry.get("value")
    for entry in lons:
        ts = entry.get("start_epoch_ms")
        points_by_ts.setdefault(ts, {})["lon"] = entry.get("value")

    # Optional series
    elev_map = {e.get("start_epoch_ms"): e.get("value") for e in _series(detail, "elevation")}
    hr_map = {e.get("start_epoch_ms"): e.get("value") for e in _series(detail, "heart_rate")}

    name = detail.get("tags", {}).get("com.nike.name") or "Nike Run Club"
    start_dt = datetime.fromtimestamp(detail.get("start_epoch_ms", 0) / 1000, tz=timezone.utc)

    # GPX skeleton
    GPX_NS = "http://www.topografix.com/GPX/1/1"
    TPX_NS = "http://www.garmin.com/xmlschemas/TrackPointExtension/v1"
    ET.register_namespace("", GPX_NS)
    ET.register_namespace("gpxtpx", TPX_NS)
    gpx = ET.Element(f"{{{GPX_NS}}}gpx", attrib={
        "version": "1.1",
        "creator": "nike-to-strava",
    })
    md = ET.SubElement(gpx, f"{{{GPX_NS}}}metadata")
    ET.SubElement(md, f"{{{GPX_NS}}}time").text = start_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    trk = ET.SubElement(gpx, f"{{{GPX_NS}}}trk")
    ET.SubElement(trk, f"{{{GPX_NS}}}name").text = name
    ET.SubElement(trk, f"{{{GPX_NS}}}type").text = "running"
    seg = ET.SubElement(trk, f"{{{GPX_NS}}}trkseg")

    for ts in sorted(points_by_ts.keys()):
        p = points_by_ts[ts]
        if "lat" not in p or "lon" not in p:
            continue
        pt = ET.SubElement(seg, f"{{{GPX_NS}}}trkpt", attrib={
            "lat": f"{p['lat']:.7f}",
            "lon": f"{p['lon']:.7f}",
        })
        if ts in elev_map:
            ET.SubElement(pt, f"{{{GPX_NS}}}ele").text = f"{elev_map[ts]:.2f}"
        ET.SubElement(pt, f"{{{GPX_NS}}}time").text = (
            datetime.fromtimestamp(ts / 1000, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")[:-4] + "Z"
        )
        if ts in hr_map:
            ext = ET.SubElement(pt, f"{{{GPX_NS}}}extensions")
            tpx = ET.SubElement(ext, f"{{{TPX_NS}}}TrackPointExtension")
            ET.SubElement(tpx, f"{{{TPX_NS}}}hr").text = str(int(hr_map[ts]))

    return b'<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(gpx, encoding="utf-8")


# ---------------------------------------------------------------------------
# Strava
# ---------------------------------------------------------------------------

def strava_refresh_access_token() -> str:
    resp = requests.post("https://www.strava.com/oauth/token", data={
        "client_id": os.environ["STRAVA_CLIENT_ID"],
        "client_secret": os.environ["STRAVA_CLIENT_SECRET"],
        "refresh_token": os.environ["STRAVA_REFRESH_TOKEN"],
        "grant_type": "refresh_token",
    })
    resp.raise_for_status()
    return resp.json()["access_token"]


def strava_upload_gpx(access_token: str, gpx_bytes: bytes, name: str) -> str:
    with tempfile.NamedTemporaryFile(suffix=".gpx", delete=False) as tf:
        tf.write(gpx_bytes)
        tmp_path = tf.name
    try:
        with open(tmp_path, "rb") as f:
            resp = requests.post(
                "https://www.strava.com/api/v3/uploads",
                headers={"Authorization": f"Bearer {access_token}"},
                data={"data_type": "gpx", "activity_type": "Run", "name": name},
                files={"file": f},
            )
    finally:
        os.unlink(tmp_path)

    if resp.status_code in (400, 409) and "duplicate" in resp.text.lower():
        return "duplicate"
    if resp.status_code == 429:
        raise RuntimeError("Strava rate limit hit — wait 15 min and re-run")
    resp.raise_for_status()
    upload_id = resp.json()["id"]

    for _ in range(20):
        time.sleep(2)
        s = requests.get(f"https://www.strava.com/api/v3/uploads/{upload_id}",
                         headers={"Authorization": f"Bearer {access_token}"})
        s.raise_for_status()
        info = s.json()
        if info.get("activity_id"):
            return str(info["activity_id"])
        if info.get("error"):
            err = info["error"].lower()
            if "duplicate" in err:
                return "duplicate"
            raise RuntimeError(f"Strava: {info['error']}")
    raise TimeoutError(f"Strava upload {upload_id} timed out")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--limit", type=int, help="Process at most N activities")
    parser.add_argument("--since", help="Only activities on/after YYYY-MM-DD")
    parser.add_argument("--include-indoor", action="store_true",
                        help="Also upload runs with no GPS (e.g. treadmill)")
    args = parser.parse_args()

    for k in ("STRAVA_CLIENT_ID", "STRAVA_CLIENT_SECRET", "STRAVA_REFRESH_TOKEN"):
        if not os.environ.get(k):
            raise SystemExit(f"ERROR: {k} not set. Run: python3 setup_strava.py")
    if not os.environ.get("NIKE_BEARER_TOKEN"):
        raise SystemExit("ERROR: NIKE_BEARER_TOKEN not set. Run: python3 setup_nike.py")

    since_ms = 0
    if args.since:
        since_ms = int(datetime.fromisoformat(args.since).replace(tzinfo=timezone.utc).timestamp() * 1000)

    conn = init_db()

    print("Fetching Nike activity list...")
    activities = nike_list_activities(since_ms)
    activities.sort(key=lambda a: a.get("start_epoch_ms", 0))
    print(f"  Found {len(activities)} Nike activities")

    to_sync = [a for a in activities if not is_synced(conn, a.get("id"))]
    print(f"  {len(to_sync)} new  ({len(activities) - len(to_sync)} already synced)")

    if args.limit:
        to_sync = to_sync[:args.limit]
        print(f"  --limit {args.limit}: processing first {len(to_sync)} only")

    if args.dry_run:
        for a in to_sync[:50]:
            ts = a.get("start_epoch_ms", 0)
            dt = datetime.fromtimestamp(ts / 1000).strftime("%Y-%m-%d %H:%M") if ts else "?"
            tags = a.get("tags", {})
            print(f"  {dt}  {tags.get('com.nike.name', '(no name)')}  [{a.get('id')}]")
        if len(to_sync) > 50:
            print(f"  ... and {len(to_sync) - 50} more")
        return

    if not to_sync:
        print("Nothing to do.")
        return

    print("\nRefreshing Strava token...")
    access_token = strava_refresh_access_token()
    token_at = time.time()
    errors = []
    skipped_indoor = 0

    for activity in tqdm(to_sync, desc="Uploading", unit="run"):
        aid = str(activity.get("id"))
        ts = activity.get("start_epoch_ms", 0)
        dt = datetime.fromtimestamp(ts / 1000).strftime("%Y-%m-%d %H:%M") if ts else "?"
        name = activity.get("tags", {}).get("com.nike.name") or "Nike Run"

        if time.time() - token_at > 3000:
            access_token = strava_refresh_access_token()
            token_at = time.time()

        try:
            detail = nike_get_activity_detail(aid)
            try:
                gpx_bytes = build_gpx(detail)
            except ValueError as e:
                if not args.include_indoor:
                    skipped_indoor += 1
                    tqdm.write(f"  SKIP {dt}  {name}  (no GPS — use --include-indoor to force)")
                    continue
                # Indoor runs without GPS can't be uploaded as GPX; skip
                skipped_indoor += 1
                tqdm.write(f"  SKIP {dt}  {name}  ({e})")
                continue

            strava_id = strava_upload_gpx(access_token, gpx_bytes, name)
            mark_synced(conn, aid, strava_id)
            tag = "DUP" if strava_id == "duplicate" else "OK "
            tqdm.write(f"  {tag} {dt}  {name}  → {strava_id}")
        except Exception as e:
            err_str = str(e)
            tqdm.write(f"  ERR {dt}  {name}: {err_str}")
            errors.append((aid, name, err_str))
            if "rate limit" in err_str.lower():
                tqdm.write("\nStrava rate limit reached. Stopping. Re-run later to resume.")
                break
        finally:
            time.sleep(0.4)

    done = len(to_sync) - len(errors) - skipped_indoor
    print(f"\nDone. {done} processed, {skipped_indoor} indoor skipped, {len(errors)} failed.")
    if errors:
        print("\nFailures:")
        for aid, name, err in errors[:20]:
            print(f"  {aid}  {name}: {err}")
        if len(errors) > 20:
            print(f"  ... and {len(errors) - 20} more")


if __name__ == "__main__":
    main()
