"""Per-track DJ data: Camelot key, BPM, energy.

Spotify no longer serves audio features (key/tempo/energy) to this app, so
we merge two local sources instead:

- Exportify CSVs (the full playlist dump plus the older Crates folder).
  They carry Key (0-11 pitch class), Mode (1 major / 0 minor), Tempo, Energy.
- Rekordbox collection: key and BPM analysed from the actual audio files.

Where both know a track, Rekordbox wins for key and BPM (it analysed the
file you will actually play); energy only exists in the CSVs.
"""

import csv
import glob
import os
import re

DEFAULT_CRATES_DIR = os.path.expanduser(
    "~/Documents/DJ Mo/Music Export and Playlists/Crates"
)
# Full Exportify dump of every playlist (Dec 2026). Override with
# HOUSEFINDER_EXPORTS_DIR; drop newer exports in here to refresh data.
DEFAULT_EXPORTS_DIR = os.path.expanduser("~/Desktop/spotify_playlists")
CRATE_NAMES = {"Openers", "Risers", "Fillers", "Bangers", "Closer"}
# Playlists that count as "your DJ library" for bridge suggestions (export
# file names, underscores for spaces; a trailing * matches a prefix). Liked
# Songs and friends are left out — too much non-house in there.
BRIDGE_PLAYLISTS = ["Openers", "Risers", "Fillers", "Bangers", "Closer",
                    "Chiller", "Next_Set", "Club_Mo*"]

# Camelot wheel. Index = pitch class (0=C ... 11=B).
_MAJOR_CAMELOT = ["8B", "3B", "10B", "5B", "12B", "7B", "2B", "9B", "4B", "11B", "6B", "1B"]
_MINOR_CAMELOT = ["5A", "12A", "7A", "2A", "9A", "4A", "11A", "6A", "1A", "8A", "3A", "10A"]

_NOTE_TO_PC = {
    "C": 0, "B#": 0, "C#": 1, "Db": 1, "D": 2, "D#": 3, "Eb": 3, "E": 4, "Fb": 4,
    "F": 5, "E#": 5, "F#": 6, "Gb": 6, "G": 7, "G#": 8, "Ab": 8, "A": 9,
    "A#": 10, "Bb": 10, "B": 11, "Cb": 11,
}


# --- Key conversion ---


def camelot_from_pitch(key, mode):
    """Spotify-style key (0-11, -1 unknown) + mode (1 major, 0 minor) -> '8A'."""
    try:
        key, mode = int(key), int(mode)
    except (TypeError, ValueError):
        return None
    if not 0 <= key <= 11:
        return None
    return (_MAJOR_CAMELOT if mode == 1 else _MINOR_CAMELOT)[key]


def camelot_from_name(name):
    """Musical key name ('Bm', 'F#', 'Abm') or Camelot ('8A') -> '8A'."""
    if not name:
        return None
    name = name.strip()
    m = re.fullmatch(r"(\d{1,2})([ABab])", name)
    if m and 1 <= int(m.group(1)) <= 12:
        return f"{int(m.group(1))}{m.group(2).upper()}"
    m = re.fullmatch(r"([A-Ga-g][#b]?)\s*(m|min|minor)?", name)
    if not m:
        return None
    root = m.group(1)[0].upper() + m.group(1)[1:]
    pc = _NOTE_TO_PC.get(root)
    if pc is None:
        return None
    return (_MINOR_CAMELOT if m.group(2) else _MAJOR_CAMELOT)[pc]


def camelot_distance(a, b):
    """Steps between two Camelot keys: 0 same, 1 adjacent/relative, 2+ further.

    Moving one number around the wheel costs 1; switching A<->B costs 1.
    """
    pa, pb = _parse_camelot(a), _parse_camelot(b)
    if not pa or not pb:
        return None
    diff = abs(pa[0] - pb[0])
    return min(diff, 12 - diff) + (pa[1] != pb[1])


def _parse_camelot(c):
    m = re.fullmatch(r"(\d{1,2})([AB])", c or "")
    return (int(m.group(1)), m.group(2)) if m else None


# --- Title / artist matching ---

_GENERIC_VERSION = re.compile(
    r"\b(original|extended|radio|club|album|single)\s*(mix|edit|version)\b"
    r"|\b(radio edit|edit|remaster(ed)?(\s*\d{4})?)\b",
    re.I,
)


def _norm_title(title):
    """Normalise so 'X - Y Remix' == 'X (Y Remix)' and generic mix tags vanish."""
    t = title or ""
    t = re.sub(r"\s+-\s+", " (", t, count=1) + (")" if re.search(r"\s+-\s+", t) else "")
    t = _GENERIC_VERSION.sub(" ", t)
    t = re.sub(r"\bfeat\.?\b.*?(?=[)\]]|$)", " ", t, flags=re.I)
    t = re.sub(r"[^\w]+", " ", t.lower())
    return " ".join(t.split())


