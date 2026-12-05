"""Click CLI entry point for House Music Finder."""

from datetime import datetime

import click

from housefinder.genres import SUBGENRES, get_genre_config, get_search_queries
from housefinder.spotify_client import HouseFinderClient, HouseFinderError, SET_SECTIONS
from housefinder.display import (
    print_tracks,
    print_artists,
    print_playlists,
    print_set_section,
    print_json,
    print_success,
    print_error,
    print_info,
    confirm_action,
)

GENRE_CHOICES = sorted(SUBGENRES.keys()) + ["all"]
TIME_RANGE_MAP = {"short": "short_term", "medium": "medium_term", "long": "long_term"}


def _get_client(ctx):
    """Lazily initialize the Spotify client on first use."""
    if "client" not in ctx.obj:
        try:
            ctx.obj["client"] = HouseFinderClient()
        except HouseFinderError as e:
            print_error(str(e))
            raise SystemExit(1)
    return ctx.obj["client"]


@click.group()
@click.pass_context
def cli(ctx):
    """House Music Finder -- discover and collect house music on Spotify."""
    ctx.ensure_object(dict)


@cli.command()
@click.argument("query")
@click.option(
    "-t", "--type", "search_type",
    type=click.Choice(["track", "artist", "playlist"], case_sensitive=False),
    default="track",
    help="What to search for.",
)
@click.option(
    "-g", "--genre",
    type=click.Choice(GENRE_CHOICES, case_sensitive=False),
    default="all",
    help="House subgenre filter.",
)
@click.option(
    "-n", "--limit",
    type=click.IntRange(1, 10),
    default=10,
    help="Number of results (max 10).",
)
@click.option("--raw", is_flag=True, help="Output raw JSON.")
@click.pass_context
def search(ctx, query, search_type, genre, limit, raw):
    """Search for house music tracks, artists, or playlists."""
    client = _get_client(ctx)

    # Augment query with genre keywords
    if genre != "all":
        config = get_genre_config(genre)
        query = f"{query} {config['search_keywords'][0]}"

    try:
        if search_type == "track":
            results = client.search_tracks(query, limit=limit)
            if raw:
                print_json(results)
            else:
                print_tracks(results)
        elif search_type == "artist":
            results = client.search_artists(query, limit=limit)
            if raw:
                print_json(results)
            else:
                print_artists(results)
        elif search_type == "playlist":
            results = client.search_playlists(query, limit=limit)
            if raw:
                print_json(results)
            else:
                print_playlists(results)
    except HouseFinderError as e:
        print_error(str(e))
        raise SystemExit(1)


@cli.command()
@click.option(
    "-g", "--genre",
    type=click.Choice(GENRE_CHOICES, case_sensitive=False),
    default="all",
    help="House subgenre to explore.",
)
@click.option(
    "-n", "--limit",
    type=click.IntRange(1, 30),
    default=10,
    help="Number of suggestions.",
)
@click.option(
    "--time-range",
    type=click.Choice(["short", "medium", "long"], case_sensitive=False),
    default="medium",
    help="Listening history window.",
)
@click.option(
    "--seed-artist",
    multiple=True,
    help="Artist name to seed from (repeatable, max 3).",
)
@click.option(
    "--no-personalize",
    is_flag=True,
    help="Skip user listening history, use genre seeds only.",
)
@click.option("--raw", is_flag=True, help="Output raw JSON.")
@click.pass_context
def discover(ctx, genre, limit, time_range, seed_artist, no_personalize, raw):
    """Get personalized house music suggestions based on your listening."""
    client = _get_client(ctx)
    sp_time_range = TIME_RANGE_MAP[time_range]

    genre_name = get_genre_config(genre)["name"]
    print_info(f"Discovering {genre_name} tracks...")

    try:
        tracks = client.discover_tracks(
            genre_key=genre,
            limit=limit,
            time_range=sp_time_range,
            seed_artists=list(seed_artist) if seed_artist else None,
            personalize=not no_personalize,
        )
    except HouseFinderError as e:
        print_error(str(e))
        raise SystemExit(1)

    if not tracks:
        print_info("No tracks found. Try a different genre or use --no-personalize.")
        return

    print_info(f"Found {len(tracks)} {genre_name} tracks:\n")
    if raw:
        print_json(tracks)
    else:
        print_tracks(tracks)


