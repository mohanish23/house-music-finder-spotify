"""Terminal output formatting for House Music Finder."""

import json
import shutil

import click
from tabulate import tabulate


def _truncate(text, max_len):
    """Truncate text with ellipsis if it exceeds max_len."""
    if len(text) <= max_len:
        return text
    return text[: max_len - 1] + "\u2026"


def _get_column_widths():
    """Calculate column widths based on terminal size."""
    term_width = shutil.get_terminal_size((80, 24)).columns
    # Reserve space for: # col (4) + padding (8) + album col (min 15)
    name_width = max(20, (term_width - 12) // 3)
    artist_width = max(15, (term_width - 12) // 4)
    album_width = max(15, (term_width - 12) // 4)
    return name_width, artist_width, album_width


def print_tracks(tracks, numbered=True):
    """Print tracks as a formatted table."""
    if not tracks:
        print_info("No tracks found.")
        return

    name_w, artist_w, album_w = _get_column_widths()
    rows = []
    for i, t in enumerate(tracks, 1):
        row = [
            i if numbered else "",
            _truncate(t["name"], name_w),
            _truncate(t["artists"], artist_w),
            _truncate(t["album"], album_w),
        ]
        rows.append(row)

    headers = ["#", "Track", "Artist(s)", "Album"]
    click.echo(tabulate(rows, headers=headers, tablefmt="simple"))


def print_artists(artists):
    """Print artists as a formatted table."""
    if not artists:
        print_info("No artists found.")
        return

    # Spotify no longer returns genres/followers in search results, so those
    # columns were always "N/A" / "0"; show the link instead.
    rows = [[i, a["name"], a.get("url", "")] for i, a in enumerate(artists, 1)]
    headers = ["#", "Artist", "Spotify"]
    click.echo(tabulate(rows, headers=headers, tablefmt="simple"))


def print_playlists(playlists):
    """Print playlists as a formatted table."""
    if not playlists:
        print_info("No playlists found.")
        return

    rows = []
    for i, p in enumerate(playlists, 1):
        rows.append([i, _truncate(p["name"], 40), p["owner"], p["tracks"]])

    headers = ["#", "Playlist", "Owner", "Tracks"]
    click.echo(tabulate(rows, headers=headers, tablefmt="simple"))


def print_json(data):
    """Print data as formatted JSON."""
    click.echo(json.dumps(data, indent=2))


def print_success(message):
    """Print a green success message."""
    click.echo(click.style(message, fg="green"))


def print_error(message):
    """Print a red error message to stderr."""
    click.echo(click.style(f"Error: {message}", fg="red"), err=True)


def print_info(message):
    """Print a dim informational message."""
    click.echo(click.style(message, dim=True))


def confirm_action(message):
    """Prompt user for confirmation. Returns True if confirmed."""
    return click.confirm(message)


def _format_duration(ms):
    """Format milliseconds as m:ss."""
    total_s = ms // 1000
    return f"{total_s // 60}:{total_s % 60:02d}"


def print_trackdata(tracks, data):
    """Print a playlist with Camelot key, BPM, energy, crate and Rekordbox status.

    tracks: playlist tracks (name, artists, duration_ms).
    data: parallel list of TrackDataIndex.lookup() results.
    """
    name_w, artist_w, _ = _get_column_widths()
    rows = []
    for i, (t, d) in enumerate(zip(tracks, data), 1):
        if d["file_exists"]:
            rb = "yes"
        elif d["in_rekordbox"]:
            rb = "missing file"
        else:
            rb = ""
        rows.append([
            i,
            _truncate(t["name"], name_w),
            _truncate(t["artists"], artist_w),
            d["camelot"] or "?",
            f"{d['bpm']:.0f}" if d["bpm"] else "?",
            f"{d['energy'] * 100:.0f}" if d["energy"] is not None else "?",
            ", ".join(d["crates"]),
            rb,
            _format_duration(t.get("duration_ms", 0)),
        ])
    headers = ["#", "Track", "Artist(s)", "Key", "BPM", "Energy", "Crate", "Rekordbox", "Time"]
    click.echo(tabulate(rows, headers=headers, tablefmt="simple"))

    n = len(tracks)
    keyed = sum(1 for d in data if d["camelot"])
    from_rb = sum(1 for d in data if d["key_source"] == "rekordbox")
    energy = sum(1 for d in data if d["energy"] is not None)
    playable = sum(1 for d in data if d["file_exists"])
    total_ms = sum(t.get("duration_ms", 0) for t in tracks)
    click.echo()
    print_info(
        f"{n} tracks | {_format_duration(total_ms)} | key+BPM known: {keyed}/{n} "
        f"({from_rb} from Rekordbox, {keyed - from_rb} from Exportify) | "
        f"energy known: {energy}/{n} | playable in Rekordbox: {playable}/{n}"
    )


def print_reorder(tracks, data, order):
    """New running order with each track's old position."""
    name_w, artist_w, _ = _get_column_widths()
    rows = []
    for pos, (t, d, old) in enumerate(zip(tracks, data, order), 1):
        moved = "" if old + 1 == pos else f"was {old + 1}"
        rows.append([
            pos, moved,
            _truncate(t["name"], name_w), _truncate(t["artists"], artist_w),
            d["camelot"] or "?",
            f"{d['bpm']:.0f}" if d["bpm"] else "?",
            f"{d['energy'] * 100:.0f}" if d["energy"] is not None else "?",
            _format_duration(t.get("duration_ms", 0)),
        ])
    click.echo(tabulate(rows, headers=["#", "Moved", "Track", "Artist(s)", "Key", "BPM", "Energy", "Time"],
                        tablefmt="simple"))


_VERDICT_STYLE = {
    "smooth": ("✅ smooth", "green"),
    "risky": ("⚠️  risky", "yellow"),
    "clash": ("❌ clash", "red"),
    "unknown": ("?  no data", None),
}


def _key_note(r):
    steps = r["key_steps"]
    if steps is None:
        return ""
    return {0: "same key", 1: "next door"}.get(steps, f"{steps} steps")


def print_keycheck(tracks, data, ratings, bridges):
    """One row per transition, then bridge suggestions for clashes and a tally.

    ratings[i] rates tracks[i] -> tracks[i+1]; bridges maps i -> suggestions.
    """
    name_w, _, _ = _get_column_widths()
    name_w = min(name_w, 28)
    rows = []
    for i, r in enumerate(ratings):
        a, b = data[i], data[i + 1]
        label, colour = _VERDICT_STYLE[r["verdict"]]
        key = f"{a['camelot'] or '?'} → {b['camelot'] or '?'}"
        note = _key_note(r)
        bpm = f"{a['bpm']:.0f} → {b['bpm']:.0f}" if a["bpm"] and b["bpm"] else "?"
        if r["bpm_pct"] is not None and r["bpm_pct"] >= 0.5:
            bpm += f" ({r['bpm_pct']:.1f}%)"
        energy = ""
        if r["energy_jump"] is not None:
            jump = r["energy_jump"]
            energy = f"{a['energy'] * 100:.0f} → {b['energy'] * 100:.0f}"
            if abs(jump) >= 20:
                energy += " big lift" if jump > 0 else " big drop"
        rows.append([
            f"{i + 1}→{i + 2}",
            _truncate(tracks[i]["name"], name_w),
            _truncate(tracks[i + 1]["name"], name_w),
            f"{key} ({note})" if note else key,
            bpm,
            energy,
            click.style(label, fg=colour) if colour else label,
        ])
    click.echo(tabulate(rows, headers=["Mix", "From", "Into", "Key", "BPM", "Energy", "Verdict"], tablefmt="simple"))

    fixable = {i: picks for i, picks in bridges.items() if picks}
    if fixable:
        click.echo(click.style("\nBridge tracks from your library (slot one in between to soften a clash):", bold=True))
        for i, picks in fixable.items():
            click.echo(f"  {i + 1}→{i + 2}  {_truncate(tracks[i]['name'], 30)} → {_truncate(tracks[i + 1]['name'], 30)}")
            for p in picks:
                e = f", energy {p['energy'] * 100:.0f}" if p["energy"] is not None else ""
                steps = "smooth both sides" if max(p["key_steps"]) <= 1 else "better, still a bit risky"
                click.echo(f"        • {p['title']} — {p['artists']}  [{p['camelot']}, {p['bpm']:.0f} BPM{e}] ({steps})")
    stuck = len(bridges) - len(fixable)
    if stuck:
        click.echo()
        print_info(f"{stuck} clash(es) are too far apart on the key wheel for one bridge track — "
                   "reordering the set is the fix.")

    counts = {v: sum(1 for r in ratings if r["verdict"] == v) for v in _VERDICT_STYLE}
    click.echo()
    print_info(
        f"{len(ratings)} transitions: {counts['smooth']} smooth, {counts['risky']} risky, "
        f"{counts['clash']} clash" + (f", {counts['unknown']} no data" if counts["unknown"] else "")
    )
    print_info("Key: same or next-door on the Camelot wheel = smooth, 2 steps = risky, 3+ = clash. "
               "BPM: up to 2.5% = smooth, up to 5% = risky. Energy jumps of 20+ get a warning.")


def print_set_section(section_name, tracks):
    """Print a set section header and its tracks with durations."""
    total_ms = sum(t.get("duration_ms", 0) for t in tracks)
    header = f"\n── {section_name}  [{_format_duration(total_ms)}] ──"
    click.echo(click.style(header, bold=True, fg="cyan"))

    if not tracks:
        click.echo(click.style("  (no tracks)", dim=True))
        return

    name_w, artist_w, _ = _get_column_widths()
    rows = [
        [i, _truncate(t["name"], name_w), _truncate(t["artists"], artist_w), _format_duration(t.get("duration_ms", 0))]
        for i, t in enumerate(tracks, 1)
    ]
    click.echo(tabulate(rows, headers=["#", "Track", "Artist(s)", "Time"], tablefmt="simple"))