def _norm_artists(artists):
    """'A, B & C feat. D' -> {'a', 'b', 'c', 'd'}."""
    parts = re.split(r",|;|&|\bfeat\.?\b|\bft\.?\b|\bx\b|\band\b|/", artists or "", flags=re.I)
    names = {" ".join(re.sub(r"[^\w]+", " ", p.lower()).split()) for p in parts}
    names.discard("")
    return names


# --- Sources ---


def export_dirs(crates_dir=None):
    """Folders of Exportify CSVs to read, newest-data folder first.

    HOUSEFINDER_EXPORTS_DIR may list several folders separated by ':'.
    """
    dirs = []
    env = os.environ.get("HOUSEFINDER_EXPORTS_DIR")
    dirs += [os.path.expanduser(d) for d in env.split(":")] if env else [DEFAULT_EXPORTS_DIR]
    dirs.append(crates_dir or os.environ.get("HOUSEFINDER_CRATES_DIR") or DEFAULT_CRATES_DIR)
    return [d for d in dirs if os.path.isdir(d)]


def load_crates(crates_dir=None):
    """Return {spotify_track_id: {...}} from every Exportify CSV we can find.

    Any playlist export contributes key/BPM/energy; only files named after one
    of the five DJ crates add a crate label.
    """
    out = {}
    for d in export_dirs(crates_dir):
        for path in sorted(glob.glob(os.path.join(d, "*.csv"))):
            playlist = os.path.splitext(os.path.basename(path))[0]
            crate = playlist if playlist in CRATE_NAMES else None
            with open(path, encoding="utf-8-sig", newline="") as fh:
                for row in csv.DictReader(fh):
                    uri = row.get("Track URI", "")
                    tid = uri.rsplit(":", 1)[-1] if uri.startswith("spotify:track:") else None
                    if not tid:
                        continue
                    rec = out.get(tid)
                    if rec is None or not rec["camelot"]:
                        camelot = camelot_from_pitch(row.get("Key"), row.get("Mode"))
                        if rec is None or camelot:
                            rec = out[tid] = {
                                "camelot": camelot,
                                "bpm": _float(row.get("Tempo")) or None,
                                "energy": _float(row.get("Energy")),
                                "crates": rec["crates"] if rec else [],
                                "playlists": rec["playlists"] if rec else set(),
                                "title": row.get("Track Name", ""),
                                "artists": row.get("Artist Name(s)", "").replace(";", ", "),
                            }
                    rec["playlists"].add(playlist)
                    if crate and crate not in rec["crates"]:
                        rec["crates"].append(crate)
    return out


def load_rekordbox():
    """Return a list of Rekordbox collection tracks, or [] if unavailable."""
    try:
        import warnings
        warnings.filterwarnings("ignore")
        from pyrekordbox import Rekordbox6Database
        db = Rekordbox6Database()
        rows = list(db.get_content())
    except Exception:
        return []
    tracks = []
    for c in rows:
        path = c.FolderPath or ""
        tracks.append({
            "rb_id": c.ID,
            "title": c.Title or "",
            "artists": c.ArtistName or "",
            "bpm": (c.BPM / 100.0) if c.BPM else None,
            "camelot": camelot_from_name(c.Key.ScaleName) if c.Key else None,
            "path": path,
            "file_exists": bool(path) and os.path.exists(path),
        })
    return tracks


def _in_bridge_pool(playlist):
    return any(playlist.startswith(p[:-1]) if p.endswith("*") else playlist == p
               for p in BRIDGE_PLAYLISTS)