@cli.command()
@click.option(
    "-g", "--genre",
    type=click.Choice(GENRE_CHOICES, case_sensitive=False),
    default="all",
    help="Subgenre for the playlist.",
)
@click.option(
    "-n", "--limit",
    type=click.IntRange(1, 50),
    default=20,
    help="Number of tracks to include.",
)
@click.option("--name", default=None, help="Playlist name.")
@click.option("--description", default="", help="Playlist description.")
@click.option("--private", "is_private", is_flag=True, help="Create as private.")
@click.option("--dry-run", is_flag=True, help="Preview without creating.")
@click.option(
    "--time-range",
    type=click.Choice(["short", "medium", "long"], case_sensitive=False),
    default="medium",
    help="Listening history window for discovery.",
)
@click.pass_context
def playlist(ctx, genre, limit, name, description, is_private, dry_run, time_range):
    """Build and save a house music playlist to your Spotify account."""
    client = _get_client(ctx)
    sp_time_range = TIME_RANGE_MAP[time_range]
    genre_config = get_genre_config(genre)

    print_info(f"Finding {genre_config['name']} tracks...")

    try:
        tracks = client.discover_tracks(
            genre_key=genre,
            limit=limit,
            time_range=sp_time_range,
            personalize=True,
        )
    except HouseFinderError as e:
        print_error(str(e))
        raise SystemExit(1)

    if not tracks:
        print_info("No tracks found. Cannot create an empty playlist.")
        return

    print_info(f"\nPlaylist preview ({len(tracks)} tracks):\n")
    print_tracks(tracks)
    click.echo()

    if dry_run:
        print_info("Dry run — no playlist created.")
        return

    # Generate name if not provided
    if not name:
        now = datetime.now()
        name = f"{genre_config['name']} Finds - {now.strftime('%b %Y')}"

    if not description:
        description = f"Auto-generated {genre_config['name']} playlist by House Music Finder"

    if not confirm_action(f"Create playlist '{name}' with {len(tracks)} tracks?"):
        print_info("Cancelled.")
        return

    try:
        pl = client.create_playlist(name, description=description, public=not is_private)
        track_uris = [t["uri"] for t in tracks]
        client.add_tracks_to_playlist(pl["id"], track_uris)
    except HouseFinderError as e:
        print_error(str(e))
        raise SystemExit(1)

    print_success(f"\nCreated playlist '{pl['name']}' with {len(tracks)} tracks!")
    print_success(f"Open in Spotify: {pl['url']}")


