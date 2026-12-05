"""Playlist snapshot store: save/list/load/restore playlist states as JSON.

Snapshots live in a `.snapshots/` directory (cwd-relative, like `.cache`).
Each file captures a playlist's full track list in playlist order, so any
destructive operation (replace/reorder/add) can be rolled back.
"""

import json
import os
import re
from datetime import datetime, timezone

SNAPSHOT_DIR = ".snapshots"


def _slug(name):
    return re.sub(r"[^A-Za-z0-9]+", "-", name).strip("-").lower() or "playlist"


def save_snapshot(playlist_id, playlist_name, tracks, reason="manual"):
    """Write a snapshot file and return its path.

    tracks: list of dicts with at least 'uri'; 'name'/'artists' kept for
    human-readable inspection of the snapshot file.
    """
    os.makedirs(SNAPSHOT_DIR, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    path = os.path.join(SNAPSHOT_DIR, f"{_slug(playlist_name)}_{ts}.json")
    payload = {
        "playlist_id": playlist_id,
        "playlist_name": playlist_name,
        "saved_at": ts,
        "reason": reason,
        "track_count": len(tracks),
        "tracks": [
            {
                "uri": t["uri"],
                "name": t.get("name", ""),
                "artists": t.get("artists", ""),
            }
            for t in tracks
        ],
    }
    with open(path, "w") as fh:
        json.dump(payload, fh, indent=2, ensure_ascii=False)
    return path


def list_snapshots(playlist_name=None):
    """Return snapshot metadata, newest first. Optionally filter by name."""
    if not os.path.isdir(SNAPSHOT_DIR):
        return []
    out = []
    for fname in os.listdir(SNAPSHOT_DIR):
        if not fname.endswith(".json"):
            continue
        path = os.path.join(SNAPSHOT_DIR, fname)
        try:
            with open(path) as fh:
                data = json.load(fh)
        except (OSError, json.JSONDecodeError):
            continue
        if playlist_name and data.get("playlist_name", "").lower() != playlist_name.lower():
            continue
        out.append(
            {
                "file": path,
                "playlist_id": data.get("playlist_id"),
                "playlist_name": data.get("playlist_name"),
                "saved_at": data.get("saved_at"),
                "reason": data.get("reason", ""),
                "track_count": data.get("track_count", 0),
            }
        )
    out.sort(key=lambda s: s.get("saved_at") or "", reverse=True)
    return out


def load_snapshot(path):
    """Load a snapshot file and return its full payload."""
    with open(path) as fh:
        return json.load(fh)