def _float(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


# --- Transition rating ---

SMOOTH, RISKY, CLASH, UNKNOWN = "smooth", "risky", "clash", "unknown"
_RANK = {SMOOTH: 0, UNKNOWN: 1, RISKY: 2, CLASH: 3}

# BPM change as % of the outgoing track. Under 2.5% you can ride the pitch
# fader without anyone noticing; past 5% vocals and kicks start to sound off.
BPM_SMOOTH_PCT, BPM_RISKY_PCT = 2.5, 5.0
# Energy jumps (0-100 scale) worth flagging. Energy never makes a "clash" —
# a big lift can be deliberate — it just gets a warning.
ENERGY_WARN = 20


def rate_key(a, b):
    d = camelot_distance(a, b)
    if d is None:
        return UNKNOWN, None
    return (SMOOTH if d <= 1 else RISKY if d == 2 else CLASH), d


def rate_bpm(a, b):
    if not a or not b:
        return UNKNOWN, None
    pct = abs(b - a) / a * 100
    return (SMOOTH if pct <= BPM_SMOOTH_PCT else RISKY if pct <= BPM_RISKY_PCT else CLASH), pct


def rate_energy(a, b):
    if a is None or b is None:
        return UNKNOWN, None
    jump = (b - a) * 100
    return (RISKY if abs(jump) >= ENERGY_WARN else SMOOTH), jump


def rate_transition(a, b):
    """a, b: lookup() results for consecutive tracks. Worst rating wins."""
    key, kd = rate_key(a["camelot"], b["camelot"])
    bpm, pct = rate_bpm(a["bpm"], b["bpm"])
    energy, jump = rate_energy(a["energy"], b["energy"])
    known = [r for r in (key, bpm) if r != UNKNOWN]
    overall = max(known + ([energy] if energy != UNKNOWN else []), key=_RANK.get) if known else UNKNOWN
    return {
        "verdict": overall,
        "key": key, "key_steps": kd,
        "bpm": bpm, "bpm_pct": pct,
        "energy": energy, "energy_jump": jump,
    }


# --- Merged index ---


class TrackDataIndex:
    """Look up Camelot key, BPM and energy for Spotify tracks."""

    def __init__(self, crates_dir=None, use_rekordbox=True):
        self.crates = load_crates(crates_dir)
        self.rekordbox = load_rekordbox() if use_rekordbox else []
        self._rb_by_title = {}
        for t in self.rekordbox:
            self._rb_by_title.setdefault(_norm_title(t["title"]), []).append(t)
        # Same song can carry a different Spotify ID (re-release, compilation),
        # so also index the CSVs by title for a title + artist fallback.
        self._csv_by_title = {}
        for rec in self.crates.values():
            self._csv_by_title.setdefault(_norm_title(rec["title"]), []).append(rec)

    @staticmethod
    def _match(index, name, artists, artist_key):
        """Find an entry with the same normalised title and a shared artist."""
        want = _norm_artists(artists)
        for c in index.get(_norm_title(name), []):
            if want & _norm_artists(c[artist_key]):
                return c
        return None

    def match_rekordbox(self, name, artists):
        """Find the Rekordbox track for a Spotify track (title + any shared artist)."""
        return self._match(self._rb_by_title, name, artists, "artists")

    def bridges(self, a, b, exclude_ids=(), limit=2):
        """Tracks from your exports that turn one clash into two easier mixes.

        Each side may be at most 2 Camelot steps, so this can only help when
        a and b are 4 or fewer steps apart; bigger jumps need reordering.
        """
        if not (a["camelot"] and b["camelot"] and a["bpm"] and b["bpm"]):
            return []
        lo_e, hi_e = sorted([a["energy"] or 0, b["energy"] or 1])
        found = []
        for tid, rec in self.crates.items():
            if tid in exclude_ids or not rec["camelot"] or not rec["bpm"]:
                continue
            if not any(_in_bridge_pool(p) for p in rec["playlists"]):
                continue
            ka, kb = camelot_distance(a["camelot"], rec["camelot"]), camelot_distance(rec["camelot"], b["camelot"])
            if ka > 2 or kb > 2:
                continue
            pa = abs(rec["bpm"] - a["bpm"]) / a["bpm"] * 100
            pb = abs(b["bpm"] - rec["bpm"]) / rec["bpm"] * 100
            if pa > BPM_SMOOTH_PCT or pb > BPM_SMOOTH_PCT:
                continue
            e = rec["energy"] if rec["energy"] is not None else (lo_e + hi_e) / 2
            e_off = max(lo_e - e, 0, e - hi_e)  # 0 when energy sits between a and b
            found.append((ka + kb, e_off, pa + pb, tid, rec))
        found.sort(key=lambda x: x[:3])
        return [{"id": tid, "key_steps": (ka, kb), **rec}
                for (_, _, _, tid, rec), (ka, kb) in
                ((f, (camelot_distance(a["camelot"], f[4]["camelot"]), camelot_distance(f[4]["camelot"], b["camelot"])))
                 for f in found[:limit])]

    def lookup(self, track):
        """track: dict with 'id', 'name', 'artists'. Returns merged DJ data."""
        csv_rec = self.crates.get(track.get("id")) or self._match(
            self._csv_by_title, track.get("name", ""), track.get("artists", ""), "artists"
        ) or {}
        rb = self.match_rekordbox(track.get("name", ""), track.get("artists", ""))

        camelot = (rb or {}).get("camelot") or csv_rec.get("camelot")
        bpm = (rb or {}).get("bpm") or csv_rec.get("bpm")
        return {
            "camelot": camelot,
            "key_source": "rekordbox" if rb and rb.get("camelot") else ("csv" if csv_rec.get("camelot") else None),
            "bpm": bpm,
            "bpm_source": "rekordbox" if rb and rb.get("bpm") else ("csv" if csv_rec.get("bpm") else None),
            "energy": csv_rec.get("energy"),
            "crates": csv_rec.get("crates", []),
            "in_rekordbox": rb is not None,
            "file_exists": bool(rb and rb["file_exists"]),
            "rb_path": (rb or {}).get("path"),
        }