@cli.command("weekly-set")
@click.option(
    "--minutes",
    type=click.IntRange(30, 180),
    default=60,
    help="Target set duration in minutes (default: 60).",
)
@click.option("--name", default=None, help="Playlist name (default: auto-generated).")
@click.option("--private", "is_private", is_flag=True, help="Create as private.")
@click.option("--dry-run", is_flag=True, help="Preview without saving to Spotify.")
@click.option("--raw", is_flag=True, help="Output raw JSON.")
@click.pass_context
def weekly_set(ctx, minutes, name, is_private, dry_run, raw):
    """Build a weekly set from your Openers, Risers, Bangers, Fillers, and Closers playlists."""
    client = _get_client(ctx)
    print_info(f"Building {minutes}-minute set from your section playlists...")

    try:
        set_tracks = client.build_weekly_set(target_minutes=minutes)
    except HouseFinderError as e:
        print_error(str(e))
        raise SystemExit(1)

    all_tracks = [t for section in SET_SECTIONS for t in set_tracks.get(section, [])]
    if not all_tracks:
        print_info("No tracks found across your section playlists.")
        return

    if raw:
        print_json(set_tracks)
        return

    for section in SET_SECTIONS:
        print_set_section(section, set_tracks.get(section, []))

    total_ms = sum(t.get("duration_ms", 0) for t in all_tracks)
    total_min = total_ms // 60000
    total_sec = (total_ms % 60000) // 1000
    click.echo()
    print_info(f"Total: {len(all_tracks)} tracks  |  {total_min}:{total_sec:02d}")
    click.echo()

    if dry_run:
        print_info("Dry run — no playlist created.")
        return

    if not name:
        now = datetime.now()
        name = f"Weekly Set — {now.strftime('%b %d, %Y')}"

    if not confirm_action(f"Save '{name}' ({len(all_tracks)} tracks) to Spotify?"):
        print_info("Cancelled.")
        return

    try:
        pl = client.create_playlist(
            name,
            description=f"{minutes}-min house set — {datetime.now().strftime('%b %d, %Y')}",
            public=not is_private,
        )
        client.add_tracks_to_playlist(pl["id"], [t["uri"] for t in all_tracks])
    except HouseFinderError as e:
        print_error(str(e))
        raise SystemExit(1)

    print_success(f"\nSaved '{pl['name']}' ({len(all_tracks)} tracks) to Spotify!")
    print_success(f"Open: {pl['url']}")


# --- Snapshots ---


@cli.command()
@click.argument("playlist_name")
@click.pass_context
def snapshot(ctx, playlist_name):
    """Save a snapshot of a playlist's current track list."""
    client = _get_client(ctx)
    try:
        pl = client.find_playlist(playlist_name)
        path = client.snapshot_playlist(pl["id"], reason="manual")
    except HouseFinderError as e:
        print_error(str(e))
        raise SystemExit(1)
    print_success(f"Snapshot saved: {path}")


@cli.command(name="snapshots")
@click.option("-p", "--playlist", default=None, help="Filter by playlist name.")
@click.pass_context
def snapshots_cmd(ctx, playlist):
    """List saved playlist snapshots (newest first)."""
    from housefinder import snapshots as snaps

    entries = snaps.list_snapshots(playlist_name=playlist)
    if not entries:
        print_info("No snapshots found.")
        return
    for i, s in enumerate(entries, 1):
        print_info(
            f"{i:>3}. [{s['saved_at']}] {s['playlist_name']}"
            f"  ({s['track_count']} tracks, {s['reason']})"
        )


@cli.command()
@click.argument("playlist_name")
@click.option(
    "-i", "--index", type=int, default=1,
    help="Which snapshot to restore (1 = newest, per `housefinder snapshots`).",
)
@click.pass_context
def restore(ctx, playlist_name, index):
    """Restore a playlist to a previous snapshot."""
    from housefinder import snapshots as snaps

    client = _get_client(ctx)
    entries = snaps.list_snapshots(playlist_name=playlist_name)
    if not entries:
        print_error(f"No snapshots found for {playlist_name!r}.")
        raise SystemExit(1)
    if not 1 <= index <= len(entries):
        print_error(f"Index {index} out of range (1-{len(entries)}).")
        raise SystemExit(1)

    target = entries[index - 1]
    if not confirm_action(
        f"Restore '{target['playlist_name']}' to snapshot from "
        f"{target['saved_at']} ({target['track_count']} tracks)? "
        f"Current state will be snapshotted first"
    ):
        print_info("Cancelled.")
        return

    try:
        data = client.restore_snapshot(target["file"])
    except HouseFinderError as e:
        print_error(str(e))
        raise SystemExit(1)
    print_success(
        f"Restored '{data['playlist_name']}' to {data['saved_at']} "
        f"({data['track_count']} tracks)."
    )


if __name__ == "__main__":
    cli()
