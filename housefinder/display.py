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
